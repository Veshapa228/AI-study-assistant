"""Application settings loaded from environment variables and an optional ``.env`` file."""

from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["development", "test", "production"]
LogFormat = Literal["text", "json"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
EmbeddingProvider = Literal["cohere", "fake"]
ChatProvider = Literal["openai", "fake"]
WebSearchProvider = Literal["tavily", "fake", "disabled"]

# Educational / reference hosts for FR-CHAT-4 (override with WEB_SEARCH_ALLOWLIST).
_DEFAULT_WEB_SEARCH_ALLOWLIST = (
    "wikipedia.org,britannica.com,khanacademy.org,openstax.org,arxiv.org,"
    "stanford.edu,mit.edu,harvard.edu"
)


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

    app_name: str = "GiLu"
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
    # Per-IP / per-email abuse throttles for unauthenticated auth endpoints (SEC-02/03).
    auth_rate_limit_window_seconds: int = Field(default=3600, ge=60, le=24 * 3600)
    auth_register_max_per_ip: int = Field(default=10, ge=1, le=1000)
    auth_password_reset_max_per_ip: int = Field(default=10, ge=1, le=1000)
    auth_password_reset_max_per_email: int = Field(default=5, ge=1, le=1000)
    auth_login_max_per_ip: int = Field(default=60, ge=1, le=10_000)
    # When True, read the client IP from X-Forwarded-For (required behind Caddy).
    trust_proxy_headers: bool = False

    # Outbound email (Mailpit in development: host 127.0.0.1 from the host, mailpit from Docker).
    smtp_host: str = "127.0.0.1"
    smtp_port: int = Field(default=1025, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_use_tls: bool = False
    smtp_timeout_seconds: int = Field(default=10, ge=1, le=60)
    email_from: str = "GiLu <noreply@study-assistant.local>"

    # "Continue with Google" (OpenID Connect). Both values come from a Google Cloud OAuth
    # client of type "Web application"; the button is hidden until both are set.
    google_client_id: str = ""
    google_client_secret: SecretStr | None = None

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
    document_upload_max_concurrent: int = Field(
        default=4,
        ge=1,
        le=64,
        description="Max concurrent upload handlers per app process (memory DoS control).",
    )
    document_extract_timeout_seconds: float = Field(
        default=120.0,
        ge=5.0,
        le=600.0,
        description="Wall-clock timeout for PDF/DOCX/PPTX text extraction in the worker.",
    )

    # Background worker (ADR 0004, NFR-REL-1).
    worker_poll_interval_seconds: float = Field(default=2.0, ge=0.1, le=60)
    processing_max_attempts: int = Field(
        default=3,
        ge=1,
        le=10,
        description="Attempts per job before an unexpected error marks the document as failed.",
    )
    processing_retry_backoff_seconds: float = Field(
        default=30.0,
        ge=0,
        le=3600,
        description=(
            "Delay before a job that failed with a transient error is tried again; doubles with "
            "each attempt so a short provider outage does not use up every attempt at once."
        ),
    )
    processing_stale_after_seconds: int = Field(
        default=15 * 60,
        ge=60,
        le=24 * 3600,
        description="A running job older than this is treated as abandoned by a crashed worker.",
    )

    # Embeddings (ADR 0009). Dimension must match document_chunks.embedding vector(N).
    embedding_provider: EmbeddingProvider = "cohere"
    embedding_model: str = "embed-multilingual-v3.0"
    embedding_dimensions: int = Field(default=1024, ge=8, le=4096)
    embedding_batch_size: int = Field(default=96, ge=1, le=96)
    embedding_timeout_seconds: float = Field(default=60.0, ge=1.0, le=300.0)
    cohere_api_key: SecretStr | None = None
    # Soft monthly embedding token budget per user (NFR-COST-1). Kept small while usage is low.
    embedding_monthly_token_quota: int = Field(default=500_000, ge=1000)
    # Safety net across all users (UTC day) for document processing and search. 0 disables.
    embedding_global_daily_token_limit: int = Field(default=1_000_000, ge=0)
    retrieval_default_limit: int = Field(
        default=6,
        ge=1,
        le=50,
        description="Max chunks retrieved for RAG (top_k).",
    )
    # Cosine distance upper bound (0 = identical, 2 = opposite). Fake embedder is noisy.
    retrieval_max_cosine_distance: float = Field(default=1.25, ge=0.0, le=2.0)
    retrieval_max_excerpt_chars: int = Field(
        default=6000,
        ge=500,
        le=50_000,
        description="Max total characters of retrieved chunk text injected into the prompt.",
    )

    # Chat LLM (ADR 0010).
    chat_provider: ChatProvider = "openai"
    chat_model: str = "gpt-6-luna"
    chat_timeout_seconds: float = Field(default=120.0, ge=5.0, le=600.0)
    # low = better tutoring quality; shares max_completion_tokens with visible text.
    chat_reasoning_effort: str = "low"
    # Shared budget for reasoning + visible tokens. 1200 is safer than 600 with effort=low.
    chat_max_completion_tokens: int = Field(default=1200, ge=64, le=8192)
    # Notes are long-form: they get a larger output budget and more of the document as input.
    notes_max_completion_tokens: int = Field(default=5000, ge=256, le=16384)
    # Quizzes and flashcard decks are JSON lists that can hold many items with formulas, so they
    # need far more room than a chat reply; a cut-off list cannot be read at all.
    study_max_completion_tokens: int = Field(default=6000, ge=512, le=16384)
    notes_max_excerpt_chars: int = Field(default=16_000, ge=1000, le=100_000)
    # Concept diagrams (ADR 0013): JSON for up to 12 nodes plus reasoning tokens.
    diagram_max_completion_tokens: int = Field(default=2500, ge=256, le=8192)
    chat_history_messages: int = Field(
        default=6,
        ge=2,
        le=40,
        description="Max prior messages (user+assistant) sent with each chat turn.",
    )
    openai_api_key: SecretStr | None = None
    chat_monthly_token_quota: int = Field(default=150_000, ge=1000)
    # Safety net across all users (UTC day). 0 disables.
    chat_global_daily_token_limit: int = Field(default=300_000, ge=0)

    # Web search for optional chat enrichment (ADR 0011 / FR-CHAT-4).
    # Use "disabled" in production to avoid requiring Tavily until web search is needed.
    web_search_provider: WebSearchProvider = "tavily"
    tavily_api_key: SecretStr | None = None
    web_search_timeout_seconds: float = Field(default=30.0, ge=1.0, le=120.0)
    web_search_max_results: int = Field(default=5, ge=1, le=10)
    # Each web search is a paid API call (about $0.008 on Tavily); count them, not tokens.
    web_search_monthly_quota: int = Field(default=30, ge=0)
    # Safety net across all users (UTC day). 0 disables.
    web_search_global_daily_limit: int = Field(default=40, ge=0)
    # Comma-separated hostnames; empty disables live search even when the toggle is on.
    web_search_allowlist: str = _DEFAULT_WEB_SEARCH_ALLOWLIST

    # Study tools (Phase 8 / FR-FLASH-2 Leitner intervals in days for boxes 1–5).
    study_quiz_question_min: int = Field(default=3, ge=1, le=20)
    study_quiz_question_max: int = Field(default=20, ge=1, le=50)
    study_flashcard_count_default: int = Field(default=12, ge=4, le=40)
    leitner_intervals_days: str = "1,3,7,14,30"

    # In-app notifications (FR-NOTIF-1). Older rows are deleted by the worker.
    notification_retention_days: int = Field(default=90, ge=7, le=365)

    @model_validator(mode="after")
    def _check_chunk_overlap(self) -> Self:
        if self.document_chunk_overlap_chars >= self.document_chunk_size_chars:
            raise ValueError("DOCUMENT_CHUNK_OVERLAP_CHARS must be smaller than the chunk size")
        return self

    @model_validator(mode="after")
    def _check_embedding_dimensions(self) -> Self:
        # Keep schema and settings aligned with ADR 0009 until a migration changes N.
        if self.embedding_dimensions != 1024:
            raise ValueError(
                "EMBEDDING_DIMENSIONS must be 1024 for embed-multilingual-v3.0 "
                "(change requires a migration and ADR update)"
            )
        return self

    @model_validator(mode="after")
    def _check_production_hardening(self) -> Self:
        """Refuse insecure or demo-only configuration when APP_ENV=production (ADR 0012)."""
        if self.app_env != "production":
            return self
        if not self.app_origin.lower().startswith("https://"):
            raise ValueError("APP_ORIGIN must use https:// in production")
        if self.log_format != "json":
            raise ValueError("LOG_FORMAT must be json in production")
        if not self.smtp_use_tls:
            raise ValueError("SMTP_USE_TLS must be true in production")
        if self.embedding_provider == "fake":
            raise ValueError("EMBEDDING_PROVIDER=fake is not allowed in production")
        if self.chat_provider == "fake":
            raise ValueError("CHAT_PROVIDER=fake is not allowed in production")
        if self.web_search_provider == "fake":
            raise ValueError("WEB_SEARCH_PROVIDER=fake is not allowed in production")
        if self.cohere_api_key is None or not self.cohere_api_key.get_secret_value().strip():
            raise ValueError("COHERE_API_KEY is required in production")
        if self.openai_api_key is None or not self.openai_api_key.get_secret_value().strip():
            raise ValueError("OPENAI_API_KEY is required in production")
        if self.web_search_provider == "tavily" and (
            self.tavily_api_key is None or not self.tavily_api_key.get_secret_value().strip()
        ):
            raise ValueError("TAVILY_API_KEY is required in production when using Tavily")
        # web_search_provider=disabled is allowed in production (no Tavily spend).
        if not self.trust_proxy_headers:
            raise ValueError(
                "TRUST_PROXY_HEADERS must be true in production so auth rate limits "
                "see the real client IP behind Caddy"
            )
        return self

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value

    @property
    def google_login_enabled(self) -> bool:
        """Whether Google sign-in is configured."""
        secret = self.google_client_secret.get_secret_value() if self.google_client_secret else ""
        return bool(self.google_client_id.strip() and secret.strip())

    @property
    def google_redirect_uri(self) -> str:
        """Where Google sends people back; must be listed in the OAuth client exactly."""
        return f"{self.app_origin.rstrip('/')}/api/v1/auth/google/callback"

    @property
    def is_production(self) -> bool:
        """Whether the application runs with production settings."""
        return self.app_env == "production"

    @property
    def web_search_allowlist_domains(self) -> list[str]:
        """Parsed hostname allowlist for FR-CHAT-4."""
        return [
            part.strip().lower().removeprefix("www.")
            for part in self.web_search_allowlist.split(",")
            if part.strip()
        ]

    @property
    def leitner_box_intervals_days(self) -> list[int]:
        """Days until next review for Leitner boxes 1–5 (FR-FLASH-2)."""
        values = [
            int(part.strip()) for part in self.leitner_intervals_days.split(",") if part.strip()
        ]
        if len(values) != 5 or any(value < 1 for value in values):
            raise ValueError("LEITNER_INTERVALS_DAYS must be five positive integers")
        return values


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, loaded once on first use."""
    return Settings()
