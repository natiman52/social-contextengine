from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views import View


@method_decorator(never_cache, name="dispatch")
class SpaView(View):
    def get(self, request, *args, **kwargs):
        index = Path(settings.BASE_DIR) / "static" / "app" / "index.html"
        if not index.exists():
            raise Http404("SPA build not found. Run npm run build in frontend/.")
        return FileResponse(index.open("rb"), content_type="text/html")