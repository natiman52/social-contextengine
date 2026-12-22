from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from apps.core.interfaces import FetchedItem
from apps.core.urls import canonicalize_url
from apps.ingestion.clustering import cluster_recent_items, jaccard
from apps.ingestion.metadata import normalize_metadata
from apps.ingestion.models import ContentUsage, RawContentGroup, RawContentItem, SourceConfig
from apps.ingestion.services import limit_recent_items, poll_source, source_is_due, store_items
from apps.publishing.models import PublisherAccount
from apps.studio.models import AIProviderConfig, DraftBundle
from apps.studio.ranking import build_candidate_slate, score_item
from apps.studio.services import synthesize_pending


class CanonicalUrlTests(TestCase):
    def test_strips_tracking_params_and_fragments(self):
        url = canonicalize_url("https://Example.com/story/?utm_source=x&id=9&fbclid=abc#top")
        self.assertEqual(url, "https://example.com/story?id=9")


class MetadataNormalizationTests(TestCase):
    def test_rss_and_telegram_fields_are_normalized(self):
        rss = normalize_metadata(
            {"author": "Ada", "image_url": "https://cdn.example.com/a.png"},
            source_type="rss",
            source_url="https://example.com/a?utm_campaign=z",
            title="Launch",
            body="Read more at https://news.example.com/launch?utm_medium=rss",
        )
        self.assertEqual(rss["source_type"], "rss")
        self.assertEqual(rss["assets"][0]["type"], "image")
        self.assertIn("https://example.com/a", rss["canonical_urls"])
        self.assertIn("https://news.example.com/launch", rss["canonical_urls"])

        telegram = normalize_metadata(
            {"views": "12", "replies": 3, "video_url": "https://cdn.example.com/v.mp4"},
            source_type="telegram",
            source_url="https://t.me/chan/1",
            body="Watch this",
        )
        self.assertEqual(telegram["source_type"], "telegram")
        self.assertEqual(telegram["views"], 12)
        self.assertEqual(telegram["replies"], 3)
        self.assertEqual(telegram["assets"][0]["type"], "video")


class SocialPollLimitTests(TestCase):
    def test_limit_keeps_the_newest_items(self):
        now = timezone.now()
        items = [
            FetchedItem(
                external_id=str(index),
                source_url=f"https://t.me/chan/{index}",
                title=f"Post {index}",
                body="Body",
                content_hash=f"hash-{index}",
                published_at=now - timedelta(minutes=index),
            )
            for index in range(15)
        ]
        kept = limit_recent_items(items, 10)
        self.assertEqual(len(kept), 10)
        self.assertEqual(kept[0].external_id, "0")
        self.assertEqual(kept[-1].external_id, "9")

    def test_poll_does_not_create_a_batch_group(self):
        source = SourceConfig.objects.create(
            name="Channel",
            plugin_name="telegram",
            config={"channels": ["chan"]},
        )
        fetched = [
            FetchedItem(
                external_id="chan/1",
                source_url="https://t.me/chan/1",
                title="Hello",
                body="Hello world",
                content_hash="hash-poll-1",
                metadata={"source_type": "telegram", "views": 10},
            )
        ]
        with patch("apps.ingestion.services.get_plugin") as get_plugin:
            plugin = get_plugin.return_value.return_value
            plugin.fetch.return_value = fetched
            created = poll_source(source, force=True)
        self.assertEqual(created, 1)
        item = RawContentItem.objects.get()
        self.assertIsNone(item.group_id)
        self.assertEqual(RawContentGroup.objects.count(), 0)
        self.assertEqual(item.metadata["source_type"], "telegram")

    def test_empty_source_is_due_even_inside_interval(self):
        source = SourceConfig.objects.create(
            name="Empty RSS",
            plugin_name="rss",
            config={"feed_url": "https://example.com/feed.xml"},
            interval=3600,
            last_run_at=timezone.now(),
        )
        self.assertTrue(source_is_due(source))
        store_items(
            source,
            [
                FetchedItem(
                    external_id="rss-1",
                    source_url="https://example.com/rss-1",
                    title="Stored",
                    body="Body",
                    content_hash="hash-empty-rss-1",
                )
            ],
        )
        self.assertFalse(source_is_due(source))

    def test_deleted_rss_item_can_be_stored_again(self):
        source = SourceConfig.objects.create(
            name="Feed",
            plugin_name="rss",
            config={"feed_url": "https://example.com/feed.xml"},
        )
        item = FetchedItem(
            external_id="rss-del",
            source_url="https://example.com/rss-del",
            title="Deleted then restored",
            body="Body",
            content_hash="hash-rss-del",
        )
        self.assertEqual(len(store_items(source, [item])), 1)
        RawContentItem.objects.filter(source=source).delete()
        self.assertEqual(len(store_items(source, [item])), 1)


