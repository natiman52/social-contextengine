from django.test import TestCase

from apps.core.hashing import make_content_hash
from apps.core.interfaces import FetchedItem
from apps.ingestion.models import RawContentItem, SourceConfig
from apps.ingestion.services import store_items


class ContentHashDedupeTests(TestCase):
    def test_same_content_hash_is_stored_once(self):
        source = SourceConfig.objects.create(
            name="Example",
            plugin_name="rss",
            config={"feed_url": "https://example.com/rss.xml"},
            is_active=True,
        )
        content_hash = make_content_hash("https://example.com/post", "Hello")
        first = FetchedItem(
            external_id="a",
            source_url="https://example.com/post",
            title="Hello",
            body="Body",
            content_hash=content_hash,
        )
        duplicate = FetchedItem(
            external_id="b",
            source_url="https://example.com/post",
            title="Hello",
            body="Body again",
            content_hash=content_hash,
        )

        self.assertEqual(len(store_items(source, [first])), 1)
        self.assertEqual(len(store_items(source, [duplicate])), 0)
        self.assertEqual(RawContentItem.objects.count(), 1)
        source.refresh_from_db()
        self.assertEqual(source.config["feed_url"], "https://example.com/rss.xml")
