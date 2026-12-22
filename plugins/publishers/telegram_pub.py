from apps.core.interfaces import PublishResult, PublisherPlugin, TransientPublishError
from apps.core.registry import register_plugin
from plugins.publishers.media import (
    append_link,
    download_media,
    media_kind,
    media_url,
)
from plugins.publishers.telegram_userbot import publish_with_userbot, userbot_configured


def channel_chat_id(config: dict) -> str:
    """Destination is the channel, never the bot. Accepts @name, name, or -100... id."""
    raw = str(config.get("chat_id") or config.get("channel") or "").strip()
    if not raw:
        return ""
    if raw.startswith("-") or raw.lstrip("-").isdigit():
        return raw
    return raw if raw.startswith("@") else f"@{raw}"


@register_plugin("publisher", "telegram")
class TelegramPublisher(PublisherPlugin):
    def validate(self, config: dict, body: str, char_limit: int) -> None:
        super().validate(config, body, char_limit)
        if not channel_chat_id(config):
            raise ValueError("Telegram credentials missing: chat_id (the channel, not the bot)")
        if userbot_configured(config):
            return
        if not config.get("bot_token"):
            raise ValueError(
                "Telegram credentials missing: userbot session_string, or bot_token for text-only fallback"
            )

    def publish(self, config: dict, body: str, media: dict | None = None) -> PublishResult:
        kind = media_kind(media)
        if userbot_configured(config):
            return publish_with_userbot(config, body, media)
        if kind == "forward_or_repost":
            return PublishResult(
                success=False,
                error=(
                    "Telegram forwarding needs a userbot session. "
                    "Run python manage.py telegram_userbot_login --account <account_key>."
                ),
            )
        return self._publish_with_bot(config, body, media)

    def _publish_with_bot(self, config: dict, body: str, media: dict | None = None) -> PublishResult:
        import httpx

        token = config["bot_token"]
        chat_id = channel_chat_id(config)
        try:
            identity = httpx.get(
                f"https://api.telegram.org/bot{token}/getMe",
                timeout=30,
            )
        except httpx.HTTPError:
            raise TransientPublishError("Telegram request failed") from None
        if identity.status_code in {429, 500, 502, 503, 504}:
            raise TransientPublishError("Telegram is unavailable")
        if identity.status_code < 400:
            bot = identity.json().get("result") or {}
            bot_names = {str(bot.get("id", "")), str(bot.get("username") or "").lower()}
            if chat_id.lstrip("@").lower() in bot_names or chat_id in bot_names:
                return PublishResult(
                    success=False,
                    error="chat_id is the bot. Set it to the channel username or channel id.",
                )
        kind = media_kind(media)
        url = media_url(media)
        method = "sendMessage"
        payload = {
            "chat_id": chat_id,
            "text": append_link(body, media) if kind in {"link", "video"} else body,
            "parse_mode": "HTML",
        }
        files = None
        if kind == "image" and url:
            method = "sendPhoto"
            payload = {
                "chat_id": chat_id,
                "caption": body[:1024],
                "parse_mode": "HTML",
            }
            files = _telegram_file("photo", url)
            if files is None:
                payload["photo"] = url
        elif kind == "video" and url:
            method = "sendVideo"
            payload = {
                "chat_id": chat_id,
                "caption": body[:1024],
                "parse_mode": "HTML",
            }
            files = _telegram_file("video", url)
            if files is None:
                payload["video"] = url
        try:
            if files:
                response = httpx.post(
                    f"https://api.telegram.org/bot{token}/{method}",
                    data=payload,
                    files=files,
                    timeout=60,
                )
            elif method in {"sendPhoto", "sendVideo"}:
                response = httpx.post(
                    f"https://api.telegram.org/bot{token}/{method}",
                    data=payload,
                    timeout=60,
                )
            else:
                response = httpx.post(
                    f"https://api.telegram.org/bot{token}/{method}",
                    json=payload,
                    timeout=30,
                )
        except httpx.HTTPError:
            raise TransientPublishError("Telegram request failed") from None
        if response.status_code in {429, 500, 502, 503, 504}:
            raise TransientPublishError("Telegram is unavailable")
        if response.status_code >= 400:
            description = ""
            try:
                description = response.json().get("description", "")
            except Exception:
                description = ""
            return PublishResult(success=False, error=description or "Telegram rejected the post")
        payload = response.json()
        message_id = ""
        if isinstance(payload, dict):
            message_id = str((payload.get("result") or {}).get("message_id", ""))
        return PublishResult(success=True, external_post_id=message_id)


def _telegram_file(field: str, url: str):
    try:
        content, content_type, filename = download_media(url)
    except Exception:
        return None
    return {field: (filename, content, content_type)}
