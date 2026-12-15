"""Offline, explicit allowlist. Extract locally. Only reviewed banking files enter retrieval."""

import argparse
import json
import re
import time
from hashlib import sha256
from pathlib import Path

import pdfplumber
from docx import Document
from docx.table import Table
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.engine import make_url

from .db import Chunk, Config, Customer, sessions, settings
from .gemini import ProviderError, embed, specification, unit
from .workbook import digest, fixture, workbook


class Rate(BaseModel):
    product: str
    tenure: str
    category: str
    slab: str
    conditions: str
    rate: str
    effective: str = "2026-04-23"


def files(root):
    found = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.name.startswith("~"):
            continue
        stem = re.sub("[^a-z0-9]", "", path.stem.lower())
        for prefix, ext in [
            ("inboundvoiceagentdummydata", ".xlsx"),
            ("assetskb", ".docx"),
            ("casatdkb", ".docx"),
            ("mfhili3in1kb", ".docx"),
            ("ratesataglance23rdapr2026", ".pdf"),
            ("testcases", ".docx"),
            ("casestudy", ".docx"),
        ]:
            if re.fullmatch(prefix + r"(?:copy)?\d*", stem) or (
                prefix == "casestudy" and stem.startswith(prefix)
            ):
                if path.suffix.lower() == ext:
                    if prefix in found and found[prefix].read_bytes() != path.read_bytes():
                        raise ValueError(
                            f"Conflicting versions of {prefix}. Choose one resource tree."
                        )
                    found[prefix] = path
    return found


def docx(path):
    doc = Document(path)
    heading = ""
    table = para = 0
    for item in doc.iter_inner_content():
        if isinstance(item, Table):
            table += 1
            header = [c.text.strip() for c in item.rows[0].cells]
            for n, row in enumerate(item.rows, 1):
                cells = [c.text.strip() for c in row.cells]
                yield (
                    f"{heading} / table {table} row {n}",
                    " | ".join(cells),
                    dict(header=header, cells=cells, heading=heading),
                )
        else:
            para += 1
            body = item.text.strip()
            if not body:
                continue
            if len(body) < 100 and (
                body.startswith("AU ")
                and not body.endswith(".")
                or item.style.name.startswith("Heading")
                or re.match(r"^\d+\. AU ", body)
            ):
                heading = body
            yield f"{heading} / ¶{para}", body, dict(heading=heading)


def pdf(path):
    with pdfplumber.open(path) as book:
        if "23rd April 2026" not in book.pages[0].extract_text():
            raise ValueError("Review effective date before import")
        for page, p in enumerate(book.pages, 1):
            yield f"page {page}", p.extract_text(), {"effective": "2026-04-23"}
            for table, rows in enumerate(p.extract_tables(), 1):
                for n, row in enumerate(rows, 1):
                    cells = [" ".join((x or "").split()) for x in row]
                    loc = f"page {page} table {table} row {n}"
                    data = dict(cells=cells, effective="2026-04-23")
                    if (page == 2 and (7 <= n <= 18 or 24 <= n <= 35)) or (
                        page == 3 and table == 1 and 4 <= n <= 11
                    ):
                        product = "NRE" if page == 3 else "NRO" if n >= 24 else "Domestic"
                        for col, category, condition in [
                            (-3, "regular", "callable"),
                            (-2, "senior", "callable"),
                            (-1, "regular", "non-callable"),
                        ]:
                            value = cells[col]
                            if not re.fullmatch(r"\d+\.\d+%", value):
                                continue
                            slab = (
                                "below ₹3 crore" if col != -1 else "₹1,00,01,000 to below ₹3 crore"
                            )
                            fact = Rate(
                                product=product,
                                tenure=cells[2],
                                category=category,
                                slab=slab,
                                conditions=condition,
                                rate=value,
                            )
                            yield (
                                loc + " " + category + " " + condition,
                                " | ".join(cells),
                                dict(rate=fact.model_dump()),
                            )
                    if page == 3 and table == 2 and cells[2] == "Personal Loan":
                        data["loan"] = dict(product=cells[2], rate=cells[4], fee=cells[5])
                    if page in (5, 6) and len(cells) >= 3 and cells[1] and cells[2]:
                        data["charge"] = dict(
                            product=cells[1],
                            conditions=cells[2:],
                            category="credit" if page == 5 else "debit",
                        )
                    yield loc, " | ".join(cells), data


def sample():
    for tag, body in [
        (
            "basic",
            "Demo Basic Savings has no minimum balance. Individual applicants only, subject to eligibility.",
        ),
        (
            "travel",
            "Demo Travel includes domestic lounge access subject to qualifying spend and eligibility.",
        ),
        (
            "fd",
            "A demo fixed deposit holds money for an agreed term. Early withdrawal conditions apply.",
        ),
        ("loan", "Demo personal loan eligibility and pricing depend on your profile."),
    ]:
        yield tag, body, dict(sample=tag, heading=body.split(" has")[0])


