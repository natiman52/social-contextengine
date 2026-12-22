from rest_framework import serializers

from apps.studio.models import DraftBundle, DraftVariant
from apps.studio.uploads import kind_from_upload, kind_from_url, save_uploaded_asset
from apps.studio.validation import variant_min_chars


class RawItemPreviewSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    title = serializers.CharField(allow_blank=True)
    external_id = serializers.CharField()
    source_url = serializers.URLField(allow_blank=True, required=False)


class DraftVariantSerializer(serializers.ModelSerializer):
    publisher_account_key = serializers.CharField(
        source="publisher_account.account_key", read_only=True
    )
    plugin_type = serializers.CharField(source="publisher_account.plugin_type", read_only=True)
    char_limit = serializers.IntegerField(source="publisher_account.char_limit", read_only=True)
    min_chars = serializers.SerializerMethodField()
    status_label = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = DraftVariant
        fields = [
            "id",
            "publisher_account",
            "publisher_account_key",
            "plugin_type",
            "format_profile",
            "body",
            "status",
            "status_label",
            "char_limit",
            "min_chars",
            "asset_kind",
            "asset_url",
            "asset_title",
            "asset_query",
        ]

    def get_min_chars(self, obj):
        return variant_min_chars(obj)


class DraftVariantUpdateSerializer(serializers.ModelSerializer):
    asset_file = serializers.FileField(required=False, allow_empty_file=False, write_only=True)
    clear_asset = serializers.BooleanField(required=False, write_only=True)

    class Meta:
        model = DraftVariant
        fields = ["body", "asset_kind", "asset_url", "asset_title", "asset_file", "clear_asset"]
        extra_kwargs = {
            "body": {"required": False},
            "asset_kind": {"required": False},
            "asset_url": {"required": False, "allow_blank": True},
            "asset_title": {"required": False, "allow_blank": True},
        }

    def validate(self, attrs):
        uploaded = attrs.get("asset_file")
        clear_asset = bool(attrs.get("clear_asset"))
        asset_url = attrs.get("asset_url", serializers.empty)
        asset_kind = attrs.get("asset_kind", serializers.empty)
        if uploaded and clear_asset:
            raise serializers.ValidationError("Choose a replacement file or remove the current media.")
        if uploaded:
            try:
                kind_from_upload(uploaded)
            except ValueError as exc:
                raise serializers.ValidationError({"asset_file": str(exc)}) from exc
        elif not clear_asset and asset_url is not serializers.empty:
            url = (asset_url or "").strip()
            if url:
                explicit = "" if asset_kind is serializers.empty else str(asset_kind or "")
                try:
                    kind_from_url(url, explicit)
                except ValueError as exc:
                    raise serializers.ValidationError({"asset_url": str(exc)}) from exc
            elif asset_kind not in {serializers.empty, "", DraftVariant.AssetKind.NONE, None}:
                raise serializers.ValidationError({"asset_url": "Add a media URL or upload a file."})
        return attrs

    def update(self, instance, validated_data):
        uploaded = validated_data.pop("asset_file", None)
        clear_asset = bool(validated_data.pop("clear_asset", False))
        request = self.context.get("request")
        if "body" in validated_data:
            instance.body = validated_data["body"]
        if clear_asset:
            instance.asset_kind = DraftVariant.AssetKind.NONE
            instance.asset_url = ""
            instance.asset_title = ""
            instance.asset_query = ""
        elif uploaded:
            try:
                kind, url = save_uploaded_asset(uploaded, request=request)
            except ValueError as exc:
                raise serializers.ValidationError({"asset_file": str(exc)}) from exc
            instance.asset_kind = kind
            instance.asset_url = url
            instance.asset_title = getattr(uploaded, "name", "") or kind
            instance.asset_query = ""
        elif "asset_url" in validated_data:
            url = (validated_data.get("asset_url") or "").strip()
            if not url:
                instance.asset_kind = DraftVariant.AssetKind.NONE
                instance.asset_url = ""
                instance.asset_title = ""
                instance.asset_query = ""
            else:
                explicit = str(validated_data.get("asset_kind") or "").strip().lower()
                if explicit not in {"image", "video"}:
                    explicit = ""
                instance.asset_kind = kind_from_url(url, explicit)
                instance.asset_url = url
                instance.asset_title = (validated_data.get("asset_title") or url)[:500]
                instance.asset_query = ""
        elif "asset_kind" in validated_data and validated_data.get("asset_kind") == DraftVariant.AssetKind.NONE:
            instance.asset_kind = DraftVariant.AssetKind.NONE
            instance.asset_url = ""
            instance.asset_title = ""
            instance.asset_query = ""
        instance.save()
        return instance


class DraftCreateSerializer(serializers.Serializer):
    body = serializers.CharField()
    account_ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=False)
    asset_kind = serializers.CharField(required=False, allow_blank=True)
    asset_url = serializers.CharField(required=False, allow_blank=True)
    asset_title = serializers.CharField(required=False, allow_blank=True)
    asset_file = serializers.FileField(required=False, allow_empty_file=False)
    publish = serializers.BooleanField(required=False, default=False)

    def validate_account_ids(self, value):
        ids = []
        for item in value:
            if item not in ids:
                ids.append(item)
        return ids


class DraftBundleSerializer(serializers.ModelSerializer):
    variants = DraftVariantSerializer(many=True, read_only=True)
    source_name = serializers.SerializerMethodField()
    preview_items = serializers.SerializerMethodField()
    selected_item_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = DraftBundle
        fields = [
            "id",
            "source_name",
            "prompt_snapshot",
            "variants",
            "preview_items",
            "selected_item_id",
            "created_at",
            "updated_at",
        ]

    def get_source_name(self, obj):
        selected = getattr(obj, "selected_item", None)
        if selected and getattr(selected, "source", None):
            return selected.source.name
        if obj.raw_group_id and getattr(obj, "raw_group", None):
            source = getattr(obj.raw_group, "source", None)
            if source:
                return source.name
        items = getattr(obj, "preview_items_cache", None)
        if items and items[0].source_id:
            return items[0].source.name
        return ""

    def get_preview_items(self, obj):
        items = getattr(obj, "preview_items_cache", None)
        if items is None:
            items = list(obj.raw_items.all()[:5])
        return RawItemPreviewSerializer(items, many=True).data
