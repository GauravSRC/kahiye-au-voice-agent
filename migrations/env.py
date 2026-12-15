from contextlib import nullcontext

from alembic import context
from sqlalchemy import text

from kahiye.db import sessions

connection = context.config.attributes.get("connection")
with nullcontext(connection) if connection is not None else sessions().kw["bind"].begin() as conn:
    conn.execute(text("CREATE SCHEMA IF NOT EXISTS kahiye"))
    conn.execute(text("REVOKE ALL ON SCHEMA kahiye FROM PUBLIC"))
    context.configure(connection=conn, version_table_schema="kahiye")
    with context.begin_transaction():
        context.run_migrations()
