import re
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Language = Literal["en", "hi", "mix"]
Kind = Literal[
    "balance",
    "transactions",
    "loan",
    "fd",
    "debit",
    "credit",
    "summary",
    "knowledge",
    "action",
    "help",
    "clarify",
    "confirm",
    "cancel",
    "verify",
    "greeting",
]


class Shared(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)
    internal_agent_secret: SecretStr = Field(min_length=32)
    livekit_url: str = ""
    livekit_api_key: str = ""
    livekit_api_secret: SecretStr = SecretStr("")
    agent_name: str = "kahiye"

    @property
    def media_ready(self):
        return bool(
            self.livekit_url.startswith("wss://")
            and self.livekit_api_key
            and self.livekit_api_secret.get_secret_value()
        )


class Settings(Shared):
    model_config = SettingsConfigDict(env_file=".env")
    app_mode: Literal["fixture", "live"] = "fixture"
    livekit_agent_id: str = Field("", pattern=r"^$|^CA_[A-Za-z0-9]+$")
    allow_official_lexical: bool = False
    database_url: SecretStr
    session_signing_secret: SecretStr = Field(min_length=32)
    admin_bootstrap_secret: SecretStr = Field(min_length=24)
    allowed_origins: str = "http://localhost:5173"
    resource_dir: str = "resources"
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = Field("gemini-3.5-flash-lite", pattern=r"^gemini-[a-z0-9.\-]+$")
    embedding_model: str = Field(
        "gemini-embedding-2", pattern=r"^(models/)?gemini-embedding-2(-[a-z0-9.]+)*$"
    )
    embedding_dimension: int = 768

    @model_validator(mode="after")
    def validate_settings(self):
        if self.embedding_dimension not in (768, 1536, 3072):
            raise ValueError("Use 768, 1536 or 3072 dimensions")
        if not self.database_url.get_secret_value().startswith("postgresql+psycopg://"):
            raise ValueError("Set DATABASE_URL for psycopg 3")
        if any(
            not re.fullmatch(r"https://[\w.-]+(:\d+)?|http://(localhost|127\.0\.0\.1):\d+", o)
            for o in self.allowed_origins.split(",")
        ):
            raise ValueError("Use exact HTTPS or local development origins")
        return self


class WorkerSettings(Shared):
    model_config = SettingsConfigDict(env_file=".env.worker")
    hosted_agent: bool = False
    api_base_url: str = "http://127.0.0.1:8000"
    sarvam_api_key: SecretStr = SecretStr("")
    sarvam_stt_model: str = "saaras:v4"
    sarvam_stt_api: Literal["realtime", "legacy"] = "realtime"
    sarvam_stt_mode: Literal["transcribe", "codemix"] = "transcribe"
    sarvam_tts_model: str = "bulbul:v3"
    sarvam_tts_speaker: str = "shubh"

    @model_validator(mode="after")
    def check(self):
        valid = {"legacy": {"saaras:v3"}, "realtime": {"saaras:v4", "saaras:v3-realtime"}}
        if self.sarvam_stt_model not in valid[self.sarvam_stt_api]:
            raise ValueError("Check Sarvam model and endpoint pairing")
        if not re.match(
            r"^https://|^http://(localhost|127\.0\.0\.1|host\.docker\.internal):\d+$",
            self.api_base_url,
        ):
            raise ValueError("Use HTTPS outside localhost")
        return self


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Event(Input):
    interaction: UUID
    event: UUID
    generation: UUID
    version: int = Field(ge=0)
    kind: Literal[
        "turn",
        "start",
        "interrupt",
        "present",
        "played",
        "invalidate",
        "confirm",
        "cancel",
        "end",
        "metrics",
        "error",
    ]
    transcript: str = Field(default="", max_length=500)
    finalized: Literal[True] = True
    language: Language = "en"
    proposal: UUID | None = None
    checkpoint: UUID | None = None
    speech_id: str = Field(default="", pattern=r"^[\w-]{0,80}$")
    metrics: dict[
        Literal[
            "stt_ms",
            "tts_ms",
            "audio_s",
            "characters",
            "stop_ms",
            "answer_ms",
            "stt_s",
            "client_ms",
            "ack_ms",
        ],
        float,
    ] = Field(default_factory=dict)


class Proposal(BaseModel):
    id: UUID
    summary: str
    checkpoint: UUID | None = None
    expires: float


class Receipt(BaseModel):
    reference: UUID
    summary: str
    state: str


class Reply(BaseModel):
    degraded: str | None = None
    version: int = 0
    intent: Kind
    route: Literal[
        "answer",
        "verify",
        "clarify",
        "proposal",
        "receipt",
        "queue",
        "closed",
        "listening",
        "error",
    ]
    speech: list[str] = Field(default_factory=list)
    citations: list[str] = Field(default_factory=list)
    proposal: Proposal | None = None
    result: Receipt | None = None
    language: Language = "en"
