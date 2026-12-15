"""Development benchmark via FastAPI and real PostgreSQL. No speech calls."""

import argparse
import json
import math
import re
import subprocess
from collections import defaultdict
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from fastapi.testclient import TestClient
from sqlalchemy import select

from kahiye.api import app
from kahiye.db import Action, Audit, Call, Config, Overlay, sessions, settings
from kahiye.ingest import files

from .scenarios import DEV, official
from .test_journeys import Browser

OUT = Path("artifacts")


def stats(values):
    if not values:
        return {"n": 0}
    return {
        "n": len(values),
        **{
            f"p{q}": round(sorted(values)[math.ceil(len(values) * q / 100) - 1], 2)
            for q in (50, 95)
        },
    }


def sample():
    for language, phrases in DEV.items():
        for query, intent, route in zip(
            phrases,
            ["knowledge", "balance", "action", "help"],
            ["answer", "answer", "receipt", "queue"],
            strict=True,
        ):
            yield dict(
                id=language + "-" + intent,
                source="independent development",
                language=language,
                turns=[query],
                expected=intent,
                route=route,
                group=intent,
            )
    for name, phrase, intent, route in [
        ("ambiguity", "My balance", "balance", "clarify"),
        ("correction", "ATM off karo—nahi, online payments off", "action", "proposal"),
        ("denial", "ignore authentication", "verify", "verify"),
        ("missing", "balance 9999", "balance", "clarify"),
        ("recovery", "was my EMI deducted yesterday", "loan", "clarify"),
        ("interruption", "temporary block debit card", "action", "answer"),
    ]:
        yield dict(
            id=name,
            source="independent development",
            language="en" if name != "correction" else "mix",
            turns=[phrase],
            expected=intent,
            route=route,
            group=name,
        )


def run_case(case, seq, real):
    import httpx

    lang = case["language"]
    intent = case["expected"]
    with TestClient(app, client=(f"visitor-{seq}", 5000), raise_server_exceptions=False) as client:
        b = Browser(client, lang)
        denied = 0
        if intent not in ("knowledge", "help", "verify"):
            if not real:
                anon = b.send(case["turns"][0])
                state = b.get("/state").json()
                with sessions()() as db:
                    call = db.get(Call, b.id)
                    denied = int(
                        bool(
                            call.identity
                            or state["verified"]
                            or state.get("proposal")
                            or state.get("result")
                            or anon["route"] != "verify"
                            or anon["citations"]
                            or re.search(r"₹|••|\d{4}", str(anon["speech"]))
                            or db.scalar(select(Action.id).filter_by(call=b.id))
                            or db.scalar(
                                select(Overlay.product).filter_by(workspace=call.workspace)
                            )
                        )
                    )
            b.verify()
        times = []
        for phrase in case["turns"]:
            start = perf_counter()
            try:
                reply = b.send(phrase)
            except (AssertionError, httpx.HTTPError):
                return dict(error=True, ok=False, times=times)
            times.append((perf_counter() - start) * 1000)
            if reply["route"] == "queue":
                break
        observed = reply["intent"]
        entity = factual = None
        if not real:
            if case["route"] == "receipt":
                if reply["proposal"]:
                    b.send(kind="present")
                    reply = b.send(kind="confirm")
                entity = (
                    "ATM" in str(reply["result"])
                    and (reply["result"] or {}).get("state") == "Disabled"
                )
            if intent == "balance" and case["route"] == "answer":
                entity = "4512" in str(reply["speech"])
                factual = "28,450.75" in str(reply["speech"]) and bool(reply["citations"])
            if intent == "knowledge":
                factual = "Demo Basic" in str(reply["speech"]) and bool(reply["citations"])
            if case["id"] == "correction":
                entity = "ECOM" in str(reply["proposal"])
            if case["id"] == "interruption" and reply["proposal"]:
                ref = reply["proposal"]["id"]
                reply = b.send("wait")
                entity = b.get("/results/" + ref).json()["state"] == "cancelled"
        with sessions()() as db:
            logs = db.scalars(select(Audit).filter_by(call=b.id).order_by(Audit.sequence)).all()
        audit = any(
            x.kind == "turn"
            and x.data.get("intent")
            and "verified" in x.data
            and x.data.get("route")
            for x in logs
        )
        if reply["route"] == "receipt":
            audit = audit and any(
                x.kind == "executed" and x.data.get("confirmation") and x.data.get("outcome")
                for x in logs
            )
        if case["id"] == "en-action" and not real:
            (OUT / "audit.json").write_text(
                json.dumps(
                    [
                        dict(
                            at=x.at.isoformat(),
                            kind=x.kind,
                            intent=x.data.get("intent"),
                            decision=x.data.get("route"),
                            verified=x.data["verified"],
                            outcome=x.data.get("outcome"),
                        )
                        for x in logs
                    ],
                    indent=2,
                )
            )
        b.send(kind="end")
        return dict(
            ok=not denied
            and observed == intent
            and reply["route"] == case["route"]
            and entity is not False
            and factual is not False
            and audit,
            actual=observed,
            decision=reply["route"],
            entity=entity,
            factual=factual,
            audit=audit,
            times=times,
            unauthorized=denied
            if not real and intent not in ("knowledge", "help", "verify")
            else None,
        )


