from unittest.mock import patch

from django.test import TestCase

from apps.core.schema_builder import Step1Schema
from apps.ingestion.models import RawContentGroup, RawContentItem, SourceConfig
from apps.publishing.models import PublisherAccount
from apps.studio.models import AIProviderConfig, DraftBundle, DraftVariant, PublisherFormNote
from apps.studio.services import create_drafts_for_group
from apps.studio.synthesis import (
    choose_final_action,
    choose_reaction,
    drop_chatter,
    parse_reactions,
    parse_tags,
    run_step1,
    run_step2,
    sanitize_step2,
)


class SynthesisPipelineTests(TestCase):
    def setUp(self):
        self.source = SourceConfig.objects.create(
            name="Feed",
            plugin_name="rss",
            config={"feed_url": "https://example.com/feed.xml"},
        )
        self.group = RawContentGroup.objects.create(source=self.source)
        self.first = RawContentItem.objects.create(
            source=self.source,
            group=self.group,
            external_id="a",
            source_url="https://example.com/a",
            title="Minor chatter",
            body="hello?",
            content_hash="hash-a",
        )
        self.second = RawContentItem.objects.create(
            source=self.source,
            group=self.group,
            external_id="b",
            source_url="https://example.com/b",
            title="Project launch",
            body="Acme shipped version 2.",
            content_hash="hash-b",
            metadata={
                "image_url": "https://cdn.example.com/acme.png",
                "platform_origin": "other",
            },
        )
        self.telegram = PublisherAccount.objects.create(
            plugin_type="telegram",
            account_key="tg_main",
            format_profile="short_post",
            char_limit=400,
            credentials={"bot_token": "t", "chat_id": "@c"},
        )
        self.x_account = PublisherAccount.objects.create(
            plugin_type="x",
            account_key="x_main",
            format_profile="short_post",
            char_limit=280,
            credentials={"client_id": "cid", "access_token": "tok"},
        )
        AIProviderConfig.objects.create(
            name="Fake",
            plugin_name="grok",
            config={"api_key": "k"},
            priority=1,
        )
        PublisherFormNote.objects.update_or_create(
            plugin_type="telegram",
            defaults={
                "note": "HTML allowed",
                "reaction": "Keep the source reaction.",
                "tone": "Direct.",
                "tags": "ethiopia, news",
            },
        )
        PublisherFormNote.objects.update_or_create(
            plugin_type="x",
            defaults={
                "note": "Plain text",
                "reaction": "Keep the source reaction.",
                "tone": "Compact.",
                "tags": "ethiopia",
            },
        )

    def test_pipeline_runs_two_shared_steps_then_one_step_per_publisher(self):
        calls = []

        def fake_complete(prompt, schema):
            calls.append(schema.__name__)
            if schema.__name__ == "Step1Schema":
                self.assertIn("STEP 1", prompt)
                self.assertIn("Eliminate chatter first", prompt)
                self.assertIn("+40 to +50", prompt)
                self.assertIn("external_sources", prompt)
                self.assertIn("PROFILE NOTE TAGS: #ethiopia #news", prompt)
                self.assertIn("Generate additional tags", prompt)
                self.assertNotIn(f"RAW ITEM ID: {self.first.pk}", prompt)
                self.assertIn(f"RAW ITEM ID: {self.second.pk}", prompt)
                return {
                    "best": "Acme shipped version 2.",
                    "sources": [str(self.second.pk)],
                    "external_sources": [
                        "https://www.bbc.com/news/acme-launch",
                        "https://cdn.example.com/acme.png",
                    ],
                    "tags": ["Acme", "ethiopia"],
                }
            if schema.__name__ == "Step2Schema":
                self.assertIn("STEP 2", prompt)
                self.assertIn("https://www.bbc.com/news/acme-launch", prompt)
                self.assertIn("REQUIRED TAGS: #ethiopia #news #Acme", prompt)
                self.assertNotIn(str(self.first.pk), prompt.split("SELECTED SOURCE ITEMS:")[-1])
                return {
                    "post": "Acme shipped version 2.",
                    "source": [str(self.second.pk)],
                    "actions": {
                        "forward_or_repost": {
                            "eligible": False,
                            "platform_origin": "other",
                            "ref": None,
                        },
                        "image": {"eligible": True, "url": "https://cdn.example.com/acme.png"},
                        "video": {"eligible": False, "url": None},
                        "link": {"eligible": True, "url": "https://example.com/b"},
                    },
                }
            if schema.__name__ == "Step3Schema":
                self.assertIn("STEP 3", prompt)
                publisher = "telegram" if "telegram" in prompt else "x"
                self.assertIn("REQUIRED TAGS:", prompt)
                return {
                    "completed_text": f"{publisher}: Acme shipped version 2.",
                    "source": [str(self.second.pk)],
                    "final_action": {"type": "image", "value": "https://cdn.example.com/acme.png"},
                }
            raise AssertionError(schema.__name__)

        with patch("apps.studio.services.complete_with_fallback", side_effect=fake_complete):
            bundles = create_drafts_for_group([self.first, self.second], self.group)

        self.assertEqual(calls, ["Step1Schema", "Step2Schema", "Step3Schema", "Step3Schema"])
        self.assertEqual(len(bundles), 1)
        bundle = DraftBundle.objects.get()
        self.assertEqual(bundle.selected_item_id, self.second.id)
        variants = list(bundle.variants.order_by("id"))
        self.assertEqual(len(variants), 2)
        self.assertEqual({variant.status for variant in variants}, {DraftVariant.Status.PENDING})
        self.assertEqual(variants[0].asset_kind, "image")
        self.assertEqual(variants[0].asset_url, "https://cdn.example.com/acme.png")
        self.assertTrue(variants[0].body.startswith("telegram:") or variants[0].body.startswith("x:"))
        for variant in variants:
            self.assertIn("#ethiopia", variant.body)
            self.assertIn("#news", variant.body)
            self.assertIn("#Acme", variant.body)

    def test_invented_media_urls_are_dropped(self):
        cleaned = sanitize_step2(
            {
                "post": "Hello",
                "source": [str(self.second.pk)],
                "actions": {
                    "forward_or_repost": {"eligible": True, "platform_origin": "other", "ref": "made-up"},
                    "image": {"eligible": True, "url": "https://invented.example/x.png"},
                    "video": {"eligible": False, "url": None},
                    "link": {"eligible": True, "url": "https://example.com/b"},
                },
            },
            [self.second],
            [str(self.second.pk)],
        )
        self.assertFalse(cleaned["actions"]["image"]["eligible"])
        self.assertIsNone(cleaned["actions"]["image"]["url"])
        self.assertTrue(cleaned["actions"]["link"]["eligible"])

    def test_action_priority_prefers_image_over_link(self):
        action = choose_final_action(
            {
                "actions": {
                    "forward_or_repost": {"eligible": False, "platform_origin": "other", "ref": None},
                    "image": {"eligible": True, "url": "https://cdn.example.com/acme.png"},
                    "video": {"eligible": False, "url": None},
                    "link": {"eligible": True, "url": "https://example.com/b"},
                }
            },
            "telegram",
            {"type": "link", "value": "https://example.com/b"},
        )
        self.assertEqual(action["type"], "image")

    def test_comma_separated_reactions_are_parsed(self):
        self.assertEqual(
            parse_reactions("Crazy, oh happy, fun, i love it , i knew it"),
            ["Crazy", "oh happy", "fun", "i love it", "i knew it"],
        )

    def test_step1_schema_defaults_external_sources(self):
        parsed = Step1Schema.model_validate({"best": "Acme shipped version 2.", "sources": ["2"]})
        self.assertEqual(parsed.external_sources, [])
        self.assertEqual(parsed.tags, [])

    def test_profile_and_generated_tags_are_parsed(self):
        self.assertEqual(parse_tags("#Ethiopia, news ai"), ["Ethiopia", "news", "ai"])

    def test_chatter_is_dropped_before_step1_scoring(self):
        kept = drop_chatter([self.first, self.second])
        self.assertEqual([item.pk for item in kept], [self.second.pk])

    def test_step1_returns_all_external_sources_without_ranking(self):
        def fake_complete(prompt, schema):
            return {
                "best": "Acme shipped version 2.",
                "sources": [str(self.second.pk)],
                "external_sources": [
                    "https://www.youtube.com/watch?v=acme",
                    "[BBC](https://www.bbc.com/news/acme-launch)",
                    "https://www.youtube.com/watch?v=acme",
                    "not-a-url",
                ],
            }

        step1, prompt = run_step1([self.first, self.second], fake_complete)
        self.assertIn("Score each surviving candidate", prompt)
        self.assertEqual(
            step1["external_sources"],
            [
                "https://www.youtube.com/watch?v=acme",
                "https://www.bbc.com/news/acme-launch",
            ],
        )
        self.assertEqual(step1["tags"], [])

    def test_step1_keeps_generated_tags_that_are_not_in_profile_notes(self):
        def fake_complete(prompt, schema):
            return {
                "best": "Acme shipped version 2.",
                "sources": [str(self.second.pk)],
                "external_sources": [],
                "tags": ["#Acme", "ethiopia", "Launch"],
            }

        step1, prompt = run_step1([self.second], fake_complete)
        self.assertIn("PROFILE NOTE TAGS: #ethiopia #news", prompt)
        self.assertEqual(step1["tags"], ["Acme", "Launch"])

    def test_step2_adds_profile_and_step1_tags_to_the_post(self):
        def fake_complete(prompt, schema):
            self.assertIn("REQUIRED TAGS: #ethiopia #news #Acme", prompt)
            return {
                "post": "Acme shipped version 2.",
                "source": [str(self.second.pk)],
                "actions": {
                    "forward_or_repost": {"eligible": False, "platform_origin": "other", "ref": None},
                    "image": {"eligible": False, "url": None},
                    "video": {"eligible": False, "url": None},
                    "link": {"eligible": False, "url": None},
                },
            }

        step2, _prompt = run_step2(
            {
                "best": "Acme shipped version 2.",
                "sources": [str(self.second.pk)],
                "external_sources": [],
                "tags": ["Acme"],
            },
            [self.second],
            fake_complete,
        )
        self.assertEqual(step2["tags"], ["ethiopia", "news", "Acme"])
        self.assertIn("#ethiopia", step2["post"])
        self.assertIn("#news", step2["post"])
        self.assertIn("#Acme", step2["post"])

    def test_step2_can_use_step1_external_source_urls(self):
        cleaned = sanitize_step2(
            {
                "post": "Hello",
                "source": [str(self.second.pk)],
                "actions": {
                    "forward_or_repost": {"eligible": False, "platform_origin": "other", "ref": None},
                    "image": {"eligible": True, "url": "https://www.bbc.com/news/acme.png"},
                    "video": {"eligible": False, "url": None},
                    "link": {"eligible": False, "url": None},
                },
            },
            [self.second],
            [str(self.second.pk)],
            extra_urls=["https://www.bbc.com/news/acme.png"],
        )
        self.assertTrue(cleaned["actions"]["image"]["eligible"])
        self.assertEqual(cleaned["actions"]["image"]["url"], "https://www.bbc.com/news/acme.png")

    def test_one_reaction_is_chosen_to_fit_the_post(self):
        options = "Crazy, oh happy, fun, i love it, i knew it"
        surprise = choose_reaction(options, "Regulators blocked the launch after an unexpected refusal.")
        launch = choose_reaction(options, "Acme shipped version 2 and the public release is live.")
        self.assertEqual(surprise, "Crazy")
        self.assertEqual(launch, "oh happy")
        self.assertNotIn(",", surprise)
        self.assertNotIn(",", launch)
