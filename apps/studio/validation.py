from django.conf import settings

from apps.studio.models import DraftVariant


def normalize_body(raw: str) -> str:
    return (raw or "").replace("\r\n", "\n")


def variant_min_chars(variant: DraftVariant) -> int:
    if variant.has_asset():
        return 1
    minimum = max(int(settings.POST_MIN_CHARS), 1)
    limit = variant.publisher_account.char_limit
    if limit:
        return min(minimum, limit)
    return minimum


def variant_body_error(variant: DraftVariant, body: str | None = None) -> str | None:
    text = normalize_body(variant.body if body is None else body)
    account = variant.publisher_account
    if not text.strip():
        return f"{account.account_key} needs post text before it can be allowed."
    minimum = variant_min_chars(variant)
    if len(text) < minimum:
        return (
            f"{account.account_key} is {len(text)} characters. "
            f"Text-only posts need at least {minimum} characters."
        )
    if account.char_limit and len(text) > account.char_limit:
        return (
            f"{account.account_key} is {len(text)} characters. "
            f"The limit is {account.char_limit}."
        )
    return None
