"""Private migration process. Copy only the allowlisted organizer snapshot and validated KB."""

import argparse
import json
import re
import secrets
from hashlib import sha256
from pathlib import Path

from alembic import command
from alembic.config import Config as Alembic
from dotenv import dotenv_values
from psycopg import sql
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from kahiye.db import Chunk, Config, Customer, Product, Transaction, sessions, settings
from kahiye.gemini import specification, unit
from kahiye.ingest import files
from kahiye.workbook import digest

PRIVATE = Path(".env.deploy")
ROLE = "kahiye_runtime"


def private_value(key):
    value = dotenv_values(PRIVATE, interpolate=False).get(key)
    if not value:
        value = secrets.token_urlsafe(36)
        with PRIVATE.open("a", encoding="utf8") as f:
            f.write(f"\n{key}={value}\n")
        PRIVATE.chmod(0o600)
    return value


def urls(ref):
    if ref == "local-rehearsal":
        local = make_url(settings().database_url.get_secret_value())
        if local.host not in ("localhost", "127.0.0.1") or local.port != 55432:
            raise ValueError("Local rehearsal requires the project's Compose instance")
        owner = local.set(database="kahiye_rehearsal")
        name = ROLE
        password = private_value("LOCAL_REHEARSAL_PASSWORD")
    else:
        values = dotenv_values(PRIVATE, interpolate=False)
        raw = values.get("SUPABASE_SESSION_URI")
        admin = values.get("SUPABASE_DB_PASSWORD")
        if not raw or not admin or not re.fullmatch("[a-z0-9]{20}", ref):
            raise ValueError("Check project ref, SUPABASE_SESSION_URI and SUPABASE_DB_PASSWORD")
        uri = make_url(raw.replace("[YOUR-PASSWORD]", ""))
        if (
            not (uri.host or "").endswith(".pooler.supabase.com")
            or uri.port != 5432
            or uri.username != "postgres." + ref
            or uri.database != "postgres"
        ):
            raise ValueError("Use the selected project's exact Session pooler URI")
        owner = uri.set(
            drivername="postgresql+psycopg", password=admin, query={"sslmode": "require"}
        )
        name = ROLE + "." + ref
        password = private_value("KAHIYE_RUNTIME_PASSWORD")
    return owner, owner.set(username=name, password=password)


def grant(conn, password):
    # Only the API can write call state. No migrations or baseline administration.
    existing = conn.scalar(text("select 1 from pg_roles where rolname='kahiye_runtime'"))
    if not existing:
        raw = conn.connection.driver_connection
        verifier = raw.pgconn.encrypt_password(
            password.encode(), ROLE.encode(), b"scram-sha-256"
        ).decode()
        raw.execute(
            sql.SQL("CREATE ROLE kahiye_runtime LOGIN NOINHERIT PASSWORD {}").format(
                sql.Literal(verifier)
            )
        )
    elif not conn.scalar(text("select has_schema_privilege('kahiye_runtime','kahiye','usage')")):
        raise ValueError("Unexpected existing runtime role")
    statements = [
        # Foreign-key checks lock referenced rows as the table owner. Managed
        # postgres is not a superuser. Keep the immutable statement triggers.
        "GRANT UPDATE (id) ON kahiye.customer, kahiye.product TO CURRENT_USER",
        "REVOKE ALL ON SCHEMA kahiye FROM PUBLIC",
        "GRANT USAGE ON SCHEMA kahiye TO kahiye_runtime",
        "GRANT SELECT ON kahiye.customer,kahiye.product,kahiye.entry,kahiye.chunk TO kahiye_runtime",
        "GRANT SELECT, INSERT ON kahiye.audit TO kahiye_runtime",
        "GRANT USAGE ON SEQUENCE kahiye.audit_sequence_seq TO kahiye_runtime",
        "GRANT SELECT,INSERT,UPDATE ON kahiye.interaction,kahiye.proposal,kahiye.settings TO kahiye_runtime",
        "GRANT SELECT,INSERT,UPDATE,DELETE ON kahiye.overlay TO kahiye_runtime",
        "ALTER TABLE kahiye.settings ENABLE ROW LEVEL SECURITY",
    ]
    for r in ("anon", "authenticated", "service_role"):
        if conn.scalar(text("SELECT 1 FROM pg_roles WHERE rolname=:r"), dict(r=r)):
            statements.extend(
                [
                    f"REVOKE ALL ON SCHEMA kahiye FROM {r}",
                    f"REVOKE ALL ON ALL TABLES IN SCHEMA kahiye FROM {r}",
                ]
            )
    for stmt in statements:
        conn.execute(text(stmt))
    for action, policy in [
        ("SELECT", "USING (key IN ('active','worker'))"),
        ("UPDATE", "USING (key='worker') WITH CHECK (key='worker')"),
        ("INSERT", "WITH CHECK (key='worker')"),
    ]:
        name = "runtime_" + action.lower()
        if not conn.scalar(
            text(
                "SELECT 1 FROM pg_policies WHERE schemaname='kahiye' AND tablename='settings' AND policyname=:name"
            ),
            dict(name=name),
        ):
            conn.execute(
                text(
                    f"CREATE POLICY {name} ON kahiye.settings FOR {action} TO kahiye_runtime {policy}"
                )
            )


