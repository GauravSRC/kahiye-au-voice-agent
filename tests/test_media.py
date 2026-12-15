import asyncio
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from kahiye.api import app, video_token
from kahiye.auth import token
from kahiye.contracts import WorkerSettings
from kahiye.db import Call, now, sessions, uid
from kahiye.gemini import ProviderError, suggest
from kahiye.worker import Dialogue, EventType, providers

from .test_journeys import Browser

pytestmark = pytest.mark.usefixtures("baseline")


def test_interrupt_prevents_voice_consent():
    with TestClient(app) as client:
        b = Browser(client)
        b.verify()
        with sessions().begin() as db:
            c = db.get(Call, b.id)
            c.voice = True
        worker = Browser.__new__(Browser)
        worker.id, worker.language, worker.client = b.id, "en", client
        worker.headers = {
            "Authorization": "Bearer " + token("worker", b.id, now() + timedelta(minutes=2))
        }
        assert worker.post("/challenge", alias="Demo 002").status_code == 403
        gen = uid()
        worker.send(kind="start", generation=gen)
        p = worker.send("temporarily block debit card", generation=gen)["proposal"]
        assert b.post("/events", **b.event(kind="present")).status_code == 403
        delayed = worker.event(kind="played", generation=gen, speech_id="tts-1")
        new = uid()
        worker.send(kind="interrupt", generation=new)
        assert worker.post("/events", **delayed).status_code == 409
        assert worker.send("yes", generation=new)["route"] == "clarify"
        assert b.get("/results/" + p["id"]).json()["state"] == "cancelled"
        gen = uid()
        worker.send(kind="start", generation=gen)
        worker.send("disable online payments", generation=gen)
        worker.send(kind="played", generation=gen, speech_id="tts-2")
        next_gen = uid()
        worker.send(kind="start", generation=next_gen)
        assert worker.send("haan", generation=next_gen)["result"]["state"] == "Disabled"


def test_scoped_room_token():
    import jwt

    from kahiye.api import cfg

    c = Call(id=uid(), room=uid())
    with (
        patch.object(cfg, "livekit_api_key", "local"),
        patch.object(cfg, "livekit_api_secret", __import__("pydantic").SecretStr("z" * 36)),
    ):
        data = jwt.decode(video_token(c, "caller")["token"], "z" * 36, algorithms=["HS256"])
    assert data["video"]["room"] == c.room
    assert not data["video"].get("roomAdmin")
    assert data["video"]["canPublishSources"] == ["microphone"]
    assert "token" not in str(data["roomConfig"])


def test_provider_selection_and_failure():
    for path, model in [("legacy", "saaras:v3"), ("realtime", "saaras:v4")]:
        cfg = WorkerSettings(
            internal_agent_secret="x" * 36,
            sarvam_stt_api=path,
            sarvam_stt_model=model,
            sarvam_api_key="offline",
        )
        stt, tts = providers(cfg)
        assert stt.capabilities.streaming and tts.sample_rate == 24000
    with pytest.raises(RuntimeError):
        providers(WorkerSettings(internal_agent_secret="x" * 36, sarvam_api_key=""))
    with patch("kahiye.gemini.client", side_effect=ProviderError("invalid_response")):
        metrics = {}
        assert suggest("anything", metrics).intent == "clarify" and metrics["model_error"]


@pytest.mark.parametrize("phrase", ["yes", "हाँ", "haan ji"])
def test_output_uses_only_final(phrase):
    observed = []

    async def run():
        async def stream():
            for typ, text in [
                (EventType.START_OF_SPEECH, ""),
                (EventType.INTERIM_TRANSCRIPT, "yes"),
                (EventType.FINAL_TRANSCRIPT, phrase),
                (EventType.END_OF_SPEECH, ""),
            ]:
                yield SimpleNamespace(type=typ, alternatives=[SimpleNamespace(text=text)])

        async def start():
            return True

        async def respond(text, *args):
            observed.append(text)

        d = Dialogue(None, uid(), None, None)
        d.start = start
        d.respond = respond
        with pytest.raises(ConnectionError):
            await d.listen(stream())
        await d.task

    asyncio.run(run())
    assert observed == [phrase]
