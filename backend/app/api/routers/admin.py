"""Administrator endpoints (FR-ADMIN-1, FR-ADMIN-2)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Query, status

from app.api.auth_http import user_response
from app.api.dependencies import AdminAuthDep, AdminServiceDep, DbSessionDep, StorageDep
from app.domain.enums import UserRole
from app.schemas.auth import (
    AdminSetActiveRequest,
    AdminSetRoleRequest,
    AdminUsageResponse,
    AdminUserListResponse,
    UserResponse,
)

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/users", response_model=AdminUserListResponse)
def list_users(
    _auth: AdminAuthDep,
    admin_service: AdminServiceDep,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> AdminUserListResponse:
    items, total = admin_service.list_users(limit=limit, offset=offset)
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
