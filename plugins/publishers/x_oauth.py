"""X (Twitter) OAuth 2.0 Authorization Code flow with PKCE."""

from __future__ import annotations

import base64
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

AUTHORIZE_URL = "https://twitter.com/i/oauth2/authorize"
TOKEN_URL = "https://api.x.com/2/oauth2/token"
DEFAULT_SCOPES = "tweet.read tweet.write users.read offline.access media"


def generate_pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return verifier, challenge


def generate_state() -> str:
    return secrets.token_urlsafe(32)


def build_authorize_url(
    *,
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str,
    scopes: str = DEFAULT_SCOPES,
) -> str:
    query = urlencode(
        {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "scope": scopes,
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
    )
    return f"{AUTHORIZE_URL}?{query}"


def _token_headers(client_id: str, client_secret: str) -> dict:
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    if client_secret:
        raw = f"{client_id}:{client_secret}".encode("utf-8")
        headers["Authorization"] = "Basic " + base64.b64encode(raw).decode("ascii")
    return headers


def exchange_code(
    *,
    code: str,
    code_verifier: str,
    client_id: str,
    client_secret: str,
    redirect_uri: str,
) -> dict:
    import httpx

    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "code_verifier": code_verifier,
        "client_id": client_id,
    }
    response = httpx.post(
        TOKEN_URL,
        data=data,
        headers=_token_headers(client_id, client_secret),
        timeout=30,
    )
    if response.status_code >= 400:
        raise ValueError("X token exchange was rejected")
    return _normalize_token_payload(response.json())


def refresh_access_token(*, refresh_token: str, client_id: str, client_secret: str) -> dict:
    import httpx

    data = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": client_id,
    }
    try:
        response = httpx.post(
            TOKEN_URL,
            data=data,
            headers=_token_headers(client_id, client_secret),
            timeout=30,
        )
    except httpx.HTTPError:
        from apps.core.interfaces import TransientPublishError

        raise TransientPublishError("X token refresh failed") from None
    if response.status_code in {429, 500, 502, 503, 504}:
        from apps.core.interfaces import TransientPublishError

        raise TransientPublishError("X token refresh is unavailable")
    if response.status_code >= 400:
        detail = ""
        try:
            payload = response.json()
            if isinstance(payload, dict):
                detail = str(payload.get("error_description") or payload.get("error") or "").strip()
        except Exception:
            detail = ""
        message = "X token refresh was rejected. Reconnect the X account."
        if detail:
            message = f"{message} {detail}"
        raise ValueError(message)
    payload = _normalize_token_payload(response.json())
    if not payload.get("refresh_token"):
        payload["refresh_token"] = refresh_token
    return payload


def _normalize_token_payload(payload: dict) -> dict:
    expires_in = int(payload.get("expires_in") or 7200)
    expires_at = (datetime.now(timezone.utc) + timedelta(seconds=expires_in)).isoformat()
    return {
        "access_token": payload.get("access_token") or "",
        "refresh_token": payload.get("refresh_token") or "",
        "expires_at": expires_at,
        "token_type": payload.get("token_type") or "bearer",
        "scope": payload.get("scope") or "",
    }


def parse_scopes(raw: str) -> set[str]:
    return {part.strip() for part in (raw or "").replace(",", " ").split() if part.strip()}


def has_media_permission(scope: str) -> bool:
    granted = parse_scopes(scope)
    return "media" in granted or "media.write" in granted


def parse_expiry(value):
    if not value:
        return None
    when = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when


def expires_soon(value, *, within_minutes: int = 5) -> bool:
    when = parse_expiry(value)
    if when is None:
        return False
    return when <= datetime.now(timezone.utc) + timedelta(minutes=within_minutes)
