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
        assert worker.post("/events", **worker.event(kind="present")).status_code == 403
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
        assert not b.get("/state").json()["proposal"]["checkpoint"]
        assert b.post("/events", **b.event(kind="confirm", generation=gen)).status_code == 403
        b.send(kind="present")
        stale = b.event(kind="confirm", generation=gen)
        next_gen = uid()
        worker.send(kind="start", generation=next_gen)
        assert b.post("/events", **stale).status_code == 409
        assert worker.send("haan", generation=next_gen)["route"] == "clarify"
        gen = uid()
        worker.send(kind="start", generation=gen)
        worker.send("disable online payments", generation=gen)
        b.send(kind="present")
        assert b.send(kind="confirm", generation=gen)["result"]["state"] == "Disabled"
        b.send(kind="end")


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
@pytest.mark.parametrize("end_first", [True, False])
def test_output_uses_only_final(phrase, end_first):
    observed = []

    async def run():
        async def stream():
            final = [(EventType.FINAL_TRANSCRIPT, phrase), (EventType.END_OF_SPEECH, "")]
            if end_first:
                final.reverse()
            for typ, text in [
                (EventType.START_OF_SPEECH, ""),
                (EventType.INTERIM_TRANSCRIPT, "yes"),
                *final,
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


def test_operator_connection_lease(monkeypatch):
    from kahiye import api
    from kahiye.db import settings

    monkeypatch.setattr(api, "video_token", lambda c, identity: {"identity": identity})
    with TestClient(app) as client:
        b = Browser(client)
        b.send("human help")
        with sessions().begin() as db:
            db.get(Call, b.id).voice = True

        def login():
            token = b.post(
                "/login", secret=settings().admin_bootstrap_secret.get_secret_value()
            ).json()["token"]
            return {"Authorization": "Bearer " + token}

        op, other = login(), login()

        def take(headers):
            return client.post("/take/" + b.id, headers=headers)

        def report(headers, attempt, status):
            return client.post(
                "/media/" + b.id, headers=headers, json=dict(attempt=attempt, status=status)
            )

        first = take(op).json()
        assert first["context"]["phase"] == "connecting"
        assert take(other).status_code == 409
        assert report(other, first["attempt"], "ready").status_code == 403
        assert report(op, first["attempt"], "failed").json()["phase"] == "failed"
        retry = take(other).json()["attempt"]
        assert report(b.headers, first["attempt"], "ready").status_code == 409
        assert report(other, retry, "ready").json()["phase"] == "connecting"
        assert report(b.headers, retry, "ready").json()["phase"] == "connected"
        assert report(b.headers, retry, "waiting").json()["phase"] == "connecting"
        with sessions().begin() as db:
            call = db.get(Call, b.id)
            call.context = {**call.context, "deadline": 0}
        api.clean()
        assert b.get("/state").json()["phase"] == "failed"
        assert take(op).status_code == 200
        b.send(kind="end")
