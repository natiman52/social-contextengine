"""Three-step synthesis. Each AI call returns only the JSON for that step."""

from __future__ import annotations

import hashlib
import json
import re
from urllib.parse import urlparse

from django.conf import settings

from apps.core.schema_builder import Step1Schema, Step2Schema, Step3Schema
from apps.ingestion.models import RawContentItem
from apps.studio.models import DraftVariant, PublisherFormNote, SourceTypeNote

URL_RE = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)
TOKEN_RE = re.compile(r"[a-z0-9']+")
REACTION_HINTS = (
    (("crazy", "wild", "insane", "wow"), ("shock", "surpris", "unexpected", "ban", "block", "refus", "crisis", "outage", "hack", "scandal")),
    (("happy", "glad", "joy"), ("launch", "win", "success", "approv", "celebrat", "shipped", "release")),
    (("fun", "funny"), ("meme", "joke", "funny", "lol", "game", "play")),
    (("love",), ("love", "great", "amazing", "best", "beautiful", "favorite")),
    (("knew",), ("confirm", "finally", "predict", "expected", "again", "already")),
)
STEP_JSON_RULE = (
    "Return ONLY valid JSON. No markdown code fences, no explanations, no trailing commas."
)
ACTION_PRIORITY = ("forward_or_repost", "video", "image", "link", "none")
PUBLISHER_ACTIONS = {
    "telegram": {"forward_or_repost", "video", "image", "link", "none"},
    "x": {"forward_or_repost", "video", "image", "link", "none"},
    "linkedin": {"image", "link", "none"},
}


def _active_source_notes() -> dict[str, str]:
    return dict(SourceTypeNote.objects.filter(is_active=True).values_list("source_type", "note"))


def parse_reactions(raw: str) -> list[str]:
    return [part.strip() for part in (raw or "").split(",") if part.strip()]


TAG_SPLIT_RE = re.compile(r"[\s,]+")
TAG_CLEAN_RE = re.compile(r"[^A-Za-z0-9_]+")


def parse_tags(raw) -> list[str]:
    if raw is None:
        parts = []
    elif isinstance(raw, (list, tuple)):
        parts = []
        for item in raw:
            parts.extend(TAG_SPLIT_RE.split(str(item or "").strip()))
    else:
        parts = TAG_SPLIT_RE.split(str(raw or "").strip())
    tags: list[str] = []
    seen: set[str] = set()
    for part in parts:
        value = TAG_CLEAN_RE.sub("", (part or "").strip().lstrip("#"))
        if not value:
            continue
        key = value.lower()
        if key in seen:
            continue
        seen.add(key)
        tags.append(value)
    return tags


def format_hashtags(tags: list[str]) -> str:
    return " ".join(f"#{tag}" for tag in parse_tags(tags))


def merge_tags(*groups) -> list[str]:
    merged: list[str] = []
    for group in groups:
        merged.extend(parse_tags(group))
    return parse_tags(merged)


def collect_profile_tags() -> list[str]:
    values = PublisherFormNote.objects.filter(is_active=True).values_list("tags", flat=True)
    return merge_tags(*values)


def choose_reaction(raw: str, post_text: str = "") -> str:
    options = parse_reactions(raw)
    if not options:
        return (raw or "").strip() or "Keep the source reaction."
    best = options[0]
    best_score = _hint_score(best, post_text)
    for option in options[1:]:
        score = _hint_score(option, post_text)
        if score > best_score:
            best = option
            best_score = score
    return best


def post_has_tag(text: str, tag: str) -> bool:
    needle = f"#{tag}".lower()
    return needle in (text or "").lower()


def ensure_post_tags(post: str, tags: list[str]) -> str:
    text = (post or "").rstrip()
    wanted = parse_tags(tags)
    missing = [tag for tag in wanted if not post_has_tag(text, tag)]
    if not missing:
        return text
    suffix = format_hashtags(missing)
    if not text:
        return suffix
    return f"{text}\n\n{suffix}"


