import logging
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core.interfaces import FetchedItem
from apps.core.registry import get_plugin
from apps.core.secrets import resolve_secrets
from apps.ingestion.clustering import cluster_recent_items
from apps.ingestion.metadata import SOCIAL_SOURCE_TYPES, normalize_metadata
from apps.ingestion.models import RawContentItem, SourceConfig

logger = logging.getLogger(__name__)


def limit_recent_items(items: list[FetchedItem], limit: int) -> list[FetchedItem]:
    if limit <= 0 or len(items) <= limit:
        return items
    dated = [item for item in items if item.published_at is not None]
    undated = [item for item in items if item.published_at is None]
    dated.sort(key=lambda item: item.published_at, reverse=True)
    return (dated + undated)[:limit]


def store_items(source: SourceConfig, items: list[FetchedItem]) -> list[RawContentItem]:
    created: list[RawContentItem] = []
    for item in items:
        if RawContentItem.objects.filter(content_hash=item.content_hash).exists():
            continue
        if RawContentItem.objects.filter(source=source, external_id=item.external_id).exists():
            continue
        metadata = normalize_metadata(
            item.metadata,
            source_type=source.plugin_name,
            source_url=item.source_url,
            title=item.title or "",
            body=item.body or "",
        )
        try:
            with transaction.atomic():
                obj = RawContentItem.objects.create(
                    source=source,
                    external_id=item.external_id[:255],
                    source_url=item.source_url[:500],
                    title=(item.title or "")[:500],
                    body=item.body or "",
                    content_hash=item.content_hash,
                    metadata=metadata,
                    published_at=item.published_at,
                )
            created.append(obj)
        except IntegrityError:
            continue
    return created


def source_is_due(source: SourceConfig, now=None) -> bool:
    if not source.is_active:
        return False
    if source.last_run_at is None:
        return True
    if not source.items.exists():
        return True
    now = now or timezone.now()
    return now - source.last_run_at >= timedelta(seconds=source.interval)


def poll_source(source: SourceConfig, *, force: bool = False) -> int:
    if not force and not source_is_due(source):
        return 0
    plugin = get_plugin("source", source.plugin_name)()
    fetched = plugin.fetch(resolve_secrets(source.config or {}))
    if source.plugin_name in SOCIAL_SOURCE_TYPES:
        fetched = limit_recent_items(fetched, settings.SOCIAL_POLL_ITEM_LIMIT)
    created = store_items(source, fetched)
    source.last_run_at = timezone.now()
    source.save(update_fields=["last_run_at"])
    return len(created)


def poll_all_sources(*, source_id: int | None = None, force: bool = False) -> int:
    queryset = SourceConfig.objects.all() if source_id else SourceConfig.objects.filter(is_active=True)
    if source_id is not None:
        queryset = queryset.filter(pk=source_id)
    total = 0
    for source in queryset:
        try:
            created = poll_source(source, force=force)
            if created:
                logger.info("source %s (%s) stored %s items", source.pk, source.name, created)
            total += created
        except Exception:
            logger.exception("source %s (%s) failed", source.pk, source.name)
    cluster_recent_items()
    return total
