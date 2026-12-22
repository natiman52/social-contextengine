"""Find an existing web asset. This module searches; it does not generate media."""

from __future__ import annotations

import logging
import re
from html import unescape
from urllib.parse import parse_qs, unquote, urlparse

logger = logging.getLogger(__name__)

OPENVERSE_IMAGES = "https://api.openverse.org/v1/images/"
DUCKDUCKGO_HTML = "https://html.duckduckgo.com/html/"
USER_AGENT = "ContentEngine/1.0 (asset lookup)"
VIDEO_HOSTS = ("youtube.com", "youtu.be", "vimeo.com", "dailymotion.com")


def search_asset(query: str, kind: str, fallback_url: str = "") -> dict:
    """Return the best matching existing asset for a post.

    ``kind`` is link, image, or video. Generation is never used.
    """
    query = (query or "").strip()
    kind = (kind or "link").strip().lower()
    if kind not in {"link", "image", "video"}:
        kind = "link"
    found = None
    try:
        if kind == "image":
            found = _search_image(query)
        elif kind == "video":
            found = _search_video(query)
        else:
            found = _search_link(query)
    except Exception:
        logger.exception("asset search failed for %s %r", kind, query)
        found = None
    if found and found.get("url"):
        return found
    if fallback_url:
        return {"kind": "link" if kind != "link" else kind, "url": fallback_url, "title": query}
    return {"kind": "none", "url": "", "title": ""}


def _search_image(query: str) -> dict | None:
    import httpx

    if not query:
        return None
    response = httpx.get(
        OPENVERSE_IMAGES,
        params={"q": query, "page_size": 5},
        headers={"User-Agent": USER_AGENT},
        timeout=20,
    )
    response.raise_for_status()
    results = (response.json() or {}).get("results") or []
    for item in results:
        url = item.get("url") or item.get("thumbnail") or ""
        if url:
            return {
                "kind": "image",
                "url": url,
                "title": item.get("title") or query,
            }
    return _search_link(query)


def _search_video(query: str) -> dict | None:
    hits = _duckduckgo(f"{query} video")
    for hit in hits:
        host = urlparse(hit["url"]).netloc.lower()
        if any(name in host for name in VIDEO_HOSTS):
            return {"kind": "video", "url": hit["url"], "title": hit["title"] or query}
    if hits:
        return {"kind": "video", "url": hits[0]["url"], "title": hits[0]["title"] or query}
    return None


def _search_link(query: str) -> dict | None:
    hits = _duckduckgo(query)
    if not hits:
        return None
    return {"kind": "link", "url": hits[0]["url"], "title": hits[0]["title"] or query}


def _duckduckgo(query: str) -> list[dict]:
    import httpx

    if not query:
        return []
    response = httpx.post(
        DUCKDUCKGO_HTML,
        data={"q": query},
        headers={"User-Agent": USER_AGENT},
        timeout=20,
        follow_redirects=True,
    )
    response.raise_for_status()
    return _parse_duckduckgo(response.text)


def _parse_duckduckgo(html: str) -> list[dict]:
    hits = []
    for match in re.finditer(
        r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
        html,
        flags=re.IGNORECASE | re.DOTALL,
    ):
        url = _unwrap_duckduckgo(unescape(match.group(1)))
        title = re.sub(r"<[^>]+>", "", unescape(match.group(2))).strip()
        if url.startswith("http"):
            hits.append({"url": url, "title": title})
        if len(hits) >= 8:
            break
    return hits


def _unwrap_duckduckgo(url: str) -> str:
    parsed = urlparse(url)
    if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
        target = parse_qs(parsed.query).get("uddg", [""])[0]
        if target:
            return unquote(target)
    return url
