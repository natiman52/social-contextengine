from unittest.mock import patch

from django.test import SimpleTestCase

from apps.core.interfaces import PublishResult
from plugins.publishers.telegram_pub import TelegramPublisher
from plugins.publishers.telegram_userbot import userbot_configured


class TelegramUserbotTests(SimpleTestCase):
    def test_userbot_configured_requires_session(self):
        self.assertFalse(userbot_configured({"api_id": "1", "api_hash": "h"}))
        self.assertTrue(
            userbot_configured({"api_id": "1", "api_hash": "h", "session_string": "sess"})
        )

    def test_forward_without_userbot_is_rejected(self):
        plugin = TelegramPublisher()
        result = plugin.publish(
            {"bot_token": "token", "chat_id": "@dest"},
            "Hello",
            media={"kind": "forward_or_repost", "url": "sourcechan/12"},
        )
        self.assertFalse(result.success)
        self.assertIn("userbot", result.error.lower())

    def test_userbot_publish_is_used_when_session_exists(self):
        plugin = TelegramPublisher()
        with patch(
            "plugins.publishers.telegram_pub.publish_with_userbot",
            return_value=PublishResult(success=True, external_post_id="99"),
        ) as mocked:
            result = plugin.publish(
                {
                    "chat_id": "@dest",
                    "api_id": "1",
                    "api_hash": "h",
                    "session_string": "sess",
                },
                "Hello",
                media={"kind": "forward_or_repost", "url": "sourcechan/12"},
            )
        mocked.assert_called_once()
        self.assertTrue(result.success)
        self.assertEqual(result.external_post_id, "99")
