"""Record AI usage for quotas and admin statistics (NFR-COST-1)."""

from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy.orm import Session

from app.data.models.usage import LlmUsage


def record_embedding_usage(
    session: Session,
    *,
    user_id: uuid.UUID,
    provider: str,
    model: str,
    input_tokens: int,
    estimated_cost: Decimal | None = None,
) -> LlmUsage:
    row = LlmUsage(
        user_id=user_id,
        operation="embed",
        provider=provider,
        model=model,
        input_tokens=input_tokens,
        output_tokens=0,
        estimated_cost=estimated_cost,
    )
    session.add(row)
    session.flush()
    return row
