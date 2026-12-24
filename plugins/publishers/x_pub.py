from apps.core.interfaces import PublishResult, PublisherPlugin, TransientPublishError
from apps.core.registry import register_plugin
from apps.core.secrets import resolve_secrets
from plugins.publishers.media import download_media, media_kind, media_url, parse_x_status_id
from plugins.publishers.x_oauth import expires_soon, refresh_access_token

TWEETS_URL = "https://api.x.com/2/tweets"
MEDIA_UPLOAD_URL = "https://api.x.com/2/media/upload"
IMAGE_MAX_BYTES = 5 * 1024 * 1024
GIF_SIMPLE_MAX_BYTES = 5 * 1024 * 1024
GIF_MAX_BYTES = 15 * 1024 * 1024
VIDEO_MAX_BYTES = 512 * 1024 * 1024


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
        content, content_type, filename = download_media(url)
        content_type, filename = normalize_media(content, content_type, filename)
        if video or content_type.startswith("video/"):
            if len(content) > VIDEO_MAX_BYTES:
                raise ValueError("X video is larger than 512 MB")
            return self._upload_chunked(token, content, content_type or "video/mp4", "tweet_video")
        if "gif" in content_type:
            if len(content) > GIF_MAX_BYTES:
                raise ValueError("X GIF is larger than 15 MB")
            if len(content) > GIF_SIMPLE_MAX_BYTES:
                return self._upload_chunked(token, content, content_type, "tweet_gif")
            category = "tweet_gif"
        else:
            if not content_type.startswith("image/"):
                raise ValueError("X image upload needs a JPEG, PNG, GIF, or WEBP file")
            if len(content) > IMAGE_MAX_BYTES:
                raise ValueError("X images must be 5 MB or smaller")
            category = "tweet_image"
        try:
            return self._upload_simple(token, content, content_type, filename, category)
        except ValueError:
            return self._upload_chunked(token, content, content_type, category)

    def _upload_simple(
        self,
        token: str,
        content: bytes,
        content_type: str,
        filename: str,
        category: str,
    ) -> str:
        import httpx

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
            raise ValueError(_media_error(response) or "X rejected the image")
        return _media_id(response.json() or {})

    def _upload_chunked(self, token: str, content: bytes, content_type: str, category: str) -> str:
        import httpx
        import time

        headers = {"Authorization": f"Bearer {token}"}
        try:
            init = httpx.post(
                "https://api.x.com/2/media/upload/initialize",
                headers={**headers, "Content-Type": "application/json"},
                json={
                    "media_type": content_type or "application/octet-stream",
                    "total_bytes": len(content),
                    "media_category": category,
                },
                timeout=30,
            )
        except httpx.HTTPError:
            raise TransientPublishError("X media upload failed") from None
        if init.status_code in {429, 500, 502, 503, 504}:
            raise TransientPublishError("X media upload is unavailable")
        if init.status_code >= 400:
            raise ValueError(_media_error(init) or "X rejected the media")
        media_id = _media_id(init.json() or {})
        chunk_size = 4 * 1024 * 1024
        for index, start in enumerate(range(0, len(content), chunk_size)):
            chunk = content[start : start + chunk_size]
            try:
                append = httpx.post(
                    f"https://api.x.com/2/media/upload/{media_id}/append",
                    headers=headers,
                    data={"segment_index": str(index)},
                    files={"media": ("chunk", chunk, "application/octet-stream")},
                    timeout=60,
                )
            except httpx.HTTPError:
                raise TransientPublishError("X media upload failed") from None
            if append.status_code in {429, 500, 502, 503, 504}:
                raise TransientPublishError("X media upload is unavailable")
            if append.status_code >= 400:
                raise ValueError(_media_error(append) or "X rejected a media chunk")
        try:
            finalize = httpx.post(
                f"https://api.x.com/2/media/upload/{media_id}/finalize",
                headers=headers,
                timeout=30,
            )
        except httpx.HTTPError:
            raise TransientPublishError("X media upload failed") from None
        if finalize.status_code in {429, 500, 502, 503, 504}:
            raise TransientPublishError("X media upload is unavailable")
        if finalize.status_code >= 400:
            raise ValueError(_media_error(finalize) or "X could not finalize the media")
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
                raise ValueError("X media processing failed")
            time.sleep(int(info.get("check_after_secs") or 1))
        return media_id


def normalize_media(content: bytes, content_type: str, filename: str) -> tuple[str, str]:
    sniffed = _sniff_media_type(content)
    media_type = sniffed or (content_type or "").split(";")[0].strip().lower() or "application/octet-stream"
    name = (filename or "asset").split("?")[0].strip() or "asset"
    extension = {
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/gif": ".gif",
        "image/webp": ".webp",
        "video/mp4": ".mp4",
        "video/webm": ".webm",
        "video/quicktime": ".mov",
    }.get(media_type)
    if extension and not name.lower().endswith(extension) and "." not in name.rsplit("/", 1)[-1]:
        name = f"{name}{extension}"
    return media_type, name


def _sniff_media_type(content: bytes) -> str:
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"GIF87a") or content.startswith(b"GIF89a"):
        return "image/gif"
    if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return "image/webp"
    if len(content) > 12 and content[4:8] == b"ftyp":
        return "video/mp4"
    if content.startswith(b"\x1aE\xdf\xa3"):
        return "video/webm"
    return ""


def _media_id(payload: dict) -> str:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    media_id = (
        payload.get("id")
        or data.get("id")
        or payload.get("media_id_string")
        or data.get("media_id_string")
        or payload.get("media_id")
        or data.get("media_id")
        or ""
    )
    if not media_id:
        raise ValueError("X media upload returned no id")
    return str(media_id)


def _response_payload(response) -> dict:
    try:
        payload = response.json()
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def missing_media_scope(payload: dict) -> bool:
    missing = payload.get("missing_scopes")
    values = list(missing) if isinstance(missing, list) else []
    errors = payload.get("errors")
    if isinstance(errors, list):
        for item in errors:
            if isinstance(item, dict) and isinstance(item.get("missing_scopes"), list):
                values.extend(item.get("missing_scopes"))
    names = {str(item).strip() for item in values}
    return bool(names & {"media", "media.write"})


def _media_error(response) -> str:
    payload = _response_payload(response)
    message = _safe_error(response)
    if missing_media_scope(payload):
        return f"{message} Reconnect the X account so it can grant media access."
    return message


def _safe_error(response) -> str:
    payload = _response_payload(response)
    if not payload:
        status = getattr(response, "status_code", "")
        return f"X rejected the request ({status})" if status else "X rejected the post"
    parts: list[str] = []
    missing = payload.get("missing_scopes")
    if isinstance(missing, list) and missing:
        parts.append("missing scopes: " + ", ".join(str(item) for item in missing))
    for key in ("detail", "title", "error_description", "type"):
        value = str(payload.get(key) or "").strip()
        if value and value not in parts:
            parts.append(value)
    errors = payload.get("errors")
    if isinstance(errors, list) and errors:
        first = errors[0] if isinstance(errors[0], dict) else {}
        for key in ("message", "detail", "title", "type"):
            value = str(first.get(key) or "").strip()
            if value and value not in parts:
                parts.append(value)
        nested_missing = first.get("missing_scopes")
        if isinstance(nested_missing, list) and nested_missing:
            label = "missing scopes: " + ", ".join(str(item) for item in nested_missing)
            if label not in parts:
                parts.append(label)
    if parts:
        return " | ".join(parts)[:500]
    status = getattr(response, "status_code", "")
    return f"X rejected the request ({status})" if status else "X rejected the post"
