from django.urls import path

from apps.publishing.oauth_views import x_oauth_callback

urlpatterns = [
    path("x/callback/", x_oauth_callback, name="x-oauth-callback"),
]
