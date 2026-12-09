"""Global search response schemas (FR-SEARCH-1)."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field


class SearchHitOut(BaseModel):
    resource_type: str
    resource_id: uuid.UUID
    title: str
    href: str
    subject_id: uuid.UUID | None = None


class SearchGroupOut(BaseModel):
    resource_type: str
    items: list[SearchHitOut] = Field(default_factory=list)


class SearchResponse(BaseModel):
    query: str
    groups: list[SearchGroupOut]
