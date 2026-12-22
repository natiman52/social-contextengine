import json

from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from apps.dashboard.forms import AccountForm, ProviderForm, SourceForm, config_summary
from apps.ingestion.models import SourceConfig
from apps.publishing.models import PublisherAccount, PublishLog
from apps.studio.models import AIProviderConfig


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True)


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "is_staff", "is_active"]


class UserUpdateSerializer(serializers.Serializer):
    password = serializers.CharField(required=False, allow_blank=True, write_only=True)
    is_active = serializers.BooleanField(required=False)
    is_staff = serializers.BooleanField(required=False)

    def validate_password(self, value):
        if value:
            validate_password(value)
        return value

    def update(self, instance, validated_data):
        if "is_active" in validated_data:
            instance.is_active = validated_data["is_active"]
        if "is_staff" in validated_data:
            instance.is_staff = validated_data["is_staff"]
        password = (validated_data.get("password") or "").strip()
        if password:
            instance.set_password(password)
        instance.save()
        return instance


class UserCreateSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True)

    class Meta:
        model = User
        fields = ["username", "password"]

    def validate_password(self, value):
        validate_password(value)
        return value

    def create(self, validated_data):
        return User.objects.create_user(
            username=validated_data["username"],
            password=validated_data["password"],
        )


def _form_errors(form):
    errors = {}
    for field, messages in form.errors.items():
        if field == "__all__":
            errors["non_field_errors"] = messages
        else:
            errors[field] = messages
    return errors


class SourceCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    plugin_name = serializers.CharField()
    feed_url = serializers.URLField(required=False, allow_blank=True)
    channels = serializers.CharField(required=False, allow_blank=True)
    users = serializers.CharField(required=False, allow_blank=True)
    tags = serializers.CharField(required=False, allow_blank=True)
    bearer_token = serializers.CharField(required=False, allow_blank=True)
    page_limit = serializers.IntegerField(required=False, min_value=1)
    config_json = serializers.CharField(required=False, allow_blank=True)
    interval = serializers.IntegerField(min_value=1, default=300)
    is_active = serializers.BooleanField(default=True)

    def create(self, validated_data):
        form = SourceForm(data=validated_data)
        if not form.is_valid():
            raise serializers.ValidationError(_form_errors(form))
        return form.save()


def _join_list(value) -> str:
    if isinstance(value, list):
        return ", ".join(str(item) for item in value)
    return str(value or "")


class SourceSerializer(serializers.ModelSerializer):
    summary = serializers.SerializerMethodField()
    feed_url = serializers.SerializerMethodField()
    channels = serializers.SerializerMethodField()
    users = serializers.SerializerMethodField()
    tags = serializers.SerializerMethodField()
    config_json = serializers.SerializerMethodField()

    class Meta:
        model = SourceConfig
        fields = [
            "id",
            "name",
            "plugin_name",
            "interval",
            "is_active",
            "last_run_at",
            "summary",
            "feed_url",
            "channels",
            "users",
            "tags",
            "config_json",
        ]

    def get_summary(self, obj):
        return config_summary(obj.config)

    def get_feed_url(self, obj):
        return str((obj.config or {}).get("feed_url") or "")

    def get_channels(self, obj):
        return _join_list((obj.config or {}).get("channels"))

    def get_users(self, obj):
        return _join_list((obj.config or {}).get("users"))

    def get_tags(self, obj):
        return _join_list((obj.config or {}).get("tags"))

    def get_config_json(self, obj):
        public = {
            key: value
            for key, value in (obj.config or {}).items()
            if not any(word in key.lower() for word in ("token", "secret", "password", "key"))
        }
        return public


class SourceUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120, required=False)
    plugin_name = serializers.CharField(required=False)
    feed_url = serializers.URLField(required=False, allow_blank=True)
    channels = serializers.CharField(required=False, allow_blank=True)
    users = serializers.CharField(required=False, allow_blank=True)
    tags = serializers.CharField(required=False, allow_blank=True)
    bearer_token = serializers.CharField(required=False, allow_blank=True)
    page_limit = serializers.IntegerField(required=False, min_value=1)
    config_json = serializers.CharField(required=False, allow_blank=True)
    interval = serializers.IntegerField(required=False, min_value=1)
    is_active = serializers.BooleanField(required=False)

    def update(self, instance, validated_data):
        if set(validated_data) <= {"is_active"}:
            if "is_active" in validated_data:
                instance.is_active = validated_data["is_active"]
                instance.save(update_fields=["is_active", "updated_at"])
            return instance
        config = instance.config or {}
        payload = {
            "name": validated_data.get("name", instance.name),
            "plugin_name": validated_data.get("plugin_name", instance.plugin_name),
            "feed_url": validated_data.get("feed_url", config.get("feed_url") or ""),
            "channels": validated_data.get("channels", _join_list(config.get("channels"))),
            "users": validated_data.get("users", _join_list(config.get("users"))),
            "tags": validated_data.get("tags", _join_list(config.get("tags"))),
            "bearer_token": validated_data.get("bearer_token", ""),
            "page_limit": validated_data.get("page_limit", config.get("page_limit") or 1),
            "config_json": validated_data.get("config_json", ""),
            "interval": validated_data.get("interval", instance.interval),
            "is_active": validated_data.get("is_active", instance.is_active),
        }
        if not payload["config_json"] and payload["plugin_name"] not in {"rss", "telegram", "x"}:
            public = {
                key: value
                for key, value in config.items()
                if not any(word in key.lower() for word in ("token", "secret", "password", "key"))
            }
            payload["config_json"] = json.dumps(public)
        form = SourceForm(data=payload, instance=instance)
        if not form.is_valid():
            raise serializers.ValidationError(_form_errors(form))
        return form.save()


