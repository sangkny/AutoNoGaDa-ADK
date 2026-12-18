"""ADK auth routes — additive token expiry metadata for SVG-PCT (XPN-001).

Reuses shared-libraries JWT/OAuth helpers without peer edits. Existing fields
(access_token, token_type, …) unchanged; expires_in / expires_at are additive.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, Field

from auth.dependencies import verify_dev_password
from auth.jwt_handler import (
    create_access_token,
    is_refresh_revoked,
    revoke_refresh_token,
    verify_refresh_payload,
)
from auth.oauth2 import exchange_github_code, exchange_google_code
from services.auth_token_meta import with_token_expiry

router = APIRouter()


@router.post("/token")
async def login(form: OAuth2PasswordRequestForm = Depends()) -> dict:
    role = verify_dev_password(form.username, form.password)
    token = create_access_token(subject=form.username, role=role)
    return with_token_expiry(
        {"access_token": token, "token_type": "bearer"}
    )


class OAuthCodeBody(BaseModel):
    code: str = Field(..., min_length=1, max_length=4000)
    redirect_uri: str | None = Field(default=None, max_length=2000)


@router.post("/oauth/google")
async def oauth_google(body: OAuthCodeBody) -> dict:
    raw = await exchange_google_code(body.code, body.redirect_uri)
    return with_token_expiry(raw)


@router.post("/oauth/github")
async def oauth_github(body: OAuthCodeBody) -> dict:
    raw = await exchange_github_code(body.code, body.redirect_uri)
    return with_token_expiry(raw)


class RefreshBody(BaseModel):
    refresh_token: str = Field(..., min_length=20)


@router.post("/refresh")
async def auth_refresh(body: RefreshBody) -> dict:
    if is_refresh_revoked(body.refresh_token):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="revoked")
    try:
        p = verify_refresh_payload(body.refresh_token)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e),
        ) from e
    sub = str(p.get("sub", ""))
    role = str(p.get("role", ""))
    if not sub or not role:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid")
    access = create_access_token(subject=sub, role=role)
    return with_token_expiry(
        {"access_token": access, "token_type": "bearer"}
    )


class LogoutBody(BaseModel):
    refresh_token: str | None = None


@router.post("/logout")
async def auth_logout(body: LogoutBody) -> dict[str, str]:
    if body.refresh_token:
        revoke_refresh_token(body.refresh_token)
    return {"status": "ok"}
