import hashlib
import hmac
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.constants import TokenType
from app.core.exceptions import (
    AuthenticationException,
    InactiveUserException,
    InvalidCredentialsException,
    ResourceConflictException,
)
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
    verify_token_type,
)
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.repositories.refresh_token import RefreshTokenRepository
from app.repositories.user import UserRepository
from app.schemas.user import (
    LoginRequest,
    TokenResponse,
    UserCreate,
)


class AuthService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.user_repository = UserRepository(db)
        self.refresh_token_repository = RefreshTokenRepository(db)

    async def register_user(
        self,
        user_data: UserCreate,
    ) -> User:
        existing_user = await self.user_repository.get_by_email(
            str(user_data.email)
        )

        if existing_user is not None:
            raise ResourceConflictException(
                "Email is already registered"
            )

        hashed_password = hash_password(user_data.password)

        user_payload = {
            "full_name": user_data.full_name,
            "email": str(user_data.email),
            "hashed_password": hashed_password,
        }

        try:
            user = await self.user_repository.create(user_payload)
            await self.db.commit()
            return user

        except IntegrityError as exc:
            await self.db.rollback()
            raise ResourceConflictException(
                "User could not be created because a conflicting record exists"
            ) from exc

        except Exception:
            await self.db.rollback()
            raise

    async def login_user(
        self,
        login_data: LoginRequest,
    ) -> TokenResponse:
        user = await self.user_repository.get_by_email(
            str(login_data.email)
        )

        if user is None or not verify_password(
            login_data.password,
            user.hashed_password,
        ):
            raise InvalidCredentialsException()

        if not user.is_active:
            raise InactiveUserException()

        access_token = create_access_token(
            subject=str(user.id)
        )

        refresh_token = create_refresh_token(
            subject=str(user.id)
        )

        payload = decode_token(refresh_token)

        if payload is None:
            raise RuntimeError(
                "Generated refresh token could not be decoded"
            )

        jti = payload["jti"]
        expires_at = datetime.fromtimestamp(
            payload["exp"],
            tz=UTC,
        )

        token_hash = hashlib.sha256(
            refresh_token.encode("utf-8")
        ).hexdigest()

        refresh_token_data = {
            "user_id": user.id,
            "jti": jti,
            "token_hash": token_hash,
            "expires_at": expires_at,
        }

        try:
            await self.refresh_token_repository.create(
                refresh_token_data
            )

            await self.db.commit()

        except IntegrityError as exc:
            await self.db.rollback()
            raise ResourceConflictException(
                "Could not create refresh token"
            ) from exc

        except Exception:
            await self.db.rollback()
            raise

        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
            expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        )

    async def _validate_refresh_token(
        self,
        raw_token: str,
    ) -> tuple[User, RefreshToken]:
        payload = verify_token_type(
            raw_token,
            TokenType.REFRESH,
        )

        if payload is None:
            raise AuthenticationException(
                "Invalid or expired refresh token"
            )

        try:
            user_id = UUID(payload["sub"])
        except (ValueError, TypeError, KeyError):
            raise AuthenticationException(
                "Invalid or expired refresh token"
            ) from None

        jti = payload.get("jti")

        if not isinstance(jti, str):
            raise AuthenticationException(
                "Invalid or expired refresh token"
            )

        stored_token = (
            await self.refresh_token_repository.get_active_token_for_update(
                jti
            )
        )

        if stored_token is None:
            raise AuthenticationException(
                "Invalid or expired refresh token"
            )

        token_hash = hashlib.sha256(
            raw_token.encode("utf-8")
        ).hexdigest()

        if not hmac.compare_digest(
            stored_token.token_hash,
            token_hash,
        ):
            raise AuthenticationException(
                "Invalid or expired refresh token"
            )

        if stored_token.user_id != user_id:
            raise AuthenticationException(
                "Invalid or expired refresh token"
            )

        user = await self.user_repository.get_by_id(user_id)

        if user is None:
            raise AuthenticationException(
                "Invalid or expired refresh token"
            )

        if not user.is_active:
            raise InactiveUserException()

        return user, stored_token

    async def refresh_tokens(
        self,
        raw_token: str,
    ) -> TokenResponse:
        user, old_token = await self._validate_refresh_token(
            raw_token
        )

        access_token = create_access_token(
            subject=str(user.id)
        )

        new_refresh_token = create_refresh_token(
            subject=str(user.id)
        )

        payload = decode_token(new_refresh_token)

        if payload is None:
            raise RuntimeError(
                "Generated refresh token could not be decoded"
            )

        token_hash = hashlib.sha256(
            new_refresh_token.encode("utf-8")
        ).hexdigest()

        new_token_data = {
            "user_id": user.id,
            "jti": payload["jti"],
            "token_hash": token_hash,
            "expires_at": datetime.fromtimestamp(
                payload["exp"],
                tz=UTC,
            ),
        }

        try:
            await self.refresh_token_repository.revoke_token(
                old_token
            )

            await self.refresh_token_repository.create(
                new_token_data
            )

            await self.db.commit()

        except IntegrityError as exc:
            await self.db.rollback()
            raise ResourceConflictException(
                "Could not rotate refresh token"
            ) from exc

        except Exception:
            await self.db.rollback()
            raise

        return TokenResponse(
            access_token=access_token,
            refresh_token=new_refresh_token,
            token_type="bearer",
            expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        )

    async def logout(
        self,
        raw_token: str,
    ) -> dict[str, str]:
        _, stored_token = await self._validate_refresh_token(
            raw_token
        )

        try:
            await self.refresh_token_repository.revoke_token(
                stored_token
            )

            await self.db.commit()

        except Exception:
            await self.db.rollback()
            raise

        return {
            "success": "true",
            "message": "Successfully logged out",
        }
