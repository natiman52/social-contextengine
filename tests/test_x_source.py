from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from plugins.sources.x_source import XSource, normalize_tag, normalize_username, tweet_to_item


class XSourceHelpersTests(SimpleTestCase):
    def test_usernames_and_tags_are_normalized(self):
        self.assertEqual(normalize_username("https://x.com/BBCNews"), "BBCNews")
        self.assertEqual(normalize_username("@reuters"), "reuters")
        self.assertEqual(normalize_tag("#Ethiopia"), "Ethiopia")
        self.assertEqual(normalize_tag("bad tag"), "")

    def test_tweet_payload_keeps_metrics_and_image(self):
        item = tweet_to_item(
            {
                "id": "11",
                "text": "Acme shipped version 2.",
                "author_id": "7",
                "created_at": "2026-12-22T12:00:00.000Z",
                "public_metrics": {
                    "impression_count": 90,
                    "like_count": 4,
                    "reply_count": 1,
                    "retweet_count": 2,
                },
                "attachments": {"media_keys": ["m1"]},
            },
            {"7": {"username": "acme"}},
            {"m1": {"type": "photo", "url": "https://pbs.example.com/acme.jpg"}},
        )
        self.assertEqual(item.external_id, "11")
        self.assertEqual(item.source_url, "https://x.com/acme/status/11")
        self.assertEqual(item.metadata["views"], 90)
        self.assertEqual(item.metadata["image_url"], "https://pbs.example.com/acme.jpg")
        self.assertEqual(item.metadata["platform_origin"], "x")


class XSourceFetchTests(SimpleTestCase):
    def test_fetch_reads_users_and_tags(self):
        user_lookup = MagicMock()
        user_lookup.status_code = 200
        user_lookup.json.return_value = {"data": {"id": "7", "username": "acme"}}
        user_lookup.raise_for_status = MagicMock()

        user_tweets = MagicMock()
        user_tweets.status_code = 200
        user_tweets.raise_for_status = MagicMock()
        user_tweets.json.return_value = {
            "data": [
                {
                    "id": "11",
                    "text": "From the watched user",
                    "author_id": "7",
                    "created_at": "2026-12-22T12:00:00.000Z",
                    "public_metrics": {"like_count": 3},
                }
            ],
            "includes": {"users": [{"id": "7", "username": "acme"}]},
        }

        tag_search = MagicMock()
        tag_search.status_code = 200
        tag_search.raise_for_status = MagicMock()
        tag_search.json.return_value = {
            "data": [
                {
                    "id": "22",
                    "text": "From a watched tag",
                    "author_id": "8",
                    "created_at": "2026-12-22T13:00:00.000Z",
                    "public_metrics": {"like_count": 5},
                }
            ],
            "includes": {"users": [{"id": "8", "username": "newsdesk"}]},
        }

        client = MagicMock()
        client.get.side_effect = [user_lookup, user_tweets, tag_search]
        client.__enter__.return_value = client
        client.__exit__.return_value = False

        with patch("httpx.Client", return_value=client):
            items = XSource().fetch(
                {
                    "bearer_token": "token",
                    "users": ["acme"],
                    "tags": ["ethiopia"],
                }
            )

        self.assertEqual([item.external_id for item in items], ["22", "11"])
        self.assertEqual(client.get.call_count, 3)
        search_kwargs = client.get.call_args_list[2].kwargs
        self.assertIn("#ethiopia", search_kwargs["params"]["query"])
