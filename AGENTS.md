# Mangaka AI engineering reference

This file records current implementation contracts for future work. Read the relevant code before changing a workflow. Keep live Mage calls out of automated tests and do not submit paid work for verification without explicit authorization.

## Repository and commands

| Path | Purpose |
| --- | --- |
| `frontend/src/app/` | Next.js entry point, themes, layouts, and studio page |
| `frontend/src/components/` | Cast, controls, tooltips, and welcome sections |
| `frontend/src/lib/studio.ts` | Browser API, storage, upload, and recovery helpers |
| `frontend/tests/` | Isolated Playwright journeys |
| `backend/main.py` | FastAPI entry point, owned routes, media and generation orchestration |
| `backend/app/` | Configuration, database, catalog, model routing, and prompts |
| `backend/migrations/` | Alembic revisions through `0009_byok_launch_safety` |
| `backend/tests/` | Mock API and workflow regressions |
| `vercel.json` | Same-origin web/API service routing |

Use Node.js 24, npm with the committed lockfile, and Python 3.12 with `backend/requirements.txt`. Backend test fixtures require `MANGAKA_TEST_MODE=true` and an isolated SQLite `DATABASE_URL`. Mock mode is unavailable on Vercel. Run migrations against the direct or session-pooler connection, separate from the transaction-pooler runtime URL.

```powershell
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe -m pytest backend/tests -q
.\.venv\Scripts\python.exe -m compileall -q backend
Set-Location frontend
npx tsc --noEmit
npm run build
npx playwright test
```

Playwright starts both services on isolated ports with mock SQLite. Keep user-run servers separate from its `.next-playwright` build directory. At the last cleanup, 63 backend tests, 35 Playwright checks, TypeScript, and the production build passed. The repository has no configured ESLint command.

## Configuration and deployment

`.env.example` is the public template. Production requires `DATABASE_URL` and `SESSION_SECRET`. Server-funded and sponsored modes also require `MAGE_API_KEY`; pure BYOK does not. `MIGRATION_DATABASE_URL` uses a direct or session-pooler PostgreSQL connection. Runtime `DATABASE_URL` uses the Supabase transaction pooler with mandatory TLS. The server-only `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` enable private Storage. `SUPABASE_UPLOAD_BUCKET`, `SUPABASE_CHARACTER_BUCKET`, and `SUPABASE_DOWNLOAD_BUCKET` default to the corresponding `mangaka-*` names. `SHOW_GEM_BALANCE` and frontend build-time `NEXT_PUBLIC_SHOW_GEM_BALANCE` are false by default.

`vercel.json` routes `/api/*` to FastAPI and all other paths to Next.js through one browser origin. When separate Vercel projects are necessary, use the frontend `BACKEND_ORIGIN` rewrite. Apply Alembic migrations before deploying API changes. The Vercel API function limit is 300 seconds for media transfer. Do not expose Mage or Supabase service credentials to the browser. Keep Mage automatic top-up off.

## Product and frontend behavior

The default entry is a story composer. Text creates an original manga; JPEG/PNG upload registers a completed manga without a paid generation. Optional references and Cast are available before the first manga. A project with Cast but no generation remains in the welcome stage when reopened. The first creation or upload enters the workspace. A draft project is created only when needed, and the first generation assigns a useful title to an untitled draft without replacing an existing title.

Auto keeps model details hidden and offers independent manga/video formats. Custom displays searchable compatible model choices, supported options, and estimates. The selected manga and anime cards keep separate version arrows and actions. Desktop shows page and video together; mobile stacks them. Status uses real elapsed time and friendly recovery text. Anime can take several minutes; a refresh must preserve pending jobs and drafts.

The welcome page includes the four-step guide, five genre examples, feature rows, and a bundled benchmark animation. Genre prompts update the existing composer. Decorative assets and examples are local. The two themes are Washi & Sumi and Midnight Anime, plus System preference. A pre-paint script resolves stored/system theme before hydration. Motion and pointer effects are decorative, stop when settled, and respect reduced-motion and touch settings. Keep keyboard navigation, contrast, and native video controls intact.

The shared Gem balance is hidden by default. `GemEstimateTooltip` presents approximate costs on paid controls with keyboard and touch support. Manga owns page changes, redraws, story rewriting, Cast saving, and page download. Anime owns video changes and MP4 download. Displayed estimates never replace actual Mage billing.

## Data, ownership, and lineage

