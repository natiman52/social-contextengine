from django import forms
from django.contrib import admin, messages
from unfold.admin import ModelAdmin, TabularInline

from apps.core.registry import plugin_names
from apps.studio.models import (
    AIProviderConfig,
    DraftBundle,
    DraftVariant,
    PublisherFormNote,
    SourceTypeNote,
)
from apps.studio.services import BundleApprovalError, approve_bundle_validated, regenerate_profiles


class SourceTypeNoteForm(forms.ModelForm):
    class Meta:
        model = SourceTypeNote
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        names = plugin_names("source")
        self.fields["source_type"] = forms.ChoiceField(choices=[(name, name) for name in names])


class PublisherFormNoteForm(forms.ModelForm):
    class Meta:
        model = PublisherFormNote
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        names = plugin_names("publisher")
        self.fields["plugin_type"] = forms.ChoiceField(choices=[(name, name) for name in names])


class AIProviderConfigForm(forms.ModelForm):
    class Meta:
        model = AIProviderConfig
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        names = plugin_names("ai")
        self.fields["plugin_name"] = forms.ChoiceField(choices=[(name, name) for name in names])


class DraftVariantInline(TabularInline):
    model = DraftVariant
    extra = 0
    fields = ("publisher_account", "format_profile", "body", "status", "asset_kind", "asset_url")
    readonly_fields = ("publisher_account", "format_profile", "status", "asset_kind", "asset_url")
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.action(description="Approve and dispatch selected bundles")
def approve_and_dispatch_selected(modeladmin, request, queryset):
    count = 0
    for bundle in queryset:
        try:
            approve_bundle_validated(bundle)
        except BundleApprovalError as exc:
            modeladmin.message_user(request, f"Bundle {bundle.pk}: {exc}", level=messages.ERROR)
            continue
        count += 1
    modeladmin.message_user(request, f"Approved and dispatched {count} bundle(s).")


@admin.action(description="Regenerate drafts")
def regenerate_drafts(modeladmin, request, queryset):
    """Re-synthesize one format profile at a time, including a single selected variant."""
    if queryset.model is DraftVariant:
        grouped: dict[int, list] = {}
        for variant in queryset:
            grouped.setdefault(variant.bundle_id, []).append(variant.format_profile)
        bundles = {
            bundle.pk: bundle
            for bundle in DraftBundle.objects.filter(pk__in=grouped)
        }
        targets = [(bundles[bundle_id], profiles) for bundle_id, profiles in grouped.items()]
    else:
        targets = [
            (bundle, list(bundle.variants.values_list("format_profile", flat=True)))
            for bundle in queryset
        ]
    done = 0
    for bundle, profiles in targets:
        try:
            regenerate_profiles(bundle, profiles)
            done += 1
        except Exception as exc:
            modeladmin.message_user(
                request,
                f"Bundle {bundle.pk}: {exc}",
                level=messages.ERROR,
            )
    modeladmin.message_user(request, f"Regenerated {done} bundle(s).")


@admin.register(SourceTypeNote)
class SourceTypeNoteAdmin(ModelAdmin):
    form = SourceTypeNoteForm
    list_display = ("source_type", "is_active", "updated_at")
    list_filter = ("is_active",)
    search_fields = ("source_type", "note")


@admin.register(PublisherFormNote)
class PublisherFormNoteAdmin(ModelAdmin):
    form = PublisherFormNoteForm
    list_display = ("plugin_type", "reaction", "tone", "tags", "is_active", "updated_at")
    list_filter = ("is_active",)
    search_fields = ("plugin_type", "note", "reaction", "tone", "tags")


@admin.register(AIProviderConfig)
class AIProviderConfigAdmin(ModelAdmin):
    form = AIProviderConfigForm
    list_display = ("name", "plugin_name", "priority", "is_active")
    list_filter = ("is_active", "plugin_name")
    search_fields = ("name", "plugin_name")


@admin.register(DraftBundle)
class DraftBundleAdmin(ModelAdmin):
    list_display = ("id", "raw_group", "selected_item", "created_at", "updated_at")
    readonly_fields = ("raw_group", "selected_item", "prompt_snapshot", "created_at", "updated_at")
    filter_horizontal = ("raw_items",)
    inlines = [DraftVariantInline]
    actions = [approve_and_dispatch_selected, regenerate_drafts]


@admin.register(DraftVariant)
class DraftVariantAdmin(ModelAdmin):
    list_display = ("id", "bundle", "publisher_account", "format_profile", "status", "asset_kind")
    list_filter = ("status", "format_profile")
    search_fields = ("body", "format_profile", "publisher_account__account_key")
    actions = [regenerate_drafts]
