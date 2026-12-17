"""One outbound LiveKit worker. Sarvam owns endpointing. No automatic LLM replies."""

import asyncio
import json
import logging
from contextlib import aclosing
from importlib.metadata import version
from time import monotonic
from uuid import uuid4

import httpx
from livekit import agents, rtc
from livekit.plugins import sarvam

from .contracts import Event, Reply, WorkerSettings

EventType = agents.stt.SpeechEventType
OPTIONS = agents.APIConnectOptions(max_retry=0, timeout=8)


def providers(cfg):
    if not cfg.sarvam_api_key.get_secret_value():
        raise RuntimeError("Set SARVAM_API_KEY in .env.worker")
    if any(version(name) != "1.9.2" for name in ("livekit-agents", "livekit-plugins-sarvam")):
        raise RuntimeError("Use uv sync --locked --extra voice")
    key = cfg.sarvam_api_key.get_secret_value()
    args = dict(model=cfg.sarvam_stt_model, mode=cfg.sarvam_stt_mode, api_key=key)
    stt = (
        sarvam.STTRealtime(language="auto", endpointing="vad", **args)
        if cfg.sarvam_stt_api == "realtime"
        else sarvam.STT(language="unknown", **args)
    )
    tts = sarvam.TTS(
        model=cfg.sarvam_tts_model,
        speaker=cfg.sarvam_tts_speaker,
        target_language_code="en-IN",
        speech_sample_rate=24000,
        api_key=key,
    )
    return stt, tts


