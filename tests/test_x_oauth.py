import base64
import hashlib
from unittest.mock import patch

from django.test import TestCase

from apps.publishing.models import PublisherAccount, XOAuthAttempt
from apps.publishing.x_oauth_flow import finish_x_oauth, redirect_uri_for_request, start_x_oauth
from plugins.publishers.x_oauth import generate_pkce_pair, has_media_permission, refresh_access_token
from plugins.publishers.x_pub import _media_error, normalize_media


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
        url = start_x_oauth(account, redirect_uri="https://content.natiman.dev/oauth/x/callback/")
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
                "scope": "tweet.read tweet.write users.read offline.access media",
            },
        ) as exchange:
            finish_x_oauth(state=attempt.state, code="abc")
        exchange.assert_called_once()
        account.refresh_from_db()
        self.assertEqual(account.credentials["access_token"], "access")
        self.assertEqual(account.credentials["refresh_token"], "refresh")
        self.assertIn("media", account.credentials["scope"])
        attempt.refresh_from_db()
        self.assertIsNotNone(attempt.completed_at)

    def test_connect_fails_when_media_scope_was_not_granted(self):
        account = PublisherAccount.objects.create(
            plugin_type="x",
            account_key="x_media",
            format_profile="short_post",
            char_limit=280,
            credentials={"client_id": "cid", "client_secret": "secret"},
        )
        start_x_oauth(account, redirect_uri="https://content.natiman.dev/oauth/x/callback/")
        attempt = XOAuthAttempt.objects.get(account=account)
        with patch(
            "apps.publishing.x_oauth_flow.exchange_code",
            return_value={
                "access_token": "access",
                "refresh_token": "refresh",
                "expires_at": "2026-12-31T00:00:00+00:00",
                "scope": "tweet.read tweet.write users.read offline.access",
            },
        ):
            with self.assertRaises(ValueError) as caught:
                finish_x_oauth(state=attempt.state, code="abc")
        self.assertIn("media upload permission", str(caught.exception))
        account.refresh_from_db()
        self.assertFalse(account.credentials.get("access_token"))

    def test_media_error_only_asks_reconnect_when_media_scope_is_missing(self):
        class FakeResponse:
            def __init__(self, payload, status_code=403):
                self._payload = payload
                self.status_code = status_code

            def json(self):
                return self._payload

        missing = _media_error(
            FakeResponse(
                {
                    "title": "Forbidden",
                    "detail": "Your client app is not configured with the appropriate oauth2 scopes.",
                    "type": "https://api.x.com/2/problems/missing-scopes",
                    "missing_scopes": ["media"],
                }
            )
        )
        self.assertIn("missing scopes: media", missing)
        self.assertIn("Reconnect the X account", missing)

        forbidden = _media_error(
            FakeResponse(
                {
                    "title": "Forbidden",
                    "detail": "Forbidden",
                    "type": "about:blank",
                }
            )
        )
        self.assertIn("Forbidden", forbidden)
        self.assertIn("about:blank", forbidden)
        self.assertNotIn("Reconnect the X account", forbidden)
        self.assertTrue(has_media_permission("tweet.write media.write"))
        self.assertFalse(has_media_permission("tweet.read tweet.write users.read"))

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