class AccountCreateSerializer(serializers.Serializer):
    account_key = serializers.SlugField(max_length=64)
    plugin_type = serializers.CharField()
    format_profile = serializers.CharField(max_length=64)
    char_limit = serializers.IntegerField(min_value=1, default=280)
    auto_publish = serializers.BooleanField(default=False)
    is_active = serializers.BooleanField(default=True)
    bot_token = serializers.CharField(required=False, allow_blank=True)
    chat_id = serializers.CharField(required=False, allow_blank=True)
    api_id = serializers.CharField(required=False, allow_blank=True)
    api_hash = serializers.CharField(required=False, allow_blank=True)
    session_string = serializers.CharField(required=False, allow_blank=True)
    phone = serializers.CharField(required=False, allow_blank=True)
    api_key = serializers.CharField(required=False, allow_blank=True)
    api_secret = serializers.CharField(required=False, allow_blank=True)
    access_token = serializers.CharField(required=False, allow_blank=True)
    access_token_secret = serializers.CharField(required=False, allow_blank=True)
    li_access_token = serializers.CharField(required=False, allow_blank=True)
    author_urn = serializers.CharField(required=False, allow_blank=True)
    refresh_token = serializers.CharField(required=False, allow_blank=True)
    expires_at = serializers.CharField(required=False, allow_blank=True)
    client_id = serializers.CharField(required=False, allow_blank=True)
    client_secret = serializers.CharField(required=False, allow_blank=True)
    redirect_uri = serializers.CharField(required=False, allow_blank=True)

    def create(self, validated_data):
        form = AccountForm(data=validated_data)
        if not form.is_valid():
            raise serializers.ValidationError(_form_errors(form))
        return form.save()


class AccountSerializer(serializers.ModelSerializer):
    x_connected = serializers.SerializerMethodField()
    telegram_userbot_connected = serializers.SerializerMethodField()
    chat_id = serializers.SerializerMethodField()
    client_id = serializers.SerializerMethodField()
    redirect_uri = serializers.SerializerMethodField()
    author_urn = serializers.SerializerMethodField()

    class Meta:
        model = PublisherAccount
        fields = [
            "id",
            "account_key",
            "plugin_type",
            "format_profile",
            "char_limit",
            "auto_publish",
            "is_active",
            "x_connected",
            "telegram_userbot_connected",
            "chat_id",
            "client_id",
            "redirect_uri",
            "author_urn",
        ]

    def get_chat_id(self, obj):
        return str((obj.credentials or {}).get("chat_id") or "")

    def get_client_id(self, obj):
        value = str((obj.credentials or {}).get("client_id") or "")
        return "" if value.startswith("env:") else value

    def get_redirect_uri(self, obj):
        return str((obj.credentials or {}).get("redirect_uri") or "")

    def get_author_urn(self, obj):
        return str((obj.credentials or {}).get("author_urn") or "")

    def get_x_connected(self, obj):
        if obj.plugin_type != "x":
            return False
        return bool((obj.credentials or {}).get("access_token"))

    def get_telegram_userbot_connected(self, obj):
        if obj.plugin_type != "telegram":
            return False
        creds = obj.credentials or {}
        return bool(creds.get("session_string") and creds.get("api_id") and creds.get("api_hash"))


