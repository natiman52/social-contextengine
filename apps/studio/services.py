import logging
import uuid

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.core.registry import get_plugin
from apps.core.secrets import resolve_secrets
from apps.ingestion.clustering import cluster_recent_items
from apps.ingestion.models import ContentUsage, RawContentGroup, RawContentItem
from apps.publishing.models import PublisherAccount
from apps.publishing.tasks import publish_variant
from apps.studio.models import (
    AIProviderConfig,
    DraftBundle,
    DraftVariant,
)
from apps.studio.synthesis import (
    action_to_variant_fields,
    item_id,
    run_step1,
    run_step2,
    run_step3,
)
from apps.studio.validation import normalize_body, variant_body_error

logger = logging.getLogger(__name__)


def passes_signal_filter(item: RawContentItem) -> bool:
    metadata = item.metadata or {}
    if "views" in metadata and metadata["views"] < settings.SIGNAL_MIN_VIEWS:
        return False
    if "replies" in metadata and metadata["replies"] < settings.SIGNAL_MIN_REPLIES:
        return False
    return True


def complete_with_fallback(prompt: str, schema: type):
    providers = AIProviderConfig.objects.filter(is_active=True).order_by("priority", "id")
    if not providers:
        raise RuntimeError("No active AI providers")
    errors = []
    for provider in providers:
        plugin = get_plugin("ai", provider.plugin_name)()
        try:
            config = resolve_secrets(provider.config or {})
            data = plugin.synthesize(config, prompt, schema)
            validated = schema.model_validate(data)
            return validated.model_dump()
        except Exception as exc:
            logger.warning("AI provider %s failed: %s", provider.plugin_name, exc)
            errors.append(f"{provider.plugin_name}: {exc}")
    raise RuntimeError("All AI providers failed: " + "; ".join(errors))


def run_synthesis_pipeline(items: list[RawContentItem], accounts) -> dict:
    """Run step 1, step 2, then one step 3 call per publisher account."""
    if not items:
        raise ValueError("No source items to evaluate")
    step1, prompt1 = run_step1(items, complete_with_fallback)
    step2, prompt2 = run_step2(step1, items, complete_with_fallback)
    selected = next(
        (item for item in items if item_id(item) in set(step1["sources"])),
        items[0],
    )
    finals = {}
    prompts = ["STEP 1\n" + prompt1, "STEP 2\n" + prompt2]
    for account in accounts:
        step3, prompt3 = run_step3(step2, account, complete_with_fallback)
        finals[account.id] = step3
        prompts.append(f"STEP 3 {account.plugin_type}/{account.account_key}\n" + prompt3)
    return {
        "selected": selected,
        "step1": step1,
        "step2": step2,
        "finals": finals,
        "prompt": "\n\n".join(prompts),
    }


def create_drafts_for_group(
    items: list[RawContentItem], group: RawContentGroup | None = None
) -> list[DraftBundle]:
    accounts = list(PublisherAccount.objects.filter(is_active=True))
    if not accounts:
        return []
    result = run_synthesis_pipeline(items, accounts)
    selected = result["selected"]
    bundle = DraftBundle.objects.create(
        prompt_snapshot=result["prompt"],
        raw_group=group,
        selected_item=selected,
    )
    bundle.raw_items.set(items)
    created_variants = []
    for account in accounts:
        final = result["finals"][account.id]
        asset = action_to_variant_fields(final["final_action"])
        variant = DraftVariant.objects.create(
            bundle=bundle,
            publisher_account=account,
            format_profile=account.format_profile,
            body=final["completed_text"],
            status=DraftVariant.Status.PENDING,
            asset_kind=asset["asset_kind"],
            asset_url=asset["asset_url"],
            asset_title=asset["asset_title"],
            asset_query=asset["asset_query"],
        )
        created_variants.append((variant, account))
        if account.auto_publish and variant_body_error(variant) is None:
            variant_id = variant.id
            account_id = account.id

            def enqueue(vid=variant_id, aid=account_id):
                publish_variant.delay(vid, aid)

            transaction.on_commit(enqueue)
    used_ids = {str(value) for value in (result["step1"].get("sources") or [])}
    used_items = [item for item in items if str(item.pk) in used_ids] or [selected]
    record_content_usage(used_items, accounts, bundle)
    return [bundle]


