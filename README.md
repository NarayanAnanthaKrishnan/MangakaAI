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

Keep local configuration in the repository root's `.env`. Use `.env.example` for the public template. The health check returns service status and makes no Mage calls. Normal application use invokes live Mage; test fixtures are isolated.

## Deploy the studio

Import the private repository as a Vercel Services project from the repository root. The root configuration builds the frontend and backend separately and serves them on one domain. Use live Mage credentials and enforce backend quota limits for previews. Verify the preview root and `/api/health`.

If Services is unavailable, import `backend/` as a FastAPI project and `frontend/` as a Next.js project. Set the frontend's server-side `BACKEND_ORIGIN` to the backend origin, without a trailing slash, for same-origin `/api/*` requests. Confirm the frontend can reach the backend before applying deployment protection. Store Mage credentials on the backend only.

## Backend (Phase 2)

The API supports project and version history, anonymous signed cookies, the model catalog, Auto and Custom generation, signed image uploads, polling and media downloads. See the route table in AGENTS.md. Generation handlers use the official synchronous Mage SDK in FastAPI's worker threadpool and return immediately after submission. The browser should poll the generation ID rather than waiting on a long-running HTTP request.

### Database setup

For isolated automated testing, set `MANGAKA_TEST_MODE=true` and `DATABASE_URL=sqlite:///D:/MangakaAI/mangaka-test.sqlite3` in the test backend terminal. Do not point tests at the live database. The SQLite database is initialized on startup. For Supabase, install backend requirements including psycopg, set DATABASE_URL to the PostgreSQL transaction pooler URL, and use a separate migration/session pooler connection via MIGRATION_DATABASE_URL if necessary. Supply a strong, stable SESSION_SECRET in deployment. Use separate SQLite test databases and the configured Supabase database for live use.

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
- GET /api/models returns the benchmark-selected variants, their live supported options, and the Auto configuration. Live default Gem pricing is architecture-level.
- Poll manga every two seconds and anime every five to fifteen seconds. Terminal statuses are completed, failed and cancelled. Mock output is labeled fixture media and does not represent Mage quality.
- Visitors share one review budget across images and videos, without generation-count or daily quotas. Set `REVIEW_GEM_BUDGET=50000` and `REVIEW_BUDGET_START` to the fixed UTC review start timestamp on the backend. Blank start counts all history. Missing or nonpositive budget returns 503; exhaustion returns 429 while existing creations and free uploads remain accessible. Recorded charges less refunds count toward the budget. The last accepted job can exceed the threshold because the REST catalog prices default settings and Mage reports exact charges after submission.
- Media expires according to Mage's returned timestamps. A browser should use the download endpoint for originals, and prompt the user to recreate or upload expired inputs.

Supabase, real Mage catalog, signed upload CORS, and production deployments require external verification. No paid jobs were used for development.

## Studio (Phase 3)

The frontend now uses Next.js, React, native fetch and Tailwind CSS for the welcome screen, story workspace, model drawer, uploads, conversation, version previews, recovery, polling, cancellation and downloads. Browser drafts preserve completed reference asset IDs, and generation requests save their idempotency key until an acknowledgment arrives. The simulated public showcase has been removed. Only genuine media should be featured.

Backend additions include upload completion, owned asset lookup, active generation discovery, cancellation, and normalized model metadata. Live creation has no access code. Configure the shared review budget before permitting paid requests. Automated fixtures are restricted to an isolated SQLite database using MANGAKA_TEST_MODE=true; the normal application always uses live Mage.

The browser first attempts direct CDN download. Where the CDN provides attachment headers, the authorized route redirects to the CDN. Configure SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY and a private SUPABASE_DOWNLOAD_BUCKET for the one-time storage-copy fallback when direct browser downloads are unavailable. Configure retention/cleanup for the private download bucket before production use. These storage integrations need live verification.

To run browser tests from frontend/ in a network-enabled environment:

