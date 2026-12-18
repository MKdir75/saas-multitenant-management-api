from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import (
    InvalidHashError,
    VerificationError,
    VerifyMismatchError,
)
from jose import JWTError, jwt

from app.core.config import settings
from app.core.constants import TokenType

# ==========================================
# PASSWORD HASHING
# ==========================================

password_hasher = PasswordHasher(
    time_cost=settings.ARGON2_TIME_COST,
    memory_cost=settings.ARGON2_MEMORY_COST,
    parallelism=settings.ARGON2_PARALLELISM,
)


def hash_password(password: str) -> str:
    """
    Hash a plain-text password using Argon2.
    """
    return password_hasher.hash(password)


def verify_password(
    plain_password: str,
    hashed_password: str,
) -> bool:
    """
    Verify a plain-text password against its hash.
    """
    try:
        return password_hasher.verify(
            hashed_password,
            plain_password,
        )

    except (
        VerifyMismatchError,
        VerificationError,
        InvalidHashError,
    ):
        return False


def needs_rehash(hashed_password: str) -> bool:
    """
    Check whether the stored password hash
    needs to be updated.
    """
    return password_hasher.check_needs_rehash(
        hashed_password
    )


# ==========================================
# JWT TOKEN GENERATION
# ==========================================

def create_token(
    subject: str,
    token_type: TokenType,
    expires_delta: timedelta,
    additional_claims: dict[str, Any] | None = None,
) -> str:
    """
    Create a signed JWT token.

    Reserved JWT claims cannot be overridden
    through additional_claims.
    """

    now = datetime.now(UTC)

    payload = {
        **(additional_claims or {}),
        "sub": subject,
        "type": token_type.value,
        "iat": now,
        "exp": now + expires_delta,
        "jti": str(uuid4()),
    }

    return jwt.encode(
        payload,
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )


# ==========================================
# ACCESS TOKEN
# ==========================================

def create_access_token(
    subject: str,
    additional_claims: dict[str, Any] | None = None,
) -> str:
    """
    Create a short-lived access token.
    """

    return create_token(
        subject=subject,
        token_type=TokenType.ACCESS,
        expires_delta=timedelta(
            minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES
        ),
        additional_claims=additional_claims,
    )


# ==========================================
# REFRESH TOKEN
# ==========================================

def create_refresh_token(
    subject: str,
) -> str:
    """
    Create a long-lived refresh token.
    """

    return create_token(
        subject=subject,
        token_type=TokenType.REFRESH,
        expires_delta=timedelta(
            days=settings.REFRESH_TOKEN_EXPIRE_DAYS
        ),
    )


# ==========================================
# JWT TOKEN DECODING
# ==========================================

def decode_token(
    token: str,
) -> dict[str, Any] | None:
    """
    Decode and validate a JWT token.

    Returns:
        Decoded payload if valid.
        None if invalid or expired.
    """

    try:
        return jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
        )

    except JWTError:
        return None


# ==========================================
# TOKEN TYPE VERIFICATION
# ==========================================

def verify_token_type(
    token: str,
    expected_type: TokenType,
) -> dict[str, Any] | None:
    """
    Validate JWT token and verify its type.

    Example:
        Access token cannot be used
        as a refresh token.
    """

    payload = decode_token(token)

    if payload is None:
        return None

    if payload.get("type") != expected_type.value:
        return None

    if not payload.get("sub"):
        return None

    if not payload.get("jti"):
        return None

    return payload