class ClusteringTests(TestCase):
    def setUp(self):
        self.rss = SourceConfig.objects.create(
            name="Feed",
            plugin_name="rss",
            config={"feed_url": "https://example.com/feed.xml"},
        )
        self.telegram = SourceConfig.objects.create(
            name="TG",
            plugin_name="telegram",
            config={"channels": ["chan"]},
        )

    def _item(self, source, external_id, **kwargs):
        defaults = {
            "source": source,
            "external_id": external_id,
            "source_url": kwargs.pop("source_url", f"https://example.com/{external_id}"),
            "title": kwargs.pop("title", external_id),
            "body": kwargs.pop("body", ""),
            "content_hash": kwargs.pop("content_hash", f"hash-{external_id}"),
            "metadata": kwargs.pop("metadata", {}),
        }
        defaults.update(kwargs)
        return RawContentItem.objects.create(**defaults)

    def test_canonical_url_and_shared_media_cluster_across_sources(self):
        first = self._item(
            self.rss,
            "rss-1",
            source_url="https://example.com/story?utm_source=rss",
            title="Acme ships version 2",
            metadata={"canonical_url": "https://example.com/story", "image_url": "https://cdn.example.com/acme.png"},
        )
        second = self._item(
            self.telegram,
            "tg-1",
            source_url="https://t.me/chan/9",
            title="Different headline",
            metadata={
                "canonical_urls": ["https://example.com/story?utm_medium=social"],
                "image_url": "https://cdn.example.com/acme.png",
            },
        )
        cluster_recent_items()
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertIsNotNone(first.group_id)
        self.assertEqual(first.group_id, second.group_id)

    def test_jaccard_clusters_similar_text(self):
        left = {"acme", "ships", "version", "today"}
        right = {"acme", "ships", "version", "now"}
        self.assertGreaterEqual(jaccard(left, right), 0.45)
        first = self._item(
            self.rss,
            "rss-2",
            title="Acme ships version today",
            body="Acme ships version today with a public build.",
        )
        second = self._item(
            self.telegram,
            "tg-2",
            source_url="https://t.me/chan/10",
            title="Acme ships version now",
            body="Acme ships version now with a public build.",
        )
        cluster_recent_items()
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.group_id, second.group_id)

    def test_unrelated_items_from_one_poll_group_split_apart(self):
        old_group = RawContentGroup.objects.create(source=self.rss, label="Old poll batch")
        first = self._item(
            self.rss,
            "rss-split-1",
            group=old_group,
            title="Volcano erupts in Iceland",
            body="Ash closed the northern airport overnight.",
        )
        second = self._item(
            self.rss,
            "rss-split-2",
            group=old_group,
            title="Local bakery wins pastry prize",
            body="Judges praised the laminated dough.",
        )
        cluster_recent_items()
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertIsNotNone(first.group_id)
        self.assertIsNotNone(second.group_id)
        self.assertNotEqual(first.group_id, second.group_id)


