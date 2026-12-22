import json
import re

from django import forms

from apps.core.registry import plugin_names
from apps.ingestion.models import SourceConfig
from apps.publishing.models import PublisherAccount
from apps.studio.models import AIProviderConfig
from plugins.sources.telegram_source import normalize_channel
from plugins.sources.x_source import normalize_tag, normalize_username

_SECRET_WORDS = ("token", "secret", "password", "key")


def config_summary(config: dict) -> str:
    parts = []
    for key, value in (config or {}).items():
        if any(word in key.lower() for word in _SECRET_WORDS):
            continue
        if isinstance(value, list):
            shown = ", ".join(str(item) for item in value)
        else:
            shown = str(value)
        if len(shown) > 90:
            shown = shown[:87] + "..."
        parts.append(f"{key}: {shown}")
    return " · ".join(parts)


def _channels(raw: str) -> list[str]:
    found = []
    for part in re.split(r"[\s,]+", (raw or "").strip()):
        name = normalize_channel(part)
        if name and name not in found:
            found.append(name)
    return found


def _split_values(raw: str, normalizer) -> list[str]:
    found = []
    for part in re.split(r"[\s,]+", (raw or "").strip()):
        value = normalizer(part)
        if value and value not in found:
            found.append(value)
    return found


class SourceForm(forms.Form):
    name = forms.CharField(max_length=120)
    plugin_name = forms.ChoiceField(choices=())
    feed_url = forms.URLField(
        required=False,
        assume_scheme="https",
        widget=forms.URLInput(attrs={"placeholder": "https://example.com/feed.xml"}),
    )
    channels = forms.CharField(
        required=False,
        widget=forms.TextInput(
            attrs={"placeholder": "@channel or https://t.me/channel, separated by commas"}
        ),
    )
    users = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "@user or https://x.com/user, separated by commas"}),
    )
    tags = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "news, ai, ethiopia, separated by commas"}),
    )
    bearer_token = forms.CharField(required=False, widget=forms.PasswordInput(render_value=False))
    page_limit = forms.IntegerField(min_value=1, initial=1, required=False)
    config_json = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 4, "placeholder": '{"feed_url": "https://..."}'}),
    )
    interval = forms.IntegerField(
        min_value=1,
        initial=300,
        help_text="Seconds between pulls.",
    )
    is_active = forms.BooleanField(required=False, initial=True)

    def __init__(self, *args, instance=None, **kwargs):
        self.instance = instance
        super().__init__(*args, **kwargs)
        names = plugin_names("source")
        self.fields["plugin_name"].choices = [(name, name) for name in names]

    def clean(self):
        cleaned = super().clean()
        plugin = cleaned.get("plugin_name")
        if not plugin:
            return cleaned
        if plugin == "rss":
            if "feed_url" in self.errors:
                return cleaned
            feed_url = (cleaned.get("feed_url") or "").strip()
            if not feed_url:
                self.add_error("feed_url", "An RSS source needs a feed URL.")
            else:
                cleaned["config"] = {"feed_url": feed_url}
        elif plugin == "telegram":
            channels = _channels(cleaned.get("channels") or "")
            if not channels:
                self.add_error("channels", "Add at least one public channel username.")
            else:
                cleaned["config"] = {
                    "channels": channels,
                    "page_limit": cleaned.get("page_limit") or 1,
                }
        elif plugin == "x":
            users = _split_values(cleaned.get("users") or "", normalize_username)
            tags = _split_values(cleaned.get("tags") or "", normalize_tag)
            bearer_token = (cleaned.get("bearer_token") or "").strip()
            if not users and not tags:
                self.add_error("users", "Add at least one X user or tag.")
            existing_token = ""
            if self.instance is not None:
                existing_token = str((self.instance.config or {}).get("bearer_token") or "")
            if not bearer_token and not existing_token:
                self.add_error("bearer_token", "An X source needs a bearer token.")
            if users or tags:
                token = bearer_token or existing_token
                if token:
                    cleaned["config"] = {
                        "users": users,
                        "tags": tags,
                        "bearer_token": token,
                    }
        else:
            raw = (cleaned.get("config_json") or "").strip()
            if not raw:
                self.add_error("config_json", "This source type needs a JSON config object.")
            else:
                cleaned["config"] = _parse_object(self, "config_json", raw)
        return cleaned

    def save(self) -> SourceConfig:
        values = {
            "name": self.cleaned_data["name"].strip(),
            "plugin_name": self.cleaned_data["plugin_name"],
            "config": self.cleaned_data["config"],
            "interval": self.cleaned_data["interval"],
            "is_active": self.cleaned_data["is_active"],
        }
        if self.instance is None:
            return SourceConfig.objects.create(**values)
        for key, value in values.items():
            setattr(self.instance, key, value)
        self.instance.save()
        return self.instance


