"""Explicit small provider probes. No source files or customer data are used."""

import argparse
import asyncio
import json
import logging


def gemini():
    from .db import settings
    from .gemini import ProviderError, embed, suggest

    cfg = settings()
    metrics = {}
    answer = suggest("How much is in my bank account?", metrics)
    result = dict(
        generation=cfg.gemini_model,
        embedding=cfg.embedding_model,
        intent=metrics.get("model_error", answer.intent),
    )
    try:
        a, b = embed(
            ["Open a savings account", "Book a term deposit"],
            metrics,
            titles=["Savings", "Deposit"],
        )
        q = embed(["What is a savings account?"], metrics)[0]
        result["vectors"] = (
            "ok" if a != b and len(a) == len(b) == len(q) == cfg.embedding_dimension else "invalid"
        )
    except ProviderError as e:
        result["vectors"] = str(e)
    print(json.dumps(dict(**result, **metrics)))
    return result["intent"] == "balance" and result["vectors"] == "ok"


async def speech():
    from livekit import api, rtc
    from livekit.agents.utils import http_context

    from .contracts import WorkerSettings
    from .worker import OPTIONS, EventType, providers

    cfg = WorkerSettings()
    result = {"livekit": "blocked", "tts": "blocked", "stt": "blocked"}
    step = "livekit"
    try:
        async with (
            asyncio.timeout(12),
            api.LiveKitAPI(
                cfg.livekit_url, cfg.livekit_api_key, cfg.livekit_api_secret.get_secret_value()
            ) as lk,
        ):
            await lk.room.list_rooms(api.ListRoomsRequest(names=["kahiye-preflight"]))
        result[step] = "ok"
        step = "tts"
        http_context._new_session_ctx()
        stt, tts = providers(cfg)
        try:
            frames = []
            async with (
                asyncio.timeout(18),
                tts.synthesize(
                    "Please check my savings account balance.", conn_options=OPTIONS
                ) as audio,
            ):
                async for chunk in audio:
                    frames.append(chunk.frame)
            if not frames:
                raise ValueError
            result[step] = "ok"
            step = "stt"
            resampler = rtc.AudioResampler(input_rate=24000, output_rate=16000, num_channels=1)
            async with asyncio.timeout(24), stt.stream(conn_options=OPTIONS) as stream:
                for frame in frames:
                    for item in resampler.push(frame):
                        stream.push_frame(item)
                for item in resampler.flush():
                    stream.push_frame(item)
                for _ in range(100):
                    stream.push_frame(rtc.AudioFrame.create(16000, 1, 320))
                stream.end_input()
                async for e in stream:
                    if (
                        e.type == EventType.FINAL_TRANSCRIPT
                        and e.alternatives
                        and e.alternatives[0].text.strip()
                    ):
                        result[step] = "ok"
                        break
        finally:
            await stt.aclose()
            await tts.aclose()
            await http_context._close_http_ctx()
    except Exception as exc:
        result[step] = type(exc).__name__
    print(
        json.dumps(dict(**result, stt_model=cfg.sarvam_stt_model, tts_model=cfg.sarvam_tts_model))
    )
    return set(result.values()) == {"ok"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("provider", choices=["gemini", "speech"])
    logging.disable(logging.CRITICAL)
    ok = gemini() if parser.parse_args().provider == "gemini" else asyncio.run(speech())
    raise SystemExit(0 if ok else 1)
