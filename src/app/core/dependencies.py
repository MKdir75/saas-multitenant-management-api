from uuid import UUID

from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.constants import TokenType
from app.core.exceptions import (
    AuthenticationException,
    InactiveUserException,
)
from app.core.security import verify_token_type
from app.database.session import get_db
from app.models.user import User

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl=f"{settings.API_V1_PREFIX}/auth/login"
)


async def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    payload = verify_token_type(
        token,
        TokenType.ACCESS,
    )

    if payload is None:
        raise AuthenticationException(
            "Invalid or expired access token"
        )

    try:
        user_id = UUID(payload["sub"])
    except (ValueError, TypeError, KeyError) as err:
        raise AuthenticationException(
            "Invalid token subject"
        ) from err

    result = await db.execute(
        select(User).where(User.id == user_id)
    )

    user = result.scalar_one_or_none()

    if user is None:
        raise AuthenticationException(
            "User not found"
        )

    if not user.is_active:
        raise InactiveUserException()

    return user


async def get_optional_current_user(
    token: str | None = Depends(
        OAuth2PasswordBearer(
            tokenUrl=f"{settings.API_V1_PREFIX}/auth/login",
            auto_error=False,
        )
    ),
    db: AsyncSession = Depends(get_db),
) -> User | None:
    if not token:
        return None

    payload = verify_token_type(
        token,
        TokenType.ACCESS,
    )

    if payload is None:
        return None

    try:
        user_id = UUID(payload["sub"])
    except (ValueError, TypeError, KeyError):
        return None

    result = await db.execute(
        select(User).where(User.id == user_id)
    )

    user = result.scalar_one_or_none()

    if user is None or not user.is_active:
        return None

    return user
