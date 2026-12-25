"""Выдача токена заранее заданному пользователю."""

from fastapi import APIRouter, HTTPException

from app.schemas.auth import LoginRequest, TokenResponse
from app.security import create_access_token, verify_credentials

router = APIRouter(prefix="/auth", tags=["Авторизация"])


@router.post("/token", response_model=TokenResponse)
def login(data: LoginRequest) -> dict:
    if not verify_credentials(data.username, data.password):
        raise HTTPException(status_code=401, detail="Неверные учетные данные")
    token, expires = create_access_token(data.username)
    return {"access_token": token, "token_type": "bearer", "expires_in": expires}
