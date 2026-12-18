import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    InvitationStatus,
)
from app.core.exceptions import (
    PermissionDeniedException,
    ResourceConflictException,
    ResourceNotFoundException,
    TenantIsolationException,
)
from app.models.invitation import Invitation
from app.models.membership import Membership
from app.models.user import User
from app.repositories.invitation import InvitationRepository
from app.repositories.membership import MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.role import RoleRepository
from app.repositories.user import UserRepository
from app.schemas.invitation import InvitationCreate


class InvitationService:
    INVITATION_EXPIRE_DAYS = 7

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.invitation_repository = InvitationRepository(db)
        self.membership_repository = MembershipRepository(db)
        self.organization_repository = OrganizationRepository(db)
        self.role_repository = RoleRepository(db)
        self.user_repository = UserRepository(db)

    @staticmethod
    def _hash_token(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    @staticmethod
    def _validate_pagination(
        offset: int,
        limit: int,
    ) -> None:
        if offset < 0:
            raise ValueError("Offset cannot be negative")

        if limit < 1 or limit > MAX_PAGE_SIZE:
            raise ValueError(
                f"Limit must be between 1 and {MAX_PAGE_SIZE}"
            )

    async def _require_organization_admin(
        self,
        user_id: UUID,
        organization_id: UUID,
    ) -> None:
        organization = await self.organization_repository.get_by_id(
            organization_id
        )

        if organization is None:
            raise ResourceNotFoundException("Organization not found")

        if not organization.is_active:
            raise PermissionDeniedException("Organization is inactive")

        membership = (
            await self.membership_repository.get_active_membership_with_role(
                user_id=user_id,
                organization_id=organization_id,
            )
        )

        if membership is None:
            raise TenantIsolationException(
                "You are not an active member of this organization"
            )

        if membership.role.name != "ORGANIZATION_ADMIN":
            raise PermissionDeniedException(
                "Organization admin permission required"
            )

    async def create_invitation(
        self,
        current_user: User,
        organization_id: UUID,
        invitation_data: InvitationCreate,
    ) -> tuple[Invitation, str]:
        try:
            # Serialize invitation mutations for this organization.
            organization = (
                await self.organization_repository.get_by_id_for_update(
                    organization_id
                )
            )

            if organization is None:
                raise ResourceNotFoundException("Organization not found")

            if not organization.is_active:
                raise PermissionDeniedException("Organization is inactive")

            await self._require_organization_admin(
                user_id=current_user.id,
                organization_id=organization_id,
            )

            email = invitation_data.email.strip().lower()

            # The assigned role must belong to this organization.
            role = await self.role_repository.get_by_id(
                invitation_data.role_id
            )

            if role is None:
                raise ResourceNotFoundException("Role not found")

            if role.organization_id != organization_id:
                raise TenantIsolationException(
                    "Role does not belong to this organization"
                )

            if not role.is_active:
                raise PermissionDeniedException(
                    "Cannot invite a user with an inactive role"
                )

            # Do not invite someone who is already a member.
            existing_user = await self.user_repository.get_by_email(email)

            if existing_user is not None:
                existing_membership = (
                    await self.membership_repository.get_by_user_and_organization(
                        user_id=existing_user.id,
                        organization_id=organization_id,
                    )
                )

                if existing_membership is not None:
                    raise ResourceConflictException(
                        "This user already has a membership in this organization"
                    )

            # Revoke an older pending invitation before creating a new one.
            existing_invitation = (
                await self.invitation_repository.get_pending_invitation(
                    organization_id=organization_id,
                    email=email,
                )
            )

            if existing_invitation is not None:
                await self.invitation_repository.update(
                    existing_invitation,
                    {"status": InvitationStatus.REVOKED.value},
                )

            raw_token = secrets.token_urlsafe(32)
            token_hash = self._hash_token(raw_token)

            invitation = await self.invitation_repository.create(
                {
                    "organization_id": organization_id,
                    "invited_by_id": current_user.id,
                    "role_id": role.id,
                    "email": email,
                    "token_hash": token_hash,
                    "status": InvitationStatus.PENDING.value,
                    "expires_at": datetime.now(UTC)
                    + timedelta(days=self.INVITATION_EXPIRE_DAYS),
                }
            )

            await self.db.commit()
            return invitation, raw_token

        except IntegrityError as exc:
            await self.db.rollback()
            raise ResourceConflictException(
                "Invitation could not be created because of a conflict"
            ) from exc

        except Exception:
            await self.db.rollback()
            raise

    async def get_organization_invitations(
        self,
        current_user: User,
        organization_id: UUID,
        offset: int = 0,
        limit: int = DEFAULT_PAGE_SIZE,
    ) -> list[Invitation]:
        self._validate_pagination(offset, limit)

        await self._require_organization_admin(
            user_id=current_user.id,
            organization_id=organization_id,
        )

        return await self.invitation_repository.get_organization_invitations(
            organization_id=organization_id,
            offset=offset,
            limit=limit,
        )

    async def revoke_invitation(
        self,
        current_user: User,
        organization_id: UUID,
        invitation_id: UUID,
    ) -> Invitation:
        try:
            organization = (
                await self.organization_repository.get_by_id_for_update(
                    organization_id
                )
            )

            if organization is None:
                raise ResourceNotFoundException("Organization not found")

            if not organization.is_active:
                raise PermissionDeniedException("Organization is inactive")

            await self._require_organization_admin(
                user_id=current_user.id,
                organization_id=organization_id,
            )

            invitation = await self.invitation_repository.get_by_id(
                invitation_id
            )

            if invitation is None:
                raise ResourceNotFoundException("Invitation not found")

            if invitation.organization_id != organization_id:
                raise TenantIsolationException(
                    "Invitation does not belong to this organization"
                )

            if invitation.status != InvitationStatus.PENDING.value:
                raise PermissionDeniedException(
                    "Only pending invitations can be revoked"
                )

            invitation = await self.invitation_repository.update(
                invitation,
                {"status": InvitationStatus.REVOKED.value},
            )

            await self.db.commit()
            return invitation

        except Exception:
            await self.db.rollback()
            raise

    async def accept_invitation(
        self,
        current_user: User,
        raw_token: str,
    ) -> Membership:
        try:
            token_hash = self._hash_token(raw_token)

            invitation = (
                await self.invitation_repository.get_by_token_hash(
                    token_hash
                )
            )

            if invitation is None:
                raise ResourceNotFoundException(
                    "Invitation not found or token is invalid"
                )

            # Serialize acceptance with other invitation operations.
            organization = (
                await self.organization_repository.get_by_id_for_update(
                    invitation.organization_id
                )
            )

            if organization is None:
                raise ResourceNotFoundException("Organization not found")

            if not organization.is_active:
                raise PermissionDeniedException("Organization is inactive")

            # Re-read after acquiring the organization lock.
            invitation = (
                await self.invitation_repository.get_by_token_hash(
                    token_hash
                )
            )

            if invitation is None:
                raise ResourceNotFoundException("Invitation not found")

            if invitation.status != InvitationStatus.PENDING.value:
                raise PermissionDeniedException(
                    "This invitation is no longer pending"
                )

            if invitation.expires_at <= datetime.now(UTC):
                await self.invitation_repository.update(
                    invitation,
                    {"status": InvitationStatus.EXPIRED.value},
                )
                await self.db.commit()

                raise PermissionDeniedException(
                    "This invitation has expired"
                )

            # The authenticated account must match the invited email.
            if current_user.email.strip().lower() != invitation.email.lower():
                raise PermissionDeniedException(
                    "This invitation belongs to a different email address"
                )

            if not current_user.is_active:
                raise PermissionDeniedException(
                    "Inactive users cannot accept invitations"
                )

            role = (
                await self.role_repository.get_by_id(invitation.role_id)
                if invitation.role_id is not None
                else None
            )

            if role is None:
                raise ResourceNotFoundException(
                    "The invitation role no longer exists"
                )

            if role.organization_id != invitation.organization_id:
                raise TenantIsolationException(
                    "Invitation role does not belong to this organization"
                )

            if not role.is_active:
                raise PermissionDeniedException(
                    "The invitation role is inactive"
                )

            existing_membership = (
                await self.membership_repository.get_by_user_and_organization(
                    user_id=current_user.id,
                    organization_id=invitation.organization_id,
                )
            )

            if existing_membership is not None:
                raise ResourceConflictException(
                    "You already have a membership in this organization"
                )

            membership = await self.membership_repository.create(
                {
                    "user_id": current_user.id,
                    "organization_id": invitation.organization_id,
                    "role_id": role.id,
                    "is_active": True,
                }
            )

            await self.invitation_repository.update(
                invitation,
                {
                    "status": InvitationStatus.ACCEPTED.value,
                    "accepted_at": datetime.now(UTC),
                },
            )

            await self.db.commit()
            return membership

        except IntegrityError as exc:
            await self.db.rollback()
            raise ResourceConflictException(
                "Invitation acceptance failed because of a conflict"
            ) from exc

        except Exception:
            await self.db.rollback()
            raise
