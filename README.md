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

The browser uses one `/api/*` origin. The backend signs an HttpOnly anonymous session cookie and checks ownership for every project, asset, character, and generation. The owner Mage key and Supabase service credentials stay on the server. In BYOK mode, visitors opt to keep their Mage key in browser tab storage or remembered browser storage; it is sent only to same-origin API requests and is never persisted by the server.

### Generation and versions

Auto currently selects Nano Banana 3 (`nano_banana_v2` / `nano-banana-v3`) at 2K, 2:3 for manga and Lemon 2 (`lemon` / `lemon-2`) at 720p, 16:9, eight seconds with native audio for anime. Manga and video format choices are independent. Custom exposes curated benchmark-selected variants and validates each option against the live Mage catalog and the current operation. Unsupported media inputs or excessive references are rejected before submission.

Each paid request is saved with its exact configuration, prompt, source assets, Cast snapshot, and unique idempotency key. Generation returns immediately; the browser polls the stored job. A transport or polling failure does not start another paid request. Every anime version records its exact source manga. Regeneration replays saved inputs, while refinements branch from the selected version. Historical versions remain available.

Cast selection is stored per story. A character can be description-only, portrait-only, or both. A saved manga page can also become a character reference. New work uses the active Cast; regeneration and original-prompt editing preserve the historical Cast snapshot. Portraits use model reference slots, while descriptions do not. Where a Custom model cannot accept portraits, the UI explains the available description fallback before submission.

### Uploads, media, and spending

Signed browser uploads keep files up to 100 MB outside normal API request bodies. When a signed transfer fails, smaller files can use the same-origin fallback; on Vercel that fallback is limited to 4 MiB. Larger files use a private Supabase staging upload, then server-side transfer to Mage. The backend validates image bytes, ownership, and expiry before registration. A direct manga upload creates a completed, zero-Gem version.

Mage media can expire, so the application records expiry and supports private Storage copies where configured. Downloads use owned routes and the correct media type and filename. Saving Cast and viewing existing work remain available when Mage cannot accept a new paid job.

Legacy server-funded mode has no application Gem budget. Sponsored trials have a separate shared admission cap. Mage's available balance and its own insufficient-funds response are the spending boundary; keep Mage automatic top-up disabled. Database-backed admission caps concurrent jobs at three per session and six globally, limits paid starts to ten per session per minute, and limits upload signing. Uncertain submissions retain their recovery guard. Estimates are approximate; Mage billing is authoritative. The shared balance is hidden unless both `SHOW_GEM_BALANCE=true` on the backend and `NEXT_PUBLIC_SHOW_GEM_BALANCE=true` in the frontend build.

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

## BYOK and optional free trial

Keep both `REQUIRE_USER_API_KEY=false` and `NEXT_PUBLIC_REQUIRE_USER_API_KEY=false` for existing server-funded behavior. Set both to `true` for visitor-funded generation; the server Mage key is optional in pure BYOK mode. The frontend flag belongs in the frontend build environment, not only the root backend `.env`.

To offer one free manga image before requesting the visitor's key, also set:

```dotenv
SPONSORED_TRIAL_ENABLED=true
TRIAL_TOTAL_GEMS=150000
TRIAL_IP_SESSIONS=3
MAGE_API_KEY=<your dedicated server key>
TURNSTILE_SITE_KEY=<public widget key>
TURNSTILE_SECRET_KEY=<server-only widget secret>
TURNSTILE_HOSTNAME=<deployment hostname without scheme>
SHOWCASE_PUBLIC_ORIGIN=https://<deployment hostname>
```

Missing Turnstile configuration disables new production trials. Trial verification is checked on the server before sponsored uploads or generations. Five verification attempts per session/IP per minute and 120 globally per minute are allowed; failed attempts count. Three trial activations per IP bucket per rolling 24 hours are allowed by default. No accounts are required, so this is a browser-session allowance, not a guaranteed one-person entitlement.

Trial manga uses Nano Banana 3 at 2K, 2:3. No video generation is included in the trial. Videos, additional manga, Custom settings, refinements, and regeneration require a visitor Mage key. Paid Auto defaults are not changed by enabling trials. Connecting a key funds new requests with that key; existing sponsored jobs retain their original funding source.

