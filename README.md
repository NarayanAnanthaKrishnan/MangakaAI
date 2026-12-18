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
