from fastapi import APIRouter

from app.api.v1.endpoints import (
    audit_logs,
    auth,
    health,
    invitations,
    memberships,
    organizations,
    permissions,
    roles,
    subscriptions,
    usage,
    users,
)

api_router = APIRouter()

api_router.include_router(
    health.router,
    prefix="/health",
    tags=["Health"],
)

api_router.include_router(
    auth.router,
    prefix="/auth",
    tags=["Authentication"],
)

api_router.include_router(
    organizations.router,
    prefix="/organizations",
    tags=["Organizations"],
)

api_router.include_router(
    users.router,
    prefix="/users",
    tags=["Users"],
)

api_router.include_router(
    memberships.router,
    prefix="/memberships",
    tags=["Memberships"],
)

api_router.include_router(
    roles.router,
    prefix="",
    tags=["Roles"],
)

api_router.include_router(
    permissions.router,
    prefix="/permissions",
    tags=["Permissions"],
)

api_router.include_router(
    invitations.router,
    prefix="",
    tags=["Invitations"],
)

api_router.include_router(
    subscriptions.router,
    prefix="",
    tags=["Subscriptions"],
)

api_router.include_router(
    usage.router,
    prefix="",
    tags=["Usage"],
)

api_router.include_router(
    audit_logs.router,
    prefix="",
    tags=["Audit Logs"],
)
