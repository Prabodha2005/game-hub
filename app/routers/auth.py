"""Optional player account registration and login endpoints."""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import time

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.models.user import User

router = APIRouter(prefix="/api/auth", tags=["Auth"])

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_-]{3,20}$")
PBKDF2_ITERATIONS = 200_000
TOKEN_TTL_SECONDS = 60 * 60 * 24 * 30  # 30 days


class AuthRequest(BaseModel):
    """Credentials payload for account registration or login."""

    username: str = Field(..., min_length=3, max_length=20)
    password: str = Field(..., min_length=4, max_length=128)


class AuthResponse(BaseModel):
    """Authenticated user session payload."""

    username: str
    token: str


class MeResponse(BaseModel):
    """Current authenticated user info."""

    username: str


def _hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        PBKDF2_ITERATIONS,
    ).hex()
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${digest}"


def _verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, iter_str, salt, expected_hex = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
    except ValueError:
        return False

    computed_hex = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        iterations,
    ).hex()
    return hmac.compare_digest(computed_hex, expected_hex)


def _create_token(username: str) -> str:
    exp = int(time.time()) + TOKEN_TTL_SECONDS
    payload = f"{username}:{exp}".encode("utf-8")
    payload_b64 = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
    sig = hmac.new(
        settings.AUTH_SECRET.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    return f"{payload_b64}.{sig}"


def _verify_token(token: str) -> str | None:
    try:
        payload_b64, sig = token.split(".", 1)
    except ValueError:
        return None

    expected_sig = hmac.new(
        settings.AUTH_SECRET.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        return None

    padded = payload_b64 + "=" * (-len(payload_b64) % 4)
    try:
        decoded = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
        username, exp_str = decoded.rsplit(":", 1)
        if int(exp_str) < int(time.time()):
            return None
        return username
    except Exception:
        return None


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register_user(
    payload: AuthRequest,
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    """Create a new optional player account."""
    clean_username = payload.username.strip()
    if not USERNAME_PATTERN.match(clean_username):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username must be 3-20 characters (letters, numbers, _ or -).",
        )

    existing = (
        await db.execute(
            select(User).where(func.lower(User.username) == clean_username.lower())
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username is already taken.",
        )

    user = User(
        username=clean_username,
        password_hash=_hash_password(payload.password),
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return AuthResponse(username=user.username, token=_create_token(user.username))


@router.post("/login", response_model=AuthResponse)
async def login_user(
    payload: AuthRequest,
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    """Sign in to an existing player account."""
    clean_username = payload.username.strip()
    user = (
        await db.execute(
            select(User).where(func.lower(User.username) == clean_username.lower())
        )
    ).scalar_one_or_none()
    if user is None or not _verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )
    return AuthResponse(username=user.username, token=_create_token(user.username))


@router.get("/me", response_model=MeResponse)
async def get_current_user(
    authorization: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> MeResponse:
    """Verify an optional Bearer session token and return the username."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing session token.",
        )
    token = authorization.split(" ", 1)[1].strip()
    username = _verify_token(token)
    if not username:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session token.",
        )

    user = (
        await db.execute(select(User).where(User.username == username))
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User no longer exists.",
        )
    return MeResponse(username=user.username)
