"""Dispatch-time candidate ranking for Step 1."""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import timedelta

from django.conf import settings
from django.db.models import Count, Prefetch
from django.utils import timezone

from apps.ingestion.metadata import SOCIAL_SOURCE_TYPES
from apps.ingestion.models import ContentUsage, RawContentItem
from apps.publishing.models import PublisherAccount


def _age_hours(item: RawContentItem, now) -> float:
    stamp = item.published_at or item.created_at or now
    seconds = max((now - stamp).total_seconds(), 0.0)
    return seconds / 3600.0


def _freshness(item: RawContentItem, now) -> float:
    source_type = (item.metadata or {}).get("source_type") or getattr(item.source, "plugin_name", "")
    half_life = (
        settings.RANK_SOCIAL_HALF_LIFE_HOURS
        if source_type in SOCIAL_SOURCE_TYPES
        else settings.RANK_RSS_HALF_LIFE_HOURS
    )
    half_life = max(float(half_life), 0.1)
    return math.exp(-math.log(2) * _age_hours(item, now) / half_life)


def _text_completeness(item: RawContentItem) -> float:
    text = f"{item.title or ''} {item.body or ''}".strip()
    return min(1.0, len(text) / 280.0)


def _cluster_bonus(item: RawContentItem, cluster_sizes: dict[int, int]) -> float:
    if not item.group_id:
        return 0.0
    size = cluster_sizes.get(item.group_id, 1)
    return min(0.08, 0.03 * max(size - 1, 0))


def _social_lift(item: RawContentItem, now) -> float:
    metadata = item.metadata or {}
    source_type = metadata.get("source_type") or getattr(item.source, "plugin_name", "")
    if source_type not in SOCIAL_SOURCE_TYPES:
        return 0.0
    views = int(metadata.get("views") or 0)
    likes = int(metadata.get("likes") or 0)
    replies = int(metadata.get("replies") or 0)
    reposts = int(metadata.get("reposts") or 0)
    engagement = views + (2 * likes) + (3 * replies) + (3 * reposts)
    velocity = engagement / max(_age_hours(item, now), 0.5)
    lift = min(0.25, 0.08 * math.log1p(velocity))
    if metadata.get("assets") or metadata.get("image_url") or metadata.get("video_url"):
        lift += 0.05
    return lift


def score_item(item: RawContentItem, *, now, max_weight: float, cluster_sizes: dict[int, int]) -> float:
    weight = float(getattr(item.source, "weight", 1.0) or 1.0)
    normalized_weight = weight / max(max_weight, 0.1)
    if (item.metadata or {}).get("author"):
        normalized_weight = min(1.0, normalized_weight + 0.05)
    return (
        (0.45 * _freshness(item, now))
        + (0.20 * normalized_weight)
        + (0.20 * _text_completeness(item))
        + _cluster_bonus(item, cluster_sizes)
        + _social_lift(item, now)
    )


def _usage_blocked(item: RawContentItem, account_ids: set[int]) -> bool:
    usages = list(item.usages.all())
    run_ids = {usage.run_id for usage in usages}
    if len(run_ids) >= settings.CONTENT_MAX_USES:
        return True
    if not account_ids:
        return False
    used_accounts = {usage.publisher_account_id for usage in usages if usage.publisher_account_id}
    return account_ids.issubset(used_accounts)


def candidate_queryset():
    since = timezone.now() - timedelta(hours=settings.CLUSTER_LOOKBACK_HOURS)
    return (
        RawContentItem.objects.filter(created_at__gte=since)
        .select_related("source", "group")
        .prefetch_related(Prefetch("usages", queryset=ContentUsage.objects.all()))
        .annotate(cluster_size=Count("group__items"))
    )


def build_candidate_slate(limit: int | None = None) -> list[RawContentItem]:
    from apps.studio.services import passes_signal_filter

    now = timezone.now()
    accounts = list(PublisherAccount.objects.filter(is_active=True))
    account_ids = {account.id for account in accounts}
    items = [
        item
        for item in candidate_queryset()
        if passes_signal_filter(item) and not _usage_blocked(item, account_ids)
    ]
    if not items:
        return []

    max_weight = max((float(item.source.weight or 1.0) for item in items), default=1.0)
    cluster_sizes = {item.group_id: item.cluster_size for item in items if item.group_id}
    ranked = sorted(
        items,
        key=lambda item: (
            score_item(item, now=now, max_weight=max_weight, cluster_sizes=cluster_sizes),
            item.pk,
        ),
        reverse=True,
    )

    per_cluster: dict[int | None, int] = defaultdict(int)
    per_source: dict[str, int] = defaultdict(int)
    quotas = {
        "telegram": settings.RANK_TELEGRAM_QUOTA,
        "x": settings.RANK_X_QUOTA,
        "rss": settings.RANK_RSS_QUOTA,
    }
    slate: list[RawContentItem] = []
    slate_limit = limit if limit is not None else settings.RANK_SLATE_LIMIT
    cluster_cap = settings.RANK_CLUSTER_CAP

    for item in ranked:
        source_type = (item.metadata or {}).get("source_type") or item.source.plugin_name or "rss"
        if per_source[source_type] >= quotas.get(source_type, settings.RANK_RSS_QUOTA):
            continue
        cluster_key = item.group_id
        if cluster_key and per_cluster[cluster_key] >= cluster_cap:
            continue
        slate.append(item)
        per_source[source_type] += 1
        if cluster_key:
            per_cluster[cluster_key] += 1
        if len(slate) >= slate_limit:
            break
    return slate