The 150,000-Gem cap has no automatic reset. New trial admission reserves 250 Gems for the single manga image, with a 250-Gem session allowance. Historical trial video charges and uncertain reservations remain in shared accounting. Trial accounting reconciles exact billing, and retains unknown charges. Unexpected charges above a reservation pause new trials. This is an admission safeguard, not a guaranteed provider-billing ceiling. Keep Mage automatic top-up disabled.

Keys use sessionStorage by default; Remember opts into localStorage, and Disconnect clears both. Stories remain in the existing anonymous-session database. The keyless sample uses bundled media and supports playback and PDF export without generation. SHOWCASE_PUBLIC_ORIGIN must serve those assets over HTTPS for cloned samples used in live generation.

A migration is a one-time database structure update, not a data move. With the root `.env` configured for the intended database, apply all migrations before starting the updated API:

```powershell
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini current
```

For local trials without paid calls, use a separate SQLite database. In the backend terminal:

```powershell
$env:MANGAKA_TEST_MODE="true"
$env:REQUIRE_USER_API_KEY="true"
$env:SPONSORED_TRIAL_ENABLED="true"
$env:DATABASE_URL="sqlite:///D:/MangakaAI/manual-trial.sqlite3"
$env:MIGRATION_DATABASE_URL=$env:DATABASE_URL
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000
```

In the frontend terminal, set `NEXT_PUBLIC_REQUIRE_USER_API_KEY=true`, then run `npm run dev` from `frontend/`. Local mock mode bypasses external Turnstile/Mage; use `mage_sk_local_test` when prompted. Mock mode cannot run on Vercel.

Run browser modes separately: default `npx playwright test studio.spec.mjs pdf-import.spec.mjs pdf-export.spec.mjs`; BYOK with `NEXT_PUBLIC_REQUIRE_USER_API_KEY=true` and `SPONSORED_TRIAL_ENABLED=false`, run `npx playwright test byok.spec.mjs`; with both enabled run `npx playwright test trial.spec.mjs`. Do not run benchmark scripts for verification.

## Tests

### Prompt quality comparisons

New manga prompts keep four panels but let the story determine panel sizes, arrangement and viewpoints. Anime prompts animate the full page in reading order with character action, restrained camera movement and motivated cuts. Refinements preserve unrelated details; historical regeneration keeps its saved prompt.

For a visual comparison, use existing outputs or separately authorize paid runs. Compare the pre-change template with the current template using identical story text, Cast, references, model, aspect ratio, resolution, duration and audio settings. Keep the submitted prompts and settings with each result; historical Regenerate intentionally does not apply a new template. Compare multiple takes when available rather than treating one output as conclusive.

| Case | Example input | Look for |
| --- | --- | --- |
| Action | A courier leaps a flooded alley, loses a parcel, then catches it on the far ledge. | Clear movement direction, readable action, useful changes in framing |
| Conversation | Two siblings at a cafe admit that each secretly bought the same farewell gift. | Expressions, reaction shots, concise readable balloons |
| Quiet atmosphere | A lighthouse keeper notices the first returning bird after a long winter. | Restrained pacing, setting detail, purposeful silent panels |
| Reveal | A child follows glowing footprints and discovers their missing toy repairing the moon. | Clear setup and reveal, panel emphasis, coherent story order |
| Uploaded monochrome page | An existing owned page with unequal panel sizes | Layout preserved on refinement, source ink and monochrome preserved in video |

Score layout readability, framing variety, story clarity, character consistency and lettering from 1 (poor) to 5 (strong). For anime, also score motion, narrative continuity, pacing and audio relevance. Record cost and latency when known. Mock tests verify instructions and workflow contracts, not these visual scores.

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

Run the production build and Playwright separately so they do not share Next.js output. The verified suite contains 63 backend tests and 35 Playwright checks across legacy, BYOK, sponsored trials, and credential helpers. There is no configured ESLint command.

## Deployment and limitations

