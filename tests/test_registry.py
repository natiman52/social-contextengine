from django.test import SimpleTestCase

from apps.core.registry import autodiscover, plugin_names


class RegistryDiscoveryTests(SimpleTestCase):
    def test_autodiscover_registers_builtin_plugins(self):
        autodiscover()
        self.assertEqual(plugin_names("source"), ["rss", "telegram", "x"])
        self.assertEqual(plugin_names("ai"), ["gemini", "grok"])
        self.assertEqual(plugin_names("publisher"), ["linkedin", "telegram", "x"])
