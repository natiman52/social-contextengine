from datetime import datetime, timedelta, timezone

from apps.core.interfaces import PublishResult, PublisherPlugin, TransientPublishError
from apps.core.registry import register_plugin
from apps.core.secrets import resolve_secrets
from plugins.publishers.media import append_link

TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
POSTS_URL = "https://api.linkedin.com/rest/posts"


def _parse_expiry(value):
    if not value:
        return None
    when = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when


def expires_soon(value, *, within_minutes: int = 5) -> bool:
    when = _parse_expiry(value)
    if when is None:
        return False
    return when <= datetime.now(timezone.utc) + timedelta(minutes=within_minutes)


@register_plugin("publisher", "linkedin")
class LinkedInPublisher(PublisherPlugin):
    def prepare(self, account) -> dict:
        stored = dict(account.credentials or {})
        resolved = resolve_secrets(stored)
        if not expires_soon(resolved.get("expires_at")):
            return resolved
        refreshed = self._refresh(resolved)
        stored["access_token"] = refreshed["access_token"]
        if refreshed.get("refresh_token"):
            stored["refresh_token"] = refreshed["refresh_token"]
        stored["expires_at"] = refreshed["expires_at"]
        account.credentials = stored
        account.save(update_fields=["credentials", "updated_at"])
        return resolve_secrets(stored)

    def validate(self, config: dict, body: str, char_limit: int) -> None:
        super().validate(config, body, char_limit)
        required = ("access_token", "author_urn")
        missing = [key for key in required if not config.get(key)]
        if missing:
            raise ValueError("LinkedIn credentials missing: " + ", ".join(missing))

    def publish(self, config: dict, body: str, media: dict | None = None) -> PublishResult:
        import httpx

        version = config.get("version") or "202511"
        commentary = append_link(body, media)
        if media and media.get("kind") == "image" and media.get("url") and media["url"] not in commentary:
            commentary = f"{commentary.rstrip()}\n{media['url']}"
        try:
            response = httpx.post(
                POSTS_URL,
                headers={
                    "Authorization": f"Bearer {config['access_token']}",
                    "Content-Type": "application/json",
                    "X-Restli-Protocol-Version": "2.0.0",
                    "LinkedIn-Version": str(version),
                },
                json={
                    "author": config["author_urn"],
                    "commentary": commentary,
                    "visibility": "PUBLIC",
                    "distribution": {
                        "feedDistribution": "MAIN_FEED",
                        "targetEntities": [],
                        "thirdPartyDistributionChannels": [],
                    },
                    "lifecycleState": "PUBLISHED",
                    "isReshareDisabledByAuthor": False,
                },
                timeout=30,
            )
        except httpx.HTTPError:
            raise TransientPublishError("LinkedIn request failed") from None
        if response.status_code in {429, 500, 502, 503, 504}:
            raise TransientPublishError("LinkedIn is unavailable")
        if response.status_code >= 400:
            return PublishResult(success=False, error=_safe_error(response))
        post_id = response.headers.get("x-restli-id", "")
        return PublishResult(success=True, external_post_id=post_id)

    def _refresh(self, resolved: dict) -> dict:
        import httpx

        required = ("refresh_token", "client_id", "client_secret")
        missing = [key for key in required if not resolved.get(key)]
        if missing:
            raise ValueError("LinkedIn refresh credentials missing: " + ", ".join(missing))
        try:
            response = httpx.post(
                TOKEN_URL,
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": resolved["refresh_token"],
                    "client_id": resolved["client_id"],
                    "client_secret": resolved["client_secret"],
                },
                timeout=30,
            )
        except httpx.HTTPError:
            raise TransientPublishError("LinkedIn token refresh failed") from None
        if response.status_code in {429, 500, 502, 503, 504}:
            raise TransientPublishError("LinkedIn token refresh is unavailable")
        if response.status_code >= 400:
            raise ValueError("LinkedIn token refresh was rejected")
        payload = response.json()
        expires_in = int(payload.get("expires_in") or 3600)
        expires_at = (datetime.now(timezone.utc) + timedelta(seconds=expires_in)).isoformat()
        return {
            "access_token": payload["access_token"],
            "refresh_token": payload.get("refresh_token") or "",
            "expires_at": expires_at,
        }


def _safe_error(response) -> str:
    try:
        payload = response.json()
    except Exception:
        return "LinkedIn rejected the post"
    if isinstance(payload, dict):
        message = payload.get("message") or payload.get("error_description")
        if message:
            return str(message)[:500]
    return "LinkedIn rejected the post"
