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

    database_url: SecretStr = Field(
        description="SQLAlchemy URL, e.g. postgresql+psycopg://user:password@localhost:5432/db",
    )
    database_connect_timeout_seconds: int = Field(default=3, ge=1, le=30)
    database_pool_size: int = Field(default=5, ge=1, le=50)
    database_max_overflow: int = Field(default=10, ge=0, le=100)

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