def snapshot(local, live):
    cfg = settings()
    inputs = files(Path(cfg.resource_dir))
    hashes = {k: sha256(p.read_bytes()).hexdigest() for k, p in inputs.items()}
    mode = "live" if live else "fixture"
    spec = specification(cfg.model_copy(update={"app_mode": mode}))
    dataset = hashes["inboundvoiceagentdummydata"]
    versions = [
        digest(hashes[k], "v1", json.dumps(spec, sort_keys=True) if live else "offline")
        for k in sorted(["assetskb", "casatdkb", "mfhili3in1kb", "ratesataglance23rdapr2026"])
    ]
    row = local.get(Config, "index:" + digest(*versions, dataset))
    if (
        not row
        or not row.data["official"]
        or row.data["mode"] != mode
        or row.data["index"] != spec
        or row.data["documents"] != versions
        or row.data["dataset"] != dataset
    ):
        raise ValueError("Stage a complete matching index locally first")
    report = row.data
    people = select(Customer.id).where(Customer.dataset == dataset)
    products = select(Product.id).where(Product.owner.in_(people))
    return report, [
        select(Customer).where(Customer.dataset == dataset),
        select(Product).where(Product.owner.in_(people)),
        select(Transaction).where(Transaction.account.in_(products)),
        select(Chunk).where(Chunk.document.in_(versions)),
    ]


def copy(local, remote, live, activate):
    report, queries = snapshot(local, live)
    remote.execute(text("select pg_advisory_xact_lock(3639)"))
    counts = []
    for query in queries:
        cls = query.column_descriptions[0]["entity"]
        columns = cls.__table__.columns.keys()
        rows = {r.id: {k: getattr(r, k) for k in columns} for r in local.scalars(query)}
        if not rows:
            raise ValueError("Empty source relation")
        if cls == Chunk and live:
            for row in rows.values():
                vec = row["embedding"]
                if any(
                    abs(a - b) > 1e-6
                    for a, b in zip(vec, unit(vec, report["index"]["dimension"]), strict=True)
                ):
                    raise ValueError("Embedding norm")
        present = set(remote.scalars(query.with_only_columns(cls.id)))
        additions = [r for k, r in rows.items() if k not in present]
        if additions:
            remote.execute(cls.__table__.insert(), additions)
        # Bound each fetch on the session pooler. The vector snapshot can exceed
        # the statement timeout when returned in a single result over a slow link.
        counts.append(len(rows))
        for row in remote.scalars(query.execution_options(yield_per=96)):
            if rows.pop(row.id, None) != {k: getattr(row, k) for k in columns}:
                raise ValueError("Remote snapshot conflict")
        if rows:
            raise ValueError("Incomplete remote snapshot")
    if counts != [
        report["customers"],
        sum(report[k] for k in ("balance", "loan", "fd", "debit", "credit")),
        report["transactions"],
        report["chunks"],
    ]:
        raise ValueError("Source counts")
    remote.merge(
        Config(key="index:" + digest(*report["documents"], report["dataset"]), data=report)
    )
    if activate:
        remote.merge(Config(key="active", data=report))
    print(
        "Validated customers/products/entries/chunks",
        counts,
        report["index"],
        "dataset",
        report["dataset"][:12],
    )


def deploy(ref, stage, *, lexical=False):
    if stage and lexical:
        raise ValueError("Select either staging or keyword search")
    local = make_url(settings().database_url.get_secret_value())
    if local.host not in ("localhost", "127.0.0.1"):
        raise ValueError("Local source required")
    owner, app = urls(ref)
    if (
        ref != "local-rehearsal"
        and Path(".env.runtime").exists()
        and dotenv_values(".env.runtime", interpolate=False).get("DATABASE_URL")
        != app.render_as_string(hide_password=False)
    ):
        raise ValueError("A different runtime target already exists")
    engine = create_engine(owner, hide_parameters=True, connect_args={"connect_timeout": 10})
    with engine.begin() as conn:
        if conn.scalar(
            text(
                "select to_regnamespace('kahiye') is not null and to_regclass('kahiye.alembic_version') is null"
            )
        ):
            raise ValueError("Unrecognized schema")
        config = Alembic("alembic.ini")
        config.attributes["connection"] = conn
        command.upgrade(config, "head")
        grant(conn, app.password)
    with sessions()() as source, Session(engine) as target, target.begin():
        if lexical and (prior := target.get(Config, "active")) and prior.data["mode"] == "live":
            raise ValueError("Refusing to downgrade an active live index")
        copy(source, target, not (stage or lexical), not stage or ref == "local-rehearsal")
    runtime = create_engine(app, hide_parameters=True, connect_args={"connect_timeout": 10})
    with Session(runtime) as db:
        if db.scalar(text("SELECT current_user")) != ROLE:
            raise ValueError("Role mismatch")
        for table in ("audit", "customer", "product", "entry", "chunk"):
            if db.scalar(
                text("select has_table_privilege(current_user,:name,'UPDATE,DELETE,TRUNCATE')"),
                {"name": "kahiye." + table},
            ):
                raise ValueError("Unexpected write access")
        active = db.get(Config, "active")
        print("Runtime permissions checked. Active mode", active.data["mode"] if active else "none")
    if ref != "local-rehearsal":
        path = Path(".env.runtime")
        if path.exists() and dotenv_values(path, interpolate=False).get(
            "DATABASE_URL"
        ) != app.render_as_string(hide_password=False):
            raise ValueError("Existing runtime file differs")
        if not path.exists():
            with path.open("x", encoding="utf8") as f:
                f.write("DATABASE_URL=" + app.render_as_string(hide_password=False) + "\n")
            path.chmod(0o600)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-ref", required=True)
    parser.add_argument("--stage-lexical", action="store_true")
    parser.add_argument(
        "--serve-lexical",
        action="store_true",
        help="Explicitly select validated organizer keyword search until indexing completes",
    )
    args = parser.parse_args()
    try:
        deploy(args.project_ref, args.stage_lexical, lexical=args.serve_lexical)
    except Exception as exc:
        raise SystemExit(
            "Deployment stopped. "
            + (type(exc).__name__ + " at step " + str(exc.__traceback__.tb_next.tb_lineno))
        ) from None
