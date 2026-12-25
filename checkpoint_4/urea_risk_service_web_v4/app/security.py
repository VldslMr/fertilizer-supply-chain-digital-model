"""Выдача и проверка JWT."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

import jwt

from app import config


def verify_credentials(username: str, password: str) -> bool:
    valid_name = secrets.compare_digest(username, config.ADMIN_USERNAME)
    valid_password = secrets.compare_digest(password, config.ADMIN_PASSWORD)
    return valid_name and valid_password


def create_access_token(user_id: str) -> tuple[str, int]:
    expires_seconds = config.JWT_EXPIRE_MINUTES * 60
    expires = datetime.now(timezone.utc) + timedelta(seconds=expires_seconds)
    payload = {"sub": user_id, "exp": expires}
    return jwt.encode(payload, config.JWT_SECRET, algorithm=config.JWT_ALGORITHM), expires_seconds


def decode_access_token(token: str) -> str:
    payload = jwt.decode(token, config.JWT_SECRET, algorithms=[config.JWT_ALGORITHM])
    user_id = payload.get("sub")
    if not isinstance(user_id, str) or not user_id:
        raise jwt.InvalidTokenError("В токене нет идентификатора пользователя")
    return user_id
