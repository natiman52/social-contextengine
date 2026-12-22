"""Group recent raw items that cover the same story."""

from __future__ import annotations

import logging
import re
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from apps.core.urls import canonicalize_url
from apps.ingestion.models import RawContentGroup, RawContentItem

logger = logging.getLogger(__name__)
TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokens(item: RawContentItem) -> set[str]:
    text = f"{item.title or ''} {(item.body or '')[:200]}".lower()
    return {token for token in TOKEN_RE.findall(text) if len(token) > 2}


def jaccard(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    union = left | right
    if not union:
        return 0.0
    return len(left & right) / len(union)


def item_urls(item: RawContentItem) -> set[str]:
    metadata = item.metadata or {}
    values = [
        item.source_url,
        metadata.get("canonical_url"),
        metadata.get("link_url"),
        *(metadata.get("canonical_urls") or []),
    ]
    return {canonicalize_url(str(value)) for value in values if value}


def item_assets(item: RawContentItem) -> set[str]:
    metadata = item.metadata or {}
    urls = set()
    for entry in metadata.get("assets") or []:
        if isinstance(entry, dict) and entry.get("url"):
            urls.add(str(entry["url"]).strip())
        elif entry:
            urls.add(str(entry).strip())
    for key in ("image_url", "video_url"):
        if metadata.get(key):
            urls.add(str(metadata[key]).strip())
    return {url for url in urls if url}


class _UnionFind:
    def __init__(self, ids: list[int]):
        self.parent = {item_id: item_id for item_id in ids}

    def find(self, item_id: int) -> int:
        parent = self.parent[item_id]
        if parent != item_id:
            self.parent[item_id] = self.find(parent)
        return self.parent[item_id]

    def union(self, left: int, right: int) -> None:
        root_left = self.find(left)
        root_right = self.find(right)
        if root_left != root_right:
            self.parent[root_right] = root_left


def cluster_recent_items(*, lookback_hours: int | None = None) -> int:
    hours = lookback_hours if lookback_hours is not None else settings.CLUSTER_LOOKBACK_HOURS
    threshold = settings.CLUSTER_JACCARD_THRESHOLD
    since = timezone.now() - timedelta(hours=hours)
    items = list(
        RawContentItem.objects.filter(created_at__gte=since).select_related("source", "group")
    )
    if not items:
        return 0

    uf = _UnionFind([item.pk for item in items])
    url_index: dict[str, int] = {}
    asset_index: dict[str, int] = {}
    token_map = {item.pk: _tokens(item) for item in items}

    for item in items:
        for url in item_urls(item):
            previous = url_index.get(url)
            if previous is None:
                url_index[url] = item.pk
            else:
                uf.union(previous, item.pk)
        for asset in item_assets(item):
            previous = asset_index.get(asset)
            if previous is None:
                asset_index[asset] = item.pk
            else:
                uf.union(previous, item.pk)

    for index, left in enumerate(items):
        left_tokens = token_map[left.pk]
        if not left_tokens:
            continue
        for right in items[index + 1 :]:
            if uf.find(left.pk) == uf.find(right.pk):
                continue
            if jaccard(left_tokens, token_map[right.pk]) >= threshold:
                uf.union(left.pk, right.pk)

    clusters: dict[int, list[RawContentItem]] = {}
    for item in items:
        clusters.setdefault(uf.find(item.pk), []).append(item)

    assigned = 0
    claimed: set[int] = set()
    for members in clusters.values():
        group = _reuse_or_create_group(members, claimed)
        claimed.add(group.pk)
        member_ids = [item.pk for item in members]
        RawContentItem.objects.filter(pk__in=member_ids).exclude(group=group).update(group=group)
        assigned += len(members)
    RawContentGroup.objects.filter(items__isnull=True, bundles__isnull=True).delete()
    logger.info("clustered %s items into %s stories", assigned, len(clusters))
    return len(clusters)


def _reuse_or_create_group(members: list[RawContentItem], claimed: set[int]) -> RawContentGroup:
    member_ids = [item.pk for item in members]
    shared_ids = {item.group_id for item in members if item.group_id}
    group = None
    if len(shared_ids) == 1:
        candidate_id = next(iter(shared_ids))
        if candidate_id not in claimed:
            outsiders = (
                RawContentItem.objects.filter(group_id=candidate_id)
                .exclude(pk__in=member_ids)
                .exists()
            )
            if not outsiders:
                group = RawContentGroup.objects.filter(pk=candidate_id).first()
    lead = members[0]
    urls = set()
    for item in members:
        urls.update(item_urls(item))
    canonical = next(iter(sorted(urls)), "")
    label = (lead.title or lead.external_id or "")[:255]
    source = lead.source if all(item.source_id == lead.source_id for item in members) else None
    if group is None:
        return RawContentGroup.objects.create(
            source=source,
            label=label,
            canonical_url=canonical[:500],
        )
    updates = []
    if label and group.label != label:
        group.label = label
        updates.append("label")
    if canonical and group.canonical_url != canonical[:500]:
        group.canonical_url = canonical[:500]
        updates.append("canonical_url")
    if group.source_id != (source.pk if source else None):
        group.source = source
        updates.append("source")
    if updates:
        updates.append("updated_at")
        group.save(update_fields=updates)
    return group
