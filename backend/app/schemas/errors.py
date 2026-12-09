"""Standard error response format shared by every endpoint (see docs/API_INTEGRATION.md)."""

from typing import Any

from pydantic import BaseModel, Field


class ErrorBody(BaseModel):
    code: str = Field(description="Stable machine-readable error code, e.g. NOT_FOUND")
    message: str = Field(description="Human-readable message that is safe to show to users")
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    error: ErrorBody
