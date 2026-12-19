import logging
from typing import Any
from urllib.parse import urlencode

import httpx
from app.core.config import get_settings
from app.services.encryption_service import encrypt_token

logger = logging.getLogger(__name__)

settings = get_settings()


def get_authorization_url(state: str) -> str:
    params = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": settings.GOOGLE_REDIRECT_URI,
        "scope": " ".join(settings.GOOGLE_OAUTH_SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
        "response_type": "code",
    }
    return f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}"


async def exchange_code_for_tokens(code: str) -> dict[str, Any]:
    token_data = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "client_secret": settings.GOOGLE_CLIENT_SECRET,
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": settings.GOOGLE_REDIRECT_URI,
    }
    async with httpx.AsyncClient() as client:
        response = await client.post(
            "https://oauth2.googleapis.com/token",
            data=token_data,
        )
        if response.status_code >= 400:
            logger.error(
                "Google token exchange failed: status=%s body=%s",
                response.status_code,
                response.text[:1000],
            )
        response.raise_for_status()
        return response.json()


async def refresh_access_token(refresh_token: str) -> dict[str, Any]:
    token_data = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "client_secret": settings.GOOGLE_CLIENT_SECRET,
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    }
    async with httpx.AsyncClient() as client:
        response = await client.post(
            "https://oauth2.googleapis.com/token",
            data=token_data,
        )
        if response.status_code >= 400:
            logger.error(
                "Google token refresh failed: status=%s body=%s",
                response.status_code,
                response.text[:1000],
            )
        response.raise_for_status()
        return response.json()


async def get_user_info(access_token: str) -> dict[str, Any]:
    async with httpx.AsyncClient() as client:
        response = await client.get(
            "https://www.googleapis.com/oauth2/v2/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if response.status_code >= 400:
            logger.error(
                "Google userinfo request failed: status=%s body=%s",
                response.status_code,
                response.text[:1000],
            )
        response.raise_for_status()
        return response.json()


def get_encrypted_tokens(token_response: dict[str, Any]) -> dict[str, str | None]:
    access_token = token_response.get("access_token")
    refresh_token = token_response.get("refresh_token")
    return {
        "access_token_encrypted": encrypt_token(access_token) if access_token else None,
        "refresh_token_encrypted": (
            encrypt_token(refresh_token) if refresh_token else None
        ),
        "expires_in": token_response.get("expires_in"),
    }