The root `vercel.json` defines web and API services on one origin. If Vercel Services is unavailable, deploy `frontend/` and `backend/` separately and set the frontend's server-side `BACKEND_ORIGIN` to the API origin. Apply migration head `0009_byok_launch_safety` before serving the updated API. Configure a stable `SESSION_SECRET`, Mage credentials, PostgreSQL TLS connections, and three private Supabase buckets: uploads, characters, and downloads. Remove obsolete Vercel variables `REVIEW_GEM_BUDGET` and `REVIEW_BUDGET_START`. The API function allows up to 300 seconds for media transfers.

The studio animates the full manga page without panel segmentation or stitching. Auto eight-second Lemon 2 cost and latency have not been independently measured; a five-second benchmark charged 1,113 Gems. Temporary Mage media has a finite lifetime, so durable access depends on Storage configuration and successful copying. The public example is bundled media; its source is separate from a visitor's projects.

For route contracts, data lineage, model compatibility, and implementation guidance, see [AGENTS.md](AGENTS.md).

### Finding saved stories

My Stories refreshes when opened and offers Retry for connection errors. Stories belong to the signed anonymous browser session, not to the connected Mage key. Keep the same hostname and browser profile, preserve the session cookie, and keep `SESSION_SECRET` stable across restarts. `localhost` and `127.0.0.1` have separate cookies.

If the library is unexpectedly empty, confirm that the backend still uses the database where those stories were created. The manual trial and Playwright SQLite databases are separate from live data; switching `DATABASE_URL` does not migrate earlier projects. Preserve the original database and session configuration when investigating. An expired image does not delete its story, and reconnecting a key does not recover a different anonymous session.

New trial videos are rejected server-side. Existing submitted trial videos retain their original funding for polling/cancellation; unconfirmed video submissions are not replayed. A connected key funds new work. Confirmed zero-charge/refunded manga failures retain the existing maximum of three deliberate attempts; unknown billing remains reserved. No new migration beyond existing head `0009_byok_launch_safety` is required for this change.

### Production launch

Enable REQUIRE_USER_API_KEY and frontend build-time NEXT_PUBLIC_REQUIRE_USER_API_KEY together. Enable SPONSORED_TRIAL_ENABLED for one free Auto manga, then require the visitor key for all further generation. Configure the dedicated server Mage key with automatic top-up disabled, Turnstile site/secret keys and exact TURNSTILE_HOSTNAME, stable SESSION_SECRET, HTTPS SHOWCASE_PUBLIC_ORIGIN, TLS PostgreSQL runtime URL, and private Supabase upload/character/download buckets. Keep MANGAKA_TEST_MODE=false. The lifetime trial admission cap defaults to 150,000 Gems with 250 reserved per manga; it is not a provider billing ceiling.

Back up the database and apply migration 0009_byok_launch_safety using MIGRATION_DATABASE_URL on a direct/session-pooler connection before starting this API. It classifies legacy funding and adds durable key-check limits (30 per session/IP and 300 globally per rolling minute). Keep the original owner key available for legacy jobs. Validate a preview with a separate database and correctly configured Turnstile hostname before promoting the same commit. Paid verification needs separate authorization. Monitor trial reservations, billing discrepancies, 429s and stuck jobs. Disable SPONSORED_TRIAL_ENABLED to stop new free trials while preserving BYOK and existing job tracking; retain the schema when rolling back application code.

### Trial launch checks

`GET /api/trial` reports `enabled` separately from `configured`. In production, `configured` requires all three Turnstile settings; enablement alone does not offer a free manga. Set the real matching widget keys and exact deployed hostname in Vercel, allow that hostname in Cloudflare, and redeploy. Never bypass verification to enable trials. Check a fresh browser session for inline availability and Create free manga; unavailable or failed checks must offer an explanation and Retry. Verify widget loading without submitting paid generation.

Paid actions show estimates and require confirmation of the effective model and settings. Estimates use matching resolution/audio benchmarks; unsupported combinations show Estimate unavailable. The Mage account balance is account-wide and includes other sessions and sponsored work when funded by that account. Existing Auto duration settings remain unchanged.