def record_content_usage(items: list[RawContentItem], accounts, bundle: DraftBundle) -> str:
    run_id = uuid.uuid4().hex
    rows = []
    for item in items:
        for account in accounts:
            rows.append(
                ContentUsage(
                    raw_item=item,
                    publisher_account=account,
                    bundle=bundle,
                    run_id=run_id,
                )
            )
    if rows:
        ContentUsage.objects.bulk_create(rows)
    return run_id


def synthesize_pending() -> int:
    from apps.studio.ranking import build_candidate_slate

    if not PublisherAccount.objects.filter(is_active=True).exists():
        logger.info("synthesis skipped; no active publisher accounts")
        return 0
    if not AIProviderConfig.objects.filter(is_active=True).exists():
        logger.info("synthesis skipped; no active AI providers")
        return 0
    cluster_recent_items()
    created = 0
    for _ in range(settings.SYNTHESIS_MAX_DRAFTS_PER_RUN):
        items = build_candidate_slate()
        if not items:
            break
        group = items[0].group
        try:
            bundles = create_drafts_for_group(items, group)
        except Exception:
            logger.exception("synthesis failed for ranked slate")
            break
        if not bundles:
            logger.error("synthesis produced no drafts for ranked slate")
            break
        created += len(bundles)
    return created


class BundleApprovalError(Exception):
    def __init__(self, messages: list[str]):
        self.messages = messages
        super().__init__("; ".join(messages))


def _pending_variants(bundle: DraftBundle):
    return list(
        bundle.variants.filter(status=DraftVariant.Status.PENDING).select_related(
            "publisher_account"
        )
    )


def save_variant_bodies(bundle: DraftBundle, bodies: dict[int, str] | None = None) -> list[str]:
    """Apply optional body updates and persist valid changes. Returns error messages."""
    errors: list[str] = []
    variants = _pending_variants(bundle)
    updates: list[tuple[DraftVariant, str]] = []
    for variant in variants:
        if bodies is not None:
            if variant.id not in bodies:
                continue
            body = normalize_body(bodies[variant.id])
        else:
            body = normalize_body(variant.body)
        error = variant_body_error(variant, body)
        if error:
            errors.append(error)
            continue
        if variant.body != body:
            updates.append((variant, body))
    for variant, body in updates:
        variant.body = body
        variant.save(update_fields=["body", "updated_at"])
    return errors


def validate_bundle_for_approval(bundle: DraftBundle) -> list[str]:
    errors: list[str] = []
    variants = _pending_variants(bundle)
    if not variants:
        errors.append(f"Bundle {bundle.pk} has no pending draft to allow.")
        return errors
    for variant in variants:
        error = variant_body_error(variant)
        if error:
            errors.append(error)
    return errors


def approve_bundle_validated(bundle: DraftBundle) -> DraftBundle:
    errors = validate_bundle_for_approval(bundle)
    if errors:
        raise BundleApprovalError(errors)
    return approve_bundle(bundle)


def approve_bundle(bundle: DraftBundle) -> DraftBundle:
    """Queue each pending variant. The bundle itself is not published."""
    variant_ids = list(
        bundle.variants.filter(status=DraftVariant.Status.PENDING).values_list(
            "id", "publisher_account_id"
        )
    )

    def enqueue():
        for variant_id, account_id in variant_ids:
            publish_variant.delay(variant_id, account_id)

    transaction.on_commit(enqueue)
    bundle.save(update_fields=["updated_at"])
    return bundle


