import base64
import hashlib
from unittest.mock import patch

from django.test import TestCase

from apps.publishing.models import PublisherAccount, XOAuthAttempt
from apps.publishing.x_oauth_flow import finish_x_oauth, start_x_oauth
from plugins.publishers.x_oauth import generate_pkce_pair, refresh_access_token
from plugins.publishers.x_pub import normalize_media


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
        url = start_x_oauth(account, redirect_uri="http://content.natiman.dev/oauth/x/callback/")
        self.assertIn("code_challenge_method=S256", url)
        self.assertIn("client_id=cid", url)
        self.assertNotIn("media.write", url)
        self.assertRegex(url, r"(?:^|[+%20])media(?:&|$)")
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

    def test_refresh_rejection_asks_to_reconnect(self):
        class FakeResponse:
            status_code = 400

            def json(self):
                return {
                    "error": "invalid_request",
                    "error_description": "Value passed for the token was invalid.",
                }

        with patch("httpx.post", return_value=FakeResponse()):
            with self.assertRaises(ValueError) as caught:
                refresh_access_token(
                    refresh_token="bad",
                    client_id="cid",
                    client_secret="secret",
                )
        self.assertIn("Reconnect the X account", str(caught.exception))
        self.assertIn("Value passed for the token was invalid.", str(caught.exception))

    def test_normalize_media_adds_jpeg_type_and_extension(self):
        content_type, filename = normalize_media(b"\xff\xd8\xff\x00", "application/octet-stream", "asset")
        self.assertEqual(content_type, "image/jpeg")
        self.assertEqual(filename, "asset.jpg")
