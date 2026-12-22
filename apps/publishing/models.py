from django.core.exceptions import ValidationError
from django.db import models

from apps.core.fields import EncryptedJSONField


class PublisherAccount(models.Model):
    plugin_type = models.CharField(max_length=64)
    account_key = models.CharField(max_length=64, unique=True)
    format_profile = models.CharField(
        max_length=64,
        help_text="Schema field name, for example short_post or linkedin_post.",
    )
    char_limit = models.PositiveIntegerField(default=280)
    auto_publish = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    credentials = EncryptedJSONField(
        help_text=(
            "Telegram: chat_id of the destination channel, plus userbot api_id, api_hash, "
            "and session_string. Forwarding needs the userbot. bot_token is only a text fallback. "
            "X: client_id and client_secret, then connect with OAuth 2.0 PKCE. "
            "Use env:VAR_NAME for secrets."
        )
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["account_key"]

    def __str__(self):
        return self.account_key

    def clean(self):
        super().clean()
        if self.format_profile and not self.format_profile.isidentifier():
            raise ValidationError(
                {"format_profile": "Use a letter or underscore, then letters, digits, or underscores."}
            )


class PublishLog(models.Model):
    class Status(models.TextChoices):
        QUEUED = "QUEUED", "Queued"
        SUCCESS = "SUCCESS", "Success"
        FAILED = "FAILED", "Failed"

    variant = models.ForeignKey(
        "studio.DraftVariant",
        on_delete=models.CASCADE,
        related_name="publish_logs",
    )
    account = models.ForeignKey(
        PublisherAccount,
        on_delete=models.PROTECT,
        related_name="publish_logs",
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.QUEUED)
    attempts = models.PositiveIntegerField(default=0)
    error = models.TextField(blank=True)
    external_post_id = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["variant", "account"],
                name="uniq_publish_variant_account",
            )
        ]
        indexes = [
            models.Index(fields=["status"], name="publish_log_status_idx"),
        ]

    def __str__(self):
        return f"{self.account_id}:{self.variant_id} {self.status}"


class XOAuthAttempt(models.Model):
    """PKCE verifier stored until X redirects back to the callback URL."""

    account = models.ForeignKey(
        PublisherAccount,
        on_delete=models.CASCADE,
        related_name="x_oauth_attempts",
    )
    state = models.CharField(max_length=128, unique=True)
    code_verifier = models.CharField(max_length=128)
    redirect_uri = models.URLField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"X OAuth {self.account_id} {self.state[:8]}"


class TelegramLoginAttempt(models.Model):
    """Partial Telethon session stored between sending a login code and confirming it."""

    account = models.ForeignKey(
        PublisherAccount,
        on_delete=models.CASCADE,
        related_name="telegram_login_attempts",
    )
    phone = models.CharField(max_length=32)
    phone_code_hash = models.CharField(max_length=128)
    payload = EncryptedJSONField()
    needs_password = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Telegram login {self.account_id}"