class Dialogue:
    def __init__(self, client, interaction, source, tts):
        self.client = client
        self.interaction = interaction
        self.source = source
        self.tts = tts
        self.generation = str(uuid4())
        self.task = None
        self.lock = asyncio.Lock()
        self.stopped = asyncio.Event()
        self.speaking = False
        self.state = {}
        self.audio_position = 0.0

    async def refresh(self):
        resp = await self.client.get("/state")
        resp.raise_for_status()
        self.state = resp.json()
        if self.state["phase"] in ("connecting", "connected", "failed", "operator", "ended"):
            self.stop()

    def stop(self):
        self.source.clear_queue()
        self.stopped.set()
        if self.task and self.task != asyncio.current_task():
            self.task.cancel()

    async def send(self, kind, generation, **fields):
        async with self.lock:
            if generation != self.generation or self.stopped.is_set():
                return None
            p = self.state.get("proposal") or {}
            event = Event(
                interaction=self.interaction,
                event=uuid4(),
                generation=generation,
                version=self.state["version"],
                language=self.state["language"],
                kind=kind,
                proposal=p.get("id"),
                checkpoint=p.get("checkpoint"),
                **fields,
            )
            try:
                response = await self.client.post("/events", json=event.model_dump(mode="json"))
                if response.status_code == 409:
                    await self.refresh()
                    return None
                response.raise_for_status()
                reply = Reply.model_validate(response.json())
            except httpx.TransportError:
                # Reconcile by reading state. Never replay an uncertain mutation.
                await self.refresh()
                return None
            self.state.update(reply.model_dump(mode="json"))
            return reply

    async def start(self):
        interrupted = self.speaking
        before = monotonic()
        if self.task:
            self.task.cancel()
        self.source.clear_queue()
        self.speaking = False
        self.generation = str(uuid4())
        metrics = {"stop_ms": (monotonic() - before) * 1000} if interrupted else {}
        await self.refresh()
        result = await self.send(
            "interrupt" if interrupted else "start", self.generation, metrics=metrics
        )
        return bool(result)

    async def respond(self, text, generation, end, seconds, delay):
        try:
            timing = {"stt_s": seconds}
            if delay is not None:
                timing["stt_ms"] = 1000 * delay
            reply = await self.send("turn", generation, transcript=text, metrics=timing)
            if reply is None or generation != self.generation or self.stopped.is_set():
                return
            speech = " ".join(reply.speech)
            if not speech:
                return
            self.tts.update_options(
                target_language_code="en-IN" if reply.language == "en" else "hi-IN"
            )
            self.speaking = True
            started = monotonic()
            metrics = {"audio_s": 0.0, "characters": len(speech)}
            speech_id = ""
            async with (
                asyncio.timeout(30),
                self.tts.synthesize(speech, conn_options=OPTIONS) as audio,
            ):
                async for item in audio:
                    if generation != self.generation or self.stopped.is_set():
                        return
                    if not speech_id:
                        speech_id = item.request_id
                        metrics.update(
                            tts_ms=1000 * (monotonic() - started),
                            answer_ms=1000 * (monotonic() - end),
                        )
                    metrics["audio_s"] += item.frame.duration
                    await self.source.capture_frame(item.frame)
                await self.source.wait_for_playout()
            if not speech_id:
                raise RuntimeError("Empty audio")
            await self.send(
                "played" if reply.proposal else "metrics",
                generation,
                speech_id=speech_id,
                metrics=metrics,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logging.error("Speech response unavailable (%s)", type(exc).__name__)
            try:
                await self.send("error", generation, speech_id="response-" + type(exc).__name__)
            finally:
                self.stop()
        finally:
            if self.generation == generation:
                self.speaking = False

    async def listen(self, stream):
        # Sarvam realtime VAD can send END before FINAL. Pair both once per
        # utterance, and discard any unfinished state on a new speech start.
        active = False
        stopped = None
        parts = []
        delay = None
        started = monotonic()
        async for event in stream:
            if event.type == EventType.START_OF_SPEECH:
                parts.clear()
                stopped = delay = None
                started = monotonic()
                active = await self.start()
                continue
            if not active:
                continue
            if event.type == EventType.FINAL_TRANSCRIPT and event.alternatives:
                parts.append(event.alternatives[0].text)
                offset = getattr(event.alternatives[0], "end_time", 0)
                if offset and 0 < offset <= self.audio_position:
                    delay = self.audio_position - offset
            elif event.type == EventType.END_OF_SPEECH:
                stopped = monotonic()
            text = " ".join(parts).strip()
            if stopped is not None and text:
                active = False
                self.task = asyncio.create_task(
                    self.respond(text, self.generation, stopped, stopped - started, delay)
                )
        raise ConnectionError("Sarvam stream closed")


async def feed(audio, stream, dialogue):
    async for item in audio:
        stream.push_frame(item.frame)
        dialogue.audio_position += item.frame.duration
    stream.end_input()


async def job(ctx: agents.JobContext):
    cfg = WorkerSettings()
    metadata = json.loads(ctx.job.metadata)
    await ctx.connect(auto_subscribe=agents.AutoSubscribe.AUDIO_ONLY)
    if ctx.room.name != metadata["room"]:
        return
    async with httpx.AsyncClient(base_url=cfg.api_base_url, timeout=15) as client:
        assignment = await client.post(
            "/assign",
            json=metadata,
            headers={"Authorization": "Bearer " + cfg.internal_agent_secret.get_secret_value()},
        )
        assignment.raise_for_status()
        client.headers["Authorization"] = "Bearer " + assignment.json()["token"]
        stt, tts = providers(cfg)
        source = rtc.AudioSource(24000, 1, queue_size_ms=200)
        d = Dialogue(client, metadata["interaction"], source, tts)

        @ctx.room.on("participant_connected")
        def joined(participant):
            if participant.identity.startswith("operator-"):
                d.stop()

        @ctx.room.on("participant_disconnected")
        def left(participant):
            if participant.identity == "caller":
                d.stop()

        failure = "stream-ended"
        try:
            await d.refresh()
            if d.stopped.is_set():
                return
            caller = await asyncio.wait_for(ctx.wait_for_participant(identity="caller"), 25)
            await ctx.room.local_participant.publish_track(
                rtc.LocalAudioTrack.create_audio_track("Kahiye", source),
                rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE),
            )
            (await client.post("/agent")).raise_for_status()
            renewed = monotonic()
            async with (
                aclosing(
                    rtc.AudioStream.from_participant(
                        participant=caller,
                        track_source=rtc.TrackSource.SOURCE_MICROPHONE,
                        sample_rate=16000,
                        num_channels=1,
                    )
                ) as audio,
                stt.stream(conn_options=OPTIONS) as stream,
            ):
                tasks = [
                    asyncio.create_task(fn)
                    for fn in (d.listen(stream), feed(audio, stream, d), d.stopped.wait())
                ]
                try:
                    async with asyncio.timeout(600):
                        while not d.stopped.is_set():
                            done, _ = await asyncio.wait(
                                tasks, timeout=1, return_when=asyncio.FIRST_COMPLETED
                            )
                            if done:
                                for task in done:
                                    task.result()
                                break
                            status = await client.get("/state")
                            if status.status_code != 200 or status.json()["phase"] in (
                                "queued",
                                "connecting",
                                "connected",
                                "failed",
                                "operator",
                                "ended",
                            ):
                                d.stop()
                            elif monotonic() - renewed >= 8:
                                (await client.post("/agent")).raise_for_status()
                                renewed = monotonic()
                finally:
                    for task in tasks:
                        task.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
        except Exception as exc:
            failure = "media-" + type(exc).__name__
            logging.error("Media stopped (%s)", failure)
        finally:
            try:
                if not d.stopped.is_set():
                    await d.send("error", d.generation, speech_id=failure)
            finally:
                d.stop()
                await asyncio.gather(
                    stt.aclose(), tts.aclose(), source.aclose(), return_exceptions=True
                )
                ctx.shutdown()


