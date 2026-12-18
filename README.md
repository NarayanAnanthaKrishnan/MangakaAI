# Mangaka AI

Mangaka AI is a manga-to-anime studio for the Mage technical assignment. The current scaffold serves the Next.js landing page and a FastAPI health endpoint. See [AGENTS.md](AGENTS.md) for the product requirements, API contract, and implementation sequence.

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

Open http://localhost:3000 and check http://localhost:3000/api/health. The latter passes through Next.js to FastAPI and returns `{"status":"ok","generation_mode":"mock"}` by default.

Keep local configuration in the repository root's `.env`. Use `.env.example` for the public template. Phase 1 does not submit generation requests. The health check reports the configured mode and makes no Mage calls.

## Deploy the scaffold

Import the private repository as a Vercel Services project from the repository root. The root configuration builds the frontend and backend separately and serves them on one domain. Keep `MAGE_MOCK_MODE=true` for preview deployments. Verify the preview root and `/api/health`.

If Services is unavailable, import `backend/` as a FastAPI project and `frontend/` as a Next.js project. Set the frontend's server-side `BACKEND_ORIGIN` to the backend origin, without a trailing slash, for same-origin `/api/*` requests. Confirm the frontend can reach the backend before applying deployment protection. Store Mage credentials on the backend only.

## Backend (Phase 2)

The API supports project and version history, anonymous signed cookies, the model catalog, Auto and Custom generation, signed image uploads, polling and media downloads. See the route table in AGENTS.md. Generation handlers use the official synchronous Mage SDK in FastAPI's worker threadpool and return immediately after submission. The browser should poll the generation ID rather than waiting on a long-running HTTP request.

### Database setup

For local mock development, explicitly set `DATABASE_URL=sqlite:///D:/MangakaAI/mangaka.sqlite3` in the backend terminal if .env contains the production database URL. The SQLite database is initialized on startup. For Supabase, install backend requirements including psycopg, set DATABASE_URL to the PostgreSQL transaction pooler URL, and use a separate migration/session pooler connection via MIGRATION_DATABASE_URL if necessary. Supply a strong, stable SESSION_SECRET in deployment. Keep separate databases for live and mock deployments.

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
- GET /api/models returns normalized variants and valid options, the Auto configuration, and whether the catalog is a mock fixture. Live default Gem pricing is architecture-level.
- Poll manga every two seconds and anime every five to fifteen seconds. Terminal statuses are completed, failed and cancelled. Mock output is labeled fixture media and does not represent Mage quality.
- Live generation is disabled until all five configured quota values are positive. Counts reset at UTC midnight. The Gem threshold stops subsequent submissions once recorded spend reaches the configured value; the last job can exceed that threshold because Mage reports exact cost after submission.
- Media expires according to Mage's returned timestamps. A browser should use the download endpoint for originals, and prompt the user to recreate or upload expired inputs.

Supabase, real Mage catalog, signed upload CORS, and production deployments require external verification. No paid jobs were used for development.
