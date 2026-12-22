from django.db.models import Exists, OuterRef
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.studio.models import DraftBundle, DraftVariant
from apps.studio.serializers import (
    DraftBundleSerializer,
    DraftVariantSerializer,
    DraftVariantUpdateSerializer,
)
from apps.studio.services import (
    BundleApprovalError,
    approve_bundle_validated,
    approve_variant_validated,
    reject_bundle,
    reject_variant,
)


def _pending_variant_exists():
    return DraftVariant.objects.filter(
        bundle_id=OuterRef("pk"),
        status=DraftVariant.Status.PENDING,
    )


class DraftListView(generics.ListAPIView):
    serializer_class = DraftBundleSerializer

    def get_queryset(self):
        queryset = (
            DraftBundle.objects.select_related("raw_group__source", "selected_item__source")
            .prefetch_related(
                "variants__publisher_account",
                "raw_items__source",
            )
            .order_by("-created_at")
        )
        status_filter = (self.request.query_params.get("status") or "").strip()
        exclude_status = (self.request.query_params.get("exclude_status") or "").strip()
        pending_aliases = {"PENDING", "PENDING_APPROVAL"}
        if status_filter:
            if status_filter in pending_aliases:
                queryset = queryset.filter(Exists(_pending_variant_exists()))
            else:
                queryset = queryset.filter(variants__status=status_filter).distinct()
        if exclude_status:
            if exclude_status in pending_aliases:
                queryset = queryset.exclude(Exists(_pending_variant_exists()))
            else:
                queryset = queryset.exclude(variants__status=exclude_status).distinct()
        try:
            offset = max(0, int(self.request.query_params.get("offset") or 0))
        except (TypeError, ValueError):
            offset = 0
        limit = self.request.query_params.get("limit")
        if limit:
            try:
                page_size = max(0, int(limit))
            except (TypeError, ValueError):
                page_size = None
            if page_size is not None:
                queryset = queryset[offset : offset + page_size]
            elif offset:
                queryset = queryset[offset:]
        elif offset:
            queryset = queryset[offset:]
        return queryset

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        bundles = list(queryset)
        for bundle in bundles:
            bundle.preview_items_cache = list(bundle.raw_items.all()[:5])
        serializer = self.get_serializer(bundles, many=True)
        return Response(serializer.data)


class DraftDetailView(generics.RetrieveAPIView):
    serializer_class = DraftBundleSerializer

    def get_queryset(self):
        return DraftBundle.objects.select_related(
            "raw_group__source",
            "selected_item__source",
        ).prefetch_related(
            "variants__publisher_account",
            "raw_items__source",
        )

    def retrieve(self, request, *args, **kwargs):
        bundle = self.get_object()
        items = list(bundle.raw_items.all()[:20])
        if bundle.selected_item_id and all(item.pk != bundle.selected_item_id for item in items):
            items = [bundle.selected_item, *items[:19]]
        elif bundle.selected_item_id:
            items.sort(key=lambda item: 0 if item.pk == bundle.selected_item_id else 1)
        bundle.preview_items_cache = items
        serializer = self.get_serializer(bundle)
        return Response(serializer.data)


class DraftVariantUpdateView(generics.UpdateAPIView):
    serializer_class = DraftVariantUpdateSerializer
    parser_classes = [JSONParser, FormParser, MultiPartParser]
    http_method_names = ["patch", "head", "options"]

    def get_queryset(self):
        return DraftVariant.objects.filter(
            bundle_id=self.kwargs["pk"],
            status=DraftVariant.Status.PENDING,
        )

    def get_object(self):
        return get_object_or_404(self.get_queryset(), pk=self.kwargs["variant_id"])

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        variant = serializer.save()
        variant = DraftVariant.objects.select_related("publisher_account").get(pk=variant.pk)
        return Response(DraftVariantSerializer(variant).data)


class ApproveDraftView(APIView):
    def post(self, request, pk):
        bundle = get_object_or_404(
            DraftBundle.objects.prefetch_related("variants__publisher_account"),
            pk=pk,
        )
        try:
            bundle = approve_bundle_validated(bundle)
        except BundleApprovalError as exc:
            return Response({"errors": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        bundle = DraftBundle.objects.prefetch_related("variants__publisher_account").get(pk=bundle.pk)
        return Response(DraftBundleSerializer(bundle).data)


class RejectDraftView(APIView):
    def post(self, request, pk):
        bundle = reject_bundle(get_object_or_404(DraftBundle, pk=pk))
        bundle = DraftBundle.objects.prefetch_related("variants__publisher_account").get(pk=bundle.pk)
        return Response(DraftBundleSerializer(bundle).data)


class ApproveVariantView(APIView):
    def post(self, request, pk, variant_id):
        variant = get_object_or_404(
            DraftVariant.objects.select_related("bundle", "publisher_account"),
            pk=variant_id,
            bundle_id=pk,
        )
        try:
            approve_variant_validated(variant)
        except BundleApprovalError as exc:
            return Response({"errors": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        bundle = DraftBundle.objects.prefetch_related("variants__publisher_account").get(pk=pk)
        items = list(bundle.raw_items.all()[:20])
        bundle.preview_items_cache = items
        return Response(DraftBundleSerializer(bundle).data)


class RejectVariantView(APIView):
    def post(self, request, pk, variant_id):
        variant = get_object_or_404(
            DraftVariant.objects.select_related("bundle", "publisher_account"),
            pk=variant_id,
            bundle_id=pk,
        )
        reject_variant(variant)
        bundle = DraftBundle.objects.prefetch_related("variants__publisher_account").get(pk=pk)
        items = list(bundle.raw_items.all()[:20])
        bundle.preview_items_cache = items
        return Response(DraftBundleSerializer(bundle).data)
