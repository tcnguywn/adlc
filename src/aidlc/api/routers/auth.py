"""Auth REST router (`/api/v1/auth/register`, `/login`, `/api/v1/users/me`)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aidlc.api.deps import get_current_user, get_db_session, get_settings
from aidlc.core.config import PlatformSettings
from aidlc.core.exceptions import ConflictError, UnauthorizedError
from aidlc.core.security import create_access_token, hash_password, verify_password
from aidlc.db import UserModel

router = APIRouter(prefix="/api/v1", tags=["auth"])


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=6, max_length=128)
    full_name: str = Field(min_length=1, max_length=200)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str
    password: str


class UserResponse(BaseModel):
    id: str
    email: str
    full_name: str
    is_active: bool


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


@router.post("/auth/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    session: AsyncSession = Depends(get_db_session),
) -> UserResponse:
    existing = (
        await session.execute(select(UserModel).where(UserModel.email == payload.email.lower()))
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError("EMAIL_EXISTS", f"Email '{payload.email}' is already registered.")

    user = UserModel(
        email=payload.email.lower(),
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name,
    )
    session.add(user)
    await session.commit()
    return UserResponse(id=user.id, email=user.email, full_name=user.full_name, is_active=user.is_active)


@router.post("/auth/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    session: AsyncSession = Depends(get_db_session),
    settings: PlatformSettings = Depends(get_settings),
) -> TokenResponse:
    user = (
        await session.execute(select(UserModel).where(UserModel.email == payload.email.lower()))
    ).scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.hashed_password):
        raise UnauthorizedError("Invalid email or password.")
    token = create_access_token(user.id, settings, email=user.email)
    return TokenResponse(access_token=token)


@router.get("/users/me", response_model=UserResponse)
async def get_me(user: UserModel = Depends(get_current_user)) -> UserResponse:
    return UserResponse(id=user.id, email=user.email, full_name=user.full_name, is_active=user.is_active)
