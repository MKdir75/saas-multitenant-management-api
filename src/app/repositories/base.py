from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.base import Base


class BaseRepository[ModelType: Base]:
    def __init__(
        self,
        model: type[ModelType],
        db: AsyncSession,
    ) -> None:
        self.model = model
        self.db = db

    async def get_by_id(
        self,
        record_id: UUID,
    ) -> ModelType | None:
        result = await self.db.execute(
            select(self.model).where(
                self.model.id == record_id
            )
        )
        return result.scalar_one_or_none()

    async def get_all(
        self,
        offset: int = 0,
        limit: int = 20,
    ) -> list[ModelType]:
        result = await self.db.execute(
            select(self.model)
            .offset(offset)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def create(
        self,
        data: dict[str, Any],
    ) -> ModelType:
        instance = self.model(**data)

        self.db.add(instance)
        await self.db.flush()
        await self.db.refresh(instance)

        return instance

    async def update(
        self,
        instance: ModelType,
        data: dict[str, Any],
    ) -> ModelType:
        for field, value in data.items():
            setattr(instance, field, value)

        await self.db.flush()
        await self.db.refresh(instance)

        return instance

    async def delete(
        self,
        instance: ModelType,
    ) -> None:
        await self.db.delete(instance)
        await self.db.flush()
