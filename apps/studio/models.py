from django.db import models

from apps.core.fields import EncryptedJSONField


class SourceTypeNote(models.Model):
    """Prompt text added for a source plugin, such as rss or telegram."""

    source_type = models.CharField(max_length=64, unique=True)
    note = models.TextField()
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["source_type"]

    def __str__(self):
        return self.source_type


class PublisherFormNote(models.Model):
    """Reaction, tone, tags, and format notes for a publisher plugin."""

    plugin_type = models.CharField(max_length=64, unique=True)
    note = models.TextField(
        help_text="Platform format rules used in step 3, such as HTML allowed or plain text only."
    )
    reaction = models.TextField(
        blank=True,
        help_text="Comma-separated reaction cues. Synthesis picks one that fits the post.",
    )
    tone = models.TextField(
        blank=True,
        help_text="Tone guidance for this publisher.",
    )
    tags = models.TextField(
        blank=True,
        help_text="Comma-separated tags that every post should include, such as ethiopia, news.",
    )
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["plugin_type"]

    def __str__(self):
        return self.plugin_type


class AIProviderConfig(models.Model):
    name = models.CharField(max_length=120)
    plugin_name = models.CharField(max_length=64)
    config = EncryptedJSONField(
        help_text='Example: {"api_key": "env:GEMINI_API_KEY", "model": "gemini-2.0-flash"}.'
    )
    priority = models.PositiveIntegerField(
        default=100, help_text="Lower values are tried first."
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["priority", "name"]

    def __str__(self):
        return self.name


class DraftBundle(models.Model):
    """One synthesis run for a pull. Publishing state lives on each variant."""

    raw_group = models.ForeignKey(
        "ingestion.RawContentGroup",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="bundles",
    )
    raw_items = models.ManyToManyField(
        "ingestion.RawContentItem",
        related_name="bundles",
        blank=True,
    )
    selected_item = models.ForeignKey(
        "ingestion.RawContentItem",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="selected_bundles",
    )
    prompt_snapshot = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Bundle {self.pk}"


class DraftVariant(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        REJECTED = "REJECTED", "Rejected"
        QUEUED = "QUEUED", "Queued"
        PUBLISHED = "PUBLISHED", "Published"
        FAILED = "FAILED", "Failed"

    class AssetKind(models.TextChoices):
        NONE = "none", "None"
        LINK = "link", "Link"
        IMAGE = "image", "Image"
        VIDEO = "video", "Video"
        FORWARD = "forward_or_repost", "Forward or repost"

    bundle = models.ForeignKey(DraftBundle, on_delete=models.CASCADE, related_name="variants")
    publisher_account = models.ForeignKey(
        "publishing.PublisherAccount",
        on_delete=models.PROTECT,
        related_name="variants",
    )
    format_profile = models.CharField(max_length=64)
    body = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    asset_kind = models.CharField(
        max_length=32,
        choices=AssetKind.choices,
        default=AssetKind.NONE,
    )
    asset_url = models.CharField(max_length=1000, blank=True)
    asset_title = models.CharField(max_length=500, blank=True)
    asset_query = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["bundle", "publisher_account"],
                name="uniq_variant_bundle_account",
            )
        ]
        ordering = ["id"]

    def __str__(self):
        return f"{self.format_profile} for {self.publisher_account_id}"

    def media_payload(self) -> dict:
        return {
            "kind": self.asset_kind or self.AssetKind.NONE,
            "url": self.asset_url or "",
            "title": self.asset_title or "",
        }

    def has_asset(self) -> bool:
        kind = self.asset_kind or self.AssetKind.NONE
        return kind != self.AssetKind.NONE and bool((self.asset_url or "").strip())
