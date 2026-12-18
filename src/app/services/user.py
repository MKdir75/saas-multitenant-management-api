from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.repositories.user import UserRepository
from app.schemas.user import UserUpdate


class UserService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.user_repository = UserRepository(db)

    async def get_profile(
        self,
        current_user: User,
    ) -> User:
        return current_user

    async def update_profile(
        self,
        current_user: User,
        user_data: UserUpdate,
    ) -> User:
        update_data = user_data.model_dump(
            exclude_unset=True,
        )

        try:
            updated_user = await self.user_repository.update(
                current_user,
                update_data,
            )

            await self.db.commit()

            return updated_user

        except Exception:
            await self.db.rollback()
            raise
