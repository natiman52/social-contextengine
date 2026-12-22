from django.urls import path

from apps.studio.api import (
    ApproveDraftView,
    ApproveVariantView,
    DraftDetailView,
    DraftListView,
    DraftVariantUpdateView,
    RejectDraftView,
    RejectVariantView,
)

urlpatterns = [
    path("drafts/", DraftListView.as_view(), name="draft-list"),
    path("drafts/<int:pk>/", DraftDetailView.as_view(), name="draft-detail"),
    path(
        "drafts/<int:pk>/variants/<int:variant_id>/",
        DraftVariantUpdateView.as_view(),
        name="draft-variant-update",
    ),
    path("drafts/<int:pk>/approve/", ApproveDraftView.as_view(), name="draft-approve"),
    path("drafts/<int:pk>/reject/", RejectDraftView.as_view(), name="draft-reject"),
    path(
        "drafts/<int:pk>/variants/<int:variant_id>/approve/",
        ApproveVariantView.as_view(),
        name="draft-variant-approve",
    ),
    path(
        "drafts/<int:pk>/variants/<int:variant_id>/reject/",
        RejectVariantView.as_view(),
        name="draft-variant-reject",
    ),
]
