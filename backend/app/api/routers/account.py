"""Account self-service endpoints (FR-AUTH-6, FR-USAGE-1)."""

from __future__ import annotations

from fastapi import APIRouter, Response, status

from app.api.auth_http import clear_auth_cookies, user_response
from app.api.dependencies import (
    AccountServiceDep,
    CurrentAuthDep,
    DbSessionDep,
    SettingsDep,
    StorageDep,
)
from app.application.usage_quotas import UsageQuotaService
from app.domain.enums import UiLanguage
from app.schemas.auth import (
    ChangePasswordRequest,
    DeleteAccountRequest,
    SessionResponse,
    UpdateProfileRequest,
)
from app.schemas.usage import AccountUsageResponse, QuotaBucketOut

router = APIRouter(prefix="/account", tags=["account"])


@router.get("/usage", response_model=AccountUsageResponse)
def get_usage(
    auth: CurrentAuthDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> AccountUsageResponse:
    """Return the caller's monthly chat and embedding token budgets and web searches."""
    quotas = UsageQuotaService(session, settings)
    chat = quotas.chat_status(auth.user.id)
    embedding = quotas.embedding_status(auth.user.id)
    web_search = quotas.web_search_status(auth.user.id)
    unlimited = quotas.is_unlimited(auth.user.id)
    return AccountUsageResponse(
        chat=QuotaBucketOut(
            kind=chat.kind,
            used=chat.used,
            limit=chat.limit,
            remaining=chat.remaining,
            period_start=chat.period_start,
            unlimited=unlimited,
        ),
        embedding=QuotaBucketOut(
            kind=embedding.kind,
            used=embedding.used,
            limit=embedding.limit,
            remaining=embedding.remaining,
            period_start=embedding.period_start,
            unlimited=unlimited,
        ),
        web_search=QuotaBucketOut(
            kind=web_search.kind,
            used=web_search.used,
            limit=web_search.limit,
            remaining=web_search.remaining,
            period_start=web_search.period_start,
            unlimited=unlimited,
        ),
    )


@router.patch("/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    body: ChangePasswordRequest,
    response: Response,
    auth: CurrentAuthDep,
    account_service: AccountServiceDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> None:
    account_service.change_password(
        auth.user,
        current_password=body.current_password,
        new_password=body.new_password,
    )
    session.commit()
    clear_auth_cookies(response, settings)


@router.patch("/profile", response_model=SessionResponse)
def update_profile(
    body: UpdateProfileRequest,
    auth: CurrentAuthDep,
    account_service: AccountServiceDep,
    session: DbSessionDep,
) -> SessionResponse:
    user = account_service.update_profile(
        auth.user,
        display_name=body.display_name,
        ui_language=UiLanguage(body.ui_language) if body.ui_language is not None else None,
    )
    session.commit()
    return SessionResponse(user=user_response(user))


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(
    body: DeleteAccountRequest,
    response: Response,
    auth: CurrentAuthDep,
    account_service: AccountServiceDep,
    session: DbSessionDep,
    settings: SettingsDep,
    storage: StorageDep,
) -> None:
    user_id = auth.user.id
    account_service.delete_account(auth.user, password=body.password)
    session.commit()
    # Database rows are gone through cascades; uploaded files live outside the database.
    storage.delete_all_for_user(user_id)
    clear_auth_cookies(response, settings)