def ingest(official, *, activate=True, batch_size=64, interval=0):
    cfg = settings()
    if not official and make_url(cfg.database_url.get_secret_value()).host not in (
        "localhost",
        "127.0.0.1",
        "db",
        "host.docker.internal",
    ):
        raise ValueError("The independent demo requires a local development database")
    sources = files(Path(cfg.resource_dir)) if official else {}
    required = {
        "assetskb",
        "casatdkb",
        "mfhili3in1kb",
        "ratesataglance23rdapr2026",
        "inboundvoiceagentdummydata",
    }
    if official and (missing := required - sources.keys()):
        raise ValueError(f"Missing {sorted(missing)} in RESOURCE_DIR")
    hashes = {k: sha256(p.read_bytes()).hexdigest() for k, p in sources.items()}
    dataset = hashes.get("inboundvoiceagentdummydata", digest("independent-v1"))
    customers, products, tx, report = (
        workbook(sources["inboundvoiceagentdummydata"], dataset) if official else fixture(dataset)
    )
    live = cfg.app_mode == "live"
    if live and not cfg.gemini_api_key.get_secret_value():
        raise ValueError("Live indexing requires GEMINI_API_KEY")
    spec = specification(cfg)
    docs = []
    expected = {}
    for key in sorted(required - {"inboundvoiceagentdummydata"} if official else {"fixture"}):
        path = sources.get(key)
        document = digest(
            hashes.get(key, dataset), "v1", json.dumps(spec, sort_keys=True) if live else "offline"
        )
        docs.append(document)
        parts = sample() if not path else pdf(path) if path.suffix.lower() == ".pdf" else docx(path)
        for i, (loc, body, data) in enumerate(parts):
            item = Chunk(
                id=digest(document, i),
                document=document,
                source=f"{path.name if path else 'Independent fixture'} / {loc}",
                body=body,
                facts=data,
            )
            expected[item.id] = item
        if not any(c.document == document for c in expected.values()):
            raise ValueError("Empty source")
    # Commit only fully validated batches to new, content-addressed documents.
    # Old calls still use their own immutable list, even after cutover.
    query = select(Chunk).where(Chunk.document.in_(docs))
    with sessions()() as db:
        done = set(db.scalars(query.with_only_columns(Chunk.id)))
    missing = [row for key, row in expected.items() if key not in done]
    usage = {}
    for start in range(0, len(missing), batch_size):
        batch = missing[start : start + batch_size]
        if live:
            if start and interval:
                time.sleep(interval)
            vectors = embed(
                [c.body or c.source for c in batch],
                usage,
                titles=[c.facts.get("heading") or c.source for c in batch],
            )
            for chunk, vector in zip(batch, vectors, strict=True):
                chunk.embedding = vector
        with sessions().begin() as db:
            db.execute(text("select pg_advisory_xact_lock(3639)"))
            present = set(db.scalars(select(Chunk.id).where(Chunk.id.in_([x.id for x in batch]))))
            db.add_all([x for x in batch if x.id not in present])
        if live:
            print("indexed", len(done) + start + len(batch), "of", len(expected), flush=True)
    with sessions().begin() as db:
        db.execute(text("select pg_advisory_xact_lock(3639)"))
        seen = set()
        for row in db.scalars(query.execution_options(yield_per=128)):
            item = expected.get(row.id)
            if not item or (row.document, row.body, row.facts) != (
                item.document,
                item.body,
                item.facts,
            ):
                raise ValueError("Chunk mismatch")
            if live:
                normalized = unit(row.embedding, cfg.embedding_dimension)
                if any(abs(a - b) > 1e-6 for a, b in zip(normalized, row.embedding, strict=True)):
                    raise ProviderError("unnormalized")
            seen.add(row.id)
        if seen != expected.keys():
            raise ValueError("Incomplete index")
        if not db.scalar(select(Customer).filter_by(dataset=dataset)):
            for group in (customers, products, tx):
                db.add_all(group)
                db.flush()
        report.update(
            dataset=dataset,
            documents=docs,
            hashes=hashes,
            official=official,
            mode=cfg.app_mode,
            index=spec,
            chunks=len(seen),
        )
        db.merge(Config(key="index:" + digest(*docs, dataset), data=report))
        if activate:
            db.merge(Config(key="active", data=report))
    print(
        json.dumps(
            {**report, "issues": len(report["issues"]), "activated": activate, "usage": usage},
            indent=2,
        )
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--official", action="store_true")
    parser.add_argument("--stage-only", action="store_true")
    parser.add_argument("--interval", type=float, default=0, help="Seconds between live batches")
    parser.add_argument(
        "--batch-size", type=int, default=64, choices=range(1, 101), metavar="1..100"
    )
    args = parser.parse_args()
    try:
        ingest(
            args.official,
            activate=not args.stage_only,
            batch_size=args.batch_size,
            interval=args.interval,
        )
    except ProviderError as exc:
        raise SystemExit(
            f"Gemini indexing stopped ({exc}). Active selection preserved. Run the same command to resume."
        ) from None
