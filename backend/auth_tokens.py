"""JWT access-token creation and validation configuration."""

import os
from datetime import datetime, timedelta, timezone
from typing import Dict

import jwt


JWT_ALGORITHM = "HS256"


def jwt_settings():
    secret = os.getenv("JWT_SECRET_KEY", "")
    if len(secret) < 32:
        raise RuntimeError("JWT_SECRET_KEY must be configured with at least 32 characters.")

    try:
        expiry_minutes = int(os.getenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "60"))
    except ValueError as error:
        raise RuntimeError("JWT_ACCESS_TOKEN_EXPIRE_MINUTES must be a positive integer.") from error
    if not 1 <= expiry_minutes <= 1440:
        raise RuntimeError("JWT_ACCESS_TOKEN_EXPIRE_MINUTES must be between 1 and 1440.")
    return secret, expiry_minutes


def create_access_token(user_id: int) -> Dict[str, object]:
    secret, expiry_minutes = jwt_settings()
    issued_at = datetime.now(timezone.utc)
    expires_at = issued_at + timedelta(minutes=expiry_minutes)
    token = jwt.encode(
        {
            "sub": str(user_id),
            "iat": issued_at,
            "exp": expires_at,
        },
        secret,
        algorithm=JWT_ALGORITHM,
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": expiry_minutes * 60,
    }


def decode_access_token(token: str) -> Dict[str, object]:
    secret, _ = jwt_settings()
    return jwt.decode(
        token,
        secret,
        algorithms=[JWT_ALGORITHM],
        options={"require": ["sub", "iat", "exp"]},
    )
