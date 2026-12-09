"""Global search across the signed-in user's materials (FR-SEARCH-1)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import CurrentAuthDep, DbSessionDep
from app.application.search import SearchService
from app.schemas.search import SearchGroupOut, SearchHitOut, SearchResponse

router = APIRouter(prefix="/search", tags=["search"])


@router.get("", response_model=SearchResponse)
def search(
    auth: CurrentAuthDep,
    session: DbSessionDep,
    q: Annotated[str, Query(min_length=1, max_length=100)],
) -> SearchResponse:
    results = SearchService(session).search(auth.user.id, q)
    return SearchResponse(
        query=results.query,
        groups=[
            SearchGroupOut(
                resource_type=group.resource_type,
                items=[
                    SearchHitOut(
                        resource_type=item.resource_type,
                        resource_id=item.resource_id,
                        title=item.title,
                        href=item.href,
                        subject_id=item.subject_id,
                    )
                    for item in group.items
                ],
            )
            for group in results.groups
        ],
    )
