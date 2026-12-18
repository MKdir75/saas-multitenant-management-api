from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.refresh_token import RefreshToken
from app.repositories.base import BaseRepository


class RefreshTokenRepository(BaseRepository[RefreshToken]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(RefreshToken, db)

    async def get_by_jti(
        self,
        jti: str,
    ) -> RefreshToken | None:
        result = await self.db.execute(
            select(RefreshToken).where(
                RefreshToken.jti == jti
            )
        )
        return result.scalar_one_or_none()

    async def get_active_token(
        self,
        jti: str,
    ) -> RefreshToken | None:
        now = datetime.now(UTC)

        result = await self.db.execute(
            select(RefreshToken).where(
                RefreshToken.jti == jti,
                RefreshToken.revoked_at.is_(None),
                RefreshToken.expires_at > now,
            )
        )
        return result.scalar_one_or_none()

    async def get_user_tokens(
        self,
        user_id: UUID,
        offset: int = 0,
        limit: int = 20,
    ) -> list[RefreshToken]:
        result = await self.db.execute(
            select(RefreshToken)
            .where(RefreshToken.user_id == user_id)
            .order_by(RefreshToken.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def revoke_token(
        self,
        token: RefreshToken,
    ) -> RefreshToken:
        if token.revoked_at is None:
            token.revoked_at = datetime.now(UTC)
            await self.db.flush()
            await self.db.refresh(token)

        return token

    async def revoke_all_user_tokens(
        self,
        user_id: UUID,
    ) -> int:
        now = datetime.now(UTC)

        result = await self.db.execute(
            update(RefreshToken)
            .where(
                RefreshToken.user_id == user_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )

        return result.rowcount or 0

    async def get_active_token_for_update(
        self,
        jti: str,
    ) -> RefreshToken | None:
        now = datetime.now(UTC)

        result = await self.db.execute(
            select(RefreshToken)
            .where(
                RefreshToken.jti == jti,
                RefreshToken.revoked_at.is_(None),
                RefreshToken.expires_at > now,
            )
            .with_for_update()
        )

        return result.scalar_one_or_none()