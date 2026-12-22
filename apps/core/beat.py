import logging

from django.db.utils import OperationalError, ProgrammingError

logger = logging.getLogger(__name__)


def _sync_periodic_task(PeriodicTask, name, task, *, interval=None, enabled=True, kwargs="{}"):
    obj, _ = PeriodicTask.objects.get_or_create(
        name=name,
        defaults={
            "interval": interval,
            "task": task,
            "enabled": enabled,
            "kwargs": kwargs,
        },
    )
    changed = False
    if obj.task != task:
        obj.task = task
        changed = True
    if interval is not None and obj.interval_id != interval.id:
        obj.interval = interval
        obj.crontab = None
        changed = True
    if obj.enabled != enabled:
        obj.enabled = enabled
        changed = True
    if (obj.kwargs or "{}") != kwargs:
        obj.kwargs = kwargs
        changed = True
    if changed:
        obj.save()
    return obj


def ensure_periodic_tasks(sender, **kwargs):
    from django.db import connection

    existing = set(connection.introspection.table_names())
    if "django_celery_beat_periodictask" not in existing:
        return
    try:
        from django_celery_beat.models import IntervalSchedule, PeriodicTask
    except (OperationalError, ProgrammingError):
        return

    every_eight_hours, _ = IntervalSchedule.objects.get_or_create(
        every=8, period=IntervalSchedule.HOURS
    )
    every_ten, _ = IntervalSchedule.objects.get_or_create(
        every=10, period=IntervalSchedule.MINUTES
    )
    every_day, _ = IntervalSchedule.objects.get_or_create(
        every=1, period=IntervalSchedule.DAYS
    )
    specs = (
        ("poll-all-sources", every_eight_hours, "apps.ingestion.tasks.poll_all_sources", True),
        ("cluster-recent-stories", every_eight_hours, "apps.ingestion.tasks.cluster_recent_items", True),
        ("synthesize-pending", every_eight_hours, "apps.studio.tasks.synthesize_pending", False),
        ("cleanup-stale-content", every_day, "apps.ingestion.tasks.cleanup_stale_content", True),
        (
            "refresh-expiring-linkedin-tokens",
            every_ten,
            "apps.publishing.tasks.refresh_expiring_linkedin_tokens",
            True,
        ),
        (
            "refresh-expiring-x-tokens",
            every_ten,
            "apps.publishing.tasks.refresh_expiring_x_tokens",
            True,
        ),
    )
    for name, interval, task, enabled in specs:
        _sync_periodic_task(PeriodicTask, name, task, interval=interval, enabled=enabled)


def connect_beat_schedule() -> None:
    from django.db.models.signals import post_migrate

    post_migrate.connect(ensure_periodic_tasks, dispatch_uid="content-engine-beat-tasks")
