"""Per-user monthly AI token quotas (FR-USAGE-1, NFR-COST-1).

Budgets reset on the UTC calendar month (not a per-user anniversary). Checks take a
per-user PostgreSQL transaction advisory lock so concurrent requests near the limit
cannot both pass within the same database transaction.
Grounded chat and study-tool generation also require embedding headroom for query vectors.
Administrators have no limits: their usage is still recorded (and counts toward the site's
daily totals), but they are never refused.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.config.settings import Settings
from app.data.models.usage import LlmUsage
from app.data.models.user import User
from app.domain.enums import UserRole
from app.domain.exceptions import UsageQuotaExceededError

CHAT_OPERATIONS = frozenset(
    {
        "chat",
        "notes",
        "quiz",
        "flashcards",
        "competition",
        "diagram",
        "note_translation",
        "photo_transcription",
        "exam",
    }
)
EMBED_OPERATIONS = frozenset({"embed"})
WEB_SEARCH_OPERATION = "web_search"


@dataclass(frozen=True, slots=True)
class QuotaStatus:
    kind: str
    used: int
    limit: int
    remaining: int
    period_start: datetime


class UsageQuotaService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._admin_cache: dict[uuid.UUID, bool] = {}

    def is_unlimited(self, user_id: uuid.UUID) -> bool:
        """Administrators are exempt from every AI limit."""
        if user_id not in self._admin_cache:
            role = self._session.scalar(select(User.role).where(User.id == user_id))
            self._admin_cache[user_id] = role == UserRole.ADMIN.value
        return self._admin_cache[user_id]

    def ensure_chat_quota(self, user_id: uuid.UUID) -> None:
        if self.is_unlimited(user_id):
            return
        self._lock_user(user_id)
        self.ensure_global_daily_chat_quota()
        status = self.chat_status(user_id)
        if status.used >= status.limit:
            raise UsageQuotaExceededError(
                "You have reached your monthly AI chat limit. "
                "Other features still work; try again next month or ask an admin.",
                details={
                    "quota": "chat",
                    "used": status.used,
                    "limit": status.limit,
                    "period_start": status.period_start.isoformat(),
                },
            )

    def ensure_global_daily_chat_quota(self) -> None:
        """Site-wide UTC daily safety net for AI chat and generation (all users)."""
        self._ensure_global_daily(
            quota="chat_global_daily",
            operations=CHAT_OPERATIONS,
            limit=self._settings.chat_global_daily_token_limit,
        )

    def ensure_global_daily_embedding_quota(self) -> None:
        """Site-wide UTC daily safety net for document processing and search (all users)."""
        self._ensure_global_daily(
            quota="embedding_global_daily",
            operations=EMBED_OPERATIONS,
            limit=self._settings.embedding_global_daily_token_limit,
        )

    def _ensure_global_daily(self, *, quota: str, operations: frozenset[str], limit: int) -> None:
        """Refuse once today's usage across all users reaches the limit. 0 disables it."""
        if limit <= 0:
            return
        day_start = self._day_start()
        used = int(
            self._session.scalar(
                select(
                    func.coalesce(func.sum(LlmUsage.input_tokens + LlmUsage.output_tokens), 0)
                ).where(
                    LlmUsage.operation.in_(operations),
                    LlmUsage.created_at >= day_start,
                )
            )
            or 0
        )
        if used >= limit:
            raise UsageQuotaExceededError(
                "Today's site-wide AI limit is reached; please try again tomorrow.",
                details={
                    "reason": "site_daily_limit",
                    "quota": quota,
                    "used": used,
                    "limit": limit,
                    "period_start": day_start.isoformat(),
                },
            )

    def ensure_embedding_quota(self, user_id: uuid.UUID) -> None:
        if self.is_unlimited(user_id):
            return
        self._lock_user(user_id)
        self.ensure_global_daily_embedding_quota()
        status = self.embedding_status(user_id)
        if status.used >= status.limit:
            raise UsageQuotaExceededError(
                "You have reached your monthly embedding limit. "
                "Document indexing and search-backed chat are paused until next month.",
                details={
                    "quota": "embedding",
                    "used": status.used,
                    "limit": status.limit,
                    "period_start": status.period_start.isoformat(),
                },
            )

    def ensure_web_search_quota(self, user_id: uuid.UUID) -> None:
        """Web searches are counted per call: a monthly allowance per person and a daily cap
        for the whole site. Checked before searching, so a refused search costs nothing."""
        if self.is_unlimited(user_id):
            return
        self._lock_user(user_id)
        daily_limit = self._settings.web_search_global_daily_limit
        if daily_limit > 0:
            day_start = self._day_start()
            used_today = self._count_web_searches(None, day_start)
            if used_today >= daily_limit:
                raise UsageQuotaExceededError(
                    "Today's site-wide web search limit is reached; please try again tomorrow.",
                    details={
                        "reason": "web_search_site_daily_limit",
                        "quota": "web_search_global_daily",
                        "used": used_today,
                        "limit": daily_limit,
                        "period_start": day_start.isoformat(),
                    },
                )
        status = self.web_search_status(user_id)
        if status.used >= status.limit:
            raise UsageQuotaExceededError(
                "You have used this month's web searches. Turn off web search to keep chatting.",
                details={
                    "reason": "web_search_limit",
                    "quota": "web_search",
                    "used": status.used,
                    "limit": status.limit,
                    "period_start": status.period_start.isoformat(),
                },
            )

    def web_search_status(self, user_id: uuid.UUID) -> QuotaStatus:
        period_start = self._month_start()
        limit = self._settings.web_search_monthly_quota
        used = self._count_web_searches(user_id, period_start)
        return QuotaStatus(
            kind="web_search",
            used=used,
            limit=limit,
            remaining=max(0, limit - used),
            period_start=period_start,
        )

    def _count_web_searches(self, user_id: uuid.UUID | None, since: datetime) -> int:
        query = (
            select(func.count())
            .select_from(LlmUsage)
            .where(LlmUsage.operation == WEB_SEARCH_OPERATION, LlmUsage.created_at >= since)
        )
        if user_id is not None:
            query = query.where(LlmUsage.user_id == user_id)
        return int(self._session.scalar(query) or 0)

    def chat_status(self, user_id: uuid.UUID) -> QuotaStatus:
        return self._status(
            user_id,
            kind="chat",
            operations=CHAT_OPERATIONS,
            limit=self._settings.chat_monthly_token_quota,
        )

    def embedding_status(self, user_id: uuid.UUID) -> QuotaStatus:
        return self._status(
            user_id,
            kind="embedding",
            operations=EMBED_OPERATIONS,
            limit=self._settings.embedding_monthly_token_quota,
        )

    def _lock_user(self, user_id: uuid.UUID) -> None:
        """Serialize quota checks for one user within the current transaction."""
        # Stable positive int64 from UUID for pg_advisory_xact_lock.
        key = int.from_bytes(user_id.bytes[:8], "big") & ((1 << 63) - 1)
        self._session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})

    def _status(
        self,
        user_id: uuid.UUID,
        *,
        kind: str,
        operations: frozenset[str],
        limit: int,
    ) -> QuotaStatus:
        period_start = self._month_start()
        used = int(
            self._session.scalar(
                select(
                    func.coalesce(func.sum(LlmUsage.input_tokens + LlmUsage.output_tokens), 0)
                ).where(
                    LlmUsage.user_id == user_id,
                    LlmUsage.operation.in_(operations),
                    LlmUsage.created_at >= period_start,
                )
            )
            or 0
        )
        return QuotaStatus(
            kind=kind,
            used=used,
            limit=limit,
            remaining=max(0, limit - used),
            period_start=period_start,
        )

    @staticmethod
    def _month_start() -> datetime:
        now = datetime.now(UTC)
        return datetime(now.year, now.month, 1, tzinfo=UTC)

    @staticmethod
    def _day_start() -> datetime:
        now = datetime.now(UTC)
        return datetime(now.year, now.month, now.day, tzinfo=UTC)
