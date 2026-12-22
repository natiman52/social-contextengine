from django.urls import path, re_path

from apps.dashboard.spa import SpaView

urlpatterns = [
    re_path(r"^(?!api/|admin/|static/|media/).*$", SpaView.as_view(), name="spa"),
]