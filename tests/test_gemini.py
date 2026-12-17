from types import SimpleNamespace as Obj
from unittest.mock import MagicMock

import httpx
import pytest
from pydantic import SecretStr

from kahiye import gemini
from kahiye.api import readiness, ready
from kahiye.db import Config, sessions, settings, uid
from kahiye.ingest import ingest


@pytest.fixture
def sdk(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(settings(), "gemini_api_key", SecretStr("fake"))
    fake = MagicMock()
    monkeypatch.setattr(gemini.genai, "Client", fake)
    return fake.return_value.__enter__.return_value.models


def test_structured_and_accounting(sdk):
    sdk.generate_content.return_value = Obj(
        text='{"intent":"balance","topic":"other"}',
        candidates=[Obj(finish_reason="STOP")],
        usage_metadata=Obj(prompt_token_count=6, candidates_token_count=3, thoughts_token_count=2),
    )
    metrics = {}
    assert gemini.suggest("check", metrics).intent == "balance"
    assert metrics["input_tokens"] == 6 and metrics["output_tokens"] == 5
    assert gemini.genai.Client.call_args.kwargs["api_key"] == "fake"
    assert sdk.generate_content.call_args.kwargs["config"].response_json_schema


@pytest.mark.parametrize(
    "text,reason",
    [
        ("", "STOP"),
        ("{}", "SAFETY"),
        ('{"intent":"confirm","topic":"basic"}', "STOP"),
        ("invalid", "STOP"),
    ],
)
def test_reject(sdk, text, reason):
    sdk.generate_content.return_value = Obj(
        text=text, candidates=[Obj(finish_reason=reason)], usage_metadata=None
    )
    m = {}
    assert gemini.suggest("x", m).intent == "clarify" and m["model_error"]


@pytest.mark.parametrize(
    "error,code",
    [(httpx.ReadTimeout("secret"), "timeout"), (gemini.genai.errors.ClientError(429, {}), "quota")],
)
def test_no_retry_or_disclosure(sdk, error, code):
    sdk.generate_content.side_effect = error
    metrics = {}
    assert gemini.suggest("x", metrics).intent == "clarify"
    assert metrics["model_error"] == code and "secret" not in str(metrics)
    assert sdk.generate_content.call_count == 1


def test_separate_embedding_inputs(sdk):
    cfg = settings()
    row = Obj(values=[3, 4] + [0] * (cfg.embedding_dimension - 2), statistics=None)
    sdk.embed_content.return_value = Obj(embeddings=[row, row])
    v = gemini.embed(["a", "b"], {}, titles=["A", "B"])
    assert len(v) == 2 and v[0][:2] == [0.6, 0.8]
    contents = sdk.embed_content.call_args.kwargs["contents"]
    assert [c.parts[0].text for c in contents] == ["title: A | text: a", "title: B | text: b"]
    sdk.embed_content.return_value.embeddings.pop()
    with pytest.raises(gemini.ProviderError):
        gemini.embed(["a", "b"], {}, titles=["a", "b"])
    gemini.embed(["x"], {})
    assert (
        sdk.embed_content.call_args.kwargs["contents"][0].parts[0].text
        == "task: question answering | query: x"
    )
    for invalid in ([1], [0] * 768, [float("nan")] * 768):
        with pytest.raises(gemini.ProviderError):
            gemini.unit(invalid, 768)


def test_resume_atomic_cutover(monkeypatch, sdk):
    from kahiye import ingest as module

    cfg = settings()
    with sessions()() as db:
        old = db.get(Config, "active")
    monkeypatch.setattr(cfg, "app_mode", "live")
    monkeypatch.setattr(cfg, "embedding_model", "gemini-embedding-2-" + uid())
    monkeypatch.setattr(module, "sample", lambda: ((str(i), str(i), {}) for i in range(65)))
    row = Obj(values=[1] + [0] * 767, statistics=None)
    sdk.embed_content.side_effect = [
        Obj(embeddings=[row] * 64),
        httpx.ReadTimeout("x"),
        Obj(embeddings=[row]),
    ]
    try:
        with pytest.raises(gemini.ProviderError):
            ingest(False)
        with sessions()() as db:
            assert db.get(Config, "active").data == old.data
        ingest(False)
        assert [len(i.kwargs["contents"]) for i in sdk.embed_content.call_args_list] == [64, 1, 1]
        assert ready()["index_ready"]
        assert ready()["index_ready"]
        assert sdk.embed_content.call_count == 3
        with sessions()() as db:
            assert readiness(db)["imported"]
            monkeypatch.setattr(cfg, "embedding_dimension", 1536)
            assert not readiness(db)["imported"]
    finally:
        with sessions().begin() as db:
            db.merge(old)
