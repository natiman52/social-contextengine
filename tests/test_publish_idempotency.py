from unittest.mock import patch

from django.test import TestCase

from apps.core.interfaces import PublishResult, PublisherPlugin
from apps.publishing.models import PublishLog, PublisherAccount
from apps.publishing.tasks import publish_variant
from apps.studio.models import DraftBundle, DraftVariant


class _FakePublisher(PublisherPlugin):
    calls = 0

    def publish(self, config, body, media=None):
        _FakePublisher.calls += 1
        return PublishResult(success=True, external_post_id="ext-1")


class PublishIdempotencyTests(TestCase):
    def test_second_dispatch_does_not_call_the_plugin(self):
        _FakePublisher.calls = 0
        account = PublisherAccount.objects.create(
            plugin_type="telegram",
            account_key="tg_channel_1",
            format_profile="telegram_post",
            char_limit=4096,
            credentials={"bot_token": "token", "chat_id": "1"},
        )
        bundle = DraftBundle.objects.create(prompt_snapshot="prompt")
        variant = DraftVariant.objects.create(
            bundle=bundle,
            publisher_account=account,
            format_profile="telegram_post",
            body="Hello from the idempotent publish test body that is long enough to pass the minimum.",
        )

        with patch("apps.publishing.services.get_plugin", return_value=_FakePublisher):
            first = publish_variant.run(variant.id, account.id)
            second = publish_variant.run(variant.id, account.id)

        self.assertEqual(first, "published")
        self.assertEqual(second, "skipped")
        self.assertEqual(_FakePublisher.calls, 1)
        log = PublishLog.objects.get(variant=variant, account=account)
        self.assertEqual(log.status, PublishLog.Status.SUCCESS)
        self.assertEqual(log.external_post_id, "ext-1")
