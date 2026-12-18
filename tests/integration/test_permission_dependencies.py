from collections.abc import AsyncGenerator
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import register_exception_handlers
from app.core.permissions import require_permissions
from app.database.session import get_db
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.permission import Permission
from app.models.role import Role
from app.models.role_permission import RolePermission
from app.models.user import User


@pytest_asyncio.fixture
async def protected_client(
    db_session: AsyncSession,
) -> AsyncGenerator[AsyncClient]:
    test_app = FastAPI()

    register_exception_handlers(test_app)

    async def override_get_db() -> AsyncGenerator[AsyncSession]:
        yield db_session

    test_app.dependency_overrides[get_db] = override_get_db

    @test_app.get(
        "/organizations/{organization_id}/protected",
    )
    async def protected_endpoint(
        current_user=Depends(require_permissions("users.read")),
    ):
        return {
            "user_id": str(current_user.id),
        }

    transport = ASGITransport(app=test_app)

    async with AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as test_client:
        yield test_client

    test_app.dependency_overrides.clear()


async def register_and_login(
    client: AsyncClient,
    prefix: str,
) -> tuple[UUID, str]:
    email = f"{prefix}_{uuid4().hex[:10]}@example.com"
    password = "StrongPassword123!"

    register_response = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Permission Dependency Test User",
            "email": email,
            "password": password,
        },
    )

    assert register_response.status_code == 201

    user_id = UUID(register_response.json()["id"])

    login_response = await client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": password,
        },
    )

    assert login_response.status_code == 200

    return user_id, login_response.json()["access_token"]


async def create_organization(
    client: AsyncClient,
    access_token: str,
) -> UUID:
    response = await client.post(
        "/api/v1/organizations/",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
        json={
            "name": "Permission Dependency Organization",
            "slug": f"permission-dependency-{uuid4().hex[:10]}",
        },
    )

    assert response.status_code == 201

    return UUID(response.json()["id"])


async def create_custom_membership(
    db_session: AsyncSession,
    user_id: UUID,
    organization_id: UUID,
) -> Membership:
    role = Role(
        organization_id=organization_id,
        name=f"CUSTOM_{uuid4().hex[:8]}",
        description="Custom integration test role",
        is_system_role=False,
        is_active=True,
    )

    db_session.add(role)
    await db_session.flush()

    membership = Membership(
        user_id=user_id,
        organization_id=organization_id,
        role_id=role.id,
        is_active=True,
    )

    db_session.add(membership)
    await db_session.flush()

    return membership


async def create_permission(
    db_session: AsyncSession,
) -> Permission:
    permission = Permission(
        name="users.read",
        resource="users",
        action="read",
        description="Permission dependency test",
        is_system_permission=True,
    )

    db_session.add(permission)
    await db_session.flush()

    return permission


async def assign_permission(
    db_session: AsyncSession,
    role_id: UUID,
    permission_id: UUID,
) -> None:
    db_session.add(
        RolePermission(
            role_id=role_id,
            permission_id=permission_id,
        )
    )

    await db_session.flush()


