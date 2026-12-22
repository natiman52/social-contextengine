import logging

from celery import shared_task

from apps.core.interfaces import TransientPublishError
from apps.publishing.services import dispatch_publish

logger = logging.getLogger(__name__)


@shared_task(
    name="apps.publishing.tasks.publish_variant",
    autoretry_for=(TransientPublishError,),
    retry_backoff=True,
    retry_backoff_max=600,
    retry_jitter=True,
    max_retries=5,
)
def publish_variant(variant_id, account_id):
    return dispatch_publish(variant_id, account_id)


@shared_task(name="apps.publishing.tasks.refresh_expiring_linkedin_tokens")
def refresh_expiring_linkedin_tokens():
    from apps.core.registry import get_plugin
    from apps.publishing.models import PublisherAccount

    plugin = get_plugin("publisher", "linkedin")()
    for account in PublisherAccount.objects.filter(is_active=True, plugin_type="linkedin"):
        try:
            plugin.prepare(account)
        except Exception:
            logger.exception("LinkedIn token refresh failed for %s", account.account_key)


@shared_task(name="apps.publishing.tasks.refresh_expiring_x_tokens")
def refresh_expiring_x_tokens():
    from apps.core.registry import get_plugin
    from apps.publishing.models import PublisherAccount

    plugin = get_plugin("publisher", "x")()
    for account in PublisherAccount.objects.filter(is_active=True, plugin_type="x"):
        try:
            plugin.prepare(account)
        except Exception:
            logger.exception("X token refresh failed for %s", account.account_key)
