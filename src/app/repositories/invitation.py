from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.invitation import Invitation
from app.repositories.base import BaseRepository


class InvitationRepository(BaseRepository[Invitation]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(Invitation, db)

    async def get_by_token_hash(
        self,
        token_hash: str,
    ) -> Invitation | None:
        result = await self.db.execute(
            select(Invitation).where(
                Invitation.token_hash == token_hash
            )
        )
        return result.scalar_one_or_none()

    async def get_pending_invitation(
        self,
        organization_id: UUID,
        email: str,
    ) -> Invitation | None:
        result = await self.db.execute(
            select(Invitation).where(
                Invitation.organization_id == organization_id,
                Invitation.email == email,
                Invitation.status == "pending",
            )
        )
        return result.scalar_one_or_none()

    async def get_organization_invitations(
        self,
        organization_id: UUID,
        offset: int = 0,
        limit: int = 20,
    ) -> list[Invitation]:
        result = await self.db.execute(
            select(Invitation)
            .where(
                Invitation.organization_id == organization_id
            )
            .order_by(Invitation.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_pending_invitations(
        self,
        organization_id: UUID,
        offset: int = 0,
        limit: int = 20,
    ) -> list[Invitation]:
        result = await self.db.execute(
            select(Invitation)
            .where(
                Invitation.organization_id == organization_id,
                Invitation.status == "pending",
            )
            .order_by(Invitation.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_expired_invitations(
        self,
        organization_id: UUID,
    ) -> list[Invitation]:
        now = datetime.now(UTC)

        result = await self.db.execute(
            select(Invitation).where(
                Invitation.organization_id == organization_id,
                Invitation.status == "pending",
                Invitation.expires_at <= now,
            )
        )
        return list(result.scalars().all())
