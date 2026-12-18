# Mangaka AI

Mangaka AI is a manga-to-anime studio for the Mage technical assignment. The studio serves the Next.js frontend and FastAPI backend. See [AGENTS.md](AGENTS.md) for the product requirements, API contract, and implementation sequence.

## Run locally

Use Node.js 24, npm, and Python 3.12. In PowerShell from the repository root, run the backend in one terminal.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000
```

In another terminal, start Next.js.

```powershell
Set-Location frontend
npm ci
npm run dev
```

Open http://localhost:3000 and check http://localhost:3000/api/health. The latter passes through Next.js to FastAPI and returns `{"status":"ok"}`. The Python backend also accepts `/health` for direct health probes.

Keep local configuration in the repository root's `.env`. Use `.env.example` for the public template. Phase 1 does not submit generation requests. The health check reports the configured mode and makes no Mage calls.

## Deploy the scaffold

Import the private repository as a Vercel Services project from the repository root. The root configuration builds the frontend and backend separately and serves them on one domain. Use live Mage credentials and enforce backend quota limits for previews. Verify the preview root and `/api/health`.

If Services is unavailable, import `backend/` as a FastAPI project and `frontend/` as a Next.js project. Set the frontend's server-side `BACKEND_ORIGIN` to the backend origin, without a trailing slash, for same-origin `/api/*` requests. Confirm the frontend can reach the backend before applying deployment protection. Store Mage credentials on the backend only.

## Backend (Phase 2)

The API supports project and version history, anonymous signed cookies, the model catalog, Auto and Custom generation, signed image uploads, polling and media downloads. See the route table in AGENTS.md. Generation handlers use the official synchronous Mage SDK in FastAPI's worker threadpool and return immediately after submission. The browser should poll the generation ID rather than waiting on a long-running HTTP request.

### Database setup

For isolated automated testing, explicitly set `DATABASE_URL=sqlite:///D:/MangakaAI/mangaka.sqlite3` in the backend terminal if .env contains the production database URL. The SQLite database is initialized on startup. For Supabase, install backend requirements including psycopg, set DATABASE_URL to the PostgreSQL transaction pooler URL, and use a separate migration/session pooler connection via MIGRATION_DATABASE_URL if necessary. Supply a strong, stable SESSION_SECRET in deployment. Use separate SQLite test databases and the configured Supabase database for live use.

Apply migrations before deploying the API:

```powershell
python -m alembic -c backend/alembic.ini upgrade head
```

Tests use an isolated SQLite database and fixture media:

```powershell
python -m pip install pytest
python -m pytest backend/tests -q
```

### API integration notes

- Begin with GET /api/projects to establish the anonymous session. Preserve cookies on all same-origin requests.
- POST generation requests include a caller-generated unique idempotency_key. Keep the same key for transport retries, and use a new key for intentionally new versions.
- For uploads, POST /api/uploads/sign with content_type and size in bytes, then PUT the raw file to the returned upload_url with the ticket headers. Register the completed upload using asset_id, or attach reference_asset_id to a manga generation. Mock uploads use the local API; live uploads use Mage storage.
- GET /api/models returns normalized variants and valid options, the Auto configuration, for the live Mage catalog. Live default Gem pricing is architecture-level.
- Poll manga every two seconds and anime every five to fifteen seconds. Terminal statuses are completed, failed and cancelled. Mock output is labeled fixture media and does not represent Mage quality.
- Each generation type is enabled when its session limit, global limit, and the shared Gem threshold are positive. Missing limits return 503; exhausted limits return 429. Counts reset at UTC midnight. The Gem threshold stops subsequent submissions once recorded spend reaches the configured value; the last job can exceed that threshold because Mage reports exact cost after submission.
- Media expires according to Mage's returned timestamps. A browser should use the download endpoint for originals, and prompt the user to recreate or upload expired inputs.

Supabase, real Mage catalog, signed upload CORS, and production deployments require external verification. No paid jobs were used for development.

## Studio (Phase 3)

The frontend now uses Next.js, React, native fetch and Tailwind CSS for the welcome screen, story workspace, model drawer, uploads, conversation, version previews, recovery, polling, cancellation and downloads. Browser drafts preserve completed reference asset IDs, and generation requests save their idempotency key until an acknowledgment arrives. The simulated public showcase has been removed. Only genuine media should be featured.

Backend additions include upload completion, owned asset lookup, active generation discovery, cancellation, and normalized model metadata. Live creation has no access code. Configure DEMO_LIMIT_WINDOW as daily or review, with optional DEMO_REVIEW_START, and set the relevant image or video quota values and shared Gem threshold before permitting paid requests. The five limit settings retain their existing names. Automated fixtures are restricted to an isolated SQLite database using MANGAKA_TEST_MODE=true; the normal application always uses live Mage.

The browser first attempts direct CDN download. Where the CDN provides attachment headers, the authorized route redirects to the CDN. Configure SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY and a private SUPABASE_DOWNLOAD_BUCKET for the one-time storage-copy fallback when direct browser downloads are unavailable. Configure retention/cleanup for the private download bucket before production use. These storage integrations need live verification.

To run browser tests from frontend/ in a network-enabled environment:

```powershell
npm install -D @playwright/test
npx playwright install chromium
npx playwright test
```

The Playwright configuration starts both services in isolated mock mode. Backend tests run with python -m pytest backend/tests -q from the repository root.

## Live-only studio update

The initial Supabase migration is applied. Restart previously running backend processes after changing the environment. Custom now loads the catalog independently of project history, and the composer contains the attachment and mode controls. The catalog exposes a retry action on upstream failure. Paid generation remains blocked by the backend until positive quota values are configured.
