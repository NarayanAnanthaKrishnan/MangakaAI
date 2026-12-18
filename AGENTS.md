# Mangaka AI implementation handoff

## Assignment and product intent

Ship an original manga-to-anime studio for Mage's 48-hour take-home. The reviewer is Roi. The release requires a public Vercel URL, a private GitHub repository, reproducible setup, and a walkthrough. The default flow should pass the Mom Test. A first-time visitor can describe a story or upload manga, preview a page, select Bring to life, and preview or download the animation without learning any AI terminology.

- Text creates an original multi-panel manga page. An optional character or style reference accompanies text generation and remains available in the project. Direct manga upload creates a completed manga version without spending Gems.
- Auto is the default for new projects. Hide models, billing, durations, resolutions, aspect ratios, seeds, and other tuning controls in this mode. Custom opens a drawer with independent searchable image and video model selectors, plain-English strengths, compatibility, supported options, and catalog default pricing.
- Every preview has Regenerate, Edit prompt, Refine, Download, and version arrows. Keep prior outputs and preserve the exact source manga for every anime version. After animation, show manga and video together on desktop and stacked on mobile.
- Offer optional style chips (Shonen Action, Cozy Slice of Life, Dark Seinen, Classic B&W) and refinement chips (Add rain, More dramatic, Brighter mood, Slower camera for video). Chips feed the same prompt workflow as typed instructions. Use an accessible paper-and-ink visual style, keyboard navigation, reduced motion, and playable example media if recoverable. Clearly label mock examples.
- Show accurate status and elapsed time with friendly recovery messages. Tell Auto users that animation usually takes 5 to 10 minutes and they can refresh. Avoid fake percentages and raw provider errors.

## Verified Mage behavior

The initial workspace had a local root .env with MAGE_API_KEY and three disposable Python scripts. The audited scripts demonstrated Mango 4 and full-page Melon Pro generation. The user requested removal of all three after this handoff. The previously submitted video's terminal state could not be rechecked due to local network failure. If the user recovers the existing media, save a permitted permanent copy for the featured example. Do not publish personal media IDs or signed URLs from the scripts.

- Use official Python mage-space 0.2.0, preferably AsyncMage. Its default host is https://api.mage.space and it adds /v1 itself. Auth stays in the backend. Install and pin project dependencies.
- Auto manga uses architecture mango, model_id mango-v4, aspect ratio 2:3, and 2K. Observed latency was seconds at about 50 Gems. Create prompt: “Create an original black-and-white manga page containing exactly four panels in a 2x2 layout with clean white gutters. Maintain consistent character design, clothing, and linework. Story: {user_prompt}”. Use image for the original reference. Refine with the selected page and “{instruction}. Preserve the original characters, composition, and four-panel layout.” For uploads, preserve their actual layout.
- Auto anime uses architecture melon, model_id melon-pro, the entire source page as image, aspect ratio 16:9, resolution 720p, duration token “10”. Observed latency was 7–9 minutes at 1,050 Gems. Prompt: “Adapt the supplied 4-panel manga page into a continuous cinematic 2D anime sequence. Follow the panels in narrative order. Maintain consistent character design and mood. Natural motion, smooth camera work. Do NOT show panel borders or white gutters.” For uploads, say “manga page” without assuming four panels. The full page worked without cropping, stitching, or FFmpeg. Auto video refinements make another take from the same page with accumulated instructions.
- Custom video refinements pass the previous clip when the selected variant supports editing and fits the clip's input restrictions. Otherwise make a new take from the linked page when supported. Show “Edit existing video” or “Create a new take” before submission. Pass the previous video in its catalog field and shape, such as Cherry's videos list. Use a source page as reference or first frame only as supported by that operation. Never silently substitute a model.
- Submit with mage.generate(architecture, config, idempotency_key=stored_key) and return immediately. Never use run or requests.wait in an HTTP route. Poll with mage.requests.get(request_id). This maps to GET /v1/requests/{request_id}/status. States are queued, in_progress, completed, failed, cancelled. Read result first and results as a fallback, checking output type and URL. Read the exact charge from billing.gems_charged, preserve billing.gems_refunded independently, and record result.expires_at. Temporary media expires after 30 days. Poll every two seconds for manga and start at five seconds for video, backing off to 15 seconds. Network and polling timeouts never trigger a new paid generation.
- A thousand Gems are about one dollar per the assignment handoff. API use consumes Gems separately from app membership perks. Normal failures and external provider blocks can refund Gems. Manual cancellation and Mage policy blocks can retain charges. The catalog quotes default prices only. Use actual billing for accounting, and keep account auto-top-up disabled for a balance-bounded live demo.

