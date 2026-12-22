"""Telegram userbot helpers. Posting and forwarding use a user session, not the Bot API."""

from __future__ import annotations

import asyncio
from io import BytesIO

from apps.core.interfaces import PublishResult, TransientPublishError
from plugins.publishers.media import download_media, media_kind, media_url, parse_telegram_ref


def userbot_configured(config: dict) -> bool:
    return bool(config.get("api_id") and config.get("api_hash") and config.get("session_string"))


def run_userbot(config: dict, callback):
    api_id = int(config["api_id"])
    api_hash = str(config["api_hash"])
    session_string = str(config["session_string"])

    async def runner():
        from telethon import TelegramClient
        from telethon.sessions import StringSession

        client = TelegramClient(StringSession(session_string), api_id, api_hash)
        await client.connect()
        try:
            if not await client.is_user_authorized():
                raise ValueError(
                    "Telegram userbot session is not authorized. "
                    "Run python manage.py telegram_userbot_login --account <account_key>."
                )
            return await callback(client)
        finally:
            await client.disconnect()

    try:
        return asyncio.run(runner())
    except RuntimeError as exc:
        if "asyncio.run() cannot be called from a running event loop" not in str(exc):
            raise
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(runner())
        finally:
            loop.close()


def publish_with_userbot(config: dict, body: str, media: dict | None = None) -> PublishResult:
    dest = config.get("chat_id") or config.get("channel")
    kind = media_kind(media)
    value = media_url(media)

    async def work(client):
        destination = await client.get_entity(_peer(dest))
        if kind == "forward_or_repost" and value:
            parsed = parse_telegram_ref(value)
            if not parsed:
                return PublishResult(
                    success=False,
                    error="Telegram forward ref is not a channel/message id.",
                )
            from_channel, message_id = parsed
            source = await client.get_entity(_peer(from_channel))
            result = await client.forward_messages(destination, message_id, source)
            return PublishResult(success=True, external_post_id=_message_id(result))
        if kind in {"image", "video"} and value:
            uploaded = await _send_file(client, destination, value, body)
            return PublishResult(success=True, external_post_id=_message_id(uploaded))
        text = body
        if kind == "link" and value and value not in (body or ""):
            text = f"{body.rstrip()}\n{value}"
        sent = await client.send_message(destination, text, parse_mode="html")
        return PublishResult(success=True, external_post_id=_message_id(sent))

    try:
        return run_userbot(config, work)
    except TransientPublishError:
        raise
    except Exception as exc:
        name = exc.__class__.__name__
        if name in {"FloodWaitError", "TimedOutError", "RpcCallFailError", "ServerError"}:
            raise TransientPublishError("Telegram userbot is unavailable") from None
        return PublishResult(success=False, error=str(exc)[:500] or "Telegram userbot rejected the post")


async def _send_file(client, destination, url: str, caption: str):
    try:
        content, content_type, filename = download_media(url)
        handle = BytesIO(content)
        handle.name = filename or "asset"
        return await client.send_file(
            destination,
            handle,
            caption=(caption or "")[:1024],
            parse_mode="html",
            force_document=False,
        )
    except Exception:
        return await client.send_file(
            destination,
            url,
            caption=(caption or "")[:1024],
            parse_mode="html",
        )


def _peer(value) -> str | int:
    raw = str(value or "").strip()
    if raw.startswith("-") or raw.lstrip("-").isdigit():
        return int(raw)
    return raw if raw.startswith("@") else f"@{raw}"


def _message_id(result) -> str:
    if result is None:
        return ""
    if isinstance(result, list) and result:
        result = result[0]
    return str(getattr(result, "id", "") or "")


async def login_userbot(*, api_id: int, api_hash: str, phone: str, code: str, password: str = "") -> tuple[str, str]:
    from telethon import TelegramClient
    from telethon.errors import SessionPasswordNeededError
    from telethon.sessions import StringSession

    client = TelegramClient(StringSession(), api_id, api_hash)
    await client.connect()
    try:
        await client.send_code_request(phone)
        try:
            await client.sign_in(phone=phone, code=code)
        except SessionPasswordNeededError:
            if not password:
                raise ValueError("This Telegram account needs the 2FA password.")
            await client.sign_in(password=password)
        me = await client.get_me()
        label = getattr(me, "username", None) or getattr(me, "phone", None) or str(getattr(me, "id", ""))
        return client.session.save(), str(label)
    finally:
        await client.disconnect()


def _run_async(coro):
    try:
        return asyncio.run(coro)
    except RuntimeError as exc:
        if "asyncio.run() cannot be called from a running event loop" not in str(exc):
            raise
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(coro)
        finally:
            loop.close()


def start_userbot_login(*, api_id: int, api_hash: str, phone: str) -> dict:
    async def work():
        from telethon import TelegramClient
        from telethon.sessions import StringSession

        client = TelegramClient(StringSession(), int(api_id), api_hash)
        await client.connect()
        try:
            sent = await client.send_code_request(phone)
            return {
                "session_string": client.session.save(),
                "phone_code_hash": sent.phone_code_hash,
            }
        finally:
            await client.disconnect()

    return _run_async(work())


def confirm_userbot_login(
    *,
    api_id: int,
    api_hash: str,
    session_string: str,
    phone: str,
    phone_code_hash: str,
    code: str = "",
    password: str = "",
) -> dict:
    async def work():
        from telethon import TelegramClient
        from telethon.errors import SessionPasswordNeededError
        from telethon.sessions import StringSession

        client = TelegramClient(StringSession(session_string), int(api_id), api_hash)
        await client.connect()
        try:
            if not await client.is_user_authorized():
                try:
                    if password and not code:
                        await client.sign_in(password=password)
                    else:
                        await client.sign_in(
                            phone=phone,
                            code=code,
                            phone_code_hash=phone_code_hash,
                        )
                except SessionPasswordNeededError:
                    if not password:
                        return {
                            "needs_password": True,
                            "session_string": client.session.save(),
                        }
                    await client.sign_in(password=password)
            me = await client.get_me()
            label = (
                getattr(me, "username", None)
                or getattr(me, "phone", None)
                or str(getattr(me, "id", ""))
            )
            return {
                "needs_password": False,
                "session_string": client.session.save(),
                "label": str(label),
            }
        finally:
            await client.disconnect()

    return _run_async(work())


async def start_login(*, api_id: int, api_hash: str, phone: str):
    from telethon import TelegramClient
    from telethon.sessions import StringSession

    client = TelegramClient(StringSession(), int(api_id), api_hash)
    await client.connect()
    await client.send_code_request(phone)
    return client


async def finish_login(client, *, phone: str, code: str, password: str = "") -> tuple[str, str]:
    from telethon.errors import SessionPasswordNeededError

    try:
        try:
            await client.sign_in(phone=phone, code=code)
        except SessionPasswordNeededError:
            if not password:
                raise ValueError("This Telegram account needs the 2FA password.")
            await client.sign_in(password=password)
        me = await client.get_me()
        label = getattr(me, "username", None) or getattr(me, "phone", None) or str(getattr(me, "id", ""))
        return client.session.save(), str(label)
    finally:
        await client.disconnect()
