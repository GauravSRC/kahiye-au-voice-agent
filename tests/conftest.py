import pytest

from kahiye.db import Config, sessions, settings
from kahiye.ingest import ingest


@pytest.fixture(scope="session", autouse=True)
def baseline():
    assert settings().app_mode == "fixture"
    with sessions()() as db:
        before = db.get(Config, "active")
    ingest(False)
    yield
    if before:
        with sessions().begin() as db:
            db.merge(before)
