"""Aggregate worker, browser and backend clocks separately. Rates are per unit."""

import argparse
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select

from kahiye.db import Audit, sessions
from tests.benchmark import stats


def summarize(card):
    units = ["input_tokens", "output_tokens", "embedding_tokens", "stt_s", "characters", "audio_s"]
    counts = {k: Decimal(0) for k in units}
    timings = {}
    errors = 0
    unknown = 0
    with sessions()() as db:
        live_calls = select(Audit.call).where(
            Audit.kind == "opened", Audit.data["voice"].as_boolean()
        )
        query = select(Audit).where(Audit.call.in_(live_calls))
        for event in db.scalars(query):
            channel = event.data.get("channel")
            m = event.data.get("metrics", {})
            unknown += m.get("embedding_usage_unknown", 0)
            errors += int(
                event.kind == "error" or bool(m.get("model_error") or m.get("embedding_error"))
            )
            for key, value in m.items():
                if key.endswith("_ms"):
                    domain = (
                        "api" if key in ("backend_ms", "generation_ms", "embedding_ms") else channel
                    )
                    timings.setdefault(f"{domain}.{key}", []).append(value)
                if key in units and (channel == "worker" or key.endswith("_tokens")):
                    counts[key] += Decimal(str(value))
    report = dict(
        usage=counts,
        unmetered_embeddings=unknown,
        errors=errors,
        latency={k: stats(v) for k, v in timings.items()},
        cost=None,
    )
    if card:
        rates = json.loads(Path(card).read_text())
        date.fromisoformat(rates["date"])
        report.update(
            rate_date=rates["date"],
            currency=rates["currency"],
            observed_cost_only=sum(counts[k] * Decimal(str(rates[k])) for k in units),
        )
    print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--rates")
    summarize(parser.parse_args().rates)
