"""Normalize source metadata stored on RawContentItem."""

from __future__ import annotations

import re

from apps.core.urls import canonicalize_url

URL_RE = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)
SOCIAL_SOURCE_TYPES = {"telegram", "x"}


def extract_outbound_urls(*texts: str) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for text in texts:
        for match in URL_RE.findall(text or ""):
            canonical = canonicalize_url(match.rstrip(").,;"))
            if canonical and canonical not in seen:
                seen.add(canonical)
                found.append(canonical)
    return found


def _asset(url: str, kind: str) -> dict[str, str] | None:
    cleaned = (url or "").strip()
    if not cleaned:
        return None
    return {"url": cleaned[:1000], "type": kind}


def normalize_metadata(
    metadata: dict | None,
    *,
    source_type: str,
    source_url: str = "",
    title: str = "",
    body: str = "",
) -> dict:
    data = dict(metadata or {})
    plugin = (source_type or data.get("source_type") or data.get("platform_origin") or "").strip().lower()
    if plugin not in {"telegram", "x", "rss"}:
        plugin = plugin or "rss"
    data["source_type"] = plugin
    if plugin in SOCIAL_SOURCE_TYPES:
        data["platform_origin"] = plugin
    else:
        data.setdefault("platform_origin", "other")

    author = str(data.get("author") or "").strip()
    if author:
        data["author"] = author[:255]

    for key in ("views", "likes", "replies", "reposts"):
        if key in data and data[key] is not None and data[key] != "":
            try:
                data[key] = int(data[key])
            except (TypeError, ValueError):
                data.pop(key, None)

    assets: list[dict[str, str]] = []
    seen_assets: set[str] = set()
    for entry in data.get("assets") or []:
        if isinstance(entry, dict):
            asset = _asset(str(entry.get("url") or ""), str(entry.get("type") or "link"))
        else:
            asset = _asset(str(entry), "link")
        if asset and asset["url"] not in seen_assets:
            seen_assets.add(asset["url"])
            assets.append(asset)
    for key, kind in (("image_url", "image"), ("video_url", "video")):
        asset = _asset(str(data.get(key) or ""), kind)
        if asset and asset["url"] not in seen_assets:
            seen_assets.add(asset["url"])
            assets.append(asset)
    if assets:
        data["assets"] = assets
        if not data.get("image_url"):
            image = next((item["url"] for item in assets if item["type"] == "image"), "")
            if image:
                data["image_url"] = image
        if not data.get("video_url"):
            video = next((item["url"] for item in assets if item["type"] == "video"), "")
            if video:
                data["video_url"] = video

    canonical_urls: list[str] = []
    seen_urls: set[str] = set()
    for value in (
        data.get("canonical_url"),
        data.get("link_url"),
        source_url,
        *(data.get("canonical_urls") or []),
        *extract_outbound_urls(title, body),
    ):
        canonical = canonicalize_url(str(value or ""))
        if canonical and canonical not in seen_urls:
            seen_urls.add(canonical)
            canonical_urls.append(canonical[:500])
    if canonical_urls:
        data["canonical_url"] = canonical_urls[0]
        data["canonical_urls"] = canonical_urls
        data.setdefault("link_url", canonical_urls[0])
    return data
