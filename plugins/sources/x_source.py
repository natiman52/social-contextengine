"""Read recent X posts from followed users and hashtag searches."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone

from apps.core.hashing import make_content_hash
from apps.core.interfaces import FetchedItem, SourcePlugin
from apps.core.registry import register_plugin

logger = logging.getLogger(__name__)

API_BASE = "https://api.x.com/2"
USER_AGENT = "ContentEngine/1.0 (x source)"
USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{1,15}$")
TAG_RE = re.compile(r"^[A-Za-z0-9_]+$")
TWEET_FIELDS = "created_at,public_metrics,author_id,attachments,entities"
EXPANSIONS = "attachments.media_keys,author_id"
MEDIA_FIELDS = "url,preview_image_url,type,variants"
USER_FIELDS = "username,name"


def normalize_username(raw: str) -> str:
    value = (raw or "").strip()
    if not value:
        return ""
    value = value.split("?", 1)[0].rstrip("/")
    for prefix in ("https://x.com/", "http://x.com/", "https://twitter.com/", "http://twitter.com/", "x.com/", "twitter.com/"):
        if value.lower().startswith(prefix):
            value = value[len(prefix) :]
            break
    value = value.lstrip("@").split("/", 1)[0]
    return value if USERNAME_RE.match(value) else ""


def normalize_tag(raw: str) -> str:
    value = (raw or "").strip().lstrip("#")
    return value if TAG_RE.match(value) else ""


def _as_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        parts = re.split(r"[\s,]+", value.strip())
        return [part for part in parts if part]
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value if str(item).strip()]
    return []


def _parse_created(value: str | None):
    raw = (value or "").strip()
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def _media_from_includes(tweet: dict, media_by_key: dict[str, dict]) -> tuple[str, str, list[dict]]:
    image_url = ""
    video_url = ""
    assets: list[dict] = []
    keys = ((tweet.get("attachments") or {}).get("media_keys")) or []
    for key in keys:
        media = media_by_key.get(key) or {}
        kind = str(media.get("type") or "").lower()
        if kind == "photo":
            url = (media.get("url") or media.get("preview_image_url") or "").strip()
            if url and not image_url:
                image_url = url
            if url:
                assets.append({"url": url, "type": "image"})
        elif kind in {"video", "animated_gif"}:
            url = ""
            for variant in media.get("variants") or []:
                candidate = (variant.get("url") or "").strip()
                if candidate and "mp4" in str(variant.get("content_type") or ""):
                    url = candidate
                    break
            if not url:
                url = (media.get("preview_image_url") or "").strip()
            if url and not video_url:
                video_url = url
            if url:
                assets.append({"url": url, "type": "video"})
    return image_url, video_url, assets


def tweet_to_item(tweet: dict, users_by_id: dict[str, dict], media_by_key: dict[str, dict]) -> FetchedItem | None:
    tweet_id = str(tweet.get("id") or "").strip()
    text = (tweet.get("text") or "").strip()
    if not tweet_id or not text:
        return None
    author_id = str(tweet.get("author_id") or "")
    user = users_by_id.get(author_id) or {}
    username = str(user.get("username") or "i")
    source_url = f"https://x.com/{username}/status/{tweet_id}"
    metrics = tweet.get("public_metrics") or {}
    image_url, video_url, assets = _media_from_includes(tweet, media_by_key)
    metadata = {
        "source_type": "x",
        "platform_origin": "x",
        "author": username,
        "forward_ref": tweet_id,
        "canonical_url": source_url,
        "link_url": source_url,
    }
    if "impression_count" in metrics:
        metadata["views"] = int(metrics.get("impression_count") or 0)
    if "like_count" in metrics:
        metadata["likes"] = int(metrics.get("like_count") or 0)
    if "reply_count" in metrics:
        metadata["replies"] = int(metrics.get("reply_count") or 0)
    if "retweet_count" in metrics:
        metadata["reposts"] = int(metrics.get("retweet_count") or 0)
    if image_url:
        metadata["image_url"] = image_url
    if video_url:
        metadata["video_url"] = video_url
    if assets:
        metadata["assets"] = assets
    title = text.splitlines()[0][:500]
    return FetchedItem(
        external_id=tweet_id[:255],
        source_url=source_url[:500],
        title=title,
        body=text,
        content_hash=make_content_hash(source_url, text),
        metadata=metadata,
        published_at=_parse_created(tweet.get("created_at")),
    )


def _index_includes(payload: dict) -> tuple[dict[str, dict], dict[str, dict]]:
    includes = payload.get("includes") or {}
    users = {str(user.get("id")): user for user in includes.get("users") or [] if user.get("id")}
    media = {str(item.get("media_key")): item for item in includes.get("media") or [] if item.get("media_key")}
    return users, media


@register_plugin("source", "x")
class XSource(SourcePlugin):
    """Fetch recent posts for configured X users and hashtag searches."""

    def fetch(self, config: dict) -> list[FetchedItem]:
        import httpx

        token = str(config.get("bearer_token") or config.get("access_token") or "").strip()
        if not token:
            raise ValueError("X source config requires bearer_token")
        users = [normalize_username(value) for value in _as_list(config.get("users") or config.get("usernames"))]
        tags = [normalize_tag(value) for value in _as_list(config.get("tags") or config.get("hashtags"))]
        users = [value for value in users if value]
        tags = [value for value in tags if value]
        if not users and not tags:
            raise ValueError("X source config needs at least one user or tag")
        item_limit = min(max(int(config.get("item_limit") or 10), 1), 10)
        headers = {"Authorization": f"Bearer {token}", "User-Agent": USER_AGENT}
        items: list[FetchedItem] = []
        seen: set[str] = set()
        with httpx.Client(timeout=30, follow_redirects=True, headers=headers) as client:
            for username in users:
                try:
                    for item in self._fetch_user(client, username, item_limit):
                        if item.external_id not in seen:
                            seen.add(item.external_id)
                            items.append(item)
                except Exception:
                    logger.exception("x user %s failed", username)
            if tags:
                try:
                    for item in self._fetch_tags(client, tags, item_limit):
                        if item.external_id not in seen:
                            seen.add(item.external_id)
                            items.append(item)
                except Exception:
                    logger.exception("x tag search failed")
        items.sort(key=lambda item: item.published_at.timestamp() if item.published_at else 0, reverse=True)
        return items

    def _fetch_user(self, client, username: str, item_limit: int) -> list[FetchedItem]:
        lookup = client.get(f"{API_BASE}/users/by/username/{username}", params={"user.fields": USER_FIELDS})
        if lookup.status_code == 404:
            logger.warning("x user %s was not found", username)
            return []
        lookup.raise_for_status()
        user = (lookup.json() or {}).get("data") or {}
        user_id = str(user.get("id") or "")
        if not user_id:
            logger.warning("x user %s returned no id", username)
            return []
        response = client.get(
            f"{API_BASE}/users/{user_id}/tweets",
            params={
                "max_results": max(item_limit, 5),
                "tweet.fields": TWEET_FIELDS,
                "expansions": EXPANSIONS,
                "media.fields": MEDIA_FIELDS,
                "user.fields": USER_FIELDS,
                "exclude": "retweets,replies",
            },
        )
        response.raise_for_status()
        return self._items_from_payload(response.json() or {}, item_limit)

    def _fetch_tags(self, client, tags: list[str], item_limit: int) -> list[FetchedItem]:
        query = " OR ".join(f"#{tag}" for tag in tags)
        response = client.get(
            f"{API_BASE}/tweets/search/recent",
            params={
                "query": f"({query}) -is:retweet",
                "max_results": max(item_limit, 10),
                "tweet.fields": TWEET_FIELDS,
                "expansions": EXPANSIONS,
                "media.fields": MEDIA_FIELDS,
                "user.fields": USER_FIELDS,
            },
        )
        response.raise_for_status()
        return self._items_from_payload(response.json() or {}, item_limit)

    def _items_from_payload(self, payload: dict, item_limit: int) -> list[FetchedItem]:
        users_by_id, media_by_key = _index_includes(payload)
        items = []
        for tweet in payload.get("data") or []:
            item = tweet_to_item(tweet, users_by_id, media_by_key)
            if item:
                items.append(item)
            if len(items) >= item_limit:
                break
        return items
