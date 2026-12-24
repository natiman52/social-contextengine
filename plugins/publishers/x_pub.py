from apps.core.interfaces import PublishResult, PublisherPlugin, TransientPublishError
from apps.core.registry import register_plugin
from apps.core.secrets import resolve_secrets
from plugins.publishers.media import download_media, media_kind, media_url, parse_x_status_id
from plugins.publishers.x_oauth import expires_soon, refresh_access_token

TWEETS_URL = "https://api.x.com/2/tweets"
MEDIA_UPLOAD_URL = "https://api.x.com/2/media/upload"


@register_plugin("publisher", "x")
class XPublisher(PublisherPlugin):
    def prepare(self, account) -> dict:
        stored = dict(account.credentials or {})
        resolved = resolve_secrets(stored)
        if not expires_soon(resolved.get("expires_at")):
            return resolved
        if not resolved.get("refresh_token"):
            raise ValueError("X access token expired. Reconnect the X account.")
        refreshed = refresh_access_token(
            refresh_token=resolved.get("refresh_token") or "",
            client_id=resolved.get("client_id") or "",
            client_secret=resolved.get("client_secret") or "",
        )
        stored["access_token"] = refreshed["access_token"]
        if refreshed.get("refresh_token"):
            stored["refresh_token"] = refreshed["refresh_token"]
        stored["expires_at"] = refreshed["expires_at"]
        account.credentials = stored
        account.save(update_fields=["credentials", "updated_at"])
        return resolve_secrets(stored)

    def validate(self, config: dict, body: str, char_limit: int) -> None:
        super().validate(config, body, char_limit)
        required = ("access_token",)
        missing = [key for key in required if not config.get(key)]
        if missing:
            raise ValueError(
                "X credentials missing: "
                + ", ".join(missing)
                + ". Connect the account with OAuth 2.0 PKCE first."
            )

    def publish(self, config: dict, body: str, media: dict | None = None) -> PublishResult:
        import httpx

        token = config["access_token"]
        payload = {"text": body}
        kind = media_kind(media)
        url = media_url(media)
        try:
            if kind == "forward_or_repost" and url:
                return self._repost(token, url)
            if kind == "image" and url:
                media_id = self._upload_media(token, url, video=False)
                payload["media"] = {"media_ids": [media_id]}
            elif kind == "video" and url:
                media_id = self._upload_media(token, url, video=True)
                payload["media"] = {"media_ids": [media_id]}
            elif kind == "link" and url and url not in body:
                candidate = f"{body.rstrip()}\n{url}"
                if len(candidate) <= 280:
                    payload["text"] = candidate
            response = httpx.post(
                TWEETS_URL,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=30,
            )
        except httpx.HTTPError:
            raise TransientPublishError("X request failed") from None
        if response.status_code in {429, 500, 502, 503, 504}:
            raise TransientPublishError("X publish failed temporarily")
        if response.status_code >= 400:
            return PublishResult(success=False, error=_safe_error(response))
        data = (response.json() or {}).get("data") or {}
        return PublishResult(success=True, external_post_id=str(data.get("id", "")))

    def _repost(self, token: str, ref: str) -> PublishResult:
        import httpx

        tweet_id = parse_x_status_id(ref)
        if not tweet_id:
            return PublishResult(success=False, error="X repost ref is not a status id.")
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        try:
            me = httpx.get("https://api.x.com/2/users/me", headers=headers, timeout=30)
            if me.status_code >= 400:
                return PublishResult(success=False, error=_safe_error(me) or "X could not read the connected user")
            user_id = str(((me.json() or {}).get("data") or {}).get("id") or "")
            if not user_id:
                return PublishResult(success=False, error="X connected user id is missing")
            response = httpx.post(
                f"https://api.x.com/2/users/{user_id}/retweets",
                headers=headers,
                json={"tweet_id": tweet_id},
                timeout=30,
            )
        except httpx.HTTPError:
            raise TransientPublishError("X request failed") from None
        if response.status_code in {429, 500, 502, 503, 504}:
            raise TransientPublishError("X publish failed temporarily")
        if response.status_code >= 400:
            return PublishResult(success=False, error=_safe_error(response))
        return PublishResult(success=True, external_post_id=tweet_id)

    def _upload_media(self, token: str, url: str, *, video: bool) -> str:
        import httpx

        content, content_type, filename = download_media(url)
        if video or content_type.startswith("video/"):
            return self._upload_video(token, content, content_type)
        category = "tweet_gif" if "gif" in content_type else "tweet_image"
        try:
            response = httpx.post(
                MEDIA_UPLOAD_URL,
                headers={"Authorization": f"Bearer {token}"},
                files={"media": (filename, content, content_type)},
                data={"media_category": category},
                timeout=60,
            )
        except httpx.HTTPError:
            raise TransientPublishError("X media upload failed") from None
        if response.status_code in {429, 500, 502, 503, 504}:
            raise TransientPublishError("X media upload is unavailable")
        if response.status_code >= 400:
            raise ValueError(_safe_error(response) or "X rejected the image")
        return _media_id(response.json() or {})

    def _upload_video(self, token: str, content: bytes, content_type: str) -> str:
        import httpx
        import time

        headers = {"Authorization": f"Bearer {token}"}
        try:
            init = httpx.post(
                "https://api.x.com/2/media/upload/initialize",
                headers={**headers, "Content-Type": "application/json"},
                json={
                    "media_type": content_type or "video/mp4",
                    "total_bytes": len(content),
                    "media_category": "tweet_video",
                },
                timeout=30,
            )
        except httpx.HTTPError:
            raise TransientPublishError("X media upload failed") from None
        if init.status_code >= 400:
            raise ValueError(_safe_error(init) or "X rejected the video")
        media_id = _media_id(init.json() or {})
        chunk_size = 4 * 1024 * 1024
        for index, start in enumerate(range(0, len(content), chunk_size)):
            chunk = content[start : start + chunk_size]
            append = httpx.post(
                f"https://api.x.com/2/media/upload/{media_id}/append",
                headers=headers,
                data={"segment_index": str(index)},
                files={"media": ("chunk", chunk, "application/octet-stream")},
                timeout=60,
            )
            if append.status_code >= 400:
                raise ValueError(_safe_error(append) or "X rejected a video chunk")
        finalize = httpx.post(
            f"https://api.x.com/2/media/upload/{media_id}/finalize",
            headers=headers,
            timeout=30,
        )
        if finalize.status_code >= 400:
            raise ValueError(_safe_error(finalize) or "X could not finalize the video")
        for _ in range(10):
            status = httpx.get(
                "https://api.x.com/2/media/upload",
                headers=headers,
                params={"command": "STATUS", "media_id": media_id},
                timeout=30,
            )
            info = ((status.json() or {}).get("data") or status.json() or {}).get("processing_info") or {}
            state = info.get("state")
            if not state or state == "succeeded":
                return media_id
            if state == "failed":
                raise ValueError("X video processing failed")
            time.sleep(int(info.get("check_after_secs") or 1))
        return media_id


def _media_id(payload: dict) -> str:
    media_id = (
        payload.get("id")
        or (payload.get("data") or {}).get("id")
        or payload.get("media_id_string")
        or ""
    )
    if not media_id:
        raise ValueError("X media upload returned no id")
    return str(media_id)


def _safe_error(response) -> str:
    try:
        payload = response.json()
    except Exception:
        return "X rejected the post"
    if isinstance(payload, dict):
        detail = payload.get("detail") or payload.get("title") or payload.get("error_description")
        if detail:
            return str(detail)[:500]
        errors = payload.get("errors")
        if isinstance(errors, list) and errors:
            message = errors[0].get("message") or errors[0].get("detail")
            if message:
                return str(message)[:500]
    return "X rejected the post"
