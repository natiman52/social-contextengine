from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from apps.core.secrets import resolve_secrets
from apps.publishing.models import PublisherAccount, XOAuthAttempt
from plugins.publishers.x_oauth import (
    build_authorize_url,
    exchange_code,
    generate_pkce_pair,
    generate_state,
    has_media_permission,
)


def default_redirect_uri() -> str:
    return getattr(
        settings,
        "X_OAUTH_REDIRECT_URI",
        "https://content.natiman.dev/oauth/x/callback/",
    )


def start_x_oauth(account: PublisherAccount, redirect_uri: str | None = None) -> str:
    if account.plugin_type != "x":
        raise ValueError("OAuth 2.0 PKCE is only used for X accounts")
    resolved = resolve_secrets(account.credentials or {})
    client_id = resolved.get("client_id") or ""
    if not client_id:
        raise ValueError("X account is missing client_id")
    redirect_uri = (
        redirect_uri
        or getattr(settings, "X_OAUTH_REDIRECT_URI", "")
        or resolved.get("redirect_uri")
        or default_redirect_uri()
    ).strip()
    verifier, challenge = generate_pkce_pair()
    state = generate_state()
    XOAuthAttempt.objects.create(
        account=account,
        state=state,
        code_verifier=verifier,
        redirect_uri=redirect_uri,
    )
    return build_authorize_url(
        client_id=client_id,
        redirect_uri=redirect_uri,
        state=state,
        code_challenge=challenge,
    )


def finish_x_oauth(*, state: str, code: str) -> PublisherAccount:
    attempt = (
        XOAuthAttempt.objects.select_related("account")
        .filter(state=state, completed_at__isnull=True)
        .first()
    )
    if attempt is None:
        raise ValueError("This X login link is invalid or already used")
    if attempt.created_at < timezone.now() - timedelta(minutes=15):
        raise ValueError("This X login link expired. Start the connection again.")
    account = attempt.account
    stored = dict(account.credentials or {})
    resolved = resolve_secrets(stored)
    tokens = exchange_code(
        code=code,
        code_verifier=attempt.code_verifier,
        client_id=resolved.get("client_id") or "",
        client_secret=resolved.get("client_secret") or "",
        redirect_uri=attempt.redirect_uri,
    )
    stored["access_token"] = tokens["access_token"]
    if tokens.get("refresh_token"):
        stored["refresh_token"] = tokens["refresh_token"]
    stored["expires_at"] = tokens["expires_at"]
    granted_scope = tokens.get("scope") or ""
    if granted_scope:
        stored["scope"] = granted_scope
        if not has_media_permission(granted_scope):
            raise ValueError(
                "X did not grant media upload permission. Enable media in the X app's "
                "User authentication settings, then connect again."
            )
    stored["redirect_uri"] = attempt.redirect_uri
    account.credentials = stored
    account.save(update_fields=["credentials", "updated_at"])
    attempt.completed_at = timezone.now()
    attempt.save(update_fields=["completed_at"])
    return account