```powershell
npm install -D @playwright/test
npx playwright install chromium
npx playwright test
```

The Playwright configuration starts both services in isolated mock mode. Backend tests run with python -m pytest backend/tests -q from the repository root.

## Live-only studio update

The initial Supabase migration is applied. Restart previously running backend processes after changing the environment. Custom now loads the catalog independently of project history, and the composer contains the attachment and mode controls. The catalog exposes a retry action on upstream failure. Paid generation is protected by per-type session and global quotas and a shared Gem threshold. The development environment now has positive limits configured.

## Story cast

Cast is optional and available directly from the welcome composer and inside a story. Create a named character with a written visual description, a JPEG/PNG portrait, or both. Select Save character on a completed manga page and describe the intended person. A full page is retained as the reference; upload a close-up for greater precision. No separate portrait generation or Gem charge is incurred by saving, editing or removing a character.

Cast selections persist locally per story. New creations and refinements use the current selection. Regeneration and Edit original story reuse the stored cast snapshot, including the historical image asset and descriptions. Removing a character only hides it from the active cast. The live catalog supplies compatibility and capacity; Mango 4 allows ten references and Melon Pro seven, with source pages and one-off references counted toward the total. Melon never mixes frame inputs with reference images.

Migration 0002_story_cast adds characters, durable asset storage keys and immutable generation cast metadata. It must be applied before deploying the new API. It has already been applied to the configured development PostgreSQL database. Configure SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY and a private SUPABASE_CHARACTER_BUCKET for permanent copies. The development environment now has Storage credentials configured. Permanent character copying still needs a live verification; temporary images display their expiration and can be replaced through the drawer. Reference attachment adds no separate generation request; actual provider billing is recorded as before.

## Native anime sound

New Auto anime requests enable native audio by default (AUTO_VIDEO_GENERATE_AUDIO=true, override on the backend if needed). Melon and Melon Pro use the boolean generate_audio, which Mage documents as false by default. Custom exposes an Audio switch only for video models with a controllable boolean audio output field, using the catalog default and mapping to the provider field. Enabled audio adds natural ambience and effects guidance, without narration. Regeneration preserves the stored config, including legacy silent videos; use Bring to life again to create a new version with sound.

Verified against stored live billing: four silent 720p, 10-second Melon Pro jobs each cost 1,050 Gems. Two subsequent audio-enabled jobs with the same duration and resolution each cost 1,129 Gems, an observed increase of 79 Gems (about 7.5%). The catalog's 147-Gem architecture default refers to a different configuration. Actual billing remains authoritative; the audio track itself has not been independently inspected. No separate paid comparison was submitted.

## Browser upload recovery

Some browsers cannot PUT directly to Mage's signed Google Storage upload URLs. The shared upload helper now automatically retries a rejected cross-origin upload through the same-origin PUT /api/uploads/{asset_id} fallback. The backend validates the declared JPEG/PNG and exact size, uses the official Mage SDK to transfer the original bytes, and retains the existing owned asset ID. It checks whether the initial upload already succeeded before retransferring, and never rewrites a linked creation or character asset. Both direct and backup transfers still use /complete before registration.

The same-origin backup accepts up to 100 MB locally and 4 MiB on Vercel. If a larger direct browser upload fails, the studio requests an owned signed PUT to the private `SUPABASE_UPLOAD_BUCKET` (default `mangaka-uploads`). The completion handler retrieves and validates the staged bytes, uploads them to Mage storage using the existing zero-Gem upload operation, and removes the staging object after verification. Large browser request bodies bypass Vercel. Set the Supabase project and bucket upload limits to support the desired file sizes up to 100 MB. Periodically remove abandoned staging objects after their upload tickets have expired.

