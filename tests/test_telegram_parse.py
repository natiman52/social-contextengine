from pathlib import Path

from django.test import SimpleTestCase

from plugins.sources.telegram_source import parse_public_channel_html

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "telegram_channel.html"


class TelegramPublicPageTests(SimpleTestCase):
    def test_fixture_parses_views_replies_and_ids(self):
        html = FIXTURE.read_text()
        items = parse_public_channel_html(html, "examplechan")

        self.assertEqual(len(items), 2)
        first, second = items
        self.assertEqual(first.external_id, "examplechan/10")
        self.assertEqual(first.source_url, "https://t.me/examplechan/10")
        self.assertEqual(first.metadata["views"], 1200)
        self.assertEqual(first.metadata["replies"], 42)
        self.assertEqual(first.metadata["author"], "Example Channel")
        self.assertEqual(first.metadata["source_type"], "telegram")
        self.assertEqual(first.metadata["canonical_url"], "https://t.me/examplechan/10")
        self.assertEqual(second.external_id, "examplechan/11")
        self.assertEqual(second.source_url, "https://t.me/examplechan/11")
        self.assertEqual(second.metadata["views"], 980)
        self.assertNotIn("replies", second.metadata)
