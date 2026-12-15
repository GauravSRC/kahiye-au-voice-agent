import pytest
from sqlalchemy.engine import make_url

from kahiye.db import Config, sessions, settings
from kahiye.ingest import ingest


@pytest.fixture(scope="session", autouse=True)
def baseline():
    assert settings().app_mode == "fixture"
    assert make_url(settings().database_url.get_secret_value()).host in ("localhost", "127.0.0.1")
    with sessions()() as db:
        before = db.get(Config, "active")
    ingest(False)
    yield
    if before:
        with sessions().begin() as db:
            db.merge(before)
