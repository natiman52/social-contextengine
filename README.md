# Content Engine

Plugin-based ingest, draft, and publish pipeline. Sources, AI providers, and publishers register themselves; adding another one does not require a core edit.

Telegram ingestion reads public channel pages (`https://t.me/s/<username>`) over HTTP. Telegram publishing uses a userbot session so it can forward channel posts. X publishing uses OAuth 2.0 with PKCE. X ingestion uses the X API v2 with a bearer token, a list of users, and a list of tags.

The React dashboard lets you review drafts, edit text and media, approve one publisher variant at a time, compose a post by hand, and manage sources, accounts, providers, and users.

## Table of contents

- [Overview and architecture](#overview-and-architecture)
- [Setup and configuration](#setup-and-configuration)
- [Configure a pipeline](#configure-a-pipeline)
- [How it works](#how-it-works)
- [Draft and publish](#draft-and-publish)
- [Plugin authoring guide](#plugin-authoring-guide)
- [API and CLI reference](#api-and-cli-reference)
- [OAuth and userbot setup](#oauth-and-userbot-setup)
- [Troubleshooting](#troubleshooting)

## Overview and architecture

Content Engine turns public posts and articles into platform-ready drafts, then publishes each approved draft to its own account.

```mermaid
flowchart TD
    A[Sources: RSS, Telegram public pages, X API] --> B[Ingestion poll]
    B --> C[RawContentItem store with content-hash dedupe]
    C --> D[48h story clustering into RawContentGroup]
    D --> E[Signal filter and usage limits]
    E --> F[Deterministic pre-ranking slate]
    F --> G[Step 1: drop chatter, score, verification boost]
    G --> H[Step 2: base post and candidate actions]
    H --> I[Step 3 x N: one call per publisher account]
    I --> J[DraftBundle with one DraftVariant per account]
    J --> K[Dashboard edit: text, image, video, URL]
    K --> L[Approve or reject a variant or remaining bundle]
    L --> M[Per-variant publish queue]
    M --> N[Publisher plugin]
    N --> O{Transient error?}
    O -->|yes| P[Retry that variant and account]
    P --> N
    O -->|no| Q[PublishLog SUCCESS or FAILED]
```

ASCII view of the same path:

```text
poll sources
    -> store RawContentItem (dedupe by content_hash and source+external_id)
    -> cluster last 48h into RawContentGroup
    -> drop low-signal social items and already-used items
    -> rank a mixed slate
    -> Step 1 JSON: pick the story, return external_sources
    -> Step 2 JSON: draft the base post and list actions
    -> Step 3 JSON once per account: platform text + one final_action
    -> pending DraftVariant rows
    -> edit / approve / reject
    -> publish that variant; retry only that variant on a transient failure
```

### Built-in plugins

| Category | Name | Role |
| --- | --- | --- |
| Source | `rss` | Reads a feed URL, extracts article text with Trafilatura, and keeps enclosure or media URLs. |
| Source | `telegram` | Scrapes `https://t.me/s/<username>` for public channels. No bot token and no user session. |
| Source | `x` | Fetches recent posts for configured usernames and hashtag searches with a bearer token. |
| AI | `gemini` | Gemini JSON synthesis. Default model: `gemini-2.0-flash`. |
| AI | `grok` | xAI OpenAI-compatible JSON synthesis. Default model: `grok-4-latest`, default base URL: `https://api.x.ai/v1`. |
| Publisher | `telegram` | Posts to a channel. Forwarding needs a Telethon userbot. A `bot_token` can stay as a text-only fallback. |
| Publisher | `x` | Posts, reposts, and media uploads with OAuth 2.0 PKCE tokens. |
| Publisher | `linkedin` | Posts commentary through the LinkedIn REST Posts API and refreshes tokens when they expire. |

### Stack

- Django 5.2, Django REST Framework, token auth, drf-spectacular
- MySQL 8.4, Redis 7, Celery worker, Celery Beat with the database scheduler
- React, Vite, Tailwind CSS, TanStack Query, axios
- Encrypted JSON credentials with Fernet (`FIELD_ENCRYPTION_KEY`)
- `env:VAR_NAME` secret references resolved when a plugin runs

## Setup and configuration

### Requirements

- Docker and Docker Compose
- Optional local frontend work: Node.js 20+
- Optional local Python work: Python 3.12, MySQL client libraries, Redis

### Environment variables

If the repository includes `.env.example`:

```bash
cp .env.example .env
```

If that file is missing, create `.env` with the values below. Replace every placeholder before storing real credentials.

```bash
# Replace FIELD_ENCRYPTION_KEY before storing real credentials:
# python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Generate a Fernet key:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

| Variable | Purpose | Default |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | Django secret | `dev-only-change-me` |
| `DJANGO_DEBUG` | `1` enables debug | `0` |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hosts | `localhost,127.0.0.1,test.natiman.dev,content.natiman.dev` |
| `CSRF_TRUSTED_ORIGINS` | HTTPS and local origins allowed to submit forms | `http://localhost:8005,http://127.0.0.1:8005,http://localhost:5173,https://content.natiman.dev` |
| `FIELD_ENCRYPTION_KEY` | Fernet key for encrypted JSON fields | Dev-only zero key; replace it |
| `DB_NAME` / `DB_USER` / `DB_PASSWORD` / `DB_HOST` / `DB_PORT` | MySQL connection | `content_engine` / `content` / `content` / empty / `3306` |
| `MYSQL_ROOT_PASSWORD` | Compose MySQL root password | `root` |
| `REDIS_URL` | Celery broker and result backend | `redis://localhost:6379/0` |
| `CORS_ALLOWED_ORIGINS` | Browser origins allowed to call the API | `http://localhost:5173,https://content.natiman.dev` |
| `PUBLIC_BASE_URL` | Absolute origin prepended to uploaded media URLs | empty, so uploads stay relative `/media/...` |
| `GEMINI_API_KEY` | Gemini key when a provider uses `env:GEMINI_API_KEY` | empty |
| `GROK_API_KEY` | Grok key when a provider uses `env:GROK_API_KEY` | empty |
| `TG_API_ID` / `TG_API_HASH` | Telegram app credentials for the userbot | empty |
| `X_CLIENT_ID` / `X_CLIENT_SECRET` | X OAuth 2.0 app credentials | empty |
| `X_OAUTH_REDIRECT_URI` | X callback URL | `http://localhost:8005/oauth/x/callback/` |
| `LI_ACCESS_TOKEN` / `LI_REFRESH_TOKEN` / `LI_CLIENT_ID` / `LI_CLIENT_SECRET` | LinkedIn publisher secrets when credentials use `env:` | empty |
| `SIGNAL_MIN_VIEWS` | Drop social items whose `views` are below this | `0` |
| `SIGNAL_MIN_REPLIES` | Drop social items whose `replies` are below this | `0` |
| `POST_MIN_CHARS` | Minimum length for a text-only post | `80` |
| `SYNTHESIS_WINDOW_MINUTES` | Synthesis window setting | `180` |
| `TOKEN_OVERLAP_THRESHOLD` | Token overlap setting | `0.25` |
| `SOCIAL_POLL_ITEM_LIMIT` | Max recent social items kept from one poll | `10` |
| `CLUSTER_LOOKBACK_HOURS` | Story clustering and candidate lookback | `48` |
| `CLUSTER_JACCARD_THRESHOLD` | Text-overlap threshold for clustering | `0.45` |
| `CONTENT_MAX_USES` | Max synthesis runs that may reuse one raw item | `1` |
| `CONTENT_TTL_HOURS` | Delete unused raw items older than this | `168` |
| `SYNTHESIS_MAX_DRAFTS_PER_RUN` | Bundles created in one synthesis pass | `3` |
| `RANK_SLATE_LIMIT` | Max items sent to Step 1 | `10` |
| `RANK_CLUSTER_CAP` | Max items kept from one story group | `2` |
| `RANK_TELEGRAM_QUOTA` / `RANK_X_QUOTA` / `RANK_RSS_QUOTA` | Per-source-type slate quotas | `4` / `4` / `4` |
| `RANK_SOCIAL_HALF_LIFE_HOURS` | Freshness half-life for Telegram and X | `6` |
| `RANK_RSS_HALF_LIFE_HOURS` | Freshness half-life for RSS | `24` |

`env:VAR_NAME` is resolved when the plugin runs, so the secret can stay in the environment. Encrypted fields store the `env:` reference itself; they do not store the resolved secret.

When `DB_HOST` is unset, Django uses SQLite at `db.sqlite3`. Compose always sets `DB_HOST=db`.

### Production Compose

```bash
cp .env.example .env
# Replace FIELD_ENCRYPTION_KEY before storing real credentials:
# python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
docker compose up --build
docker compose exec web python manage.py createsuperuser
```

Open the React dashboard at `http://localhost:8005/` and sign in with any user account (`createsuperuser` works). From there you can allow or reject a draft, add a source, add a publisher account, and add an AI provider. Admin stays at `http://localhost:8005/admin/`, and the API schema at `http://localhost:8005/api/schema/swagger-ui/`.

Production Compose starts MySQL, Redis, Gunicorn on container port 8000 mapped to host `8005`, a Celery worker, and Beat. The image builds the React app into static files that Django serves. Uploaded media is stored in `/var/www/content.natiman.dev/mediafiles`, and collected static files are stored in `/var/www/content.natiman.dev/staticfiles`.

### Development with live reload

Stop the production Compose stack first if it is using ports 8005 or 5173, then:

```bash
docker compose -f docker-compose.dev.yml up --build
docker compose -f docker-compose.dev.yml exec web python manage.py createsuperuser
```

This starts Django with `runserver` on `http://localhost:8005/` and the React Vite dev server on `http://localhost:5173/`. MySQL, Redis, Celery worker, and Beat stay the same as the production Compose file. Source is bind-mounted, so code changes reload without rebuilding the images.

The Vite container proxies `/api`, `/admin`, and `/media` to Django. Use `http://localhost:5173/` while developing the UI.

### Frontend development

```bash
cd frontend
npm install
npm run dev
```

The UI uses **React**, **Tailwind CSS** (`@tailwindcss/vite`), and **axios** (via `frontend/src/api/client.js`) for API calls. Vite serves the app on `http://localhost:5173` and proxies `/api` to Django. For production, `npm run build` writes static files under `static/app/` for Django to serve.

If Django is running on Compose port 8005, the local Vite proxy already targets `http://127.0.0.1:8005`. Set `VITE_API_PROXY` to override that.

Dashboard routes:

| Path | Page |
| --- | --- |
| `/login` | Sign in |
| `/posts` | Draft list |
| `/posts/new` | Compose a draft or post now |
| `/posts/:id` | Review, edit, approve, or reject variants |
| `/sources` | Add and edit sources |
| `/accounts` | Add, edit, and connect publisher accounts |
| `/providers` | Add and edit AI providers |
| `/users` | Staff-only user management |

### Auth

API requests use a DRF token from `POST /api/auth/login/` or a token created in Admin under Auth Token.

```bash
curl -X POST http://localhost:8005/api/auth/login/ \
  -H "Content-Type: application/json" \
  -d '{"username": "admin", "password": "your-password"}'
```

The response includes `token` and `user`. Send the token on later requests:

```text
Authorization: Token <token>
```

`POST /api/auth/logout/` deletes the current token. `GET /api/auth/me/` returns the signed-in user. The dashboard stores the token in `localStorage` under `content_engine_token`. User list, create, and update endpoints require a staff account.

## Configure a pipeline

In Admin, or on the dashboard Sources, Accounts, and Providers pages, add:

1. A source.
   - RSS config: `{"feed_url": "https://example.com/feed.xml"}`
   - Telegram config: `{"channels": ["telegram"]}`
     Usernames are public channels only. No bot token and no user session. Each poll keeps the 10 most recent posts.
   - X config: `{"users": ["example"], "tags": ["news"], "bearer_token": "env:X_BEARER_TOKEN"}`
     At least one user or tag is required. Usernames may include `@` or an `x.com` / `twitter.com` URL. Tags may include `#`. Each user timeline and the combined tag search keep up to 10 recent posts.
2. An AI provider. Point the key at the environment with an `env:` reference, for example `{"api_key": "env:GEMINI_API_KEY"}` or `{"api_key": "env:GROK_API_KEY", "base_url": "https://api.x.ai/v1"}`. Lower `priority` runs first. If one provider fails schema validation, the next active provider is tried.
3. At least one publisher account per format profile you want drafted. `format_profile` is a label such as `short_post` or `linkedin_post`. `char_limit` is the maximum length for that account.

Each source has its own `interval` in seconds (default `300`) and a ranking `weight` (default `1.0`). Editing a source, account, or provider keeps the stored secret when the secret field is left blank.

Publisher credential shapes:

- Telegram: `{"chat_id": "@your_channel", "api_id": "env:TG_API_ID", "api_hash": "env:TG_API_HASH"}`. `chat_id` is the destination channel (`@name` or `-100...`). After the account exists, log in the userbot so `session_string` is stored. A `bot_token` can stay as a text-only fallback. Forwarding needs the userbot.
- X: `{"client_id": "env:X_CLIENT_ID", "client_secret": "env:X_CLIENT_SECRET", "redirect_uri": "http://localhost:8005/oauth/x/callback/"}`. After the account exists, connect it with OAuth 2.0 PKCE so the app can store `access_token`, `refresh_token`, and `expires_at`.
- LinkedIn: `{"access_token": "env:LI_ACCESS_TOKEN", "refresh_token": "env:LI_REFRESH_TOKEN", "expires_at": "2026-12-31T00:00:00+00:00", "client_id": "env:LI_CLIENT_ID", "client_secret": "env:LI_CLIENT_SECRET", "author_urn": "urn:li:person:..." }`

Celery Beat uses the database scheduler. The poll-and-synthesis cycle runs 3 times a day. LinkedIn token refresh and X token refresh stay on their own intervals and can be edited under Periodic Tasks. Each source also has its own `interval` in seconds. Manual **Pull sources** and **Make drafts** still run immediately.

Default Beat tasks:

| Periodic task | Interval | Enabled by default |
| --- | --- | --- |
| `poll-all-sources` | every 8 hours | yes |
| `cluster-recent-stories` | every 8 hours | yes |
| `synthesize-pending` | every 8 hours | no; a scheduled poll already queues synthesis |
| `cleanup-stale-content` | every 1 day | yes |
| `refresh-expiring-linkedin-tokens` | every 10 minutes | yes |
| `refresh-expiring-x-tokens` | every 10 minutes | yes |

A scheduled poll clusters recent items, then queues synthesis. A forced pull from the API also clusters, and **Make drafts** runs synthesis on demand.

## How it works

### Data models

**`SourceConfig`** stores one poll target: name, plugin name, encrypted config, interval, weight, and last run time.

**`RawContentItem`** is one ingested post or article. It keeps `external_id`, `source_url`, title, body, `content_hash`, metadata, and optional `published_at`. Two uniqueness rules apply: `(source, external_id)` and global `content_hash`. Duplicate hashes are skipped.

**`RawContentGroup`** is a story cluster. Items from the last `CLUSTER_LOOKBACK_HOURS` (48 by default) join a group when they share a canonical URL, share a media URL, or have Jaccard token overlap at or above `CLUSTER_JACCARD_THRESHOLD` (0.45). Canonical URLs drop tracking parameters such as `utm_*`, `fbclid`, and `gclid`.

**`ContentUsage`** is an audit row written when Step 1 selects a raw item. Each selected item is recorded once per active publisher account for that synthesis `run_id`. An item is blocked from later slates when it has already been used in `CONTENT_MAX_USES` runs, or when every active account has already used it.

**`AIProviderConfig`** stores a provider plugin, encrypted config, priority, and active flag.

**`SourceTypeNote`** and **`PublisherFormNote`** hold prompt guidance. Publisher notes have `reaction`, `tone`, `tags`, and format `note` fields. Step 1 generates extra topic tags beyond the profile note tags. Step 2 puts the merged tags on the base post. Step 3 uses the matching publisher's reaction, tone, and format note, and keeps those tags on the final post.

**`DraftBundle`** is one synthesis run. It has no publish status. It points at the selected item, the candidate items, the story group, and a prompt snapshot.

**`DraftVariant`** is the thing that is pending, rejected, queued, published, or failed. There is one variant per bundle and publisher account. Each variant stores platform text plus `asset_kind`, `asset_url`, and `asset_title`. `media_payload()` sends `{kind, url, title}` to the publisher.

**`PublisherAccount`** stores plugin type, unique `account_key`, format profile, character limit, `auto_publish`, and encrypted credentials.

**`PublishLog`** is unique per `(variant, account)`. A `SUCCESS` log is never posted again.

### Ingestion

Each due source calls its plugin `fetch(config)` after secrets are resolved. Social sources keep the most recent `SOCIAL_POLL_ITEM_LIMIT` items. Telegram and X items can carry `views`, `likes`, `replies`, `reposts`, image URLs, video URLs, and a `forward_ref`. RSS items usually have no view or reply counts.

Items older than `CONTENT_TTL_HOURS` that never joined a draft bundle are deleted by the daily cleanup task. Empty story groups with no bundles are deleted with them.

### Signal thresholds and ranking

Community posts are dropped when their `views` or `replies` metadata is under `SIGNAL_MIN_VIEWS` / `SIGNAL_MIN_REPLIES`. Items that do not have those fields (RSS) are kept.

Synthesis then ranks unused items and keeps a slim mixed slate:

1. Score each surviving item from freshness, source weight, text completeness, cluster size, and social engagement velocity.
2. Apply per-type quotas (`RANK_TELEGRAM_QUOTA`, `RANK_X_QUOTA`, `RANK_RSS_QUOTA`).
3. Keep at most `RANK_CLUSTER_CAP` items from one story group.
4. Stop at `RANK_SLATE_LIMIT`.

One synthesis pass can create up to `SYNTHESIS_MAX_DRAFTS_PER_RUN` bundles.

### Three-step synthesis

Synthesis makes `2 + N` AI calls, where `N` is the number of active publisher accounts. Each call is told to return only valid JSON for that step. Images and video are never generated. A URL or forward ref is used only when it is already present on the source item or in Step 1 `external_sources`.

1. Step 1 eliminates chatter first, scores the remaining candidates, applies a +40 to +50 external-source verification boost for authoritative confirmation such as BBC, major outlets, or high-profile YouTube videos, then returns:

   ```json
   {"best": "string", "sources": ["raw_item_id_1"], "external_sources": ["https://example.com/source"], "tags": ["topic"]}
   ```

   `external_sources` contains every usable verification URL for the winning item. Step 1 does not rank or drop those URLs. The field defaults to `[]` when none are found. `tags` holds extra topic tags for the winning item and does not repeat tags already stored on profile notes.

2. Step 2 drafts the base post, adds the profile note tags plus the Step 1 tags, and lists every candidate action: `forward_or_repost`, `image`, `video`, and `link`. URLs and refs that are not present on the selected items or in `external_sources` are stripped.

3. Step 3 runs once per publisher account. It writes the platform-ready text and picks one `final_action`: forward/repost, video, image, link, or none. Action priority is forward/repost when the publisher matches the origin, then video, then image, then link, then none. LinkedIn supports image, link, and none. Telegram and X support all five actions.

If a provider returns invalid JSON or fails schema validation, the next active provider is tried. If every provider fails, that synthesis run stops.

Text-only variants must meet `POST_MIN_CHARS` unless the account character limit is smaller. A variant with an attached asset may be shorter.

### Approval, editing, and manual posts

Pending variants can be edited in the dashboard or with `PATCH /api/drafts/{id}/variants/{variant_id}/`. The update accepts JSON or multipart form data:

- `body` — replacement text
- `asset_file` — uploaded image or video, up to 15 MB
- `asset_url` — remote image or video URL
- `asset_kind` — `image` or `video` when the URL has no usable extension
- `asset_title` — optional label
- `clear_asset: true` — remove the current media immediately

Uploaded files are stored under `MEDIA_ROOT` as `/media/drafts/...`. Publishers read those files from disk when the URL points at `/media/`.

You can approve or reject one variant without changing the others:

- `POST /api/drafts/{id}/variants/{variant_id}/approve/`
- `POST /api/drafts/{id}/variants/{variant_id}/reject/`

Bundle-level **Allow remaining** and **Reject remaining** still work:

- `POST /api/drafts/{id}/approve/` queues every remaining pending variant
- `POST /api/drafts/{id}/reject/` rejects every remaining pending variant

`POST /api/drafts/` creates a manual draft from the compose page. Required fields are `body` and `account_ids`. Optional media fields match variant editing. `publish: true` saves the draft and queues it immediately.

If `auto_publish` is on for an account, a newly synthesized variant is queued as soon as its body is valid.

### Idempotent publishing

Allowing a variant queues that variant on its own account. A publish failure retries only that variant and account. Transient publisher errors raise `TransientPublishError` and Celery retries with backoff, up to 5 times. A `SUCCESS` publish log is never posted again. A rejected variant is skipped.

## Draft and publish

A `DraftBundle` is one synthesis run. It has no publish status. Each `DraftVariant` is the thing that is pending, rejected, queued, published, or failed.

Synthesis makes `2 + N` AI calls, where `N` is the number of active publisher accounts. Each call is told to return only valid JSON for that step. Images and video are never generated. A URL or forward ref is used only when it is already present on the source item.

1. Step 1 compares every polled item and returns `best` plus the contributing RawItem IDs.
2. Step 2 drafts the base post with reaction and tone cues from Publisher notes, and lists every candidate action.
3. Step 3 runs once per publisher account. It writes the platform-ready text and picks one `final_action`: forward/repost, video, image, link, or none.

Publisher notes in Admin have `reaction`, `tone`, and `tags` fields. Step 1 generates extra tags beyond the profile note tags. Step 2 uses those tags so every post includes them. Step 3 uses the matching publisher's reaction, tone, and format note.

Trigger a poll:

```bash
curl -X POST http://localhost:8000/api/ingestion/run/ \
  -H "Authorization: Token <token>"
```

Or wait for Beat. Then approve pending variants in the dashboard or:

```bash
curl -X POST http://localhost:8000/api/drafts/1/approve/ \
  -H "Authorization: Token <token>"
```

`GET /api/drafts/?status=PENDING` lists bundles that still have a pending variant. `PATCH /api/drafts/{id}/variants/{variant_id}/` with `{"body": "..."}` edits a pending variant. `POST /api/drafts/{id}/reject/` rejects pending variants on that bundle. Allowing a bundle queues each pending variant on its own.

A publish failure retries only that variant and account. A `SUCCESS` publish log is never posted again.

When using Compose, the same endpoints are on `http://localhost:8005`.

## Smoke path without social credentials

Add an RSS source or a public Telegram channel, an AI provider key, and publisher accounts with `auto_publish` off. Run ingestion, let synthesis create a bundle, and confirm one `DraftVariant` exists per active publisher account.

After polling, items from the last 48 hours are clustered into story groups by canonical URL, shared media, or text overlap. Synthesis then ranks unused items, keeps a slim mixed slate, and asks the model to pick from that slate. Community posts are dropped when their `views` or `replies` metadata is under `SIGNAL_MIN_VIEWS` / `SIGNAL_MIN_REPLIES`. Items that do not have those fields (RSS) are kept.

## Plugin authoring guide

Plugins live under `plugins/` and register themselves. Core code discovers every non-package module with `pkgutil.walk_packages()` during app startup. Adding a source, AI provider, or publisher does not require a core edit.

### Registration

```python
from apps.core.registry import register_plugin

@register_plugin("source", "example")
class ExampleSource(SourcePlugin):
    ...
```

Valid categories are `source`, `ai`, and `publisher`. The second argument is the name stored on `SourceConfig.plugin_name`, `AIProviderConfig.plugin_name`, or `PublisherAccount.plugin_type`.

After you add a module, restart the web, worker, and beat processes so autodiscovery imports it. Confirm the name appears in `GET /api/meta/plugins/`.

### Source plugin

A source returns `FetchedItem` rows. Config secrets are already resolved.

```python
from datetime import datetime, timezone

from apps.core.hashing import make_content_hash
from apps.core.interfaces import FetchedItem, SourcePlugin
from apps.core.registry import register_plugin


@register_plugin("source", "example")
class ExampleSource(SourcePlugin):
    def fetch(self, config: dict) -> list[FetchedItem]:
        feed_url = (config.get("feed_url") or "").strip()
        if not feed_url:
            raise ValueError("Example source config requires feed_url")

        items = []
        for entry in load_entries(feed_url):
            url = entry["url"]
            title = entry["title"]
            body = entry["body"]
            items.append(
                FetchedItem(
                    external_id=entry["id"][:255],
                    source_url=url[:500],
                    title=title[:500],
                    body=body,
                    content_hash=make_content_hash(url, title),
                    metadata={
                        "source_type": "example",
                        "platform_origin": "other",
                        "canonical_url": url,
                        "link_url": url,
                    },
                    published_at=entry.get("published_at") or datetime.now(timezone.utc),
                )
            )
        return items
```

Useful metadata keys:

| Key | Use |
| --- | --- |
| `source_type` | Ranking quotas and source notes |
| `platform_origin` | `telegram`, `x`, or `other`; Step 3 uses this for forwards and reposts |
| `forward_ref` | Telegram `channel/message_id` or X status id |
| `canonical_url` / `link_url` | Clustering and Step 2 link actions |
| `image_url` / `video_url` / `assets` | Media actions |
| `views` / `replies` / `likes` / `reposts` | Signal filter and social ranking |
| `author` | Prompt context and a small ranking lift |

If the new source is social, add its plugin name to `SOCIAL_SOURCE_TYPES` in `apps/ingestion/metadata.py` so polls keep only recent items and ranking uses the social half-life.

The dashboard source form has dedicated fields for `rss`, `telegram`, and `x`. Any other source type uses the JSON config box.

### AI provider plugin

A provider receives a prompt and a Pydantic schema class, then returns a dict that validates against that schema.

```python
from apps.core.interfaces import AIProviderPlugin
from apps.core.registry import register_plugin
from plugins.ai.common import parse_json_payload


@register_plugin("ai", "example")
class ExampleProvider(AIProviderPlugin):
    def synthesize(self, config: dict, prompt: str, schema: type) -> dict:
        api_key = config.get("api_key")
        if not api_key:
            raise ValueError("Example config requires api_key")
        raw = call_model(
            api_key=api_key,
            model=config.get("model") or "example-model",
            prompt=(
                "Return only valid JSON matching the requested schema. "
                "No markdown code fences, no explanations, no trailing commas.\n\n"
                + prompt
            ),
            json_schema=schema.model_json_schema(),
        )
        data = parse_json_payload(raw)
        return schema.model_validate(data).model_dump()
```

The dashboard provider form stores `api_key`, optional `model`, and optional `base_url` for non-Gemini plugins.

### Publisher plugin

A publisher validates credentials and length, then publishes one body plus an optional media payload.

```python
from apps.core.interfaces import PublishResult, PublisherPlugin, TransientPublishError
from apps.core.registry import register_plugin
from plugins.publishers.media import media_kind, media_url


@register_plugin("publisher", "example")
class ExamplePublisher(PublisherPlugin):
    def validate(self, config: dict, body: str, char_limit: int) -> None:
        super().validate(config, body, char_limit)
        if not config.get("access_token"):
            raise ValueError("Example credentials missing: access_token")

    def publish(self, config: dict, body: str, media: dict | None = None) -> PublishResult:
        kind = media_kind(media)
        url = media_url(media)
        try:
            post_id = send_post(config["access_token"], body, kind, url)
        except TimeoutError as exc:
            raise TransientPublishError("Example request failed") from exc
        except PermissionError as exc:
            return PublishResult(success=False, error=str(exc))
        return PublishResult(success=True, external_post_id=str(post_id))
```

Override `prepare(account)` when the publisher must refresh tokens and write the new credentials back to the account, as the X and LinkedIn publishers do.

Raise `TransientPublishError` for timeouts, HTTP 429, and 5xx responses. Return `PublishResult(success=False, error=...)` for permanent rejections.

If the new publisher needs a dedicated dashboard credential form, add that shape to `AccountForm`. Otherwise create the account in Admin with a JSON credentials object. Add the publisher to `PUBLISHER_ACTIONS` in `apps/studio/synthesis.py` if it supports a subset of actions other than the default `link` and `none`.

### Registration and validation checklist

- [ ] The module lives under `plugins/sources/`, `plugins/ai/`, or `plugins/publishers/`, or another non-package module under `plugins/`.
- [ ] The class uses `@register_plugin("<category>", "<name>")`.
- [ ] The class subclasses `SourcePlugin`, `AIProviderPlugin`, or `PublisherPlugin`.
- [ ] Required config keys raise `ValueError` with a clear message.
- [ ] Source items set a stable `external_id` and a `content_hash` from `make_content_hash(...)`.
- [ ] Source metadata includes the keys synthesis and ranking already read.
- [ ] AI output is parsed as JSON and validated with `schema.model_validate(...)`.
- [ ] Publisher `validate()` calls `super().validate(...)` so character limits still apply.
- [ ] Transient failures raise `TransientPublishError`.
- [ ] Secrets can be stored as `env:VAR_NAME`.
- [ ] `GET /api/meta/plugins/` lists the new name after restart.
- [ ] A source poll stores items, synthesis creates one variant for each active account, and a publish writes a `PublishLog`.

## API and CLI reference

All `/api/` routes except login require `Authorization: Token <token>`. Interactive docs: `http://localhost:8005/api/schema/swagger-ui/`.

### Auth and dashboard

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/auth/login/` | Exchange username and password for a token |
| `POST` | `/api/auth/logout/` | Delete the current token |
| `GET` | `/api/auth/me/` | Current user |
| `GET` | `/api/meta/plugins/` | Registered source, publisher, and AI names |
| `GET` | `/api/dashboard/summary/` | Pending bundle count and active source/account counts |
| `GET` | `/api/publish-logs/?limit=8` | Recent publish logs |

### Sources, accounts, providers, users

| Method | Path | Purpose |
| --- | --- | --- |
| `GET`, `POST` | `/api/sources/` | List or create sources |
| `PATCH` | `/api/sources/{id}/` | Update a source; blank secrets keep the stored value |
| `GET`, `POST` | `/api/accounts/` | List or create publisher accounts |
| `PATCH` | `/api/accounts/{id}/` | Update an account; blank secrets keep the stored value |
| `POST` | `/api/accounts/{id}/x/connect/` | Start X OAuth 2.0 PKCE; returns `authorize_url` |
| `POST` | `/api/accounts/{id}/telegram/login/start/` | Send a Telegram login code |
| `POST` | `/api/accounts/{id}/telegram/login/confirm/` | Confirm the code and optional 2FA password |
| `GET`, `POST` | `/api/providers/` | List or create AI providers |
| `PATCH` | `/api/providers/{id}/` | Update a provider; blank API key keeps the stored value |
| `GET`, `POST` | `/api/users/` | Staff only: list or create users |
| `PATCH` | `/api/users/{id}/` | Staff only: update password, active flag, or staff flag |

### Ingestion, synthesis, drafts

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/ingestion/run/` | Queue a forced source pull |
| `POST` | `/api/studio/synthesize/` | Queue synthesis |
| `GET` | `/api/drafts/` | List bundles; `status=PENDING` keeps bundles with a pending variant |
| `POST` | `/api/drafts/` | Create a manual draft; `publish: true` queues it |
| `GET` | `/api/drafts/{id}/` | Bundle detail |
| `PATCH` | `/api/drafts/{id}/variants/{variant_id}/` | Edit a pending variant body or media |
| `POST` | `/api/drafts/{id}/approve/` | Queue every remaining pending variant |
| `POST` | `/api/drafts/{id}/reject/` | Reject every remaining pending variant |
| `POST` | `/api/drafts/{id}/variants/{variant_id}/approve/` | Queue one pending variant |
| `POST` | `/api/drafts/{id}/variants/{variant_id}/reject/` | Reject one pending variant |

OAuth callback:

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/oauth/x/callback/` | Finish X PKCE and store tokens on the account |

### CLI

These commands do the same work as the Celery tasks, in the foreground:

```bash
python manage.py poll_sources
python manage.py poll_sources --source 1 --force
python manage.py synthesize_pending
python manage.py publish_variant --variant 1
python manage.py publish_variant --variant 1 --account 2
python manage.py refresh_linkedin_tokens
python manage.py connect_x --account x_main
python manage.py telegram_userbot_login --account telegram
```

`--force` polls even when a source's interval has not elapsed. Inside Compose, prefix each command with `docker compose exec web`. On the development stack, use `docker compose -f docker-compose.dev.yml exec web`.

Other useful commands:

```bash
python manage.py migrate
python manage.py createsuperuser
python manage.py collectstatic --noinput
```

## OAuth and userbot setup

### Connect a Telegram userbot

Bots cannot forward posts from channels they do not belong to. Telegram publishing therefore uses a user account through Telethon.

1. Open [https://my.telegram.org](https://my.telegram.org) and sign in with the Telegram user that will post.
2. Open **API development tools** and create an app if you do not already have one.
3. Copy `api_id` and `api_hash`.
4. Put them in `.env`:

   ```bash
   TG_API_ID=your-api-id
   TG_API_HASH=your-api-hash
   ```

5. Add or keep a Telegram publisher account with:
   - `chat_id`: the destination channel, for example `@telegaiotest` or `-100...`
   - `api_id` / `api_hash`: `env:TG_API_ID` and `env:TG_API_HASH`
6. The posting user must be able to post in that destination channel. For a channel, make that user an admin with permission to post.
7. On **Accounts**, click **Connect Telegram**. Enter the phone number, send the login code, then confirm the code Telegram sends. If the account has 2FA, enter that password too. The dashboard stores `session_string` on the account.
8. Confirm the Accounts page shows **userbot connected**, then publish a forward variant.

The command-line login still works if you prefer it:

```bash
docker compose -f docker-compose.dev.yml exec web python manage.py telegram_userbot_login --account telegram
```

The userbot can forward a public channel post it can read. If Telegram says the message was not found, open that source channel once with the same user account and retry.

### Connect your own X account

X no longer uses the old API key / API secret / access token / access token secret set for this publisher. Use OAuth 2.0 Authorization Code with PKCE.

1. Open the [X Developer Portal](https://developer.x.com/en/portal/dashboard) and create a Project and App, or open an existing App.
2. Open the App's **User authentication settings** and turn on OAuth 2.0.
3. Set the App type to **Web App** if you can keep a client secret, or **Native App** if you cannot. PKCE is used in both cases.
4. Add this callback URL exactly:

   `http://localhost:8005/oauth/x/callback/`

   If you deploy elsewhere, use that host and set `X_OAUTH_REDIRECT_URI` to the same value.
5. Enable App permissions that can read and write posts. The login request asks for:

   `tweet.read tweet.write users.read offline.access media.write media`

   `offline.access` is required so the publisher can refresh the token. `media` is required to attach an image or video. `media.write` remains in the request as the older alias. After this scope change, reconnect the X account.
6. Copy the OAuth 2.0 **Client ID**. Copy the **Client Secret** if the App has one.
7. Put them in `.env`:

   ```bash
   X_CLIENT_ID=your-client-id
   X_CLIENT_SECRET=your-client-secret
   X_OAUTH_REDIRECT_URI=http://localhost:8005/oauth/x/callback/
   ```

8. Add an X publisher account in the dashboard (**Accounts**) or Admin:
   - `plugin_type`: `x`
   - `format_profile`: `short_post`
   - `char_limit`: `280`
   - credentials: `{"client_id": "env:X_CLIENT_ID", "client_secret": "env:X_CLIENT_SECRET"}`
9. Connect the account. From the dashboard, use **Connect X** and approve the X login screen. Or run:

   ```bash
   docker compose exec web python manage.py connect_x --account x_main
   ```

   Replace `x_main` with your account key. The command prints the authorize URL. Open it, sign in with the X user you want to post as, and approve. The callback at `/oauth/x/callback/` stores the tokens on that account.

10. Confirm the account shows as connected, then publish a variant. Access tokens expire; Beat refreshes them when a refresh token is stored.

If the callback fails, check that the App callback URL, `X_OAUTH_REDIRECT_URI`, and the URL in the browser are identical, including the trailing slash.

To ingest X posts, create a bearer token on the same X app and add an `x` source with users, tags, and `bearer_token`. The source uses app-only auth. Publishing still uses the user OAuth tokens above.

### Connect LinkedIn

LinkedIn publishing uses a stored access token and author URN. There is no dashboard OAuth button for LinkedIn; paste the tokens into the account credentials.

1. Open the [LinkedIn Developer Portal](https://www.linkedin.com/developers/) and create an app.
2. Request the products and scopes your app needs to post as the member or organization, typically including `w_member_social` for a personal profile.
3. Complete LinkedIn's OAuth flow for that app and copy the access token, refresh token, and expiry.
4. Find the author URN:
   - Person: `urn:li:person:...`
   - Organization: `urn:li:organization:...`
5. Put refresh credentials in `.env` if you want `env:` references:

   ```bash
   LI_ACCESS_TOKEN=your-access-token
   LI_REFRESH_TOKEN=your-refresh-token
   LI_CLIENT_ID=your-client-id
   LI_CLIENT_SECRET=your-client-secret
   ```

6. Add a LinkedIn publisher account:
   - `plugin_type`: `linkedin`
   - `format_profile`: `linkedin_post`
   - `char_limit`: a LinkedIn-sized limit such as `3000`
   - credentials:

     ```json
     {
       "access_token": "env:LI_ACCESS_TOKEN",
       "refresh_token": "env:LI_REFRESH_TOKEN",
       "expires_at": "2026-12-31T00:00:00+00:00",
       "client_id": "env:LI_CLIENT_ID",
       "client_secret": "env:LI_CLIENT_SECRET",
       "author_urn": "urn:li:person:..."
     }
     ```

7. Beat refreshes LinkedIn tokens every 10 minutes when `expires_at` is within 5 minutes. Refresh needs `refresh_token`, `client_id`, and `client_secret`. You can also run `python manage.py refresh_linkedin_tokens`.

LinkedIn posts send commentary through `https://api.linkedin.com/rest/posts`. Image URLs that are not already in the body are appended as links.

## Troubleshooting

**Compose starts, but the dashboard is empty or login fails.**  
Create a user with `createsuperuser`, then sign in at `http://localhost:8005/` or `http://localhost:5173/`. Confirm the API token is sent as `Authorization: Token <token>`.

**`FIELD_ENCRYPTION_KEY must be a urlsafe Fernet key`.**  
Generate a new key with the Fernet command above and put it in `.env`. Changing the key after credentials are stored makes existing encrypted fields unreadable.

**`Missing environment variable VAR_NAME`.**  
A config value is `env:VAR_NAME`, and that variable is not set in the process environment. Add it to `.env` and recreate the containers.

**No drafts appear after a pull.**  
Confirm at least one active AI provider and one active publisher account exist. Check worker logs. Run `synthesize_pending` in the foreground. Items can also be skipped by the signal filter, usage limit, or empty slate.

**Synthesis fails with `All AI providers failed`.**  
Check the provider key, model name, and network access from the worker. Lower `priority` is tried first. A schema validation error on one provider falls through to the next.

**A variant cannot be allowed.**  
Text-only posts need at least `POST_MIN_CHARS` characters, and every post must stay within the account `char_limit`. Attach an image, video, link, or forward if you want a shorter caption.

**Uploaded media does not publish.**  
Keep files at or under 15 MB. Use JPEG, PNG, GIF, WebP, MP4, WebM, or MOV. If a remote URL has no file extension, set the media type explicitly. Set `PUBLIC_BASE_URL` when a publisher must fetch an absolute media URL.

**Telegram forward fails with message not found.**  
Open the source channel once with the same userbot account, then retry. Confirm `session_string` is stored and the destination `chat_id` is the channel, not the bot.

**Telegram publish says forwarding needs a userbot session.**  
Connect the userbot. `bot_token` can send text, images, and links, and cannot forward.

**X callback fails.**  
The X app callback URL, `X_OAUTH_REDIRECT_URI`, and the browser URL must match exactly, including the trailing slash. The account needs `client_id` before **Connect X** can start.

**X publish says to connect with OAuth 2.0 PKCE first.**  
The account has no `access_token` yet. Complete **Connect X** or `connect_x`.

**X source fetch fails.**  
The source needs `bearer_token` and at least one user or tag. A 401 or 403 usually means the bearer token is missing, revoked, or lacks recent-search access.

**LinkedIn publish fails on credentials.**  
`access_token` and `author_urn` are required. Token refresh also needs `refresh_token`, `client_id`, and `client_secret`.

**A successful post is not sent again.**  
That is expected. `PublishLog` is unique per variant and account, and a `SUCCESS` row is skipped on later attempts.

**Port 8005 or 5173 is already allocated.**  
Stop the other Compose stack before switching between production and development files.

**Plugin name does not appear in the dashboard.**  
Restart web, worker, and beat after adding the module. Autodiscovery imports plugin modules at process start. Confirm the decorator category and name, then check `GET /api/meta/plugins/`.