class AccountForm(forms.Form):
    account_key = forms.SlugField(
        max_length=64,
        widget=forms.TextInput(attrs={"placeholder": "tg_main"}),
    )
    plugin_type = forms.ChoiceField(choices=())
    format_profile = forms.CharField(
        max_length=64,
        widget=forms.TextInput(attrs={"placeholder": "short_post"}),
        help_text="Schema field, such as short_post or linkedin_post.",
    )
    char_limit = forms.IntegerField(min_value=1, initial=280)
    auto_publish = forms.BooleanField(required=False, initial=False)
    is_active = forms.BooleanField(required=False, initial=True)
    bot_token = forms.CharField(required=False, widget=forms.TextInput(attrs={"autocomplete": "off"}))
    chat_id = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "@your_channel"}),
    )
    api_id = forms.CharField(required=False, widget=forms.TextInput(attrs={"placeholder": "env:TG_API_ID"}))
    api_hash = forms.CharField(required=False, widget=forms.TextInput(attrs={"autocomplete": "off"}))
    session_string = forms.CharField(required=False, widget=forms.TextInput(attrs={"autocomplete": "off"}))
    phone = forms.CharField(required=False, widget=forms.TextInput(attrs={"placeholder": "+251..."}))
    api_key = forms.CharField(required=False, widget=forms.TextInput(attrs={"autocomplete": "off"}))
    api_secret = forms.CharField(required=False, widget=forms.TextInput(attrs={"autocomplete": "off"}))
    access_token = forms.CharField(required=False, widget=forms.TextInput(attrs={"autocomplete": "off"}))
    li_access_token = forms.CharField(
        required=False,
        label="Access token",
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
    )
    access_token_secret = forms.CharField(
        required=False, widget=forms.TextInput(attrs={"autocomplete": "off"})
    )
    refresh_token = forms.CharField(required=False, widget=forms.TextInput(attrs={"autocomplete": "off"}))
    expires_at = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "2026-12-31T00:00:00+00:00"}),
    )
    client_id = forms.CharField(required=False)
    client_secret = forms.CharField(required=False, widget=forms.TextInput(attrs={"autocomplete": "off"}))
    redirect_uri = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "http://localhost:8005/oauth/x/callback/"}),
    )
    author_urn = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "urn:li:person:..."}),
    )

    def __init__(self, *args, instance=None, **kwargs):
        self.instance = instance
        super().__init__(*args, **kwargs)
        names = plugin_names("publisher")
        self.fields["plugin_type"].choices = [(name, name) for name in names]

    def clean_account_key(self):
        key = self.cleaned_data["account_key"]
        existing = PublisherAccount.objects.filter(account_key=key)
        if self.instance is not None:
            existing = existing.exclude(pk=self.instance.pk)
        if existing.exists():
            raise forms.ValidationError("That account key is already used.")
        return key

    def clean(self):
        cleaned = super().clean()
        plugin = cleaned.get("plugin_type")
        profile = (cleaned.get("format_profile") or "").strip()
        if profile and not profile.isidentifier():
            self.add_error(
                "format_profile",
                "Use a letter or underscore, then letters, digits, or underscores.",
            )
        if not plugin:
            return cleaned
        required = {
            "telegram": ("chat_id",),
            "x": ("client_id",),
            "linkedin": ("li_access_token", "author_urn"),
        }.get(plugin)
        stored_as = {"li_access_token": "access_token"}
        credentials = dict((self.instance.credentials or {}) if self.instance is not None else {})
        if required is None:
            self.add_error("plugin_type", "Add this account from Admin so its credential shape can be set.")
            return cleaned
        for field in required:
            value = (cleaned.get(field) or "").strip()
            stored_key = stored_as.get(field, field)
            if not value:
                value = str(credentials.get(stored_key) or "").strip()
            if not value:
                self.add_error(field, "Required for this account.")
            else:
                credentials[stored_key] = value
        optional = {
            "telegram": ("bot_token", "api_id", "api_hash", "session_string", "phone"),
            "x": ("client_secret", "redirect_uri", "access_token", "refresh_token", "expires_at"),
            "linkedin": ("refresh_token", "expires_at", "client_id", "client_secret"),
        }.get(plugin, ())
        for field in optional:
            value = (cleaned.get(field) or "").strip()
            if value:
                credentials[field] = value
        if plugin == "telegram":
            has_userbot = bool(credentials.get("api_id") and credentials.get("api_hash"))
            if not credentials.get("bot_token") and not has_userbot:
                self.add_error(
                    "api_id",
                    "Add Telegram api_id and api_hash for the userbot, or a bot_token for text-only fallback.",
                )
        cleaned["credentials"] = credentials
        return cleaned

    def save(self) -> PublisherAccount:
        values = {
            "plugin_type": self.cleaned_data["plugin_type"],
            "account_key": self.cleaned_data["account_key"],
            "format_profile": self.cleaned_data["format_profile"].strip(),
            "char_limit": self.cleaned_data["char_limit"],
            "auto_publish": self.cleaned_data["auto_publish"],
            "is_active": self.cleaned_data["is_active"],
            "credentials": self.cleaned_data["credentials"],
        }
        if self.instance is None:
            return PublisherAccount.objects.create(**values)
        for key, value in values.items():
            setattr(self.instance, key, value)
        self.instance.save()
        return self.instance


