"""Application settings loaded from environment variables and an optional ``.env`` file."""

from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["development", "test", "production"]
LogFormat = Literal["text", "json"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class Settings(BaseSettings):
    """Typed application configuration.

    Values come from environment variables (names are case-insensitive, e.g. ``DATABASE_URL``)
    or from a ``.env`` file in the working directory. Environment variables take precedence.
    A missing required value raises ``pydantic.ValidationError``, so the application refuses
    to start with incomplete configuration.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "AI Study Assistant"
    app_env: Environment = "development"
    log_level: LogLevel = "INFO"
    log_format: LogFormat = "text"
    # Public origin of the app (scheme + host + port). Used to validate Origin on cookie auth.
    app_origin: str = "http://127.0.0.1:8000"

    database_url: SecretStr = Field(
        description="SQLAlchemy URL, e.g. postgresql+psycopg://user:password@localhost:5432/db",
    )
    database_connect_timeout_seconds: int = Field(default=3, ge=1, le=30)
    database_pool_size: int = Field(default=5, ge=1, le=50)
    database_max_overflow: int = Field(default=10, ge=0, le=100)

    # Authentication (ADR 0002). Timeouts are in seconds.
    password_min_length: int = Field(default=12, ge=8, le=128)
    session_idle_timeout_seconds: int = Field(default=7 * 24 * 3600, ge=60, le=90 * 24 * 3600)
    session_absolute_timeout_seconds: int = Field(
        default=30 * 24 * 3600,
        ge=60,
        le=365 * 24 * 3600,
    )
    security_token_ttl_seconds: int = Field(default=24 * 3600, ge=60, le=7 * 24 * 3600)
    login_max_failures: int = Field(default=5, ge=1, le=50)
    login_lockout_seconds: int = Field(default=15 * 60, ge=60, le=24 * 3600)

    # Outbound email (Mailpit in development: host 127.0.0.1 from the host, mailpit from Docker).
    smtp_host: str = "127.0.0.1"
    smtp_port: int = Field(default=1025, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_use_tls: bool = False
    smtp_timeout_seconds: int = Field(default=10, ge=1, le=60)
    email_from: str = "AI Study Assistant <noreply@study-assistant.local>"

    document_max_upload_bytes: int = Field(
        default=20 * 1024 * 1024,
        ge=1,
        description="Maximum upload size per document in bytes (FR-DOC-1, default 20 MiB).",
    )
    document_max_per_user: int = Field(
        default=50,
        ge=1,
        description="Maximum stored documents per user (FR-DOC-1).",
    )
    document_max_uncompressed_bytes: int = Field(
        default=200 * 1024 * 1024,
        ge=1,
        description="Maximum unpacked size of a DOCX/PPTX file (protects against zip bombs).",
    )
    document_chunk_size_chars: int = Field(default=1500, ge=100, le=20000)
    document_chunk_overlap_chars: int = Field(default=200, ge=0, le=5000)
    uploads_root: Path = Field(
        default=Path("data/uploads"),
        description="Root directory for stored uploads (ADR 0007).",
    )

    # Background worker (ADR 0004, NFR-REL-1).
    worker_poll_interval_seconds: float = Field(default=2.0, ge=0.1, le=60)
    processing_max_attempts: int = Field(
        default=3,
        ge=1,
        le=10,
        description="Attempts per job before an unexpected error marks the document as failed.",
    )
    processing_stale_after_seconds: int = Field(
        default=15 * 60,
        ge=60,
        le=24 * 3600,
        description="A running job older than this is treated as abandoned by a crashed worker.",
    )

    @model_validator(mode="after")
    def _check_chunk_overlap(self) -> Self:
        if self.document_chunk_overlap_chars >= self.document_chunk_size_chars:
            raise ValueError("DOCUMENT_CHUNK_OVERLAP_CHARS must be smaller than the chunk size")
        return self

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value

    @property
    def is_production(self) -> bool:
        """Whether the application runs with production settings."""
        return self.app_env == "production"


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, loaded once on first use."""
    return Settings()
