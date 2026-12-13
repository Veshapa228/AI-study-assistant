"""Administrator endpoints (FR-ADMIN-1, FR-ADMIN-2)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.api.auth_http import user_response
from app.api.dependencies import AdminAuthDep, AdminServiceDep, DbSessionDep, StorageDep
from app.api.routers.messages import message_out, public_user
from app.application.messages import MessageModerationService
from app.data.repositories.users import UserFilter
from app.domain.enums import UserRole
from app.schemas.auth import (
    AdminBanRequest,
    AdminSetActiveRequest,
    AdminSetRoleRequest,
    AdminUsageResponse,
    AdminUserListResponse,
    UserResponse,
)
from app.schemas.social import MessageReportListOut, MessageReportOut, ResolveReportIn

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/users", response_model=AdminUserListResponse)
def list_users(
    _auth: AdminAuthDep,
    admin_service: AdminServiceDep,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    q: str | None = Query(default=None, max_length=100),
    user_filter: Annotated[UserFilter, Query(alias="filter")] = "all",
) -> AdminUserListResponse:
    items, total = admin_service.list_users(
        limit=limit, offset=offset, query=q, user_filter=user_filter
    )
    return AdminUserListResponse(
        items=[user_response(user) for user in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/usage", response_model=AdminUsageResponse)
def usage(_auth: AdminAuthDep, admin_service: AdminServiceDep) -> AdminUsageResponse:
    return AdminUsageResponse(**admin_service.usage_summary())


@router.patch("/users/{user_id}", response_model=UserResponse)
def set_active(
    user_id: UUID,
    body: AdminSetActiveRequest,
    auth: AdminAuthDep,
    admin_service: AdminServiceDep,
    session: DbSessionDep,
) -> UserResponse:
    user = admin_service.set_active(actor=auth.user, target_id=user_id, is_active=body.is_active)
    session.commit()
    return user_response(user)


@router.post("/users/{user_id}/ban", response_model=UserResponse)
def ban_user(
    user_id: UUID,
    body: AdminBanRequest,
    auth: AdminAuthDep,
    admin_service: AdminServiceDep,
    session: DbSessionDep,
) -> UserResponse:
    user = admin_service.ban(actor=auth.user, target_id=user_id, days=body.days)
    session.commit()
    return user_response(user)


@router.patch("/users/{user_id}/role", response_model=UserResponse)
def set_role(
    user_id: UUID,
    body: AdminSetRoleRequest,
    auth: AdminAuthDep,
    admin_service: AdminServiceDep,
    session: DbSessionDep,
) -> UserResponse:
    user = admin_service.set_role(
        actor=auth.user,
        target_id=user_id,
        role=UserRole(body.role),
    )
    session.commit()
    return user_response(user)


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: UUID,
    auth: AdminAuthDep,
    admin_service: AdminServiceDep,
    session: DbSessionDep,
    storage: StorageDep,
) -> None:
    admin_service.delete_user(actor=auth.user, target_id=user_id)
    session.commit()
    storage.delete_all_for_user(user_id)


@router.get("/message-reports", response_model=MessageReportListOut)
def list_message_reports(_auth: AdminAuthDep, session: DbSessionDep) -> MessageReportListOut:
    return MessageReportListOut(
        items=[
            MessageReportOut(
                id=item.report.id,
                message=message_out(item.message),
                sender=public_user(item.sender),
                reporter=public_user(item.reporter),
                reason=item.report.reason,
                report_count=item.report_count,
                created_at=item.report.created_at,
            )
            for item in MessageModerationService(session).open_reports()
        ]
    )


@router.post("/message-reports/{report_id}/resolve", status_code=status.HTTP_204_NO_CONTENT)
def resolve_message_report(
    report_id: UUID,
    body: ResolveReportIn,
    auth: AdminAuthDep,
    admin_service: AdminServiceDep,
    session: DbSessionDep,
    storage: StorageDep,
) -> None:
    moderation = MessageModerationService(session)
    if body.action == "delete_account":
        # Deleting the sender removes their messages, and with them every report about them.
        sender_id = moderation.sender_id(report_id)
        admin_service.delete_user(actor=auth.user, target_id=sender_id)
        session.commit()
        storage.delete_all_for_user(sender_id)
        return
    if body.action == "ban_sender":
        admin_service.ban(
            actor=auth.user, target_id=moderation.sender_id(report_id), days=body.ban_days
        )
        moderation.resolve(report_id, delete_message=True, resolution="banned")
    else:
        moderation.resolve(report_id, delete_message=body.action == "delete_message")
    session.commit()