def fit_text_with_tags(text: str, tags: list[str], char_limit: int | None = None) -> str:
    wanted = parse_tags(tags)
    tagged = ensure_post_tags(text, wanted)
    if not char_limit or len(tagged) <= char_limit:
        return tagged
    suffix = format_hashtags(wanted)
    if not suffix:
        return tagged[:char_limit]
    if len(suffix) >= char_limit:
        return suffix[:char_limit]
    body = (text or "").rstrip()
    for tag in wanted:
        body = re.sub(rf"(?i)(?:^|\s)#{re.escape(tag)}\b", " ", body)
    body = re.sub(r"[ \t]+\n", "\n", body)
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    budget = char_limit - len(suffix) - 2
    if budget < 1:
        return suffix
    return f"{body[:budget].rstrip()}\n\n{suffix}"


def _hint_score(reaction: str, post_text: str) -> int:
    reaction_l = reaction.lower()
    post_l = post_text.lower()
    score = 0
    for reaction_keys, post_keys in REACTION_HINTS:
        if any(key in reaction_l for key in reaction_keys) and any(key in post_l for key in post_keys):
            score += 2
    return score


def publisher_notes(plugin_type: str, post_text: str = "") -> dict[str, str]:
    row = PublisherFormNote.objects.filter(plugin_type=plugin_type, is_active=True).first()
    if not row:
        return {
            "note": f"Publishing form: {plugin_type}. Plain text.",
            "reaction": "Keep the source reaction. Do not invent hype.",
            "tone": "Clear and factual.",
        }
    raw_reaction = row.reaction or "Keep the source reaction. Do not invent hype."
    return {
        "note": row.note or f"Publishing form: {plugin_type}. Plain text.",
        "reaction": parse_reactions(raw_reaction),
        "tone": row.tone or "Clear and factual.",
    }



def _selection_text(step1: dict, items: list[RawContentItem]) -> str:
    parts = [step1.get("best") or ""]
    wanted = set(step1.get("sources") or [])
    for item in items:
        if item_id(item) in wanted:
            parts.extend([item.title or "", item.body or ""])
    return "\n".join(parts)


def item_id(item: RawContentItem) -> str:
    return str(item.pk)


def _item_block(item: RawContentItem) -> list[str]:
    metadata = item.metadata or {}
    source = getattr(item, "source", None)
    source_type = getattr(source, "plugin_name", "") or ""
    source_notes = _active_source_notes()
    lines = [
        f"RAW ITEM ID: {item_id(item)}",
        f"EXTERNAL ID: {item.external_id}",
        f"SOURCE TYPE: {source_type}",
        source_notes.get(source_type)
        or "Source item. Keep its subject separate from the other items.",
        f"AUTHOR: {metadata.get('author') or ''}",
        f"URL: {item.source_url or ''}",
        f"TITLE: {item.title}",
        f"IMAGE URL: {metadata.get('image_url') or ''}",
        f"VIDEO URL: {metadata.get('video_url') or ''}",
        f"VIEWS: {metadata.get('views') if 'views' in metadata else ''}",
        f"FORWARD REF: {metadata.get('forward_ref') or item.external_id or ''}",
        f"PLATFORM ORIGIN: {metadata.get('platform_origin') or source_type or 'other'}",
        item.body or "",
        "---",
    ]
    return lines


CHATTER_CUES = (
    "what do you think",
    "thoughts?",
    "drop a comment",
    "like if",
    "rt if",
    "follow for",
    "gm ",
    "gn ",
)
MARKDOWN_URL_RE = re.compile(r"\((https?://[^)\s]+)\)", re.IGNORECASE)


def is_chatter_item(item: RawContentItem) -> bool:
    text = f"{item.title or ''} {item.body or ''}".strip()
    if not text:
        return True
    compact = re.sub(r"\s+", " ", text)
    letters = re.sub(r"[^A-Za-z0-9]+", "", compact)
    if len(letters) < 12:
        return True
    lowered = compact.lower()
    if len(compact) < 80 and any(cue in lowered for cue in CHATTER_CUES):
        return True
    if len(compact) < 28 and compact.endswith("?"):
        return True
    return False


