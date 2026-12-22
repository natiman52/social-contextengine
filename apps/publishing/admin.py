from django import forms
from django.contrib import admin
from unfold.admin import ModelAdmin

from apps.core.registry import plugin_names
from apps.publishing.models import PublishLog, PublisherAccount


class PublisherAccountForm(forms.ModelForm):
    class Meta:
        model = PublisherAccount
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        names = plugin_names("publisher")
        self.fields["plugin_type"] = forms.ChoiceField(choices=[(name, name) for name in names])


@admin.register(PublisherAccount)
class PublisherAccountAdmin(ModelAdmin):
    form = PublisherAccountForm
    list_display = (
        "account_key",
        "plugin_type",
        "format_profile",
        "char_limit",
        "auto_publish",
        "is_active",
    )
    list_filter = ("plugin_type", "format_profile", "auto_publish", "is_active")
    search_fields = ("account_key", "format_profile")


@admin.register(PublishLog)
class PublishLogAdmin(ModelAdmin):
    list_display = ("variant", "account", "status", "attempts", "external_post_id", "updated_at")
    list_filter = ("status",)
    search_fields = ("external_post_id", "error", "account__account_key")
    readonly_fields = (
        "variant",
        "account",
        "status",
        "attempts",
        "error",
        "external_post_id",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
