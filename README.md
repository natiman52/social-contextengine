# Content Engine

Plugin-based ingest, draft, and publish pipeline. Sources, AI providers, and publishers register themselves; adding another one does not require a core edit.

Telegram ingestion reads public channel pages (`https://t.me/s/<username>`) over HTTP. Telegram publishing uses a userbot session so it can forward channel posts. X publishing uses OAuth 2.0 with PKCE.

## Run

```bash
cp .env.example .env
# Replace FIELD_ENCRYPTION_KEY before storing real credentials:
# python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
docker compose up --build
docker compose exec web python manage.py createsuperuser
```

Open the React dashboard at `http://localhost:8005/` and sign in with any user account (`createsuperuser` works). From there you can allow or reject a draft, add a source, add a publisher account, and add an AI provider. Admin stays at `http://localhost:8005/admin/`, and the API schema at `http://localhost:8005/api/schema/swagger-ui/`.

### Development with live reload

Stop the production Compose stack first if it is using ports 8005 or 5173, then:

```bash
docker compose -f docker-compose.dev.yml up --build
docker compose -f docker-compose.dev.yml exec web python manage.py createsuperuser
```

This starts Django with `runserver` on `http://localhost:8005/` and the React Vite dev server on `http://localhost:5173/`. MySQL, Redis, Celery worker, and Beat stay the same as the production Compose file. Source is bind-mounted, so code changes reload without rebuilding the images.

### Frontend development

```bash
cd frontend
npm install
npm run dev
```

The UI uses **React**, **Tailwind CSS** (`@tailwindcss/vite`), and **axios** (via `frontend/src/api/client.js`) for API calls. Vite serves the app on `http://localhost:5173` and proxies `/api` to Django. For production, `npm run build` writes static files under `static/app/` for Django to serve.

API requests use a DRF token from `POST /api/auth/login/` or a token created in Admin under Auth Token.

## Configure a pipeline

In Admin, add:

1. A source.
   - RSS config: `{"feed_url": "https://example.com/feed.xml"}`
   - Telegram config: `{"channels": ["telegram"]}`
     Usernames are public channels only. No bot token and no user session. Each poll keeps the 10 most recent posts.
2. An AI provider. Point the key at the environment with an `env:` reference, for example `{"api_key": "env:GEMINI_API_KEY"}` or `{"api_key": "env:GROK_API_KEY", "base_url": "https://api.x.ai/v1"}`. Lower `priority` runs first. If one provider fails schema validation, the next active provider is tried.
3. At least one publisher account per format profile you want drafted. `format_profile` is a label such as `short_post` or `linkedin_post`. `char_limit` is the maximum length for that account.

Publisher credential shapes:

- Telegram: `{"chat_id": "@your_channel", "api_id": "env:TG_API_ID", "api_hash": "env:TG_API_HASH"}`. `chat_id` is the destination channel (`@name` or `-100...`). After the account exists, log in the userbot so `session_string` is stored. A `bot_token` can stay as a text-only fallback. Forwarding needs the userbot.
- X: `{"client_id": "env:X_CLIENT_ID", "client_secret": "env:X_CLIENT_SECRET", "redirect_uri": "http://localhost:8005/oauth/x/callback/"}`. After the account exists, connect it with OAuth 2.0 PKCE so the app can store `access_token`, `refresh_token`, and `expires_at`.
- LinkedIn: `{"access_token": "env:LI_ACCESS_TOKEN", "refresh_token": "env:LI_REFRESH_TOKEN", "expires_at": "2026-12-31T00:00:00+00:00", "client_id": "env:LI_CLIENT_ID", "client_secret": "env:LI_CLIENT_SECRET", "author_urn": "urn:li:person:..." }`

`env:VAR_NAME` is resolved when the plugin runs, so the secret can stay in the environment.

Celery Beat uses the database scheduler. The poll-and-synthesis cycle runs 3 times a day. LinkedIn token refresh and X token refresh stay on their own intervals and can be edited under Periodic Tasks. Each source also has its own `interval` in seconds. Manual **Pull sources** and **Make drafts** still run immediately.

## Connect a Telegram userbot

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

## Connect your own X account

X no longer uses the old API key / API secret / access token / access token secret set for this publisher. Use OAuth 2.0 Authorization Code with PKCE.

1. Open the [X Developer Portal](https://developer.x.com/en/portal/dashboard) and create a Project and App, or open an existing App.
2. Open the App's **User authentication settings** and turn on OAuth 2.0.
3. Set the App type to **Web App** if you can keep a client secret, or **Native App** if you cannot. PKCE is used in both cases.
4. Add this callback URL exactly:

   `http://localhost:8005/oauth/x/callback/`

   If you deploy elsewhere, use that host and set `X_OAUTH_REDIRECT_URI` to the same value.
5. Enable App permissions that can read and write posts. The login request asks for:

   `tweet.read tweet.write users.read offline.access media.write`

   `offline.access` is required so the publisher can refresh the token. `media.write` is required to attach an image found for the post.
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

## Draft and publish

A `DraftBundle` is one synthesis run. It has no publish status. Each `DraftVariant` is the thing that is pending, rejected, queued, published, or failed.

Synthesis makes `2 + N` AI calls, where `N` is the number of active publisher accounts. Each call is told to return only valid JSON for that step. Images and video are never generated. A URL or forward ref is used only when it is already present on the source item.

1. Step 1 compares every polled item and returns `best` plus the contributing RawItem IDs.
2. Step 2 drafts the base post with reaction and tone cues from Publisher notes, and lists every candidate action.
3. Step 3 runs once per publisher account. It writes the platform-ready text and picks one `final_action`: forward/repost, video, image, link, or none.

Publisher notes in Admin now have `reaction` and `tone` fields. Step 2 uses those lists. Step 3 uses the matching publisher's reaction, tone, and format note.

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

## Smoke path without social credentials

Add an RSS source or a public Telegram channel, an AI provider key, and publisher accounts with `auto_publish` off. Run ingestion, let synthesis create a bundle, and confirm one `DraftVariant` exists per active publisher account.

After polling, items from the last 48 hours are clustered into story groups by canonical URL, shared media, or text overlap. Synthesis then ranks unused items, keeps a slim mixed slate, and asks the model to pick from that slate. Community posts are dropped when their `views` or `replies` metadata is under `SIGNAL_MIN_VIEWS` / `SIGNAL_MIN_REPLIES`. Items that do not have those fields (RSS) are kept.

## Run a task from the command line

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

`--force` polls even when a source's interval has not elapsed. Inside Compose, prefix each command with `docker compose exec web`.

## Tests

```bash
python manage.py test
```

Tests use SQLite and do not call the network. They cover plugin discovery, the draft schema field set, content-hash dedupe, publish-log idempotency, Telegram public-page parsing, the three-step synthesis pipeline, and X OAuth 2.0 PKCE.
