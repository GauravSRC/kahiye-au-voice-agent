"""Exercise cold dispatch without real provider calls or production databases."""

import time
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.exc import OperationalError

from kahiye import api
from kahiye.db import Call, Config, sessions, uid


def test_managed_credentials():
    from kahiye.worker import WorkerSettings, agent_server

    cfg = WorkerSettings(
        _env_file=None,
        internal_agent_secret="x" * 36,
        hosted_agent=True,
        sarvam_api_key="example",
        livekit_url="",
        livekit_api_key="",
        livekit_api_secret="",
    )
    with patch("kahiye.worker.agents.AgentServer") as server:
        agent_server(cfg)
        assert {"api_key", "api_secret", "ws_url"}.isdisjoint(server.call_args.kwargs)
        with pytest.raises(SystemExit):
            agent_server(cfg.model_copy(update={"hosted_agent": False}))
        with pytest.raises(SystemExit):
            agent_server(cfg.model_copy(update={"sarvam_api_key": SecretStr("")}))


def test_storage_outage():
    with TestClient(api.app) as client:
        with patch.object(api, "sessions", side_effect=OperationalError("select", {}, Exception())):
            assert client.get("/health").status_code == 200
            result = client.get("/ready")
            assert result.status_code == 503 and not result.json()["database"]
            assert not result.json()["voice_eligible"]
        assert client.get("/ready").json()["database"]


def test_hosted_dispatch(monkeypatch):
    cfg = api.cfg
    for key, value in dict(
        app_mode="live",
        livekit_agent_id="CA_test",
        livekit_url="wss://example.invalid",
        livekit_api_key="test",
        livekit_api_secret=SecretStr("x" * 40),
        gemini_api_key=SecretStr("mock"),
    ).items():
        monkeypatch.setattr(cfg, key, value)
    monkeypatch.setattr(api, "close_room", AsyncMock(return_value=True))
    with sessions()() as db:
        before = db.get(Config, "active")
        worker = db.get(Config, "worker")
    try:
        with sessions().begin() as db:
            # Metadata only. Prove the ordinary development selection is rejected.
            if worker:
                db.delete(db.get(Config, "worker"))
            monkeypatch.setattr(cfg, "allow_official_lexical", True)
            assert not api.readiness(db)["imported"]
            db.get(Config, "active").data = {**before.data, "official": True}
        with TestClient(api.app) as client:
            status = client.get("/ready").json()
            assert status["voice_eligible"] and not status["live"] and not status["registered"]
            assert status["lexical_only"] and not status["index_ready"]

            def open_call():
                response = client.post("/calls", json={"voice": True})
                assert response.status_code == 200, response.status_code
                call = response.json()
                return call["interaction"], {"Authorization": "Bearer " + call["token"]}

            key, caller = open_call()
            assert client.post("/calls", json={"voice": True}).status_code == 429
            with sessions()() as db:
                details = {"room": db.get(Call, key).room, "interaction": key}
            service = {"Authorization": "Bearer " + cfg.internal_agent_secret.get_secret_value()}
            assert client.post("/assign", json=details, headers=caller).status_code == 403
            assert (
                client.post("/assign", json={**details, "room": uid()}, headers=service).status_code
                == 403
            )
            claim = client.post("/assign", json=details, headers=service).json()
            assert client.post("/assign", json=details, headers=service).status_code == 409
            worker_headers = {"Authorization": "Bearer " + claim["token"]}
            assert client.post("/agent", headers=caller).status_code == 403
            assert client.post("/agent", headers=worker_headers).status_code == 200
            assert (
                client.post("/challenge", headers=caller, json={"alias": "Demo 001"}).status_code
                == 200
            )
            assert client.get("/state", headers=caller).json()["agent"] == "connected"
            for stage in ("connected", "starting"):
                with sessions().begin() as db:
                    c = db.get(Call, key)
                    assert c.context["agent"]["stage"] == stage
                    c.context = {**c.context, "agent": {"stage": stage, "until": time.time() - 1}}
                api.clean()
                assert client.get("/state", headers=caller).status_code == 410
                if stage == "connected":
                    key, caller = open_call()
    finally:
        with sessions().begin() as db:
            db.merge(before)
            if worker:
                db.merge(worker)
