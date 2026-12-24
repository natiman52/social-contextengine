from django.contrib.auth.models import User
from rest_framework import generics, status
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.registry import plugin_names
from apps.dashboard.api.serializers import (
    AccountCreateSerializer,
    AccountSerializer,
    AccountUpdateSerializer,
    DashboardSummarySerializer,
    ProviderCreateSerializer,
    ProviderSerializer,
    ProviderUpdateSerializer,
    PublishLogSerializer,
    SourceCreateSerializer,
    SourceSerializer,
    SourceUpdateSerializer,
    UserCreateSerializer,
    UserSerializer,
    UserUpdateSerializer,
)
from apps.ingestion.models import SourceConfig
from apps.publishing.models import PublishLog, PublisherAccount
from apps.publishing.telegram_login_flow import confirm_telegram_login, start_telegram_login
from apps.publishing.x_oauth_flow import default_redirect_uri, start_x_oauth
from apps.studio.models import AIProviderConfig, DraftBundle, DraftVariant
from apps.studio.tasks import synthesize_pending


class PluginsMetaView(APIView):
    def get(self, request):
        return Response(
            {
                "source": plugin_names("source"),
                "publisher": plugin_names("publisher"),
                "ai": plugin_names("ai"),
            }
        )


class DashboardSummaryView(APIView):
    def get(self, request):
        data = {
            "pending_count": DraftBundle.objects.filter(
                variants__status=DraftVariant.Status.PENDING
            )
            .distinct()
            .count(),
            "active_sources": SourceConfig.objects.filter(is_active=True).count(),
            "active_accounts": PublisherAccount.objects.filter(is_active=True).count(),
        }
        return Response(DashboardSummarySerializer(data).data)


class PublishLogListView(generics.ListAPIView):
    serializer_class = PublishLogSerializer

    def get_queryset(self):
        limit = int(self.request.query_params.get("limit", 8))
        return PublishLog.objects.select_related("account", "variant").order_by("-updated_at")[:limit]


class SourceListCreateView(generics.ListCreateAPIView):
    queryset = SourceConfig.objects.all()

    def get_serializer_class(self):
        if self.request.method == "POST":
            return SourceCreateSerializer
        return SourceSerializer

    def create(self, request, *args, **kwargs):
        serializer = SourceCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        source = serializer.save()
        return Response(SourceSerializer(source).data, status=status.HTTP_201_CREATED)


class SourceUpdateView(generics.UpdateAPIView):
    queryset = SourceConfig.objects.all()
    serializer_class = SourceUpdateSerializer
    http_method_names = ["patch", "head", "options"]

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        source = serializer.save()
        return Response(SourceSerializer(source).data)


class AccountListCreateView(generics.ListCreateAPIView):
    queryset = PublisherAccount.objects.all()

    def get_serializer_class(self):
        if self.request.method == "POST":
            return AccountCreateSerializer
        return AccountSerializer

    def create(self, request, *args, **kwargs):
        serializer = AccountCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        account = serializer.save()
        return Response(AccountSerializer(account).data, status=status.HTTP_201_CREATED)


class AccountUpdateView(generics.UpdateAPIView):
    queryset = PublisherAccount.objects.all()
    serializer_class = AccountUpdateSerializer
    http_method_names = ["patch", "head", "options"]

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        account = serializer.save()
        return Response(AccountSerializer(account).data)


class ConnectXAccountView(APIView):
    def post(self, request, pk):
        account = PublisherAccount.objects.filter(pk=pk).first()
        if account is None:
            return Response({"detail": "Account not found."}, status=status.HTTP_404_NOT_FOUND)
        try:
            authorize_url = start_x_oauth(account, redirect_uri=default_redirect_uri())
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"authorize_url": authorize_url})


class StartTelegramLoginView(APIView):
    def post(self, request, pk):
        account = PublisherAccount.objects.filter(pk=pk).first()
        if account is None:
            return Response({"detail": "Account not found."}, status=status.HTTP_404_NOT_FOUND)
        try:
            attempt = start_telegram_login(
                account,
                phone=str(request.data.get("phone") or ""),
                api_id=str(request.data.get("api_id") or ""),
                api_hash=str(request.data.get("api_hash") or ""),
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            return Response({"detail": str(exc)[:300]}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"attempt_id": attempt.id, "needs_code": True})


class ConfirmTelegramLoginView(APIView):
    def post(self, request, pk):
        account = PublisherAccount.objects.filter(pk=pk).first()
        if account is None:
            return Response({"detail": "Account not found."}, status=status.HTTP_404_NOT_FOUND)
        try:
            attempt_id = int(request.data.get("attempt_id") or 0)
        except (TypeError, ValueError):
            attempt_id = 0
        if not attempt_id:
            return Response({"detail": "attempt_id is required."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            result = confirm_telegram_login(
                account,
                attempt_id=attempt_id,
                code=str(request.data.get("code") or ""),
                password=str(request.data.get("password") or ""),
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            return Response({"detail": str(exc)[:300]}, status=status.HTTP_400_BAD_REQUEST)
        return Response(result)


class ProviderListCreateView(generics.ListCreateAPIView):
    queryset = AIProviderConfig.objects.all()

    def get_serializer_class(self):
        if self.request.method == "POST":
            return ProviderCreateSerializer
        return ProviderSerializer

    def create(self, request, *args, **kwargs):
        serializer = ProviderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        provider = serializer.save()
        return Response(ProviderSerializer(provider).data, status=status.HTTP_201_CREATED)


class ProviderUpdateView(generics.UpdateAPIView):
    queryset = AIProviderConfig.objects.all()
    serializer_class = ProviderUpdateSerializer
    http_method_names = ["patch", "head", "options"]

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        provider = serializer.save()
        return Response(ProviderSerializer(provider).data)


class SynthesizeView(APIView):
    def post(self, request):
        try:
            synthesize_pending.delay()
        except Exception as exc:
            return Response(
                {"detail": f"Could not queue drafting: {exc}"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response({"queued": True}, status=status.HTTP_202_ACCEPTED)


class UserListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsAdminUser]
    queryset = User.objects.order_by("username")

    def get_serializer_class(self):
        if self.request.method == "POST":
            return UserCreateSerializer
        return UserSerializer


class UserUpdateView(generics.UpdateAPIView):
    permission_classes = [IsAdminUser]
    queryset = User.objects.all()
    serializer_class = UserUpdateSerializer
    http_method_names = ["patch", "head", "options"]

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(UserSerializer(user).data)