Deployment uses three private buckets (`mangaka-uploads`, `mangaka-characters`, `mangaka-downloads`). Configure their names and server-only Storage credentials in Vercel. Use the Supabase transaction pooler connection string on port 6543 with `sslmode=require` for `DATABASE_URL`, and a direct or session-pooler connection with SSL for `MIGRATION_DATABASE_URL`. The Python API uses a 300-second Vercel function limit to accommodate media transfers. Verify the deployed upload, download and durable Cast flows before opening public paid generation.

Release hardening verification: all three buckets were created and verified private. A 5.3 MB signed staging upload completed through the live Mage upload API, registered as a zero-Gem manga, and saved a durable Cast portrait. Signed MP4 downloads returned matching bytes and attachment headers. The local runtime database now uses the Ohio transaction pooler with TLS, and the direct migration connection remains configured. The Welcome animation feature plays the saved five-second Lemon 2 benchmark of the Nano Banana 3 manga page. No additional paid generation was submitted.

Verification: 12 backend tests pass, frontend TypeScript checks pass, and a browser regression test was added for blocked signed PUTs. The browser test servers use isolated ports and a test database, so they cannot reuse the live studio. A zero-Gem SDK upload check could not reach Mage in the current execution environment. Restart the Python backend to load the new handler.

### Recovering a failed manga registration

The upload registration now persists successful image verification and reuses it for subsequent operations. The latest migration (0003_verified_uploads) has been applied to the configured development database. A subsequent live uploaded-manga generation is recorded as completed. Direct server-side transfers still validate the original declared file size; trusted CDN read-back may be smaller if it is a valid complete JPEG/PNG, while oversized, invalid, or expired images remain rejected. For the prior file-size-mismatch error, restart the backend and use Recover submission to register the existing uploaded image without transferring it again.

## Current release checkpoint

The latest pushed product baseline is commit `2e0e585` on `main` (local and origin tracking refs agree). The database is at Alembic head `0003_verified_uploads`, with live manga/anime and direct-upload completion recorded. The most recent verified regression run passed 14 backend tests and frontend type checking. Full browser and production deployment checks remain outstanding.

Optional Cast setup is available in the welcome composer before any manga is generated. Release hardening and deployment verification are pending. Existing Cast, creation, editing, branching, and billing behavior remain supported. See AGENTS.md for the implementation handoff.

### Characters before your first manga

Select **+ Character** in the welcome composer and give it a name plus a visual description, a JPEG or PNG portrait, or both. Saving creates a draft story if needed. The active characters appear beneath the composer and are included in the first manga generation. You can refresh, reopen the draft, toggle characters, or skip Cast entirely. Uploading and saving character references uses no Gems. The next phase is release hardening, including durable media storage and deployed upload verification.

## Appearance and motion

Mangaka AI has two coordinated themes, **Washi & Sumi** (Light) and **Midnight Anime** (Dark). The Appearance control also supports System preference. The theme is resolved before hydration and persisted in localStorage. Original rainy-city manga artwork, screentones and subtle desktop pointer parallax are purely decorative. The artwork is bundled locally in optimized WebP form. The studio uses native CSS transforms and finite sketch/filmstrip loading animations, with reduced-motion and responsive fallbacks. Character editing, generation, media previews and the original creation controls remain available in both themes. The authentic finished example remains deferred.

The presentation uses a local Geist variable font (OFL) and an editorial Georgia heading fallback. There are no new runtime dependencies. The backend suite, frontend typecheck, and seven pre-paint theme preference checks pass. The bundle compiles, but full build and browser visual verification remain pending because of the environment's worker-spawn and offline dependency restrictions.


### Optional character portraits

A description-only character is immediately available in the Cast and is included in the first manga prompt when active. Portraits can be added, replaced, or removed later. The backend forwards existing portraits as image references, adds the written traits to the prompt, and counts only used portraits against the model reference limit. Custom models without portrait support use available descriptions after confirmation; portrait-only characters require a compatible model or exclusion. Existing generation snapshots preserve the original details and media usage. Creating or editing these characters consumes no Gems.