class RankingAndUsageTests(TestCase):
    def setUp(self):
        self.rss = SourceConfig.objects.create(
            name="Feed",
            plugin_name="rss",
            config={"feed_url": "https://example.com/feed.xml"},
            weight=1.0,
        )
        self.telegram = SourceConfig.objects.create(
            name="TG",
            plugin_name="telegram",
            config={"channels": ["chan"]},
            weight=1.0,
        )
        self.account = PublisherAccount.objects.create(
            plugin_type="telegram",
            account_key="tg_rank",
            format_profile="short_post",
            char_limit=400,
            credentials={"bot_token": "t", "chat_id": "@c"},
        )
        AIProviderConfig.objects.create(
            name="Fake",
            plugin_name="grok",
            config={"api_key": "k"},
            priority=1,
        )

    def _item(self, source, external_id, **kwargs):
        metadata = kwargs.pop("metadata", {})
        metadata.setdefault("source_type", source.plugin_name)
        return RawContentItem.objects.create(
            source=source,
            external_id=external_id,
            source_url=kwargs.pop("source_url", f"https://example.com/{external_id}"),
            title=kwargs.pop("title", f"Title {external_id}"),
            body=kwargs.pop("body", "A complete enough body for ranking and synthesis."),
            content_hash=kwargs.pop("content_hash", f"hash-{external_id}"),
            metadata=metadata,
            published_at=kwargs.pop("published_at", timezone.now()),
            group=kwargs.pop("group", None),
        )

    def test_missing_social_metrics_do_not_penalize_rss(self):
        now = timezone.now()
        rss_item = self._item(self.rss, "rss-score", metadata={"author": "Ada"})
        social_item = self._item(
            self.telegram,
            "tg-score",
            source_url="https://t.me/chan/3",
            metadata={"author": "Chan"},
        )
        rss_score = score_item(rss_item, now=now, max_weight=1.0, cluster_sizes={})
        social_score = score_item(social_item, now=now, max_weight=1.0, cluster_sizes={})
        self.assertGreater(rss_score, 0.5)
        self.assertAlmostEqual(rss_score, social_score, places=2)

    def test_social_views_add_a_bounded_lift(self):
        now = timezone.now()
        quiet = self._item(self.telegram, "tg-quiet", source_url="https://t.me/chan/4")
        loud = self._item(
            self.telegram,
            "tg-loud",
            source_url="https://t.me/chan/5",
            metadata={"views": 50000, "likes": 200, "assets": [{"url": "https://cdn.example.com/x.png", "type": "image"}]},
        )
        quiet_score = score_item(quiet, now=now, max_weight=1.0, cluster_sizes={})
        loud_score = score_item(loud, now=now, max_weight=1.0, cluster_sizes={})
        self.assertGreater(loud_score, quiet_score)
        self.assertLess(loud_score - quiet_score, 0.35)

    def test_cluster_cap_and_usage_limit_slim_the_slate(self):
        group = RawContentGroup.objects.create(label="Same story")
        items = [
            self._item(self.rss, f"cluster-{index}", group=group, title=f"Story part {index}")
            for index in range(4)
        ]
        ContentUsage.objects.create(
            raw_item=items[0],
            publisher_account=self.account,
            run_id="already-used",
        )
        slate = build_candidate_slate()
        slate_ids = {item.pk for item in slate}
        self.assertNotIn(items[0].pk, slate_ids)
        clustered = [item for item in slate if item.group_id == group.pk]
        self.assertLessEqual(len(clustered), 2)

    @override_settings(SYNTHESIS_MAX_DRAFTS_PER_RUN=1)
    def test_synthesize_pending_records_usage_without_deleting_items(self):
        item = self._item(self.rss, "rss-synth", title="Project launch", body="Acme shipped version 2.")

        def fake_complete(prompt, schema):
            if schema.__name__ == "Step1Schema":
                return {"best": "Acme shipped version 2.", "sources": [str(item.pk)]}
            if schema.__name__ == "Step2Schema":
                return {
                    "post": "Acme shipped version 2.",
                    "source": [str(item.pk)],
                    "actions": {
                        "forward_or_repost": {"eligible": False, "platform_origin": "other", "ref": None},
                        "image": {"eligible": False, "url": None},
                        "video": {"eligible": False, "url": None},
                        "link": {"eligible": False, "url": None},
                    },
                }
            return {
                "completed_text": "Acme shipped version 2.",
                "source": [str(item.pk)],
                "final_action": {"type": "none", "value": None},
            }

        with patch("apps.studio.services.complete_with_fallback", side_effect=fake_complete):
            created = synthesize_pending()
        self.assertEqual(created, 1)
        self.assertTrue(RawContentItem.objects.filter(pk=item.pk).exists())
        self.assertEqual(DraftBundle.objects.count(), 1)
        self.assertEqual(ContentUsage.objects.filter(raw_item=item).count(), 1)
        self.assertEqual(build_candidate_slate(), [])
