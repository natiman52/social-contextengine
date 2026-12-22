import os
from datetime import timedelta

from django.utils import timezone

from apps.core.secrets import resolve_secrets
from apps.publishing.models import PublisherAccount, TelegramLoginAttempt
from plugins.publishers.telegram_userbot import confirm_userbot_login, start_userbot_login


def _resolved_api(account: PublisherAccount, api_id: str = "", api_hash: str = "") -> tuple[str, str, dict]:
    stored = dict(account.credentials or {})
    raw_id = (api_id or stored.get("api_id") or "").strip()
    raw_hash = (api_hash or stored.get("api_hash") or "").strip()
    if not raw_id and os.environ.get("TG_API_ID"):
        raw_id = "env:TG_API_ID"
    if not raw_hash and os.environ.get("TG_API_HASH"):
        raw_hash = "env:TG_API_HASH"
    if not raw_id or not raw_hash:
        raise ValueError("Add Telegram api_id and api_hash, or set TG_API_ID and TG_API_HASH.")
    resolved_id = resolve_secrets(raw_id)
    resolved_hash = resolve_secrets(raw_hash)
    stored["api_id"] = raw_id
    stored["api_hash"] = raw_hash
    return str(resolved_id), str(resolved_hash), stored


def start_telegram_login(
    account: PublisherAccount,
    *,
    phone: str,
    api_id: str = "",
    api_hash: str = "",
) -> TelegramLoginAttempt:
    if account.plugin_type != "telegram":
        raise ValueError("Telegram userbot login is only used for Telegram accounts.")
    phone = (phone or "").strip()
    if not phone:
        stored_phone = str((account.credentials or {}).get("phone") or "").strip()
        phone = stored_phone
    if not phone:
        raise ValueError("A phone number is required.")
    resolved_id, resolved_hash, stored = _resolved_api(account, api_id, api_hash)
    stored["phone"] = phone
    account.credentials = stored
    account.save(update_fields=["credentials", "updated_at"])
    result = start_userbot_login(api_id=int(resolved_id), api_hash=resolved_hash, phone=phone)
    return TelegramLoginAttempt.objects.create(
        account=account,
        phone=phone,
        phone_code_hash=result["phone_code_hash"],
        payload={
            "session_string": result["session_string"],
            "api_id": resolved_id,
            "api_hash": resolved_hash,
        },
    )


def confirm_telegram_login(
    account: PublisherAccount,
    *,
    attempt_id: int,
    code: str = "",
    password: str = "",
) -> dict:
    attempt = TelegramLoginAttempt.objects.filter(
        pk=attempt_id,
        account=account,
        completed_at__isnull=True,
    ).first()
    if attempt is None:
        raise ValueError("This Telegram login expired. Send a new code.")
    if attempt.created_at < timezone.now() - timedelta(minutes=10):
        raise ValueError("This Telegram login expired. Send a new code.")
    payload = dict(attempt.payload or {})
    result = confirm_userbot_login(
        api_id=int(payload["api_id"]),
        api_hash=str(payload["api_hash"]),
        session_string=str(payload.get("session_string") or ""),
        phone=attempt.phone,
        phone_code_hash=attempt.phone_code_hash,
        code=(code or "").strip(),
        password=password or "",
    )
    if result.get("needs_password"):
        payload["session_string"] = result["session_string"]
        attempt.payload = payload
        attempt.needs_password = True
        attempt.save(update_fields=["payload", "needs_password"])
        return {"needs_password": True, "attempt_id": attempt.id}
    stored = dict(account.credentials or {})
    stored["session_string"] = result["session_string"]
    stored["userbot_label"] = result.get("label") or ""
    stored["phone"] = attempt.phone
    account.credentials = stored
    account.save(update_fields=["credentials", "updated_at"])
    attempt.completed_at = timezone.now()
    attempt.save(update_fields=["completed_at"])
    return {
        "needs_password": False,
        "connected": True,
        "label": result.get("label") or "",
        "account_key": account.account_key,
    }
