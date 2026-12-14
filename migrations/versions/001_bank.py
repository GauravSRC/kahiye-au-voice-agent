from alembic import op

from kahiye.db import Base

revision = "001"
down_revision = None


def upgrade():
    Base.metadata.create_all(op.get_bind())
    op.execute("REVOKE ALL ON ALL TABLES IN SCHEMA kahiye FROM PUBLIC")
    op.execute("""
        CREATE FUNCTION kahiye.reject_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'append only'; END
        $$
    """)
    for table in ["audit", "customer", "product", "entry"]:
        op.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON kahiye.{table} FROM PUBLIC, CURRENT_USER")
        op.execute(
            f"CREATE TRIGGER immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON kahiye.{table} FOR EACH STATEMENT EXECUTE FUNCTION kahiye.reject_change()"
        )
