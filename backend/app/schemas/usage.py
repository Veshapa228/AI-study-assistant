"""Schemas for per-user AI usage quotas (FR-USAGE-1)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class QuotaBucketOut(BaseModel):
    kind: str
    used: int = Field(ge=0)
    limit: int = Field(ge=0)
    remaining: int = Field(ge=0)
    period_start: datetime
    # Administrators have no limit; used still shows what they consumed.
    unlimited: bool = False


class AccountUsageResponse(BaseModel):
    chat: QuotaBucketOut
    embedding: QuotaBucketOut
    web_search: QuotaBucketOut