Projects belong to signed anonymous HttpOnly sessions. Every project, asset, Cast, and generation lookup enforces ownership. Main persisted records are Project, Asset, Character, and Generation. Generations store project, parent, exact source manga, type, origin, action, selection mode, original user instruction, exact model prompt/configuration, Mage request ID, status, output, expiry, billing and refund amounts, Cast snapshot, and a unique idempotency key.

An uploaded manga has completed status, zero charge, and no Mage request. A generated anime always points to its exact source manga, even when it branches from an earlier anime. Regenerate replays original inputs/configuration with a fresh key. Edit original story preloads and reuses that version's original operation inputs. Refine branches from the selected output. Keep historical ordering and media access stable. Validate lineage links within the owned project and expected generation types.

Character records allow a name plus description, portrait, or both. Portraits are optional after migration `0004_optional_portraits`; `remove_portrait=true` clears one only when a description remains. Removing a character hides it from active Cast without deleting assets used by historical versions. Current Cast selection is scoped to the project in browser storage. New creation/refinement uses active Cast; regeneration and original-prompt editing reuse saved snapshots, including names, traits, asset IDs, order, and whether each portrait was used. Written descriptions do not consume image-reference slots.

## Mage catalog and routing

`backend/app/catalog.py` contains the curated benchmark-selected Custom variants. The live Mage catalog supplies current capabilities, required fields, per-model options, media roles, and reference limits. Cache successful snapshots for 15 minutes and use the last valid one during an outage; show Custom temporarily unavailable if none exists. The server validates every paid configuration before submission. Do not silently substitute a model or pass reserved prompt/model/media fields through advanced parameters.

Auto manga uses `nano_banana_v2` / `nano-banana-v3`, 2K, 2:3. Legacy Auto anime uses `lemon` / `lemon-2`, 720p, 16:9, eight seconds, native audio. Both defaults remain selectable in Custom. Auto defaults and prompt selection live in the backend model router. New generated pages contain four panels with story-driven sizes, arrangement and viewpoints, clean gutters and a clear reading path; an equal grid is optional. Refinement preserves the actual source layout unless a layout change is requested, including for uploaded pages. Anime follows the full page's intended reading order without assuming equal quadrants, cropping, stitching, or panel segmentation. Regeneration replays saved historical prompts and configurations rather than applying new templates.

Cast portraits follow the source or one-off image in reference order. Count only portraits actually submitted against model capacity. Preserve each model's input roles. In particular, Melon frame inputs and reference images cannot be mixed. For compatible Custom video editing, send the prior clip in the catalog-defined field; otherwise make a new take from the linked manga when that operation supports it. Explain the operation before submission. `POST /api/generations/{anime_id}/reanimate` always makes a new take from the exact manga page, using the selected anime's saved settings and Cast as defaults and no prior MP4 input.

The backend submits once with `mage.generate(..., idempotency_key=stored_key)` and returns promptly. Poll saved jobs with Mage request status; do not call blocking provider wait methods inside HTTP routes. Poll manga about every two seconds and video from five seconds with backoff to 15 seconds. Status transitions are monotonic. Read completed results and exact `billing.gems_charged`, keep `billing.gems_refunded` separate, and persist media expiry. Polling/network failures do not start new paid jobs.

## Spending and upload safety

Legacy mode has no application Gem budget; sponsored mode has the separate admission cap documented below. Mage's available balance and insufficient-funds response bound spending, with automatic top-up disabled. Admission permits at most three active jobs per session and six globally, counting jobs updated or created within 30 minutes. Paid starts are limited to ten per session per rolling minute. Upload signing is limited to 20 per session and 120 globally per minute. All limits are configurable. Existing outputs and free uploads remain accessible when paid creation is unavailable.

Persist the job and reservation before the outgoing Mage request. Bind the provider idempotency key to the saved payload. Duplicate browser requests share the durable row, and uncertain responses recover with the same key. A deliberate new version gets a fresh key. Do not remove an uncertain protective reservation until status and billing are known.

Uploads accept declared JPEG/PNG up to 100 MB. The browser uses the signed provider PUT with exact ticket headers. On a failed browser transfer, it can retry using the same owned asset through same-origin `PUT /api/uploads/{asset_id}` up to 100 MB locally or 4 MiB on Vercel. Larger deployed transfers use signed private Supabase staging and server-side Mage transfer. Completion validates the full decoded image, ownership, declared size limits, and expiry, then records `verified_at`. A valid CDN read-back may be smaller than the original upload. Preserve an already verified asset on registration recovery. Remove staging objects after successful transfer and clean abandoned expired objects operationally.

Private Supabase Storage provides durable character copies and MP4 download copies. Never expose service credentials. Server-side fetches must validate destinations and redirects. Expired source media needs replacement, re-upload, or regeneration guidance. Signed download routes enforce ownership and return correct JPEG, PNG, or MP4 bytes and filenames.