def drop_chatter(items: list[RawContentItem]) -> list[RawContentItem]:
    kept = [item for item in items if not is_chatter_item(item)]
    return kept or list(items)


def _usable_http_url(value: str | None) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    markdown = MARKDOWN_URL_RE.search(raw)
    if markdown:
        raw = markdown.group(1)
    raw = raw.rstrip(").,;\"'")
    parsed = urlparse(raw)
    if parsed.scheme in {"http", "https"} and parsed.netloc:
        return raw
    return ""


def collect_item_urls(item: RawContentItem) -> list[str]:
    metadata = item.metadata or {}
    values = [
        item.source_url,
        metadata.get("image_url"),
        metadata.get("video_url"),
        metadata.get("link_url"),
        metadata.get("canonical_url"),
        *(metadata.get("canonical_urls") or []),
    ]
    for asset in metadata.get("assets") or []:
        if isinstance(asset, dict) and asset.get("url"):
            values.append(asset.get("url"))
    values.extend(URL_RE.findall(item.body or ""))
    urls: list[str] = []
    seen: set[str] = set()
    for value in values:
        url = _usable_http_url(value)
        if url and url not in seen:
            seen.add(url)
            urls.append(url)
    return urls


def normalize_external_sources(raw, items: list[RawContentItem], sources: list[str]) -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()

    def add(value) -> None:
        url = _usable_http_url(value)
        if url and url not in seen:
            seen.add(url)
            urls.append(url)

    for value in raw or []:
        add(value)
    if urls:
        return urls
    wanted = set(sources)
    for item in items:
        if item_id(item) in wanted:
            for url in collect_item_urls(item):
                add(url)
    return urls


def collect_source_facts(items: list[RawContentItem]) -> dict:
    urls: set[str] = set()
    refs: set[str] = set()
    origins: set[str] = set()
    for item in items:
        metadata = item.metadata or {}
        source = getattr(item, "source", None)
        source_type = getattr(source, "plugin_name", "") or ""
        origin = str(metadata.get("platform_origin") or source_type or "other").lower()
        if origin not in {"telegram", "x"}:
            origin = "other" if origin not in {"telegram", "x", "other"} else origin
        origins.add(origin if origin in {"telegram", "x", "other"} else "other")
        for value in (
            item.source_url,
            metadata.get("image_url"),
            metadata.get("video_url"),
            metadata.get("link_url"),
            metadata.get("canonical_url"),
            *(metadata.get("canonical_urls") or []),
        ):
            if value:
                urls.add(str(value).strip())
        for asset in metadata.get("assets") or []:
            if isinstance(asset, dict) and asset.get("url"):
                urls.add(str(asset["url"]).strip())
        for match in URL_RE.findall(item.body or ""):
            urls.add(match.rstrip(").,;"))
        for value in (
            metadata.get("forward_ref"),
            item.external_id,
            item.source_url,
        ):
            if value:
                refs.add(str(value).strip())
    return {"urls": urls, "refs": refs, "origins": origins}


def _allowed_url(url: str | None, allowed: set[str]) -> str | None:
    if not url:
        return None
    candidate = str(url).strip()
    if candidate in allowed:
        return candidate
    parsed = urlparse(candidate)
    if parsed.scheme in {"http", "https"} and candidate in allowed:
        return candidate
    return None


