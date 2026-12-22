from django.urls import path

from apps.dashboard.api.auth import LoginView, LogoutView, MeView
from apps.dashboard.api.views import (
    AccountListCreateView,
    AccountUpdateView,
    ConfirmTelegramLoginView,
    ConnectXAccountView,
    StartTelegramLoginView,
    DashboardSummaryView,
    PluginsMetaView,
    ProviderListCreateView,
    ProviderUpdateView,
    PublishLogListView,
    SourceListCreateView,
    SourceUpdateView,
    SynthesizeView,
    UserListCreateView,
    UserUpdateView,
)

urlpatterns = [
    path("auth/login/", LoginView.as_view(), name="api-login"),
    path("auth/logout/", LogoutView.as_view(), name="api-logout"),
    path("auth/me/", MeView.as_view(), name="api-me"),
    path("meta/plugins/", PluginsMetaView.as_view(), name="api-meta-plugins"),
    path("dashboard/summary/", DashboardSummaryView.as_view(), name="api-dashboard-summary"),
    path("publish-logs/", PublishLogListView.as_view(), name="api-publish-logs"),
    path("sources/", SourceListCreateView.as_view(), name="api-sources"),
    path("sources/<int:pk>/", SourceUpdateView.as_view(), name="api-source-detail"),
    path("accounts/", AccountListCreateView.as_view(), name="api-accounts"),
    path("accounts/<int:pk>/", AccountUpdateView.as_view(), name="api-account-detail"),
    path("accounts/<int:pk>/x/connect/", ConnectXAccountView.as_view(), name="api-account-x-connect"),
    path(
        "accounts/<int:pk>/telegram/login/start/",
        StartTelegramLoginView.as_view(),
        name="api-account-telegram-login-start",
    ),
    path(
        "accounts/<int:pk>/telegram/login/confirm/",
        ConfirmTelegramLoginView.as_view(),
        name="api-account-telegram-login-confirm",
    ),
    path("providers/", ProviderListCreateView.as_view(), name="api-providers"),
    path("providers/<int:pk>/", ProviderUpdateView.as_view(), name="api-provider-detail"),
    path("studio/synthesize/", SynthesizeView.as_view(), name="api-synthesize"),
    path("users/", UserListCreateView.as_view(), name="api-users"),
    path("users/<int:pk>/", UserUpdateView.as_view(), name="api-user-detail"),
]