@pytest.mark.asyncio
async def test_custom_role_with_permission_is_allowed(
    client: AsyncClient,
    protected_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, admin_token = await register_and_login(
        client,
        "custom_permission_admin",
    )

    organization_id = await create_organization(
        client,
        admin_token,
    )

    user_id, member_token = await register_and_login(
        client,
        "custom_permission_member",
    )

    membership = await create_custom_membership(
        db_session,
        user_id,
        organization_id,
    )

    permission = await create_permission(db_session)

    await assign_permission(
        db_session,
        membership.role_id,
        permission.id,
    )

    response = await protected_client.get(
        f"/organizations/{organization_id}/protected",
        headers={
            "Authorization": f"Bearer {member_token}",
        },
    )

    assert response.status_code == 200
    assert response.json()["user_id"] == str(user_id)


@pytest.mark.asyncio
async def test_custom_role_without_permission_is_denied(
    client: AsyncClient,
    protected_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, admin_token = await register_and_login(
        client,
        "missing_permission_admin",
    )

    organization_id = await create_organization(
        client,
        admin_token,
    )

    user_id, member_token = await register_and_login(
        client,
        "missing_permission_member",
    )

    await create_custom_membership(
        db_session,
        user_id,
        organization_id,
    )

    response = await protected_client.get(
        f"/organizations/{organization_id}/protected",
        headers={
            "Authorization": f"Bearer {member_token}",
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_organization_admin_is_allowed(
    client: AsyncClient,
    protected_client: AsyncClient,
) -> None:
    admin_id, admin_token = await register_and_login(
        client,
        "organization_admin",
    )

    organization_id = await create_organization(
        client,
        admin_token,
    )

    response = await protected_client.get(
        f"/organizations/{organization_id}/protected",
        headers={
            "Authorization": f"Bearer {admin_token}",
        },
    )

    assert response.status_code == 200
    assert response.json()["user_id"] == str(admin_id)


@pytest.mark.asyncio
async def test_inactive_membership_is_denied(
    client: AsyncClient,
    protected_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, admin_token = await register_and_login(
        client,
        "inactive_membership_admin",
    )

    organization_id = await create_organization(
        client,
        admin_token,
    )

    user_id, member_token = await register_and_login(
        client,
        "inactive_membership_member",
    )

    membership = await create_custom_membership(
        db_session,
        user_id,
        organization_id,
    )

    membership.is_active = False
    await db_session.flush()

    response = await protected_client.get(
        f"/organizations/{organization_id}/protected",
        headers={
            "Authorization": f"Bearer {member_token}",
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_inactive_organization_is_denied(
    client: AsyncClient,
    protected_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, admin_token = await register_and_login(
        client,
        "inactive_organization_admin",
    )

    organization_id = await create_organization(
        client,
        admin_token,
    )

    organization = await db_session.get(
        Organization,
        organization_id,
    )

    assert organization is not None

    organization.is_active = False
    await db_session.flush()

    response = await protected_client.get(
        f"/organizations/{organization_id}/protected",
        headers={
            "Authorization": f"Bearer {admin_token}",
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_user_without_membership_is_denied(
    client: AsyncClient,
    protected_client: AsyncClient,
) -> None:
    _, admin_token = await register_and_login(
        client,
        "no_membership_admin",
    )

    organization_id = await create_organization(
        client,
        admin_token,
    )

    _, outsider_token = await register_and_login(
        client,
        "no_membership_outsider",
    )

    response = await protected_client.get(
        f"/organizations/{organization_id}/protected",
        headers={
            "Authorization": f"Bearer {outsider_token}",
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_missing_organization_is_not_found(
    client: AsyncClient,
    protected_client: AsyncClient,
) -> None:
    _, access_token = await register_and_login(
        client,
        "missing_organization",
    )

    response = await protected_client.get(
        f"/organizations/{uuid4()}/protected",
        headers={
            "Authorization": f"Bearer {access_token}",
        },
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_super_admin_bypasses_membership_and_permissions(
    client: AsyncClient,
    protected_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, owner_token = await register_and_login(
        client,
        "super_admin_org_owner",
    )

    organization_id = await create_organization(
        client,
        owner_token,
    )

    super_admin_id, super_admin_token = await register_and_login(
        client,
        "permission_super_admin",
    )

    super_admin = await db_session.get(
        User,
        super_admin_id,
    )

    assert super_admin is not None

    super_admin.is_super_admin = True
    await db_session.flush()

    response = await protected_client.get(
        f"/organizations/{organization_id}/protected",
        headers={
            "Authorization": f"Bearer {super_admin_token}",
        },
    )

    assert response.status_code == 200
    assert response.json()["user_id"] == str(super_admin_id)


@pytest.mark.asyncio
async def test_permission_from_another_organization_is_not_enough(
    client: AsyncClient,
    protected_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, admin_token = await register_and_login(
        client,
        "cross_tenant_admin",
    )

    organization_a_id = await create_organization(
        client,
        admin_token,
    )

    organization_b_id = await create_organization(
        client,
        admin_token,
    )

    user_id, member_token = await register_and_login(
        client,
        "cross_tenant_member",
    )

    await create_custom_membership(
        db_session,
        user_id,
        organization_a_id,
    )

    membership_b = await create_custom_membership(
        db_session,
        user_id,
        organization_b_id,
    )

    permission = Permission(
        name="users.read",
        resource="users",
        action="read",
        description="Foreign organization permission",
        is_system_permission=True,
    )

    db_session.add(permission)
    await db_session.flush()

    await assign_permission(
        db_session,
        membership_b.role_id,
        permission.id,
    )

    response = await protected_client.get(
        f"/organizations/{organization_a_id}/protected",
        headers={
            "Authorization": f"Bearer {member_token}",
        },
    )

    assert response.status_code == 403