async def heartbeat(cfg, server):
    async with httpx.AsyncClient(base_url=cfg.api_base_url, timeout=4) as client:
        while True:
            try:
                if server._registered.is_set():
                    response = await client.post(
                        "/worker",
                        headers={
                            "Authorization": "Bearer "
                            + cfg.internal_agent_secret.get_secret_value()
                        },
                        json={
                            "path": cfg.sarvam_stt_api,
                            "model": cfg.sarvam_stt_model,
                            "tts": cfg.sarvam_tts_model,
                            "speaker": cfg.sarvam_tts_speaker,
                            "name": cfg.agent_name,
                        },
                    )
                    response.raise_for_status()
            except httpx.HTTPError:
                logging.warning("API heartbeat unavailable")
            if cfg.hosted_agent:
                # Cloud dispatch can wake a sleeping agent. Avoid keeping the API awake.
                return
            await asyncio.sleep(10)


def agent_server(cfg):
    if not cfg.sarvam_api_key.get_secret_value():
        raise SystemExit("Speech provider credentials missing.")
    credentials = {}
    if not cfg.hosted_agent:
        if not cfg.media_ready:
            raise SystemExit("Local LiveKit credentials missing.")
        credentials = dict(
            ws_url=cfg.livekit_url,
            api_key=cfg.livekit_api_key,
            api_secret=cfg.livekit_api_secret.get_secret_value(),
        )
    # Cloud supplies the SDK's worker token. Never substitute the API's keys.
    return agents.AgentServer(
        **credentials,
        num_idle_processes=0,
        job_executor_type=agents.JobExecutorType.THREAD,
        drain_timeout=20,
    )


def main():
    cfg = WorkerSettings()
    server = agent_server(cfg)
    server.rtc_session(agent_name=cfg.agent_name)(job)
    tasks = set()

    @server.on("worker_registered")
    def registered(*_):
        if not tasks:
            task = asyncio.create_task(heartbeat(cfg, server))
            tasks.add(task)
            task.add_done_callback(tasks.discard)

    agents.cli.run_app(server)


if __name__ == "__main__":
    main()