def approve_variant_validated(variant: DraftVariant) -> DraftVariant:
    if variant.status != DraftVariant.Status.PENDING:
        raise BundleApprovalError([f"{variant.publisher_account.account_key} is not waiting for approval."])
    error = variant_body_error(variant)
    if error:
        raise BundleApprovalError([error])
    return approve_variant(variant)


def approve_variant(variant: DraftVariant) -> DraftVariant:
    """Queue one pending variant without touching the other variants on the bundle."""
    variant_id = variant.id
    account_id = variant.publisher_account_id

    def enqueue():
        publish_variant.delay(variant_id, account_id)

    transaction.on_commit(enqueue)
    variant.bundle.save(update_fields=["updated_at"])
    return variant


def reject_bundle(bundle: DraftBundle) -> DraftBundle:
    bundle.variants.filter(status=DraftVariant.Status.PENDING).update(
        status=DraftVariant.Status.REJECTED
    )
    bundle.save(update_fields=["updated_at"])
    return bundle


def create_manual_draft(
    *,
    body: str,
    accounts: list[PublisherAccount],
    asset_kind: str = "none",
    asset_url: str = "",
    asset_title: str = "",
    publish: bool = False,
) -> DraftBundle:
    if not accounts:
        raise ValueError("Choose at least one account.")
    text = normalize_body(body)
    kind = asset_kind if asset_kind in {choice.value for choice in DraftVariant.AssetKind} else "none"
    url = (asset_url or "").strip()
    if kind == "none" or not url:
        kind = "none"
        url = ""
    bundle = DraftBundle.objects.create(prompt_snapshot="Manual draft")
    for account in accounts:
        DraftVariant.objects.create(
            bundle=bundle,
            publisher_account=account,
            format_profile=account.format_profile,
            body=text,
            status=DraftVariant.Status.PENDING,
            asset_kind=kind,
            asset_url=url,
            asset_title=(asset_title or url)[:500] if url else "",
        )
    if publish:
        return approve_bundle_validated(bundle)
    return bundle


def reject_variant(variant: DraftVariant) -> DraftVariant:
    if variant.status == DraftVariant.Status.PENDING:
        variant.status = DraftVariant.Status.REJECTED
        variant.save(update_fields=["status", "updated_at"])
        variant.bundle.save(update_fields=["updated_at"])
    return variant


def regenerate_profiles(bundle: DraftBundle, profiles: list[str]) -> None:
    """Re-run the three-step pipeline and rewrite matching pending variants."""
    items = list(bundle.raw_items.select_related("source"))
    if not items:
        raise ValueError("Bundle has no source items")
    variants = list(
        bundle.variants.filter(
            format_profile__in=profiles,
            status=DraftVariant.Status.PENDING,
        ).select_related("publisher_account")
    )
    if not variants:
        raise ValueError("Bundle has no pending variants")
    accounts = [variant.publisher_account for variant in variants]
    result = run_synthesis_pipeline(items, accounts)
    for variant in variants:
        final = result["finals"][variant.publisher_account_id]
        asset = action_to_variant_fields(final["final_action"])
        variant.body = final["completed_text"]
        variant.asset_kind = asset["asset_kind"]
        variant.asset_url = asset["asset_url"]
        variant.asset_title = asset["asset_title"]
        variant.asset_query = asset["asset_query"]
        variant.save(
            update_fields=[
                "body",
                "asset_kind",
                "asset_url",
                "asset_title",
                "asset_query",
                "updated_at",
            ]
        )
    bundle.selected_item = result["selected"]
    bundle.prompt_snapshot = result["prompt"]
    bundle.save(update_fields=["selected_item", "prompt_snapshot", "updated_at"])


def regenerate_bundle(bundle: DraftBundle) -> None:
    profiles = list(bundle.variants.values_list("format_profile", flat=True))
    regenerate_profiles(bundle, profiles)