## API map

| Route | Purpose |
| --- | --- |
| `GET /api/health`, `GET /api/models` | Health and normalized model catalog/Auto defaults |
| `GET/POST /api/projects`, `GET /api/projects/{id}` | Owned story list, creation, and generation tree |
| `POST /api/uploads/sign`, `PUT /api/uploads/{id}`, `POST /api/uploads/{id}/storage-ticket`, `POST /api/uploads/{id}/complete` | Signed, fallback, staged, and verified upload paths |
| `GET /api/assets/{id}` | Owned asset metadata |
| `GET/POST /api/projects/{id}/characters`, `PATCH/DELETE /api/characters/{id}` | Story Cast management |
| `POST /api/generations/upload-manga`, `POST /api/generations/manga`, `POST /api/generations/anime` | Free registration and paid creation |
| `POST /api/generations/{id}/reanimate` | New anime take from the exact source page |
| `GET /api/generations/active`, `GET /api/generations/{id}`, `POST /api/generations/{id}/cancel` | Recovery, status, and cancellation |
| `GET /api/generations/{id}/download` | Owned original download |
| `GET /api/balance` | Mage balance when both backend and frontend visibility flags are enabled; otherwise 404 |

## Migrations and reference measurements

`0001_initial` creates projects, assets, generations, lineage, billing, and reservations. `0002_story_cast` adds characters, durable asset keys, and Cast snapshots. `0003_verified_uploads` adds persistent upload verification. `0004_optional_portraits` permits description-only Cast. `0005_upload_sign_events` adds durable UTC upload-signing admission events and indexes. The configured production-style database was previously confirmed at revision `0004_optional_portraits`; apply migration head `0009_byok_launch_safety` before deploying this API.

The Nano Banana 3 2K benchmark charged 76 Gems. A five-second Lemon 2 720p benchmark with audio charged 1,113 Gems; the eight-second Auto price remains unverified. Historical Melon Pro 720p/10s records charged 1,050 Gems without audio and 1,129 Gems with audio. These are observations, not price guarantees. Use exact billing from each Mage response. No paid generation is needed for routine regression tests.


## BYOK and sponsored-trial contracts

Both BYOK flags default false. Legacy mode ignores visitor credential headers and retains hidden balance behavior. Pure BYOK never falls back to the owner key. Hybrid mode additionally requires SPONSORED_TRIAL_ENABLED and a server key; visitor and server-funded jobs must keep their saved funding source through submission, recovery, polling, cancellation, and uploads. Browser keys are never persisted by the server. Use request-local clients, sanitize provider errors, reject redirects on credential-bearing browser requests, and never log headers, provider exception bodies, or traceback locals. HMAC credential identifiers are internal and must not appear in public job DTOs. Keep SESSION_SECRET stable.

Trial admission and reservations are durable and serialized. One manga image and no new video generation are available per anonymous session; Custom/refinement/regeneration requires BYOK. The shared lifetime admission cap defaults to 150,000 Gems, with a 250-Gem reservation and 250-Gem manga-only session allowance; historical video reservations remain protected in shared accounting. Unknown billing retains its reservation. Confirmed zero-charge/refunded failures allow deliberate retries, at most three starts per type. Preserve terminal state and existing media during billing-only reconciliation. Trial IP records contain keyed hashes, with IPv6 /64 grouping. Trust forwarded IPs only at the supported hosting boundary.

Turnstile verification must occur outside the shared database admission lock. Record failed verification attempts durably before the network call; enforce five per session/IP and 120 globally per rolling minute. Recheck eligibility/IP limits under a short lock before recording a successful claim. Migration 0008 adds the verification-attempt table. A request must not self-assert successful verification. Local mocks may bypass the external check, but production may not. Test replay, failed attempts, concurrency, and network errors without live provider calls.

Browser credential versions prevent delayed responses from clearing/replacing a newer key. Closing verification or disconnecting cancels its pending request. Showcase media stays read-only until copied into an owned project; new sample animation requires BYOK, while page refinement requires BYOK. Clone retries reuse one idempotency key. Keep setup commands and owner configuration in README rather than a separate BYOK document. Current head is 0008_trial_verification_attempts; apply against the direct/session-pooler migration URL, never the runtime transaction pooler. No deployment or paid verification is implied by code changes.

Migration 0009_byok_launch_safety classifies missing historical funding and adds shared credential_request_events. Verification and balance share rolling limits of 30 per session/IP and 300 globally per minute, with no provider calls under the admission lock.