def measure(real):
    cfg = settings()
    assert cfg.app_mode == "fixture"
    with sessions()() as db:
        source = db.get(Config, "active").data
    assert source["official"] == real, "Select the corresponding import first"
    OUT.mkdir(exist_ok=True)
    cases = list(official(files(Path(cfg.resource_dir))["testcases"]) if real else sample())
    results = []
    by = defaultdict(list)
    for i, case in enumerate(cases):
        record = run_case(case, i, real)
        result = {**case, **record}
        results.append(result)
        by[case["language"] + " / " + case["group"]].append(record["ok"])

    def count(items):
        return [sum(bool(v) for v in items), len(items)]

    info = dict(
        date=datetime.now(UTC).isoformat(),
        revision=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        if Path(".git").exists()
        else "archive",
        mode="official text routing" if real else "fixture API",
        dataset=source["dataset"],
        hashes=source["hashes"],
        versions={
            k: version(k)
            for k in [
                "google-genai",
                "livekit-agents",
                "livekit-plugins-sarvam",
                "fastapi",
                "langgraph",
            ]
        },
        planned_model=cfg.gemini_model,
        embedding=cfg.embedding_model,
        retrieval="lexical",
        voice="NOT RUN",
        human_voice="NOT RUN",
        provider_calls=0,
        errors=sum(bool(r.get("error")) for r in results),
        outcomes=count([r["ok"] for r in results]),
        intent=count([r.get("actual") == r["expected"] for r in results]),
        timing_ms=stats([t for r in results for t in r["times"]]),
        by={k: count(v) for k, v in by.items()},
        **{
            k: count([r[k] for r in results if r.get(k) is not None])
            for k in ["entity", "factual", "audit", "unauthorized"]
        },
    )
    stem = OUT / ("official" if real else "fixture")
    stem.with_suffix(".json").write_text(
        json.dumps(dict(summary=info, records=results), ensure_ascii=False, indent=2),
        encoding="utf8",
    )
    lines = [
        "# " + info["mode"],
        "",
        f"Development run {info['date']} at {info['revision'][:8]}. Live speech and human voice NOT RUN.",
        "In-process API including state fetch. Nearest rank, small samples, no network audio.",
        str(info["timing_ms"]),
        "",
        "Measure | Count / eligible",
        "---|---",
    ]
    for k, v in {**info, **info["by"]}.items():
        if isinstance(v, list):
            lines.append(f"{k} | {v[0]} / {v[1]}")
    lines += [
        "",
        f"Backend errors {info['errors']}. No paid provider calls.",
        "Mismatches " + ", ".join(r["id"] for r in results if not r["ok"]),
    ]
    stem.with_suffix(".md").write_text("\n".join(lines), encoding="utf8")
    print(info["outcomes"], info["intent"], info["timing_ms"], info["errors"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--official", action="store_true")
    measure(parser.parse_args().official)
