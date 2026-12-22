from unittest.mock import patch

from django.contrib.auth.models import User
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from apps.publishing.models import PublisherAccount, TelegramLoginAttempt


class TelegramLoginApiTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("ops", password="pw")
        token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
        self.account = PublisherAccount.objects.create(
            plugin_type="telegram",
            account_key="telegram",
            format_profile="telegram_post",
            char_limit=4096,
            credentials={"chat_id": "@dest", "api_id": "1", "api_hash": "hash"},
        )

    @patch("apps.publishing.telegram_login_flow.start_userbot_login")
    def test_start_login_creates_attempt(self, start_login):
        start_login.return_value = {"session_string": "partial", "phone_code_hash": "abc"}
        response = self.client.post(
            f"/api/accounts/{self.account.id}/telegram/login/start/",
            {"phone": "+251900000000"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["needs_code"])
        attempt = TelegramLoginAttempt.objects.get(pk=response.json()["attempt_id"])
        self.assertEqual(attempt.phone, "+251900000000")
        self.assertEqual(attempt.payload["session_string"], "partial")

    @patch("apps.publishing.telegram_login_flow.confirm_userbot_login")
    def test_confirm_login_stores_session(self, confirm_login):
        attempt = TelegramLoginAttempt.objects.create(
            account=self.account,
            phone="+251900000000",
            phone_code_hash="abc",
            payload={"session_string": "partial", "api_id": "1", "api_hash": "hash"},
        )
        confirm_login.return_value = {
            "needs_password": False,
            "session_string": "final-session",
            "label": "nati",
        }
        response = self.client.post(
            f"/api/accounts/{self.account.id}/telegram/login/confirm/",
            {"attempt_id": attempt.id, "code": "12345"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["connected"])
        self.account.refresh_from_db()
        self.assertEqual(self.account.credentials["session_string"], "final-session")
        listed = str(self.client.get("/api/accounts/").json())
        self.assertNotIn("final-session", listed)
