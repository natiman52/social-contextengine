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


class SourceSerializer(serializers.ModelSerializer):
    summary = serializers.SerializerMethodField()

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
        ]

    def get_summary(self, obj):
        return config_summary(obj.config)


class SourceUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = SourceConfig
        fields = ["is_active"]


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
        ]

    def get_x_connected(self, obj):
        if obj.plugin_type != "x":
            return False
        return bool((obj.credentials or {}).get("access_token"))

    def get_telegram_userbot_connected(self, obj):
        if obj.plugin_type != "telegram":
            return False
        creds = obj.credentials or {}
        return bool(creds.get("session_string") and creds.get("api_id") and creds.get("api_hash"))


class AccountUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = PublisherAccount
        fields = ["is_active", "auto_publish"]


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

    class Meta:
        model = AIProviderConfig
        fields = ["id", "name", "plugin_name", "priority", "is_active", "summary"]

    def get_summary(self, obj):
        return config_summary(obj.config)


class ProviderUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = AIProviderConfig
        fields = ["is_active"]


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