## Architecture and implementation contract

Use frontend/ for Next.js App Router, React, TypeScript, Tailwind, Motion, Lucide, TanStack Query, and browser tests. Use npm with the committed package-lock.json for the frontend. Use backend/ for FastAPI, SQLAlchemy, Alembic, PostgreSQL via Supabase, and SQLite for local mock development. Keep backend/main.py as the Vercel entrypoint and group backend/app/ code into API, configuration, database, schemas, and Mage services as those responsibilities are built. Use one private repository. Route /api/* to FastAPI and other paths to Next.js using root vercel.json with Vercel Services. If unavailable, deploy two Vercel projects from their respective roots and route /api/* through a Next.js rewrite. Keep one public browser origin. Use the Supabase transaction pooler with compatible driver configuration and explicit migrations.

### Model routing

Centralize Auto stage defaults and prompt selection in a ModelRouter. Make architecture, variant, aspect ratio, resolution, and duration configurable on the backend. Load the live catalog with mage.architectures.list() (GET /v1/architectures). Normalize image and video architecture variants from options.model_id, base_config, and input_schema. Preserve per-variant restrictions from options_by_model, max_images_by_model, and available field metadata. Expose compatible stages, reference and first-frame roles, video editing, supported duration/resolution/aspect ratio, catalog defaults, and catalog Gem estimates. Derive compatible payloads from the schema and current action. Do not drop compatible models based on a hand-maintained shortlist. Anima can be text-only, so never offer it for operations requiring media unless Mage lists that capability. Cache snapshots for 15 minutes, use the last successful catalog during an outage, and surface a temporary unavailable state when Custom has no usable snapshot. Validate compatibility server-side for every new paid submission and keep allowlisted advanced parameters separate from reserved prompt, model, and media fields.

Candidate families to evaluate against the live catalog include Mango, Nano Banana, GPT Image, Seedream, Flux, Anima, Minimax H3 Image, Krea, Z Image, Melon, Cherry, Lemon, Seedance, Pixverse, Magi, Muse, Happywan, Wan, Plum, Minimax H3, Grok Video, and LTX Video. Evaluate model quality against a fixed story and reference set in separately authorized paid testing. Keep the validated defaults until evidence supports a change.

### Persistence and lineage

- Project has id, title, created_at, and anonymous session ownership. Use HttpOnly same-origin cookies, signed session identity, and enforce ownership for all project, asset, and generation lookups.
- Generation has id, project_id, parent_id (nullable self-FK), source_manga_id (nullable FK to the exact source page), type (manga/anime), origin (generated/uploaded), action (create/regenerate/edit_prompt/refine), selection_mode (auto/custom), user_prompt, model_prompt (exact submitted prompt), architecture, model_id, model_params_json, mage_request_id, status (queued/in_progress/completed/failed/cancelled), output_url, gems_charged, error_message, created_at, updated_at. Uploads have origin uploaded, action create, status completed, zero charge, and no Mage generation or model.
- Also store owned reference asset IDs, exact submitted configuration, media expiry, refund amount, and a unique submission idempotency key. Persist the job and reserve quota before the outgoing submission. Use an atomic admission transaction, an idempotency key bound to the saved request payload, and the same key to recover uncertain submission responses. Never roll back a protective reservation when charging is uncertain.
- Regenerate replays the saved inputs and parameters with fresh randomness and a fresh idempotency key. Edit Prompt preloads the selected version's original editable instruction and reuses that operation's original media inputs. Refine branches from the selected output. Every anime carries its exact source manga even when its parent is a prior anime. Keep chronological ordering stable in the version browser. Check both lineage links stay in the owned project and have the correct generation types.

### HTTP routes

| Method and path | Contract |
| --- | --- |
| GET /api/health | Basic service health and mock/live flag, with no secret values |
| GET /api/models | Normalized catalog and current Auto defaults |
| POST /api/projects | Create a story for the current browser |
| GET /api/projects | List the current browser's recent stories |
| GET /api/projects/{id} | Project and complete generation tree |
| POST /api/uploads/sign | Validate declared JPEG or PNG and size up to 100 MB, create an owned upload record and signed upload ticket |
| POST /api/generations/upload-manga | Finalize an owned upload as a completed manga node |
| POST /api/generations/manga | project_id, user_prompt, action, selection_mode, optional parent_id, owned reference and Custom architecture/model_id/model_params |
| POST /api/generations/anime | project_id, source_manga_id, optional user_prompt, action, selection_mode, optional parent_id and Custom architecture/model_id/model_params |
| GET /api/generations/{id} | Read the stored record and poll Mage once if live. Update monotonically and return friendly normalized status |
| GET /api/generations/{id}/download | Stream an owned original with Content-Disposition and correct JPEG, PNG, or MP4 filename |

Use Mage signed browser PUT, sending the ticket's exact headers. Check browser CORS in a real deployment. If the Mage bucket cannot accept browser PUT, use signed browser-to-Supabase uploads and temporary HTTPS URLs for Mage to fetch. Keep 100 MB payloads outside Vercel functions. Validate uploaded bytes and ownership before using media. For reference_image_url compatibility accept only URLs matching an owned registered asset. Prefer internal asset IDs in the browser. Server-side asset/download fetches use trusted provider URLs, validating destinations and redirects. Handle expired source media with re-upload or regeneration guidance.

## Spending decision and execution order

The user confirmed capability-aware Custom video refinement and chose to supply their own demo limits. Per-session limits, global limits, reset period, and Gem cutoff are pending. Earlier example quotas were declined. Implement configurable controls and allow public mock mode while exact live limits are pending. Keep development deterministic and avoid additional paid tests until spending is approved. Direct upload and read-only actions do not consume generation quota.

1. Phase 1, hours 0–4. Capture the handoff, remove disposable scripts, initialize local Git if permitted, add secret ignores and env template, scaffold Next.js and FastAPI, prove same-origin health routing locally, and verify a Vercel preview when account access is available.
2. Phase 2, hours 4–14. Add migrations, sessions, SQLite mock persistence, Mage adapter, normalized catalog, routing, prompt services, signed uploads, quota admission, idempotent submission, and all required FastAPI routes. Test with recorded and mocked provider responses.
3. Phase 3, hours 14–35. Build the studio, uploads, Auto and Custom modes, branch browser, refinements, refresh recovery, and downloads. Test mobile and desktop flows.
4. Phase 4, hours 35–42. Polish accessibility and errors. Verify incompatible models, recorded billing and refunds, double-clicks, concurrency, catalog outages, live-to-terminal transitions, refresh, session isolation, expiry, and real output filenames.
5. Phase 5, hours 42–48. Verify production and the public URL, private repository access, and the first-time reviewer journey. Document setup, deployment, architecture, verified costs and latency, Auto and Custom rationale, full-page animation decision, and limitations in README.

Provider accounts and a deployed preview remain external dependencies. Permanent user media libraries, accounts, panel segmentation, stitching, and a separate prompt-enhancement LLM are outside this release. Keep this file current when implementation decisions change.

## Current implementation checkpoint

Phase 1 scaffold exists. Local Git is initialized, .env is ignored, and the disposable scripts are removed. The frontend package lock was installed successfully from cached packages. FastAPI health passed through its test client, the Next.js routing configuration resolves to the local FastAPI origin, and the frontend type check passed. The production bundle compiled, but the Next.js build and development server were blocked by the environment's child-process spawn EPERM restriction. Complete the full build and a browser-to-API smoke test in an environment that permits the Next.js worker processes. Vercel preview and private remote repository creation are still pending account access. Phase 2 backend endpoints and generation features have yet to be implemented.
