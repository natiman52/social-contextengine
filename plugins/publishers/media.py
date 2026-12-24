"""Download an existing asset URL so a publisher can attach it."""

from urllib.parse import urlparse

MAX_BYTES = 15 * 1024 * 1024


def media_kind(media: dict | None) -> str:
    if not media:
        return "none"
    return str(media.get("kind") or "none").strip().lower()


def media_url(media: dict | None) -> str:
    if not media:
        return ""
    return str(media.get("url") or media.get("ref") or media.get("value") or "").strip()


def parse_telegram_ref(value: str) -> tuple[str, int] | None:
    raw = (value or "").strip()
    if not raw:
        return None
    if "t.me/" in raw:
        raw = raw.split("t.me/", 1)[1]
        raw = raw.split("?", 1)[0].strip("/")
        if raw.startswith("s/"):
            raw = raw[2:]
    if "/" not in raw:
        return None
    channel, message_id = raw.rsplit("/", 1)
    channel = channel.lstrip("@")
    if not channel or not message_id.isdigit():
        return None
    return channel, int(message_id)


def parse_x_status_id(value: str) -> str:
    raw = (value or "").strip()
    if raw.isdigit():
        return raw
    marker = "/status/"
    if marker in raw:
        tail = raw.split(marker, 1)[1]
        digits = "".join(ch for ch in tail if ch.isdigit())
        return digits
    return ""


def append_link(body: str, media: dict | None) -> str:
    url = media_url(media)
    if not url or url in (body or ""):
        return body
    if media_kind(media) in {"link", "video"}:
        return f"{body.rstrip()}\n{url}"
    return body


def download_media(url: str) -> tuple[bytes, str, str]:
    import mimetypes

    import httpx

    if not url:
        raise ValueError("Media URL is empty")
    from apps.studio.uploads import local_media_path

    local_path = local_media_path(url)
    if local_path is not None:
        content = local_path.read_bytes()
        if len(content) > MAX_BYTES:
            raise ValueError("Media file is too large to attach")
        content_type = mimetypes.guess_type(local_path.name)[0] or "application/octet-stream"
        return content, content_type, local_path.name
    with httpx.stream("GET", url, follow_redirects=True, timeout=30) as response:
        if response.status_code >= 400:
            if response.status_code in {429, 500, 502, 503, 504}:
                response.raise_for_status()
            raise ValueError(f"Could not download media ({response.status_code})")
        content_type = (response.headers.get("content-type") or "application/octet-stream").split(";")[0]
        chunks = []
        size = 0
        for chunk in response.iter_bytes():
            size += len(chunk)
            if size > MAX_BYTES:
                raise ValueError("Media file is too large to attach")
            chunks.append(chunk)
    filename = urlparse(url).path.rsplit("/", 1)[-1] or "asset"
    return b"".join(chunks), content_type, filename