def sanitize_step2(
    data: dict,
    items: list[RawContentItem],
    allowed_ids: list[str],
    extra_urls: list[str] | None = None,
    extra_tags: list[str] | None = None,
) -> dict:
    facts = collect_source_facts(items)
    for value in extra_urls or []:
        url = _usable_http_url(value)
        if url:
            facts["urls"].add(url)
    source_ids = [str(value) for value in (data.get("source") or []) if str(value) in allowed_ids]
    if not source_ids:
        source_ids = list(allowed_ids)
    actions = data.get("actions") or {}
    forward = dict(actions.get("forward_or_repost") or {})
    image = dict(actions.get("image") or {})
    video = dict(actions.get("video") or {})
    link = dict(actions.get("link") or {})

    origin = str(forward.get("platform_origin") or "other").lower()
    if origin not in {"telegram", "x", "other"}:
        origin = "other"
    ref = str(forward.get("ref") or "").strip() or None
    if ref and ref not in facts["refs"] and ref not in facts["urls"]:
        ref = None
    forward_ok = bool(forward.get("eligible")) and bool(ref)
    image_url = _allowed_url(image.get("url"), facts["urls"])
    video_url = _allowed_url(video.get("url"), facts["urls"])
    link_url = _allowed_url(link.get("url"), facts["urls"])
    tags = merge_tags(extra_tags or [], data.get("tags") or [])
    return {
        "post": ensure_post_tags((data.get("post") or "").strip(), tags),
        "source": source_ids,
        "tags": tags,
        "actions": {
            "forward_or_repost": {
                "eligible": forward_ok,
                "platform_origin": origin,
                "ref": ref if forward_ok else None,
            },
            "image": {"eligible": bool(image.get("eligible")) and bool(image_url), "url": image_url},
            "video": {"eligible": bool(video.get("eligible")) and bool(video_url), "url": video_url},
            "link": {"eligible": bool(link.get("eligible")) and bool(link_url), "url": link_url},
        },
    }


def supported_actions(plugin_type: str) -> set[str]:
    return PUBLISHER_ACTIONS.get(plugin_type, {"link", "none"})


def choose_final_action(step2: dict, plugin_type: str, model_action: dict | None = None) -> dict:
    actions = step2.get("actions") or {}
    supported = supported_actions(plugin_type)
    forward = actions.get("forward_or_repost") or {}
    origin = str(forward.get("platform_origin") or "other")
    if (
        "forward_or_repost" in supported
        and forward.get("eligible")
        and forward.get("ref")
        and origin == plugin_type
    ):
        return {"type": "forward_or_repost", "value": forward.get("ref")}
    video = actions.get("video") or {}
    if "video" in supported and video.get("eligible") and video.get("url"):
        return {"type": "video", "value": video.get("url")}
    image = actions.get("image") or {}
    if "image" in supported and image.get("eligible") and image.get("url"):
        return {"type": "image", "value": image.get("url")}
    chosen = str((model_action or {}).get("type") or "none")
    link = actions.get("link") or {}
    if (
        chosen == "link"
        and "link" in supported
        and link.get("eligible")
        and link.get("url")
    ):
        return {"type": "link", "value": link.get("url")}
    return {"type": "none", "value": None}


