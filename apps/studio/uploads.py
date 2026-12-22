"""Store an uploaded draft image or video and return a URL publishers can fetch."""

from __future__ import annotations

import mimetypes
import uuid
from pathlib import Path
from urllib.parse import urlparse

from django.conf import settings
from django.core.files.storage import default_storage

MAX_UPLOAD_BYTES = 15 * 1024 * 1024
IMAGE_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
    "image/webp": ".webp",
}
VIDEO_TYPES = {
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/quicktime": ".mov",
}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
VIDEO_EXTS = {".mp4", ".webm", ".mov", ".m4v"}
VIDEO_HOSTS = ("youtube.com", "youtu.be", "vimeo.com", "dailymotion.com")


def kind_from_upload(uploaded) -> str:
    content_type = (getattr(uploaded, "content_type", "") or "").split(";")[0].strip().lower()
    name = getattr(uploaded, "name", "") or ""
    suffix = Path(name).suffix.lower()
    if content_type in IMAGE_TYPES or suffix in IMAGE_EXTS:
        return "image"
    if content_type in VIDEO_TYPES or suffix in VIDEO_EXTS:
        return "video"
    guessed, _encoding = mimetypes.guess_type(name)
    guessed = (guessed or "").lower()
    if guessed.startswith("image/"):
        return "image"
    if guessed.startswith("video/"):
        return "video"
    raise ValueError("Attach an image or video file.")


def kind_from_url(url: str, explicit: str = "") -> str:
    kind = (explicit or "").strip().lower()
    if kind in {"image", "video"}:
        return kind
    parsed = urlparse(url or "")
    host = (parsed.netloc or "").lower()
    path = (parsed.path or "").lower()
    suffix = Path(path).suffix.lower()
    last = Path(path).name.lower()
    image_names = {ext.lstrip(".") for ext in IMAGE_EXTS}
    video_names = {ext.lstrip(".") for ext in VIDEO_EXTS}
    if suffix in IMAGE_EXTS or last in image_names:
        return "image"
    if suffix in VIDEO_EXTS or last in video_names or any(name in host for name in VIDEO_HOSTS):
        return "video"
    raise ValueError("Use an image or video URL, or set the media type.")


def _extension_for(uploaded, kind: str) -> str:
    content_type = (getattr(uploaded, "content_type", "") or "").split(";")[0].strip().lower()
    mapping = IMAGE_TYPES if kind == "image" else VIDEO_TYPES
    if content_type in mapping:
        return mapping[content_type]
    suffix = Path(getattr(uploaded, "name", "") or "").suffix.lower()
    if kind == "image" and suffix in IMAGE_EXTS:
        return ".jpg" if suffix == ".jpeg" else suffix
    if kind == "video" and suffix in VIDEO_EXTS:
        return suffix
    return ".jpg" if kind == "image" else ".mp4"


def save_uploaded_asset(uploaded, request=None) -> tuple[str, str]:
    size = int(getattr(uploaded, "size", 0) or 0)
    if size <= 0:
        raise ValueError("The uploaded file is empty.")
    if size > MAX_UPLOAD_BYTES:
        raise ValueError("Media file is too large to attach.")
    kind = kind_from_upload(uploaded)
    filename = f"drafts/{uuid.uuid4().hex}{_extension_for(uploaded, kind)}"
    saved = default_storage.save(filename, uploaded)
    relative = default_storage.url(saved)
    if not relative.startswith("/"):
        relative = "/" + relative
    base = (getattr(settings, "PUBLIC_BASE_URL", "") or "").rstrip("/")
    if base:
        return kind, f"{base}{relative}"
    return kind, relative


def local_media_path(url: str) -> Path | None:
    raw = (url or "").strip()
    if not raw:
        return None
    media_url = settings.MEDIA_URL or "/media/"
    if not media_url.startswith("/"):
        media_url = "/" + media_url
    path = urlparse(raw).path if "://" in raw else raw
    if not path.startswith(media_url):
        return None
    relative = path[len(media_url) :].lstrip("/")
    if not relative or ".." in Path(relative).parts:
        return None
    candidate = Path(settings.MEDIA_ROOT) / relative
    try:
        resolved = candidate.resolve()
        root = Path(settings.MEDIA_ROOT).resolve()
    except OSError:
        return None
    if root not in resolved.parents and resolved != root:
        return None
    if resolved.is_file():
        return resolved
    return None
