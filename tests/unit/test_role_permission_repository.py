import uuid

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.membership import Membership
from app.models.organization import Organization
from app.models.permission import Permission
from app.models.role import Role
from app.models.role_permission import RolePermission
from app.models.user import User
from app.repositories.role_permission import RolePermissionRepository


async def create_permission_setup(
    db_session: AsyncSession,
    *,
    membership_active: bool = True,
    role_active: bool = True,
) -> tuple[User, Organization, Role, Permission]:
    unique_id = uuid.uuid4().hex

    organization = Organization(
        name=f"Test Organization {unique_id}",
        slug=f"test-org-{unique_id}",
        is_active=True,
    )

    user = User(
        full_name="Test User",
        email=f"test-{unique_id}@example.com",
        hashed_password="test-hashed-password",
        is_active=True,
        is_verified=True,
        is_super_admin=False,
    )

    db_session.add_all([organization, user])
    await db_session.flush()

    role = Role(
        organization_id=organization.id,
        name=f"TEST_ROLE_{unique_id}",
        description="Test role",
        is_system_role=False,
        is_active=role_active,
    )

    permission = Permission(
        name=f"users.read.{unique_id}",
        resource="users",
        action="read",
        description="Read users",
        is_system_permission=True,
    )

    db_session.add_all([role, permission])
    await db_session.flush()

    membership = Membership(
        user_id=user.id,
        organization_id=organization.id,
        role_id=role.id,
        is_active=membership_active,
    )

    role_permission = RolePermission(
        role_id=role.id,
        permission_id=permission.id,
    )

    db_session.add_all([membership, role_permission])
    await db_session.flush()

    return user, organization, role, permission


@pytest.mark.asyncio
async def test_get_user_permissions_success(
    db_session: AsyncSession,
) -> None:
    user, organization, _, permission = await create_permission_setup(
        db_session
    )

    repository = RolePermissionRepository(db_session)

    result = await repository.get_user_permissions(
        user_id=user.id,
        organization_id=organization.id,
    )

    assert result == [permission.name]


@pytest.mark.asyncio
async def test_get_user_permissions_excludes_foreign_organization(
    db_session: AsyncSession,
) -> None:
    user, organization, _, permission = await create_permission_setup(
        db_session
    )

    foreign_organization = Organization(
        name=f"Foreign Organization {uuid.uuid4().hex}",
        slug=f"foreign-org-{uuid.uuid4().hex}",
        is_active=True,
    )

    db_session.add(foreign_organization)
    await db_session.flush()

    foreign_role = Role(
        organization_id=foreign_organization.id,
        name=f"FOREIGN_ROLE_{uuid.uuid4().hex}",
        is_system_role=False,
        is_active=True,
    )

    foreign_permission = Permission(
        name=f"foreign.users.delete.{uuid.uuid4().hex}",
        resource="users",
        action="delete",
        is_system_permission=True,
    )

    db_session.add_all([foreign_role, foreign_permission])
    await db_session.flush()

    db_session.add(
        RolePermission(
            role_id=foreign_role.id,
            permission_id=foreign_permission.id,
        )
    )
    await db_session.flush()

    repository = RolePermissionRepository(db_session)

    result = await repository.get_user_permissions(
        user_id=user.id,
        organization_id=organization.id,
    )

    assert result == [permission.name]
    assert foreign_permission.name not in result


@pytest.mark.asyncio
async def test_get_user_permissions_excludes_inactive_membership(
    db_session: AsyncSession,
) -> None:
    user, organization, _, _ = await create_permission_setup(
        db_session,
        membership_active=False,
    )

    repository = RolePermissionRepository(db_session)

    result = await repository.get_user_permissions(
        user_id=user.id,
        organization_id=organization.id,
    )

    assert result == []


@pytest.mark.asyncio
async def test_get_user_permissions_excludes_inactive_role(
    db_session: AsyncSession,
) -> None:
    user, organization, _, _ = await create_permission_setup(
        db_session,
        role_active=False,
    )

    repository = RolePermissionRepository(db_session)

    result = await repository.get_user_permissions(
        user_id=user.id,
        organization_id=organization.id,
    )

    assert result == []


@pytest.mark.asyncio
async def test_get_user_permissions_returns_empty_when_no_membership(
    db_session: AsyncSession,
) -> None:
    unique_id = uuid.uuid4().hex

    organization = Organization(
        name=f"Empty Organization {unique_id}",
        slug=f"empty-org-{unique_id}",
        is_active=True,
    )

    user = User(
        full_name="No Membership User",
        email=f"no-membership-{unique_id}@example.com",
        hashed_password="test-hashed-password",
        is_active=True,
    )

    db_session.add_all([organization, user])
    await db_session.flush()

    repository = RolePermissionRepository(db_session)

    result = await repository.get_user_permissions(
        user_id=user.id,
        organization_id=organization.id,
    )

    assert result == []
