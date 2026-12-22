import logging
from datetime import datetime, timezone

from apps.core.hashing import make_content_hash
from apps.core.interfaces import FetchedItem, SourcePlugin
from apps.core.registry import register_plugin

logger = logging.getLogger(__name__)


def _published(entry):
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if not parsed:
        return None
    return datetime(*parsed[:6], tzinfo=timezone.utc)


def _plain(html: str) -> str:
    if not html:
        return ""
    from bs4 import BeautifulSoup

    return BeautifulSoup(html, "html.parser").get_text("\n", strip=True)


def _rss_media(entry) -> tuple[str, str]:
    image_url = ""
    video_url = ""
    for enclosure in entry.get("enclosures") or []:
        href = (enclosure.get("href") or enclosure.get("url") or "").strip()
        mime = (enclosure.get("type") or "").lower()
        if not href:
            continue
        if mime.startswith("image/") and not image_url:
            image_url = href
        elif mime.startswith("video/") and not video_url:
            video_url = href
    media = entry.get("media_content") or entry.get("media_thumbnail") or []
    if isinstance(media, dict):
        media = [media]
    for item in media:
        href = (item.get("url") or "").strip()
        mime = (item.get("type") or item.get("medium") or "").lower()
        if not href:
            continue
        if ("image" in mime or mime == "image") and not image_url:
            image_url = href
        elif ("video" in mime or mime == "video") and not video_url:
            video_url = href
    return image_url, video_url


def _article_body(url: str, summary: str) -> str:
    if not url:
        return _plain(summary)
    try:
        import trafilatura

        downloaded = trafilatura.fetch_url(url)
        if downloaded:
            text = trafilatura.extract(downloaded)
            if text:
                return text.strip()
    except Exception:
        logger.exception("trafilatura failed for %s", url)
    return _plain(summary)


@register_plugin("source", "rss")
class RSSSource(SourcePlugin):
    def fetch(self, config: dict) -> list[FetchedItem]:
        import feedparser

        feed_url = (config.get("feed_url") or "").strip()
        if not feed_url:
            raise ValueError("RSS source config requires feed_url")
        parsed = feedparser.parse(feed_url)
        if getattr(parsed, "bozo", False) and not parsed.entries:
            raise RuntimeError(f"Failed to parse feed {feed_url}")
        items = []
        for entry in parsed.entries:
            link = (entry.get("link") or "").strip()
            if not link:
                continue
            canonical = link.split("#", 1)[0]
            title = (entry.get("title") or "").strip()
            summary = entry.get("summary") or entry.get("description") or ""
            external_id = (entry.get("id") or canonical)[:255]
            metadata = {
                "source_type": "rss",
                "author": (entry.get("author") or "").strip(),
                "platform_origin": "other",
                "link_url": canonical[:500],
                "canonical_url": canonical[:500],
            }
            image_url, video_url = _rss_media(entry)
            assets = []
            if image_url:
                metadata["image_url"] = image_url
                assets.append({"url": image_url, "type": "image"})
            if video_url:
                metadata["video_url"] = video_url
                assets.append({"url": video_url, "type": "video"})
            if assets:
                metadata["assets"] = assets
            items.append(
                FetchedItem(
                    external_id=external_id,
                    source_url=canonical[:500],
                    title=title[:500],
                    body=_article_body(canonical, summary),
                    content_hash=make_content_hash(canonical, title),
                    metadata=metadata,
                    published_at=_published(entry),
                )
            )
        return items