def build_step1_prompt(items: list[RawContentItem]) -> str:
    profile_tags = collect_profile_tags()
    lines = [
        "STEP 1",
        "I am a software engineer which lives in Ethiopia and I need you to help me select the best item or topic for a post. I am using the following criteria to select the best item or topic.",
        "Follow this scoring and selection sequence exactly.",
        "1. Eliminate chatter first. Discard low-value noise, questions, emoji-only posts, and calls for replies before scoring. Example: out of 5 candidates, drop the 2 chatter items and evaluate the remaining 3.",
        "2. Score each surviving candidate with a base score from 0 to 100.",
        "- Prefer news and product updates over questions, emoji, or calls for replies.",
        "- Prefer a concrete event, launch, or report with a named project or person.",
        "- Prefer RSS over other types only if RSS is news or important info.",
        "3. Apply a high-value external-source verification boost after the base scores.",
        "- Check the outer or external sources linked or used to confirm each surviving candidate. Do this after chatter is gone so token cost stays lower.",
        "- Treat authoritative external confirmation as a high-value bonus of +40 to +50 points. Examples: BBC, major news outlets, or high-profile YouTube creators or videos.",
        "- The bonus must be large enough to reorder the standings. If three survivors score 90, 60, and 40, and the 40-point item is backed by BBC or a top YouTube video, +40 to +50 brings it to 80-90. If the 60-point item gets the same caliber of confirmation, it rises to 100-110 and wins.",
        "- Need something that is not just relevant but booming, meaning it is confirmed by more than one source.",
        "4. Select the single highest final score after the verification boost.",
        "- Include only the RawItem IDs that contributed to the chosen post.",
        "- Exclude rejected candidates.",
        "- Return every relevant, usable verification URL for the winning item in external_sources.",
        "- Do not filter, rank, or pick a single best URL inside external_sources. Step 2 will inspect the full list.",
        "- If no external URLs are found, return external_sources as [].",
        "5. Generate additional tags for the winning item.",
        "- Profile notes already contain these tags. Do not repeat them in tags.",
        f"- PROFILE NOTE TAGS: {format_hashtags(profile_tags) or '(none)'}",
        "- Return extra topic tags that fit the winning item, such as a named project, place, or subject.",
        "- If no extra tags fit, return tags as [].",
        STEP_JSON_RULE,
        'Output schema: {"best": "string", "sources": ["raw_item_id_1"], "external_sources": ["https://example.com/source"], "tags": ["topic"]}',
        "CANDIDATES:",
    ]
    for item in items:
        lines.extend(_item_block(item))
    return "\n".join(lines)


def build_step2_prompt(step1: dict, items: list[RawContentItem]) -> str:
    tags = merge_tags(collect_profile_tags(), step1.get("tags") or [])
    lines = [
        "STEP 2",
        "Using Step 1 output, draft the base post text for each publisher.",
        "List ALL potentially available actions across platforms. Do not filter by publisher availability.",
        "populate url or ref if that exact value is present in the source data or in Step 1 external_sources, otherwise search and find additional assets if post is below 100 characters.",
        "Inspect every URL in Step 1 external_sources and choose the best media or assets from that full list. Do not ignore unused verification URLs.",
        "The accounts did not make these products or live these events unless that exact item says so.",
        "Do not write as the creator.",
        "Every post must include tags. Use the profile note tags plus the extra tags from Step 1.",
        f"REQUIRED TAGS: {format_hashtags(tags) or '(none)'}",
        "Put those hashtags on the post. Return the same tags in the tags array.",
        STEP_JSON_RULE,
        "Output schema:",
        json.dumps(
            {
                "post": "string",
                "source": ["raw_item_id_1"],
                "tags": ["ethiopia", "topic"],
                "actions": {
                    "forward_or_repost": {
                        "eligible": False,
                        "platform_origin": "telegram | x | other",
                        "ref": None,
                    },
                    "image": {"eligible": False, "url": None},
                    "video": {"eligible": False, "url": None},
                    "link": {"eligible": False, "url": None},
                },
            }
        ),
        "STEP 1 OUTPUT:",
        json.dumps(step1),
        "SELECTED SOURCE ITEMS:",
    ]
    wanted = set(step1.get("sources") or [])
    for item in items:
        if item_id(item) in wanted:
            lines.extend(_item_block(item))
    return "\n".join(lines)


def build_step3_prompt(step2: dict, account) -> str:
    notes = publisher_notes(account.plugin_type, step2.get("post") or "")
    lines = [
        "STEP 3",
        f"Target publisher: {account.plugin_type}",
        f"Account: {account.account_key}",
        f"Character limit: {account.char_limit}",
        f"Minimum text length: {settings.POST_MIN_CHARS} characters unless final_action is not none.",
        "If there is no asset, write a complete post that meets the minimum text length.",
        "If an image, video, link, or forward is attached, a shorter caption is allowed.",
        "Apply final platform formatting, reaction, and tone.",
        "Use only the single reaction below. Do not add the other unused reactions.",
        "Select exactly ONE final_action that is supported and available for this publisher.",
        "Action priority, highest to lowest:",
        "1. forward_or_repost — only if publisher matches platform_origin and the action is available.",
        "2. video — if supported and available.",
        "3. image — if supported and available.",
        "4. link — fallback only if necessary; prefer none over including a link whenever possible.",
        "5. none — text-only post.",
        f"Supported actions for this publisher: {', '.join(sorted(supported_actions(account.plugin_type)))}",
        f"FORMAT NOTE: {notes['note']}",
        f"REACTION: {notes['reaction']}",
        f"TONE: {notes['tone']}",
        "Keep every required hashtag on the final post.",
        f"REQUIRED TAGS: {format_hashtags(step2.get('tags') or []) or '(none)'}",
        STEP_JSON_RULE,
        'Output schema: {"completed_text": "string", "source": ["raw_item_id_1"], "tags": ["ethiopia"], "final_action": {"type": "forward_or_repost | video | image | link | none", "value": "string | null"}}',
        "STEP 2 OUTPUT:",
        json.dumps(step2),
    ]
    return "\n".join(lines)


