import logging
import re
from datetime import datetime

from bs4 import BeautifulSoup

from apps.core.hashing import make_content_hash
from apps.core.interfaces import FetchedItem, SourcePlugin
from apps.core.registry import register_plugin

logger = logging.getLogger(__name__)

_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)


def normalize_channel(value: str) -> str:
    text = (value or "").strip()
    for prefix in ("https://t.me/s/", "http://t.me/s/", "https://t.me/", "http://t.me/"):
        if text.startswith(prefix):
            text = text[len(prefix) :]
            break
    text = text.strip().strip("/")
    if "/" in text:
        text = text.split("/", 1)[0]
    return text.lstrip("@")


def parse_compact_count(raw: str) -> int:
    text = (
        (raw or "")
        .strip()
        .lower()
        .replace("views", "")
        .replace("replies", "")
        .replace(",", "")
        .replace(" ", "")
    )
    if not text:
        return 0
    multiplier = 1
    if text.endswith("k"):
        multiplier = 1_000
        text = text[:-1]
    elif text.endswith("m"):
        multiplier = 1_000_000
        text = text[:-1]
    elif text.endswith("b"):
        multiplier = 1_000_000_000
        text = text[:-1]
    return int(float(text) * multiplier)


def _parse_datetime(value: str):
    when = datetime.fromisoformat(value)
    if when.tzinfo is None:
        from datetime import timezone

        when = when.replace(tzinfo=timezone.utc)
    return when


def _css_url(style: str) -> str:
    match = re.search(r"url\(['\"]?(.*?)['\"]?\)", style or "")
    return (match.group(1) if match else "").strip()


def _telegram_image_url(node) -> str:
    photo = node.select_one("a.tgme_widget_message_photo_wrap")
    if photo:
        found = _css_url(photo.get("style") or "")
        if found:
            return found
    image = node.select_one("img.tgme_widget_message_photo")
    if image and image.get("src"):
        return image["src"].strip()
    return ""


def _telegram_video_url(node) -> str:
    video = node.select_one("video")
    if video and video.get("src"):
        return video["src"].strip()
    source = node.select_one("video source")
    if source and source.get("src"):
        return source["src"].strip()
    return ""


def parse_public_channel_html(html: str, channel: str) -> list[FetchedItem]:
    soup = BeautifulSoup(html or "", "html.parser")
    items = []
    for node in soup.select("div.tgme_widget_message[data-post]"):
        external_id = (node.get("data-post") or "").strip()
        if "/" not in external_id:
            continue
        text_node = node.select_one(".tgme_widget_message_text")
        body = text_node.get_text("\n", strip=True) if text_node else ""
        image_url = _telegram_image_url(node)
        video_url = _telegram_video_url(node)
        if not body and not image_url and not video_url:
            continue
        date_link = node.select_one("a.tgme_widget_message_date")
        source_url = (date_link.get("href") if date_link else "") or f"https://t.me/{external_id}"
        title = (body.split("\n", 1)[0] if body else external_id)[:180]
        author_node = node.select_one(".tgme_widget_message_owner_name")
        metadata = {
            "source_type": "telegram",
            "author": author_node.get_text(strip=True) if author_node else channel,
            "platform_origin": "telegram",
            "forward_ref": external_id,
            "canonical_url": source_url,
        }
        assets = []
        if image_url:
            metadata["image_url"] = image_url
            assets.append({"url": image_url, "type": "image"})
        if video_url:
            metadata["video_url"] = video_url
            assets.append({"url": video_url, "type": "video"})
        if assets:
            metadata["assets"] = assets
        views_node = node.select_one(".tgme_widget_message_views")
        if views_node:
            metadata["views"] = parse_compact_count(views_node.get_text(strip=True))
        replies_node = node.select_one(".tgme_widget_message_replies_count")
        if replies_node is None:
            replies_node = node.select_one(".tgme_widget_message_replies")
        if replies_node is not None:
            metadata["replies"] = parse_compact_count(replies_node.get_text(strip=True))
        published_at = None
        time_node = node.select_one("time")
        if time_node and time_node.get("datetime"):
            published_at = _parse_datetime(time_node["datetime"])
        items.append(
            FetchedItem(
                external_id=external_id,
                source_url=source_url,
                title=title,
                body=body,
                content_hash=make_content_hash(source_url, title),
                metadata=metadata,
                published_at=published_at,
            )
        )
    return items


def before_id_from_html(html: str) -> int | None:
    soup = BeautifulSoup(html or "", "html.parser")
    more = soup.select_one("a.tme_messages_more")
    if more and more.get("data-before"):
        try:
            return int(more["data-before"])
        except ValueError:
            return None
    ids = []
    for node in soup.select("div.tgme_widget_message[data-post]"):
        post = node.get("data-post") or ""
        if "/" not in post:
            continue
        try:
            ids.append(int(post.rsplit("/", 1)[1]))
        except ValueError:
            continue
    return min(ids) if ids else None


@register_plugin("source", "telegram")
class TelegramPublicSource(SourcePlugin):
    """Read public channel pages at https://t.me/s/<username>. No bot and no user session."""

    def fetch(self, config: dict) -> list[FetchedItem]:
        import httpx

        channels = config.get("channels") or config.get("channals") or []
        if isinstance(channels, str):
            channels = [channels]
        if not channels:
            logger.warning(
                "Telegram source has no usernames. Set config.channels to a list of public usernames."
            )
        item_limit = min(max(int(config.get("item_limit") or 10), 1), 10)
        items: list[FetchedItem] = []
        headers = {"User-Agent": _USER_AGENT}
        with httpx.Client(timeout=30, follow_redirects=True, headers=headers) as client:
            for raw_channel in channels:
                username = normalize_channel(str(raw_channel))
                if not username:
                    continue
                try:
                    items.extend(self._fetch_channel(client, username, item_limit))
                except Exception:
                    logger.exception("telegram channel %s failed", username)
        return items

    def _fetch_channel(self, client, username: str, item_limit: int) -> list[FetchedItem]:
        url = f"https://t.me/s/{username}"
        collected: list[FetchedItem] = []
        seen: set[str] = set()
        page_limit = 1
        for page in range(page_limit):
            response = client.get(url)
            if response.status_code == 404:
                logger.warning("telegram channel %s was not found", username)
                break
            response.raise_for_status()
            page_items = parse_public_channel_html(response.text, username)
            fresh = [item for item in page_items if item.external_id not in seen]
            if not fresh:
                if page == 0:
                    logger.warning("telegram channel %s returned no public posts", username)
                break
            collected.extend(fresh)
            seen.update(item.external_id for item in fresh)
        collected.sort(
            key=lambda item: item.published_at.timestamp() if item.published_at else 0,
            reverse=True,
        )
        return collected[:item_limit]
