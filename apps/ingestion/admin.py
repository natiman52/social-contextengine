from django import forms
from django.contrib import admin
from unfold.admin import ModelAdmin

from apps.core.registry import plugin_names
from apps.ingestion.models import ContentUsage, RawContentGroup, RawContentItem, SourceConfig


class SourceConfigForm(forms.ModelForm):
    class Meta:
        model = SourceConfig
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        names = plugin_names("source")
        self.fields["plugin_name"] = forms.ChoiceField(choices=[(name, name) for name in names])


@admin.register(SourceConfig)
class SourceConfigAdmin(ModelAdmin):
    form = SourceConfigForm
    list_display = ("name", "plugin_name", "is_active", "interval", "weight", "last_run_at")
    list_filter = ("is_active", "plugin_name")
    search_fields = ("name", "plugin_name")


@admin.register(RawContentGroup)
class RawContentGroupAdmin(ModelAdmin):
    list_display = ("id", "label", "source", "canonical_url", "created_at", "updated_at")
    list_filter = ("source",)
    search_fields = ("label", "canonical_url", "source__name")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(RawContentItem)
class RawContentItemAdmin(ModelAdmin):
    list_display = ("title", "source", "group", "external_id", "published_at", "created_at")
    list_filter = ("source", "group")
    search_fields = ("title", "external_id", "source_url")
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        return [field.name for field in self.model._meta.fields]


@admin.register(ContentUsage)
class ContentUsageAdmin(ModelAdmin):
    list_display = ("id", "raw_item", "publisher_account", "bundle", "run_id", "used_at")
    list_filter = ("publisher_account",)
    search_fields = ("run_id", "raw_item__title", "raw_item__external_id")
    date_hierarchy = "used_at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