def run_step1(items: list[RawContentItem], complete) -> tuple[dict, str]:
    candidates = drop_chatter(items)
    prompt = build_step1_prompt(candidates)
    data = complete(prompt, Step1Schema)
    allowed = {item_id(item) for item in candidates}
    sources = [str(value) for value in (data.get("sources") or []) if str(value) in allowed]
    if not sources and candidates:
        sources = [item_id(candidates[0])]
    best = (data.get("best") or "").strip()
    if not best and candidates:
        selected = next((item for item in candidates if item_id(item) == sources[0]), candidates[0])
        best = selected.title or selected.body or item_id(selected)
    external_sources = normalize_external_sources(
        data.get("external_sources"),
        candidates,
        sources,
    )
    profile_tags = {tag.lower() for tag in collect_profile_tags()}
    tags = [tag for tag in parse_tags(data.get("tags")) if tag.lower() not in profile_tags]
    return {
        "best": best,
        "sources": sources,
        "external_sources": external_sources,
        "tags": tags,
    }, prompt


def run_step2(step1: dict, items: list[RawContentItem], complete) -> tuple[dict, str]:
    selected = [item for item in items if item_id(item) in set(step1.get("sources") or [])]
    if not selected:
        selected = items[:1]
    prompt = build_step2_prompt(step1, items)
    data = complete(prompt, Step2Schema)
    required_tags = merge_tags(collect_profile_tags(), step1.get("tags") or [])
    cleaned = sanitize_step2(
        data,
        selected,
        [item_id(item) for item in selected],
        extra_urls=step1.get("external_sources") or [],
        extra_tags=required_tags,
    )
    if not cleaned["post"]:
        cleaned["post"] = step1.get("best") or (selected[0].body if selected else "")
    cleaned["tags"] = merge_tags(required_tags, cleaned.get("tags") or [])
    cleaned["post"] = ensure_post_tags(cleaned["post"], cleaned["tags"])
    return cleaned, prompt


def run_step3(step2: dict, account, complete) -> tuple[dict, str]:
    prompt = build_step3_prompt(step2, account)
    data = complete(prompt, Step3Schema)
    tags = merge_tags(step2.get("tags") or [], data.get("tags") or [])
    text = (data.get("completed_text") or step2.get("post") or "").strip()
    text = fit_text_with_tags(text, tags, account.char_limit)
    source_ids = [str(value) for value in (data.get("source") or step2.get("source") or [])]
    action = choose_final_action(step2, account.plugin_type, data.get("final_action") or {})
    return {
        "completed_text": text,
        "source": source_ids or list(step2.get("source") or []),
        "tags": tags,
        "final_action": action,
    }, prompt


def action_to_variant_fields(action: dict) -> dict:
    kind = str(action.get("type") or "none")
    allowed = {choice.value for choice in DraftVariant.AssetKind}
    if kind not in allowed:
        kind = DraftVariant.AssetKind.NONE
    value = action.get("value") or ""
    return {
        "asset_kind": kind,
        "asset_url": value,
        "asset_title": kind if kind != "none" else "",
        "asset_query": "",
    }