class ProviderForm(forms.Form):
    name = forms.CharField(max_length=120)
    plugin_name = forms.ChoiceField(choices=())
    api_key = forms.CharField(
        widget=forms.TextInput(
            attrs={"placeholder": "env:VAR_NAME", "autocomplete": "off"}
        )
    )
    model = forms.CharField(required=False, widget=forms.TextInput(attrs={"placeholder": "optional"}))
    base_url = forms.URLField(
        required=False,
        assume_scheme="https",
        widget=forms.URLInput(attrs={"placeholder": "https://api.x.ai/v1"}),
    )
    priority = forms.IntegerField(
        min_value=0,
        initial=100,
        help_text="Lower numbers are tried first.",
    )
    is_active = forms.BooleanField(required=False, initial=True)

    def __init__(self, *args, instance=None, **kwargs):
        self.instance = instance
        super().__init__(*args, **kwargs)
        names = plugin_names("ai")
        self.fields["plugin_name"].choices = [(name, name) for name in names]
        if instance is not None:
            self.fields["api_key"].required = False

    def clean(self):
        cleaned = super().clean()
        plugin = cleaned.get("plugin_name")
        api_key = (cleaned.get("api_key") or "").strip()
        existing_key = ""
        if self.instance is not None:
            existing_key = str((self.instance.config or {}).get("api_key") or "")
        if plugin and not api_key and not existing_key:
            self.add_error("api_key", "Add an API key or an env:VAR_NAME reference.")
        api_key = api_key or existing_key
        if not plugin or not api_key:
            return cleaned
        config = {"api_key": api_key}
        model = (cleaned.get("model") or "").strip()
        if model:
            config["model"] = model
        base_url = (cleaned.get("base_url") or "").strip()
        if base_url and plugin != "gemini":
            config["base_url"] = base_url
        cleaned["config"] = config
        return cleaned

    def save(self) -> AIProviderConfig:
        values = {
            "name": self.cleaned_data["name"].strip(),
            "plugin_name": self.cleaned_data["plugin_name"],
            "config": self.cleaned_data["config"],
            "priority": self.cleaned_data["priority"],
            "is_active": self.cleaned_data["is_active"],
        }
        if self.instance is None:
            return AIProviderConfig.objects.create(**values)
        for key, value in values.items():
            setattr(self.instance, key, value)
        self.instance.save()
        return self.instance


def _parse_object(form: forms.Form, field: str, raw: str) -> dict:
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        form.add_error(field, "Enter a JSON object.")
        return {}
    if not isinstance(parsed, dict):
        form.add_error(field, "Config must be a JSON object.")
        return {}
    return parsed
