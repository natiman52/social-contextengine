import tempfile
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from apps.ingestion.models import RawContentItem, SourceConfig
from apps.publishing.models import PublisherAccount
from apps.studio.models import AIProviderConfig, DraftBundle, DraftVariant


class DashboardApiTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("ops", password="pw")
        token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")

    def test_anonymous_cannot_access_summary(self):
        self.client.credentials()
        response = self.client.get("/api/dashboard/summary/")
        self.assertEqual(response.status_code, 401)

    def test_non_staff_can_access_summary(self):
        response = self.client.get("/api/dashboard/summary/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("pending_count", response.json())

    def test_login_returns_token(self):
        self.client.credentials()
        response = self.client.post("/api/auth/login/", {"username": "ops", "password": "pw"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("token", response.json())

    def test_add_rss_source(self):
        response = self.client.post(
            "/api/sources/",
            {
                "name": "Example",
                "plugin_name": "rss",
                "feed_url": "https://example.com/feed.xml",
                "interval": 120,
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        source = SourceConfig.objects.get(name="Example")
        self.assertEqual(source.plugin_name, "rss")
        self.assertEqual(source.config, {"feed_url": "https://example.com/feed.xml"})

    def test_rss_source_requires_a_feed_url(self):
        response = self.client.post(
            "/api/sources/",
            {
                "name": "Empty",
                "plugin_name": "rss",
                "interval": 300,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(SourceConfig.objects.filter(name="Empty").exists())

    def test_add_telegram_source_normalizes_channels(self):
        self.client.post(
            "/api/sources/",
            {
                "name": "TG",
                "plugin_name": "telegram",
                "channels": "https://t.me/durov, @telegram",
                "page_limit": 2,
                "interval": 300,
                "is_active": True,
            },
            format="json",
        )
        source = SourceConfig.objects.get(name="TG")
        self.assertEqual(source.config["channels"], ["durov", "telegram"])
        self.assertEqual(source.config["page_limit"], 2)

    def test_add_account_hides_secret_in_list(self):
        self.client.post(
            "/api/accounts/",
            {
                "account_key": "tg_main",
                "plugin_type": "telegram",
                "format_profile": "short_post",
                "char_limit": 4096,
                "bot_token": "super-secret-token",
                "api_id": "12345",
                "api_hash": "hash",
                "chat_id": "@channel",
                "is_active": True,
            },
            format="json",
        )
        response = self.client.get("/api/accounts/")
        payload = str(response.json())
        self.assertIn("tg_main", payload)
        self.assertNotIn("super-secret-token", payload)
        account = PublisherAccount.objects.get(account_key="tg_main")
        self.assertEqual(account.credentials["bot_token"], "super-secret-token")

    def test_duplicate_account_key_is_rejected(self):
        PublisherAccount.objects.create(
            plugin_type="x",
            account_key="taken",
            format_profile="short_post",
            char_limit=280,
            credentials={"client_id": "k"},
        )
        response = self.client.post(
            "/api/accounts/",
            {
                "account_key": "taken",
                "plugin_type": "telegram",
                "format_profile": "short_post",
                "char_limit": 100,
                "bot_token": "env:TG_BOT_TOKEN",
                "chat_id": "@channel",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(PublisherAccount.objects.filter(account_key="taken").count(), 1)

    def test_add_provider(self):
        self.client.post(
            "/api/providers/",
            {
                "name": "Grok",
                "plugin_name": "grok",
                "api_key": "env:GROK_API_KEY",
                "model": "grok-4-latest",
                "base_url": "https://api.x.ai/v1",
                "priority": 10,
                "is_active": True,
            },
            format="json",
        )
        provider = AIProviderConfig.objects.get(name="Grok")
        self.assertEqual(provider.plugin_name, "grok")
        self.assertEqual(provider.priority, 10)

    def test_edit_source_account_and_provider(self):
        source = SourceConfig.objects.create(
            name="Feed",
            plugin_name="rss",
            config={"feed_url": "https://example.com/feed.xml"},
            interval=300,
            is_active=True,
        )
        source_response = self.client.patch(
            f"/api/sources/{source.pk}/",
            {
                "name": "Updated feed",
                "plugin_name": "rss",
                "feed_url": "https://example.com/new.xml",
                "interval": 180,
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(source_response.status_code, 200)
        source.refresh_from_db()
        self.assertEqual(source.name, "Updated feed")
        self.assertEqual(source.config["feed_url"], "https://example.com/new.xml")
        self.assertEqual(source.interval, 180)

        account = PublisherAccount.objects.create(
            plugin_type="telegram",
            account_key="tg_edit",
            format_profile="short_post",
            char_limit=280,
            credentials={"chat_id": "@old", "bot_token": "keep-me"},
        )
        account_response = self.client.patch(
            f"/api/accounts/{account.pk}/",
            {
                "account_key": "tg_edit",
                "plugin_type": "telegram",
                "format_profile": "short_post",
                "char_limit": 400,
                "chat_id": "@new",
                "is_active": True,
                "auto_publish": False,
            },
            format="json",
        )
        self.assertEqual(account_response.status_code, 200)
        account.refresh_from_db()
        self.assertEqual(account.char_limit, 400)
        self.assertEqual(account.credentials["chat_id"], "@new")
        self.assertEqual(account.credentials["bot_token"], "keep-me")

        provider = AIProviderConfig.objects.create(
            name="Grok",
            plugin_name="grok",
            config={"api_key": "keep-key", "model": "old"},
            priority=10,
        )
        provider_response = self.client.patch(
            f"/api/providers/{provider.pk}/",
            {
                "name": "Grok main",
                "plugin_name": "grok",
                "model": "grok-4-latest",
                "priority": 5,
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(provider_response.status_code, 200)
        provider.refresh_from_db()
        self.assertEqual(provider.name, "Grok main")
        self.assertEqual(provider.priority, 5)
        self.assertEqual(provider.config["api_key"], "keep-key")
        self.assertEqual(provider.config["model"], "grok-4-latest")

    def test_create_manual_draft_and_publish_now(self):
        account = PublisherAccount.objects.create(
            plugin_type="telegram",
            account_key="tg_manual",
            format_profile="short_post",
            char_limit=280,
            credentials={"bot_token": "t", "chat_id": "@c"},
        )
        created = self.client.post(
            "/api/drafts/",
            {
                "body": "Manual draft with enough text to meet the minimum length required before approval.",
                "account_ids": [account.pk],
            },
            format="json",
        )
        self.assertEqual(created.status_code, 201)
        bundle = DraftBundle.objects.get(pk=created.json()["id"])
        variant = bundle.variants.get()
        self.assertEqual(variant.status, DraftVariant.Status.PENDING)
        self.assertEqual(variant.publisher_account_id, account.pk)

        with patch("apps.studio.services.publish_variant.delay") as delay:
            with self.captureOnCommitCallbacks(execute=True):
                published = self.client.post(
                    "/api/drafts/",
                    {
                        "body": "Instant post with enough text to meet the minimum length required before approval.",
                        "account_ids": [account.pk],
                        "publish": True,
                    },
                    format="json",
                )
        self.assertEqual(published.status_code, 201)
        delay.assert_called_once()

    def test_pause_source(self):
        source = SourceConfig.objects.create(
            name="Feed",
            plugin_name="rss",
            config={"feed_url": "https://example.com/feed.xml"},
            is_active=True,
        )
        self.client.patch(f"/api/sources/{source.pk}/", {"is_active": False}, format="json")
        source.refresh_from_db()
        self.assertFalse(source.is_active)

    @patch("apps.studio.services.publish_variant.delay")
    def test_allow_saves_text_and_queues_publish(self, delay):
        account = PublisherAccount.objects.create(
            plugin_type="telegram",
            account_key="tg_main",
            format_profile="short_post",
            char_limit=280,
            credentials={"bot_token": "t", "chat_id": "@c"},
        )
        bundle = DraftBundle.objects.create()
        variant = DraftVariant.objects.create(
            bundle=bundle,
            publisher_account=account,
            format_profile="short_post",
            body="Old",
        )
        self.client.patch(
            f"/api/drafts/{bundle.pk}/variants/{variant.pk}/",
            {"body": "Updated post with enough text to meet the minimum length required before this draft can be approved."},
            format="json",
        )
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(f"/api/drafts/{bundle.pk}/approve/")
        self.assertEqual(response.status_code, 200)
        variant.refresh_from_db()
        self.assertEqual(variant.status, DraftVariant.Status.PENDING)
        self.assertEqual(
            variant.body,
            "Updated post with enough text to meet the minimum length required before this draft can be approved.",
        )
        delay.assert_called_once_with(variant.pk, account.pk)

    @patch("apps.studio.services.publish_variant.delay")
    def test_over_limit_text_is_not_allowed(self, delay):
        account = PublisherAccount.objects.create(
            plugin_type="x",
            account_key="x_main",
            format_profile="short_post",
            char_limit=5,
            credentials={"client_id": "k"},
        )
        bundle = DraftBundle.objects.create()
        variant = DraftVariant.objects.create(
            bundle=bundle,
            publisher_account=account,
            format_profile="short_post",
            body="Hi",
        )
        self.client.patch(
            f"/api/drafts/{bundle.pk}/variants/{variant.pk}/",
            {"body": "too long"},
            format="json",
        )
        response = self.client.post(f"/api/drafts/{bundle.pk}/approve/")
        self.assertEqual(response.status_code, 400)
        variant.refresh_from_db()
        self.assertEqual(variant.status, DraftVariant.Status.PENDING)
        delay.assert_not_called()

    @patch("apps.studio.services.publish_variant.delay")
    def test_short_text_without_asset_is_not_allowed(self, delay):
        account = PublisherAccount.objects.create(
            plugin_type="telegram",
            account_key="tg_short",
            format_profile="short_post",
            char_limit=280,
            credentials={"bot_token": "t", "chat_id": "@c"},
        )
        bundle = DraftBundle.objects.create()
        DraftVariant.objects.create(
            bundle=bundle,
            publisher_account=account,
            format_profile="short_post",
            body="Too short.",
        )
        response = self.client.post(f"/api/drafts/{bundle.pk}/approve/")
        self.assertEqual(response.status_code, 400)
        delay.assert_not_called()

    @patch("apps.studio.services.publish_variant.delay")
    def test_short_text_with_asset_can_be_allowed(self, delay):
        account = PublisherAccount.objects.create(
            plugin_type="telegram",
            account_key="tg_asset",
            format_profile="short_post",
            char_limit=280,
            credentials={"bot_token": "t", "chat_id": "@c"},
        )
        bundle = DraftBundle.objects.create()
        variant = DraftVariant.objects.create(
            bundle=bundle,
            publisher_account=account,
            format_profile="short_post",
            body="Launch day.",
            asset_kind=DraftVariant.AssetKind.IMAGE,
            asset_url="https://cdn.example.com/launch.png",
        )
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(f"/api/drafts/{bundle.pk}/approve/")
        self.assertEqual(response.status_code, 200)
        delay.assert_called_once_with(variant.pk, account.pk)

    def test_pending_variant_can_attach_replace_and_remove_media(self):
        account = PublisherAccount.objects.create(
            plugin_type="telegram",
            account_key="tg_media",
            format_profile="short_post",
            char_limit=280,
            credentials={"bot_token": "t", "chat_id": "@c"},
        )
        bundle = DraftBundle.objects.create()
        variant = DraftVariant.objects.create(
            bundle=bundle,
            publisher_account=account,
            format_profile="short_post",
            body="Launch day.",
        )
        attach = self.client.patch(
            f"/api/drafts/{bundle.pk}/variants/{variant.pk}/",
            {
                "body": "Launch day.",
                "asset_kind": "image",
                "asset_url": "https://cdn.example.com/launch.png",
            },
            format="json",
        )
        self.assertEqual(attach.status_code, 200)
        variant.refresh_from_db()
        self.assertEqual(variant.asset_kind, DraftVariant.AssetKind.IMAGE)
        self.assertEqual(variant.asset_url, "https://cdn.example.com/launch.png")
        self.assertEqual(variant.media_payload()["kind"], "image")
        self.assertEqual(variant.media_payload()["url"], "https://cdn.example.com/launch.png")

        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                upload = SimpleUploadedFile(
                    "clip.mp4",
                    b"fake-video-bytes",
                    content_type="video/mp4",
                )
                replace = self.client.patch(
                    f"/api/drafts/{bundle.pk}/variants/{variant.pk}/",
                    {"body": "Launch day.", "asset_file": upload},
                    format="multipart",
                )
                self.assertEqual(replace.status_code, 200)
                variant.refresh_from_db()
                self.assertEqual(variant.asset_kind, DraftVariant.AssetKind.VIDEO)
                self.assertIn("/media/drafts/", variant.asset_url)
                self.assertEqual(variant.media_payload()["kind"], "video")
                self.assertEqual(variant.media_payload()["url"], variant.asset_url)

        remove = self.client.patch(
            f"/api/drafts/{bundle.pk}/variants/{variant.pk}/",
            {"body": "Launch day with enough text to stand without an attached asset."},
            format="json",
        )
        self.assertEqual(remove.status_code, 200)
        clear = self.client.patch(
            f"/api/drafts/{bundle.pk}/variants/{variant.pk}/",
            {"clear_asset": True},
            format="json",
        )
        self.assertEqual(clear.status_code, 200)
        variant.refresh_from_db()
        self.assertEqual(variant.asset_kind, DraftVariant.AssetKind.NONE)
        self.assertEqual(variant.asset_url, "")
        self.assertEqual(variant.media_payload()["kind"], "none")
        self.assertEqual(variant.media_payload()["url"], "")

    def test_drafts_list_honors_limit_and_offset(self):
        account = PublisherAccount.objects.create(
            plugin_type="telegram",
            account_key="tg_page",
            format_profile="short_post",
            char_limit=100,
            credentials={"bot_token": "t", "chat_id": "@c"},
        )
        bundles = []
        for index in range(5):
            bundle = DraftBundle.objects.create()
            DraftVariant.objects.create(
                bundle=bundle,
                publisher_account=account,
                format_profile="short_post",
                body=f"Post {index}",
            )
            bundles.append(bundle)
        newest_first = list(reversed(bundles))
        first_page = self.client.get("/api/drafts/?status=PENDING&limit=2&offset=0")
        second_page = self.client.get("/api/drafts/?status=PENDING&limit=2&offset=2")
        self.assertEqual(first_page.status_code, 200)
        self.assertEqual(second_page.status_code, 200)
        self.assertEqual([item["id"] for item in first_page.json()], [newest_first[0].id, newest_first[1].id])
        self.assertEqual([item["id"] for item in second_page.json()], [newest_first[2].id, newest_first[3].id])

    @patch("apps.studio.services.publish_variant.delay")
    def test_allow_one_variant_leaves_the_other_pending(self, delay):
        telegram = PublisherAccount.objects.create(
            plugin_type="telegram",
            account_key="tg_one",
            format_profile="short_post",
            char_limit=280,
            credentials={"bot_token": "t", "chat_id": "@c"},
        )
        x_account = PublisherAccount.objects.create(
            plugin_type="x",
            account_key="x_one",
            format_profile="short_post",
            char_limit=280,
            credentials={"client_id": "k"},
        )
        bundle = DraftBundle.objects.create()
        first = DraftVariant.objects.create(
            bundle=bundle,
            publisher_account=telegram,
            format_profile="short_post",
            body="Telegram draft with enough text to meet the minimum length required before approval.",
        )
        second = DraftVariant.objects.create(
            bundle=bundle,
            publisher_account=x_account,
            format_profile="short_post",
            body="X draft with enough text to meet the minimum length required before it can be approved.",
        )
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(f"/api/drafts/{bundle.pk}/variants/{first.pk}/approve/")
        self.assertEqual(response.status_code, 200)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.status, DraftVariant.Status.PENDING)
        self.assertEqual(second.status, DraftVariant.Status.PENDING)
        delay.assert_called_once_with(first.pk, telegram.pk)

        reject = self.client.post(f"/api/drafts/{bundle.pk}/variants/{second.pk}/reject/")
        self.assertEqual(reject.status_code, 200)
        second.refresh_from_db()
        first.refresh_from_db()
        self.assertEqual(second.status, DraftVariant.Status.REJECTED)
        self.assertEqual(first.status, DraftVariant.Status.PENDING)

    def test_add_x_source_from_users_and_tags(self):
        response = self.client.post(
            "/api/sources/",
            {
                "name": "X watch",
                "plugin_name": "x",
                "users": "@bbcnews, https://x.com/reuters",
                "tags": "#ethiopia, ai",
                "bearer_token": "env:X_BEARER_TOKEN",
                "interval": 300,
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        source = SourceConfig.objects.get(name="X watch")
        self.assertEqual(source.plugin_name, "x")
        self.assertEqual(source.config["users"], ["bbcnews", "reuters"])
        self.assertEqual(source.config["tags"], ["ethiopia", "ai"])
        self.assertEqual(source.config["bearer_token"], "env:X_BEARER_TOKEN")

    def test_reject_bundle(self):
        account = PublisherAccount.objects.create(
            plugin_type="telegram",
            account_key="tg_main",
            format_profile="short_post",
            char_limit=100,
            credentials={"bot_token": "t", "chat_id": "@c"},
        )
        bundle = DraftBundle.objects.create()
        variant = DraftVariant.objects.create(
            bundle=bundle,
            publisher_account=account,
            format_profile="short_post",
            body="Hello",
        )
        self.client.post(f"/api/drafts/{bundle.pk}/reject/")
        variant.refresh_from_db()
        self.assertEqual(variant.status, DraftVariant.Status.REJECTED)

    @patch("apps.ingestion.tasks.poll_all_sources.delay")
    def test_pull_sources_is_queued(self, delay):
        response = self.client.post("/api/ingestion/run/")
        self.assertEqual(response.status_code, 202)
        delay.assert_called_once_with(force=True)

    def test_draft_detail_returns_all_variants_and_selected_item_first(self):
        source = SourceConfig.objects.create(
            name="News",
            plugin_name="rss",
            config={"feed_url": "https://example.com/feed.xml"},
        )
        other_item = RawContentItem.objects.create(
            source=source,
            external_id="item-1",
            source_url="https://example.com/1",
            title="Other item",
            content_hash="hash-detail-1",
        )
        selected_item = RawContentItem.objects.create(
            source=source,
            external_id="item-2",
            source_url="https://example.com/2",
            title="Selected item",
            content_hash="hash-detail-2",
        )
        tg = PublisherAccount.objects.create(
            plugin_type="telegram",
            account_key="tg_detail",
            format_profile="short_post",
            char_limit=4096,
            credentials={"bot_token": "t", "chat_id": "@c"},
        )
        x_acc = PublisherAccount.objects.create(
            plugin_type="x",
            account_key="x_detail",
            format_profile="short_post",
            char_limit=280,
            credentials={"client_id": "k"},
        )
        bundle = DraftBundle.objects.create(selected_item=selected_item)
        bundle.raw_items.add(other_item, selected_item)
        DraftVariant.objects.create(
            bundle=bundle,
            publisher_account=tg,
            format_profile="short_post",
            body="Telegram draft body",
        )
        DraftVariant.objects.create(
            bundle=bundle,
            publisher_account=x_acc,
            format_profile="short_post",
            body="X draft body",
            status=DraftVariant.Status.PUBLISHED,
        )

        response = self.client.get(f"/api/drafts/{bundle.pk}/")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["id"], bundle.pk)
        self.assertEqual(payload["selected_item_id"], selected_item.pk)
        self.assertEqual(len(payload["variants"]), 2)
        self.assertEqual(
            {v["publisher_account_key"] for v in payload["variants"]},
            {"tg_detail", "x_detail"},
        )
        self.assertEqual(payload["preview_items"][0]["id"], selected_item.pk)

    def test_draft_detail_returns_404_when_missing(self):
        response = self.client.get("/api/drafts/999999/")
        self.assertEqual(response.status_code, 404)

    def test_raw_content_item_can_be_deleted_in_django_admin(self):
        admin_user = User.objects.create_superuser("admin", "admin@example.com", "pw")
        source = SourceConfig.objects.create(
            name="Admin Feed",
            plugin_name="rss",
            config={"feed_url": "https://example.com/admin.xml"},
        )
        item = RawContentItem.objects.create(
            source=source,
            external_id="del-1",
            source_url="https://example.com/del-1",
            title="Deletable item",
            content_hash="hash-admin-del-1",
        )
        self.client.credentials()
        self.client.force_login(admin_user)

        delete_url = reverse("admin:ingestion_rawcontentitem_delete", args=[item.pk])
        confirm_page = self.client.get(delete_url)
        self.assertEqual(confirm_page.status_code, 200)

        delete_response = self.client.post(delete_url, {"post": "yes"})
        self.assertEqual(delete_response.status_code, 302)
        self.assertFalse(RawContentItem.objects.filter(pk=item.pk).exists())