from datetime import UTC, datetime
from functools import lru_cache
from uuid import uuid4

from sqlalchemy import BigInteger, DateTime, ForeignKey, MetaData, UniqueConstraint, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, sessionmaker
from sqlalchemy.orm import mapped_column as col

from .contracts import Settings


def uid():
    return str(uuid4())


def now():
    return datetime.now(UTC)


class Base(DeclarativeBase):
    metadata = MetaData(schema="kahiye")
    type_annotation_map = {dict: JSONB, datetime: DateTime(timezone=True)}


class Config(Base):
    __tablename__ = "settings"
    key: Mapped[str] = col(primary_key=True)
    data: Mapped[dict]


class Customer(Base):
    __tablename__ = "customer"
    id: Mapped[str] = col(primary_key=True)
    dataset: Mapped[str] = col(index=True)
    alias: Mapped[str]
    source: Mapped[str]
    __table_args__ = (UniqueConstraint("dataset", "alias"),)


class Product(Base):
    __tablename__ = "product"
    id: Mapped[str] = col(primary_key=True)
    owner: Mapped[str] = col(ForeignKey(Customer.id), index=True)
    kind: Mapped[str]
    suffix: Mapped[str]
    data: Mapped[dict]
    source: Mapped[str]


class Transaction(Base):
    __tablename__ = "entry"
    id: Mapped[str] = col(primary_key=True)
    account: Mapped[str] = col(ForeignKey(Product.id), index=True)
    day: Mapped[str]
    direction: Mapped[str]
    description: Mapped[str]
    paise: Mapped[int] = col(BigInteger)
    row: Mapped[int]
    source: Mapped[str]


class Chunk(Base):
    __tablename__ = "chunk"
    id: Mapped[str] = col(primary_key=True)
    document: Mapped[str] = col(index=True)
    source: Mapped[str]
    body: Mapped[str]
    facts: Mapped[dict]
    embedding: Mapped[list | None] = col(JSONB)


class Call(Base):
    __tablename__ = "interaction"
    id: Mapped[str] = col(primary_key=True, default=uid)
    workspace: Mapped[str] = col(default=uid, unique=True)
    room: Mapped[str] = col(default=uid, unique=True)
    created: Mapped[datetime] = col(default=now)
    expires: Mapped[datetime]
    dataset: Mapped[str]
    phase: Mapped[str] = col(default="bot")
    version: Mapped[int] = col(default=0)
    generation: Mapped[str] = col(default=uid)
    language: Mapped[str]
    voice: Mapped[bool]
    identity: Mapped[str | None] = col(ForeignKey(Customer.id))
    verified_until: Mapped[datetime | None]
    challenge: Mapped[dict] = col(default=dict)
    context: Mapped[dict] = col(default=dict)
    last: Mapped[dict] = col(default=dict)
    pending: Mapped[str | None]
    receipt: Mapped[dict] = col(default=dict)
    operator: Mapped[str | None]

    @property
    def verified(self):
        return bool(
            self.identity and self.verified_until and now() < min(self.verified_until, self.expires)
        )


class Action(Base):
    __tablename__ = "proposal"
    id: Mapped[str] = col(primary_key=True, default=uid)
    call: Mapped[str] = col(ForeignKey(Call.id), index=True)
    workspace: Mapped[str]
    owner: Mapped[str] = col(ForeignKey(Customer.id))
    product: Mapped[str] = col(ForeignKey(Product.id))
    params: Mapped[dict]
    summary: Mapped[str]
    expires: Mapped[datetime]
    version: Mapped[int]
    revision: Mapped[int]
    generation: Mapped[str]
    state: Mapped[str] = col(default="awaiting")
    checkpoint: Mapped[str | None]
    result: Mapped[dict] = col(default=dict)


class Overlay(Base):
    __tablename__ = "overlay"
    workspace: Mapped[str] = col(primary_key=True)
    product: Mapped[str] = col(ForeignKey(Product.id), primary_key=True)
    revision: Mapped[int]
    data: Mapped[dict]


class Audit(Base):
    __tablename__ = "audit"
    sequence: Mapped[int] = col(primary_key=True)
    call: Mapped[str] = col(index=True)
    at: Mapped[datetime] = col(default=now)
    event: Mapped[str] = col(default=uid)
    kind: Mapped[str]
    data: Mapped[dict]
    __table_args__ = (UniqueConstraint("call", "event"),)


@lru_cache
def settings():
    return Settings()


@lru_cache
def sessions():
    engine = create_engine(
        settings().database_url.get_secret_value(),
        pool_size=4,
        max_overflow=2,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"connect_timeout": 5},
    )
    return sessionmaker(engine, expire_on_commit=False)


def audit(db, c, kind, **data):
    db.add(
        Audit(
            call=c.id,
            kind=kind,
            event=data.pop("event", uid()),
            data={"workspace": c.workspace, "version": c.version, "verified": c.verified, **data},
        )
    )