class AccountUpdateSerializer(serializers.Serializer):
    account_key = serializers.SlugField(max_length=64, required=False)
    plugin_type = serializers.CharField(required=False)
    format_profile = serializers.CharField(max_length=64, required=False)
    char_limit = serializers.IntegerField(min_value=1, required=False)
    auto_publish = serializers.BooleanField(required=False)
    is_active = serializers.BooleanField(required=False)
    bot_token = serializers.CharField(required=False, allow_blank=True)
    chat_id = serializers.CharField(required=False, allow_blank=True)
    api_id = serializers.CharField(required=False, allow_blank=True)
    api_hash = serializers.CharField(required=False, allow_blank=True)
    session_string = serializers.CharField(required=False, allow_blank=True)
    phone = serializers.CharField(required=False, allow_blank=True)
    li_access_token = serializers.CharField(required=False, allow_blank=True)
    author_urn = serializers.CharField(required=False, allow_blank=True)
    refresh_token = serializers.CharField(required=False, allow_blank=True)
    expires_at = serializers.CharField(required=False, allow_blank=True)
    client_id = serializers.CharField(required=False, allow_blank=True)
    client_secret = serializers.CharField(required=False, allow_blank=True)
    redirect_uri = serializers.CharField(required=False, allow_blank=True)

    def update(self, instance, validated_data):
        if set(validated_data) <= {"is_active", "auto_publish"}:
            for key, value in validated_data.items():
                setattr(instance, key, value)
            instance.save()
            return instance
        creds = instance.credentials or {}
        payload = {
            "account_key": validated_data.get("account_key", instance.account_key),
            "plugin_type": validated_data.get("plugin_type", instance.plugin_type),
            "format_profile": validated_data.get("format_profile", instance.format_profile),
            "char_limit": validated_data.get("char_limit", instance.char_limit),
            "auto_publish": validated_data.get("auto_publish", instance.auto_publish),
            "is_active": validated_data.get("is_active", instance.is_active),
            "chat_id": validated_data.get("chat_id", creds.get("chat_id") or ""),
            "client_id": validated_data.get("client_id", creds.get("client_id") or ""),
            "redirect_uri": validated_data.get("redirect_uri", creds.get("redirect_uri") or ""),
            "author_urn": validated_data.get("author_urn", creds.get("author_urn") or ""),
            "bot_token": validated_data.get("bot_token", ""),
            "api_id": validated_data.get("api_id", ""),
            "api_hash": validated_data.get("api_hash", ""),
            "session_string": validated_data.get("session_string", ""),
            "phone": validated_data.get("phone", creds.get("phone") or ""),
            "li_access_token": validated_data.get("li_access_token", ""),
            "refresh_token": validated_data.get("refresh_token", ""),
            "expires_at": validated_data.get("expires_at", ""),
            "client_secret": validated_data.get("client_secret", ""),
        }
        form = AccountForm(data=payload, instance=instance)
        if not form.is_valid():
            raise serializers.ValidationError(_form_errors(form))
        return form.save()


class ProviderCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    plugin_name = serializers.CharField()
    api_key = serializers.CharField()
    model = serializers.CharField(required=False, allow_blank=True)
    base_url = serializers.URLField(required=False, allow_blank=True)
    priority = serializers.IntegerField(min_value=0, default=100)
    is_active = serializers.BooleanField(default=True)

    def create(self, validated_data):
        form = ProviderForm(data=validated_data)
        if not form.is_valid():
            raise serializers.ValidationError(_form_errors(form))
        return form.save()


class ProviderSerializer(serializers.ModelSerializer):
    summary = serializers.SerializerMethodField()
    model = serializers.SerializerMethodField()
    base_url = serializers.SerializerMethodField()

    class Meta:
        model = AIProviderConfig
        fields = ["id", "name", "plugin_name", "priority", "is_active", "summary", "model", "base_url"]

    def get_summary(self, obj):
        return config_summary(obj.config)

    def get_model(self, obj):
        return str((obj.config or {}).get("model") or "")

    def get_base_url(self, obj):
        return str((obj.config or {}).get("base_url") or "")


class ProviderUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120, required=False)
    plugin_name = serializers.CharField(required=False)
    api_key = serializers.CharField(required=False, allow_blank=True)
    model = serializers.CharField(required=False, allow_blank=True)
    base_url = serializers.URLField(required=False, allow_blank=True)
    priority = serializers.IntegerField(min_value=0, required=False)
    is_active = serializers.BooleanField(required=False)

    def update(self, instance, validated_data):
        if set(validated_data) <= {"is_active"}:
            if "is_active" in validated_data:
                instance.is_active = validated_data["is_active"]
                instance.save(update_fields=["is_active", "updated_at"])
            return instance
        config = instance.config or {}
        payload = {
            "name": validated_data.get("name", instance.name),
            "plugin_name": validated_data.get("plugin_name", instance.plugin_name),
            "api_key": validated_data.get("api_key", ""),
            "model": validated_data.get("model", config.get("model") or ""),
            "base_url": validated_data.get("base_url", config.get("base_url") or ""),
            "priority": validated_data.get("priority", instance.priority),
            "is_active": validated_data.get("is_active", instance.is_active),
        }
        form = ProviderForm(data=payload, instance=instance)
        if not form.is_valid():
            raise serializers.ValidationError(_form_errors(form))
        return form.save()


class PublishLogSerializer(serializers.ModelSerializer):
    account_key = serializers.CharField(source="account.account_key", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = PublishLog
        fields = [
            "id",
            "account_key",
            "status",
            "status_label",
            "external_post_id",
            "error",
            "updated_at",
        ]


class DashboardSummarySerializer(serializers.Serializer):
    pending_count = serializers.IntegerField()
    active_sources = serializers.IntegerField()
    active_accounts = serializers.IntegerField()