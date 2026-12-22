import base64
import hashlib
from unittest.mock import patch

from django.test import TestCase

from apps.publishing.models import PublisherAccount, XOAuthAttempt
from apps.publishing.x_oauth_flow import finish_x_oauth, start_x_oauth
from plugins.publishers.x_oauth import generate_pkce_pair


class XOAuthTests(TestCase):
    def test_pkce_challenge_is_s256(self):
        verifier, challenge = generate_pkce_pair()
        digest = hashlib.sha256(verifier.encode("ascii")).digest()
        expected = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
        self.assertEqual(challenge, expected)
        self.assertGreaterEqual(len(verifier), 43)

    def test_start_stores_verifier_and_finish_saves_tokens(self):
        account = PublisherAccount.objects.create(
            plugin_type="x",
            account_key="x_main",
            format_profile="short_post",
            char_limit=280,
            credentials={"client_id": "cid", "client_secret": "secret"},
        )
        url = start_x_oauth(account, redirect_uri="http://localhost:8005/oauth/x/callback/")
        self.assertIn("code_challenge_method=S256", url)
        self.assertIn("client_id=cid", url)
        attempt = XOAuthAttempt.objects.get(account=account)
        with patch(
            "apps.publishing.x_oauth_flow.exchange_code",
            return_value={
                "access_token": "access",
                "refresh_token": "refresh",
                "expires_at": "2026-12-31T00:00:00+00:00",
            },
        ) as exchange:
            finish_x_oauth(state=attempt.state, code="abc")
        exchange.assert_called_once()
        account.refresh_from_db()
        self.assertEqual(account.credentials["access_token"], "access")
        self.assertEqual(account.credentials["refresh_token"], "refresh")
        attempt.refresh_from_db()
        self.assertIsNotNone(attempt.completed_at)
