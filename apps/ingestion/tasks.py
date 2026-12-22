from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from apps.ingestion.clustering import cluster_recent_items
from apps.ingestion.models import RawContentGroup, RawContentItem
from apps.ingestion.services import poll_all_sources as run_poll


@shared_task(name="apps.ingestion.tasks.poll_all_sources")
def poll_all_sources(force: bool = False):
    created = run_poll(force=force)
    if not force:
        from apps.studio.tasks import synthesize_pending

        synthesize_pending.delay()
    return created


@shared_task(name="apps.ingestion.tasks.cluster_recent_items")
def cluster_recent_stories():
    return cluster_recent_items()


@shared_task(name="apps.ingestion.tasks.cleanup_stale_content")
def cleanup_stale_content():
    cutoff = timezone.now() - timedelta(hours=settings.CONTENT_TTL_HOURS)
    stale = RawContentItem.objects.filter(created_at__lt=cutoff, bundles__isnull=True)
    deleted_items, _ = stale.delete()
    empty_groups, _ = RawContentGroup.objects.filter(items__isnull=True, bundles__isnull=True).delete()
    return {"items": deleted_items, "groups": empty_groups}
