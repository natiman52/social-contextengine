from django.urls import path

from apps.ingestion.api import RunIngestionView

urlpatterns = [
    path("ingestion/run/", RunIngestionView.as_view(), name="ingestion-run"),
]
