import logging

from django.db import transaction

from apps.core.interfaces import TransientPublishError
from apps.core.registry import get_plugin
from apps.publishing.models import PublishLog, PublisherAccount
from apps.studio.models import DraftVariant
from apps.studio.validation import variant_body_error

logger = logging.getLogger(__name__)


def _mark_failed(log: PublishLog, variant: DraftVariant, error: str) -> None:
    log.status = PublishLog.Status.FAILED
    log.error = (error or "")[:4000]
    log.save(update_fields=["status", "error", "updated_at"])
    variant.status = DraftVariant.Status.FAILED
    variant.save(update_fields=["status", "updated_at"])


def dispatch_publish(variant_id: int, account_id: int) -> str:
    variant = DraftVariant.objects.select_related("bundle", "publisher_account").get(pk=variant_id)
    account = PublisherAccount.objects.get(pk=account_id)

    with transaction.atomic():
        log, created = (
            PublishLog.objects.select_for_update()
            .get_or_create(
                variant=variant,
                account=account,
                defaults={"status": PublishLog.Status.QUEUED, "attempts": 1},
            )
        )
        if log.status == PublishLog.Status.SUCCESS:
            return "skipped"
        if variant.status == DraftVariant.Status.REJECTED:
            return "skipped"
        if not created:
            log.attempts += 1
            log.error = ""
            log.save(update_fields=["status", "attempts", "error", "updated_at"])
        variant.status = DraftVariant.Status.QUEUED
        variant.save(update_fields=["status", "updated_at"])
        body = variant.body
        char_limit = account.char_limit
        plugin_type = account.plugin_type
        media = variant.media_payload()
        body_error = variant_body_error(variant)

    plugin = get_plugin("publisher", plugin_type)()
    try:
        if body_error:
            raise ValueError(body_error)
        config = plugin.prepare(account)
        plugin.validate(config, body, char_limit)
        result = plugin.publish(config, body, media=media)
    except TransientPublishError as exc:
        _mark_failed(log, variant, str(exc) or "temporary publish error")
        raise
    except Exception as exc:
        logger.exception("publish failed for variant %s", variant_id)
        _mark_failed(log, variant, str(exc))
        return "failed"

    if not result.success:
        _mark_failed(log, variant, result.error or "publish failed")
        return "failed"

    log.status = PublishLog.Status.SUCCESS
    log.external_post_id = result.external_post_id or ""
    log.error = ""
    log.save(update_fields=["status", "external_post_id", "error", "updated_at"])
    variant.status = DraftVariant.Status.PUBLISHED
    variant.save(update_fields=["status", "updated_at"])
    return "published"
