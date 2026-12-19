# Mangaka AI

Mangaka AI turns a written story or uploaded manga page into an original manga-to-anime project with editable, downloadable versions.

**Live demo:** https://mangaka-ai-five.vercel.app/

## What the studio does

- Create a manga page from a story and optional reference image, or upload a JPEG/PNG page without a generation charge.
- Animate the exact selected manga page, keep prior manga and anime versions, and download the original media.
- Change a page, redraw the same story, rewrite its prompt, refine an animation, or make another anime cut from its linked page.
- Add story-scoped Cast members with a visual description, portrait, or both. Cast setup and uploads do not consume Gems.
- Start with simple Auto controls or choose compatible image and video models and options in Custom mode.
- Recover pending work after a refresh. Status messages show elapsed time without invented progress percentages.

The welcome screen offers a four-step guide, genre prompts, feature illustrations, and a bundled example animation. The workspace displays manga and anime together on desktop and in a mobile stack. Light, Dark, and System appearance settings use local artwork, keyboard controls, and reduced-motion fallbacks.

## Architecture

| Layer | Responsibility |
| --- | --- |
| Next.js App Router, React, TypeScript, Tailwind CSS | Studio UI, drafts, uploads, previews, polling, and responsive presentation |
| FastAPI and Mage Python SDK | Owned API routes, live catalog, model routing, submission, status, billing, and media access |
| SQLAlchemy, Alembic, Supabase PostgreSQL | Projects, assets, Cast, generation lineage, idempotency, and Gem reservations |
| Private Supabase Storage | Large upload staging, durable Cast portraits, and download copies |
| Playwright and pytest | Browser and API regression tests against isolated mock data |

The browser uses one `/api/*` origin. The backend signs an HttpOnly anonymous session cookie and checks ownership for every project, asset, character, and generation. Mage credentials and Supabase service credentials stay on the server.

### Generation and versions

Auto currently selects Nano Banana 3 (`nano_banana_v2` / `nano-banana-v3`) at 2K, 2:3 for manga and Lemon 2 (`lemon` / `lemon-2`) at 720p, 16:9, eight seconds with native audio for anime. Manga and video format choices are independent. Custom exposes 13 benchmark-selected variants and validates each option against the live Mage catalog and the current operation. Unsupported media inputs or excessive references are rejected before submission.

Each paid request is saved with its exact configuration, prompt, source assets, Cast snapshot, and unique idempotency key. Generation returns immediately; the browser polls the stored job. A transport or polling failure does not start another paid request. Every anime version records its exact source manga. Regeneration replays saved inputs, while refinements branch from the selected version. Historical versions remain available.

Cast selection is stored per story. A character can be description-only, portrait-only, or both. A saved manga page can also become a character reference. New work uses the active Cast; regeneration and original-prompt editing preserve the historical Cast snapshot. Portraits use model reference slots, while descriptions do not. Where a Custom model cannot accept portraits, the UI explains the available description fallback before submission.

### Uploads, media, and spending

Signed browser uploads keep files up to 100 MB outside normal API request bodies. When a signed transfer fails, smaller files can use the same-origin fallback; on Vercel that fallback is limited to 4 MiB. Larger files use a private Supabase staging upload, then server-side transfer to Mage. The backend validates image bytes, ownership, and expiry before registration. A direct manga upload creates a completed, zero-Gem version.

Mage media can expire, so the application records expiry and supports private Storage copies where configured. Downloads use owned routes and the correct media type and filename. Saving Cast and viewing existing work remain available when Mage cannot accept a new paid job.

The application has no Gem budget. Mage's available balance and its own insufficient-funds response are the spending boundary; keep Mage automatic top-up disabled. Database-backed admission caps concurrent jobs at three per session and six globally, limits paid starts to ten per session per minute, and limits upload signing. Uncertain submissions retain their recovery guard. Estimates are approximate; Mage billing is authoritative. The shared balance is hidden unless both `SHOW_GEM_BALANCE=true` on the backend and `NEXT_PUBLIC_SHOW_GEM_BALANCE=true` in the frontend build.

## Local setup

Use Node.js 24, npm, and Python 3.12. Copy `.env.example` to a root `.env`. For live local use, configure `MAGE_API_KEY`, `DATABASE_URL`, and `SESSION_SECRET`. Use the Supabase PostgreSQL transaction pooler with `sslmode=require` for runtime access and a separate `MIGRATION_DATABASE_URL` for Alembic. Configure the three private Storage buckets when using durable media flows. The template lists admission limits, Auto model defaults, and Storage names.

Start the backend from the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Start the frontend in a second terminal:

```powershell
Set-Location frontend
npm ci
npm run dev
```

Open http://localhost:3000 and check `/api/health`. The direct backend health route is `/health`. `BACKEND_ORIGIN` may be set for a separately hosted API; otherwise local Next.js rewrites `/api/*` to port 8000. Next.js build variables such as `NEXT_PUBLIC_SHOW_GEM_BALANCE` must be set in the frontend build environment.

## Tests

Backend tests use mock mode and an isolated SQLite database; never point them at production PostgreSQL. The Playwright configuration starts separate mock backend and frontend servers and uses its own build directory.

```powershell
$env:MANGAKA_TEST_MODE='true'
$env:DATABASE_URL='sqlite:///D:/MangakaAI/mangaka-test.sqlite3'
.\.venv\Scripts\python.exe -m pytest backend/tests -q
Set-Location frontend
npx tsc --noEmit
npm run build
npx playwright test
```

Run the production build and Playwright separately so they do not share Next.js output. The current suite contains 42 backend and 23 browser tests. There is no configured ESLint command.

## Deployment and limitations

The root `vercel.json` defines web and API services on one origin. If Vercel Services is unavailable, deploy `frontend/` and `backend/` separately and set the frontend's server-side `BACKEND_ORIGIN` to the API origin. Apply migration head `0005_upload_sign_events` before serving the updated API. Configure a stable `SESSION_SECRET`, Mage credentials, PostgreSQL TLS connections, and three private Supabase buckets: uploads, characters, and downloads. Remove obsolete Vercel variables `REVIEW_GEM_BUDGET` and `REVIEW_BUDGET_START`. The API function allows up to 300 seconds for media transfers.

The studio animates the full manga page without panel segmentation or stitching. Auto eight-second Lemon 2 cost and latency have not been independently measured; a five-second benchmark charged 1,113 Gems. Temporary Mage media has a finite lifetime, so durable access depends on Storage configuration and successful copying. The public example is bundled media; its source is separate from a visitor's projects.

For route contracts, data lineage, model compatibility, and implementation guidance, see [AGENTS.md](AGENTS.md).
