from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render

from apps.dashboard.forms import AccountForm, ProviderForm, SourceForm, config_summary
from apps.ingestion.models import RawContentItem, SourceConfig
from apps.publishing.models import PublishLog, PublisherAccount
from apps.studio.models import AIProviderConfig, DraftBundle, DraftVariant
from apps.studio.services import (
    BundleApprovalError,
    approve_bundle_validated,
    reject_bundle,
    save_variant_bodies,
)


def _pk(request, key):
    try:
        return int(request.POST.get(key, ""))
    except (TypeError, ValueError):
        return None


def _bodies_from_request(request, bundle: DraftBundle) -> dict[int, str]:
    bodies = {}
    for variant in bundle.variants.all():
        raw = request.POST.get(f"body_{variant.id}")
        if raw is not None:
            bodies[variant.id] = raw
    return bodies


def _approve(request):
    bundle = get_object_or_404(DraftBundle, pk=_pk(request, "bundle_id"))
    body_errors = save_variant_bodies(bundle, _bodies_from_request(request, bundle))
    if body_errors:
        for message in body_errors:
            messages.error(request, message)
        return
    try:
        approve_bundle_validated(bundle)
    except BundleApprovalError as exc:
        for message in exc.messages:
            messages.error(request, message)
        return
    messages.success(request, f"Allowed bundle {bundle.pk}. Publishing is queued.")


def _reject(request):
    bundle = get_object_or_404(DraftBundle, pk=_pk(request, "bundle_id"))
    reject_bundle(bundle)
    messages.success(request, f"Rejected bundle {bundle.pk}.")


def _save(request):
    bundle = get_object_or_404(DraftBundle, pk=_pk(request, "bundle_id"))
    errors = save_variant_bodies(bundle, _bodies_from_request(request, bundle))
    if errors:
        for message in errors:
            messages.error(request, message)
        return
    messages.success(request, f"Saved bundle {bundle.pk}.")


def _toggle_source(request):
    source = get_object_or_404(SourceConfig, pk=_pk(request, "source_id"))
    source.is_active = not source.is_active
    source.save(update_fields=["is_active", "updated_at"])
    state = "on" if source.is_active else "paused"
    messages.success(request, f"{source.name} is {state}.")


def _toggle_account(request):
    account = get_object_or_404(PublisherAccount, pk=_pk(request, "account_id"))
    account.is_active = not account.is_active
    account.save(update_fields=["is_active", "updated_at"])
    state = "on" if account.is_active else "paused"
    messages.success(request, f"{account.account_key} is {state}.")


def _toggle_auto(request):
    account = get_object_or_404(PublisherAccount, pk=_pk(request, "account_id"))
    account.auto_publish = not account.auto_publish
    account.save(update_fields=["auto_publish", "updated_at"])
    state = "on" if account.auto_publish else "off"
    messages.success(request, f"Auto-publish for {account.account_key} is {state}.")


def _toggle_provider(request):
    provider = get_object_or_404(AIProviderConfig, pk=_pk(request, "provider_id"))
    provider.is_active = not provider.is_active
    provider.save(update_fields=["is_active", "updated_at"])
    state = "on" if provider.is_active else "paused"
    messages.success(request, f"{provider.name} is {state}.")


def _poll(request):
    from apps.ingestion.tasks import poll_all_sources

    try:
        poll_all_sources.delay(force=True)
    except Exception as exc:
        messages.error(request, f"Could not queue the source pull: {exc}")
        return
    messages.success(request, "Source pull queued.")


def _synthesize(request):
    from apps.studio.tasks import synthesize_pending

    try:
        synthesize_pending.delay()
    except Exception as exc:
        messages.error(request, f"Could not queue drafting: {exc}")
        return
    messages.success(request, "Drafting queued. New posts will show up here for approval.")


_ACTIONS = {
    "approve": _approve,
    "reject": _reject,
    "save": _save,
    "toggle_source": _toggle_source,
    "toggle_account": _toggle_account,
    "toggle_auto": _toggle_auto,
    "toggle_provider": _toggle_provider,
    "poll": _poll,
    "synthesize": _synthesize,
}


def _prepare(bundles, *, with_items=False):
    prepared = list(bundles)
    for bundle in prepared:
        bundle.draft_variants = list(bundle.variants.all())
        bundle.preview_items = list(bundle.raw_items.all())[:5] if with_items else []
    return prepared


@staff_member_required
def home(request):
    source_form = SourceForm(prefix="source")
    account_form = AccountForm(prefix="account")
    provider_form = ProviderForm(prefix="provider")

    if request.method == "POST":
        action = request.POST.get("action", "")
        if action == "add_source":
            source_form = SourceForm(request.POST, prefix="source")
            if source_form.is_valid():
                source = source_form.save()
                messages.success(request, f"Added source {source.name}.")
                return redirect("dashboard-home")
            messages.error(request, "The source was not added.")
        elif action == "add_account":
            account_form = AccountForm(request.POST, prefix="account")
            if account_form.is_valid():
                account = account_form.save()
                messages.success(request, f"Added account {account.account_key}.")
                return redirect("dashboard-home")
            messages.error(request, "The account was not added.")
        elif action == "add_provider":
            provider_form = ProviderForm(request.POST, prefix="provider")
            if provider_form.is_valid():
                provider = provider_form.save()
                messages.success(request, f"Added provider {provider.name}.")
                return redirect("dashboard-home")
            messages.error(request, "The provider was not added.")
        elif action in _ACTIONS:
            _ACTIONS[action](request)
            return redirect("dashboard-home")
        elif action:
            messages.error(request, "That action is not available.")
            return redirect("dashboard-home")

    pending_qs = (
        DraftBundle.objects.filter(variants__status=DraftVariant.Status.PENDING).distinct()
        .select_related("raw_group__source", "selected_item__source")
        .prefetch_related(
            Prefetch(
                "variants",
                queryset=DraftVariant.objects.select_related("publisher_account").order_by("id"),
            ),
            Prefetch(
                "raw_items",
                queryset=RawContentItem.objects.select_related("source").order_by("-created_at"),
            ),
        )
        .order_by("-created_at")[:25]
    )
    recent = (
        DraftBundle.objects.exclude(variants__status=DraftVariant.Status.PENDING).distinct()
        .prefetch_related(
            Prefetch(
                "variants",
                queryset=DraftVariant.objects.select_related("publisher_account").order_by("id"),
            )
        )
        .order_by("-updated_at")[:8]
    )
    sources = [
        {"obj": source, "summary": config_summary(source.config)}
        for source in SourceConfig.objects.all()
    ]
    accounts = list(PublisherAccount.objects.all())
    providers = [
        {"obj": provider, "summary": config_summary(provider.config)}
        for provider in AIProviderConfig.objects.all()
    ]
    logs = list(
        PublishLog.objects.select_related("account", "variant").order_by("-updated_at")[:8]
    )
    return render(
        request,
        "dashboard/home.html",
        {
            "source_form": source_form,
            "account_form": account_form,
            "provider_form": provider_form,
            "pending": _prepare(pending_qs, with_items=True),
            "pending_count": DraftBundle.objects.filter(
                variants__status=DraftVariant.Status.PENDING
            )
            .distinct()
            .count(),
            "recent": _prepare(recent),
            "sources": sources,
            "accounts": accounts,
            "providers": providers,
            "logs": logs,
            "active_sources": SourceConfig.objects.filter(is_active=True).count(),
            "active_accounts": PublisherAccount.objects.filter(is_active=True).count(),
        },
    )