# Relay Deployment, Environment & Operations Runbook

**Status:** Phase 1 foundation runbook (dev + production setup).  
**Important:** Do not commit `.env` files or secrets to Git. Store all backend secrets in Render environment variables and only `VITE_API_BASE_URL` in Vercel.

## 1. Local Development Setup

### Backend (FastAPI)

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
Copy-Item .env.example .env
```

Generate owner credentials and secrets (copy outputs into `backend/.env`):

```powershell
cd backend
.venv\Scripts\python.exe -m app.security.cli generate-secrets
.venv\Scripts\python.exe -m app.security.cli hash-password
# Optional in dev, recommended in production:
.venv\Scripts\python.exe -m app.security.cli generate-totp --email you@example.com
.venv\Scripts\python.exe -m app.security.cli generate-recovery-codes
```

Run the backend and tests:

```powershell
cd backend
.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
.venv\Scripts\pytest.exe -v
```

### Frontend (React + Vite + TypeScript)

```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```

Visit `http://localhost:5173`. Vite proxies `/api/*` and `/health` to `http://127.0.0.1:8000`.

## 2. Production Environments (Vercel + Render + Supabase)

### Separate Development and Production Environments

- Maintain distinct Supabase projects (or distinct databases/keys), Render services, Vercel preview/production environments, and Telegram bots/secrets for development vs. production.
- Never reuse production secrets in local `.env` files.

### Render Backend (`backend/render.yaml`)

- **Root directory:** `backend`
- **Build command:** `pip install -r requirements.txt`
- **Start command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- **Health check path:** `/health`
- **Required production env vars:**
  - `ENVIRONMENT=production`
  - `COOKIE_SECURE=true`
  - `COOKIE_SAMESITE=none` (if Vercel frontend and Render backend are on different origins; use `lax` if routed under a custom same-site domain)
  - `CORS_ORIGINS=https://<your-vercel-domain>`
  - `SESSION_SECRET` (32+ random chars)
  - `CSRF_SECRET` (32+ random chars)
  - `OWNER_EMAIL`
  - `OWNER_PASSWORD_HASH` (Argon2id hash)
  - `TOTP_ENABLED=true` (recommended)
  - `OWNER_TOTP_SECRET`
  - `OWNER_RECOVERY_CODE_HASHES` (comma-separated SHA-256 hashes)

### Vercel Frontend (`frontend/vercel.json`)

- **Root directory:** `frontend`
- **Build command:** `npm run build`
- **Output directory:** `dist`
- **Environment variables:** Only `VITE_API_BASE_URL=https://<your-render-service>.onrender.com` (no secret keys).

## 3. Render Free-Tier Availability & Monitoring

- Render Free web services spin down after 15 minutes without inbound HTTP/WebSocket traffic, take up to ~1 minute to wake on the next request, can restart at any time, and have **ephemeral filesystems**.
- **Do not** build artificial self-ping loops or promise 24/7 execution on a free instance.
- **Health endpoint (`GET /health`):** Lightweight liveness check returning `status` and UTC `timestamp` only—no DB queries, secrets, or internal diagnostics.
- **Optional external monitoring (UptimeRobot):** You may configure UptimeRobot to monitor `GET https://<render-host>/health` for downtime alerts. While monitor requests can incidentally reduce idle spin-down, that is not a Render guarantee and must not be relied on for critical scheduled jobs.
- **Upgrade path:** When reliable 24/7 execution or exact-time follow-ups become necessary, switch the Render service plan in `render.yaml` (or Render dashboard) from `free` to a paid always-on plan—no application redesign required.

## 4. Free-Tier & Provider Limits Checklist (Verify Before Wiring Phases 2–7)

Verify current official pricing, quotas, usage restrictions, and payment-method requirements before enabling each provider in later phases:

- **Vercel:** Hobby/free tier limits for commercial vs. personal use (`https://vercel.com/pricing`).
- **Render:** Free web service sleep behavior and outbound bandwidth/minute limits (`https://render.com/docs/free`, `https://render.com/docs/faq`, `https://render.com/docs/cronjobs`).
- **Supabase:** Free tier database size, inactivity pause rules, and Edge Function/scheduling limits (`https://supabase.com/docs`).
- **xAI API (Grok):** Paid API billing/credits separate from consumer Grok offerings (`https://docs.x.ai/`).
- **Resend:** Free tier daily/monthly email caps, domain verification, and inbound email availability (`https://resend.com/docs`).
- **Telegram Bot API:** Free webhook/polling limits (`https://core.telegram.org/bots/api`).
