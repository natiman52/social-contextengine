from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path("oauth/", include("apps.publishing.urls")),
    path("", include("apps.dashboard.urls")),
    path("admin/", admin.site.urls),
    path("api/", include("apps.dashboard.api.urls")),
    path("api/", include("apps.studio.urls")),
    path("api/", include("apps.ingestion.urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path(
        "api/schema/swagger-ui/",
        SpectacularSwaggerView.as_view(url_name="schema"),
        name="swagger-ui",
    ),
]

urlpatterns += [
    re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT}),
]