Alembic migration `0004_optional_portraits` makes the character image URL nullable and has been applied to the configured development PostgreSQL database. Existing portrait records remain valid. All 17 backend tests and frontend typecheck pass; browser execution remains pending. Restart the Python backend after updating so the new Character API is loaded.

### How your story comes to life

The welcome screen includes a four-step guide beneath the composer, covering ideas or manga uploads, optional Cast, refinements, and animation/downloads. Its introduction stays sticky beside the numbered cards on large screens and stacks above them on smaller screens. The section uses the existing Light and Dark theme palette, Geist and editorial serif typography, and reduced-motion preferences. Start Your Story returns focus to the composer and preserves the current draft.

Frontend typechecking and the full production build pass with worker-spawn access. The Playwright layout, theme, and CTA regression requires the unavailable `@playwright/test` dependency.

### Genre showcase

The welcome screen's genre carousel follows How It Works. Select a thumbnail tab, use the arrows, or swipe/drag the scroll-snap track. Try this prompt fills the current composer, applies the associated style, and returns focus to the prompt. Copy prompt copies the full instruction independently, with temporary success or failure feedback. Photo to manga includes a reminder to attach a reference photo. All five user-provided manga examples from `frontend/tabs/` appear in the thumbnails and slide artwork.

The slideshow advances to the next genre every 4.5 seconds while visible and loops back to the first slide. It pauses while hovering over or focusing the carousel, during swipe/drag navigation, when the browser tab is hidden, or when the user enables reduced motion. A Pause slideshow / Play slideshow control is available for manual playback.

To add or replace genre art, place PNG files in `frontend/public/examples/genres/` using these filenames and set the matching `imageUrl` in `genreShowcaseItems` in `frontend/src/components/studio/genre-showcase-section.tsx` to `/examples/genres/<filename>`. The five existing JPG files are imported directly from `frontend/tabs/`.

- `photo-to-manga.png`
- `shonen-battle.png`
- `shojo-romance.png`
- `horror.png`
- `mecha.png`

Missing or failed image URLs use the illustrated halftone placeholders. No additional dependencies or paid generations are required. `npx tsc --noEmit` and the complete production build passed with worker-spawn access, and the production preview returned HTTP 200 with all five genre names and actions. Playwright interaction coverage is authored, but browser verification is pending because the browser access host and test dependency were unavailable.

### Why Try Mangaka AI

Four alternating editorial feature rows follow the genre carousel. They introduce plain-English Auto Mode, consistent Cast references, versioned refinements, and full-page manga animation. Each row pairs the supplied copy with a theme-aware studio illustration using the existing manga artwork from `frontend/tabs/`. The frames are labeled illustrative previews; missing image URLs fall back to manga-panel wireframes. The desktop split alternates sides, while smaller screens stack the copy above its visual.

Pitch a Scene and Try a Quick Prompt focus the existing composer and preserve its draft. Add a Reference and Upload Your Manga open the existing image-picker flows when available. All four actions scroll back to the composer, respect reduced motion, and create no paid request on their own.

`npx tsc --noEmit` and the full production build passed. Static HTML checks confirmed the section order, rows, CTA labels and responsive order classes. Theme-token contrast checks passed in Light and Dark. The added Playwright layout, theme, focus and file-picker regression is syntax-checked; browser execution is pending because `@playwright/test` is unavailable.

## Benchmark-selected models

Auto uses Nano Banana 3 at 2K for manga and Lemon 2 at 720p for eight-second anime clips with native audio. Page and video formats can be selected independently. Custom supports the seven tested image models and six retained video models, including the Auto defaults. Seedance 2.5 failed its benchmark and is excluded. The catalog remains authoritative for each model?s resolutions, durations, media compatibility and reference capacity.

The Nano Banana 3 benchmark cost 76 Gems at 2K. Lemon 2 cost 1,113 Gems at 720p for five seconds with audio. Eight-second billing and latency have yet to be measured. Existing completed versions and pending submission recovery preserve their recorded configuration.
