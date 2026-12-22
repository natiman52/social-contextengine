from django.test import TestCase

from apps.core.schema_builder import build_draft_schema
from apps.publishing.models import PublisherAccount


class SchemaBuilderTests(TestCase):
    def test_field_set_uses_tightest_character_limit(self):
        PublisherAccount.objects.create(
            plugin_type="x",
            account_key="x_long_limit",
            format_profile="short_post",
            char_limit=280,
            is_active=True,
            credentials={},
        )
        PublisherAccount.objects.create(
            plugin_type="x",
            account_key="x_tight_limit",
            format_profile="short_post",
            char_limit=200,
            is_active=True,
            credentials={},
        )
        PublisherAccount.objects.create(
            plugin_type="linkedin",
            account_key="li_company",
            format_profile="long_post",
            char_limit=3000,
            is_active=True,
            credentials={},
        )
        PublisherAccount.objects.create(
            plugin_type="telegram",
            account_key="ignored",
            format_profile="ignored_post",
            char_limit=10,
            is_active=False,
            credentials={},
        )

        schema = build_draft_schema()
        properties = schema.model_json_schema()["properties"]

        self.assertEqual(set(schema.model_fields), {"short_post", "long_post"})
        self.assertEqual(properties["short_post"]["maxLength"], 200)
        self.assertEqual(properties["long_post"]["maxLength"], 3000)
