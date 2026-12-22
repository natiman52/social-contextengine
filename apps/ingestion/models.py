from django.db import models

from apps.core.fields import EncryptedJSONField


class SourceConfig(models.Model):
    name = models.CharField(max_length=120)
    plugin_name = models.CharField(max_length=64)
    config = EncryptedJSONField(
        help_text=(
            'RSS: {"feed_url": "https://..."}. '
            'Telegram: {"channels": ["username"]}. '
            "Secret values can be env:VAR_NAME."
        )
    )
    is_active = models.BooleanField(default=True)
    interval = models.PositiveIntegerField(
        default=300, help_text="Seconds between polls for this source."
    )
    weight = models.FloatField(
        default=1.0,
        help_text="Relative ranking weight used when building the synthesis slate.",
    )
    last_run_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class RawContentGroup(models.Model):
    """A cluster of items covering the same story or event."""

    source = models.ForeignKey(
        SourceConfig,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="raw_groups",
    )
    label = models.CharField(max_length=255, blank=True)
    canonical_url = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    synthesized_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.label or f"Story {self.pk}"


class RawContentItem(models.Model):
    source = models.ForeignKey(SourceConfig, on_delete=models.CASCADE, related_name="items")
    group = models.ForeignKey(
        RawContentGroup,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="items",
    )
    external_id = models.CharField(max_length=255)
    source_url = models.URLField(max_length=500)
    title = models.CharField(max_length=500, blank=True)
    body = models.TextField(blank=True)
    content_hash = models.CharField(max_length=64)
    metadata = models.JSONField(default=dict, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["source", "external_id"],
                name="uniq_raw_source_external",
            ),
            models.UniqueConstraint(fields=["content_hash"], name="uniq_raw_content_hash"),
        ]
        indexes = [
            models.Index(fields=["external_id"], name="raw_external_id_idx"),
            models.Index(fields=["created_at"], name="raw_created_at_idx"),
        ]
        ordering = ["-created_at"]

    def __str__(self):
        return self.title or self.external_id


class ContentUsage(models.Model):
    """Audit row written when a raw item is selected for a synthesis run."""

    raw_item = models.ForeignKey(
        RawContentItem,
        on_delete=models.CASCADE,
        related_name="usages",
    )
    publisher_account = models.ForeignKey(
        "publishing.PublisherAccount",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="content_usages",
    )
    bundle = models.ForeignKey(
        "studio.DraftBundle",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="content_usages",
    )
    run_id = models.CharField(max_length=64, db_index=True)
    used_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-used_at"]
        indexes = [
            models.Index(fields=["raw_item", "used_at"], name="usage_item_used_idx"),
            models.Index(fields=["publisher_account", "raw_item"], name="usage_account_item_idx"),
        ]

    def __str__(self):
        return f"Usage {self.raw_item_id} / {self.run_id}"
