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

**Restart the backend after changing `.env`.** `Settings` loads the owner hash at process startup; an already-running server keeps the old hash until restarted.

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

### Render Backend (`backend/render.yaml`) — default onrender.com URL

- **Root directory:** `backend`
- **Build command:** `pip install -r requirements.txt`
- **Start command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- **Health check path:** `/health`
- **No custom domain required.** Render supplies a URL such as
  `https://relay-api.onrender.com` (the actual URL shown by Render).
- **Required production env vars:**
  - `ENVIRONMENT=production`
  - `COOKIE_SECURE=true`
  - `COOKIE_SAMESITE=none` (Vercel and Render are different sites)
  - `CORS_ORIGINS=https://<your-vercel-project>.vercel.app`
  - `FRONTEND_BASE_URL=https://<your-vercel-project>.vercel.app`
  - `SESSION_SECRET` (32+ random chars)
  - `CSRF_SECRET` (32+ random chars)
  - `OWNER_EMAIL`, `OWNER_DISPLAY_NAME`, `OWNER_USERNAME`
  - `OWNER_PASSWORD_HASH` (Argon2id hash)
  - `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`
  - `GROQ_API_KEY`, optional `GROQ_MODEL`, `GROQ_BASE_URL`
  - `RESEND_API_KEY`; `RESEND_FROM_EMAIL` and `RESEND_WEBHOOK_SECRET` only after a domain is verified
  - `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `TELEGRAM_ALLOWED_USER_IDS`
  - `TOTP_ENABLED=false` initially; set `true` and add `OWNER_TOTP_SECRET` + `OWNER_RECOVERY_CODE_HASHES` after generating them
- **Supabase:** run migrations `001`, `002`, and `003` in the same project whose URL is configured above.
- **Telegram webhook:** register `https://<render-host>/api/v1/telegram/webhook` with `secret_token=<TELEGRAM_WEBHOOK_SECRET>`.

### Vercel Frontend (`frontend/vercel.json`) — default vercel.app URL

- **Root directory:** `frontend`
- **Build command:** `npm run build`
- **Output directory:** `dist`
- **Environment variable:** `VITE_API_BASE_URL=https://<render-host>` only (no secrets).
- **No custom domain required.** Vercel supplies a URL such as
  `https://relay-frontend.vercel.app`.

### Resend without a custom domain

- Resend requires a verified sending domain for prospect email. Without one, leave `RESEND_FROM_EMAIL` and `RESEND_WEBHOOK_SECRET` unset.
- Relay will honestly return `503` for sends until the domain is verified; inbound reply tracking also remains inactive.
- Do not use a fabricated or unverified sender address.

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
- **Groq API (Groq):** Paid API billing/credits separate from consumer Groq offerings (`https://console.groq.com/docs/`).
- **Resend:** Free tier daily/monthly email caps, domain verification, and inbound email availability (`https://resend.com/docs`).
- **Telegram Bot API:** Free webhook/polling limits (`https://core.telegram.org/bots/api`).

## 5. Phase 3–7 Configuration

### Supabase (durable source of truth)

1. Create a Supabase project.
2. Open the SQL editor and run, in order:
   - `database/migrations/001_initial_schema.sql`
   - `database/migrations/002_used_recovery_codes.sql`
   - `database/migrations/003_service_role_grants.sql`
3. Set backend variables:
   - `SUPABASE_URL`
   - `SUPABASE_SERVICE_ROLE_KEY` (backend only, never `VITE_*`)
4. Restart the backend. `/api/v1/system/readiness` should report `storage_backend: supabase`.
5. Verify RLS remains default-deny for anon/authenticated browser keys and that only the service role reaches the tables.

### Groq research and drafting

- Set `GROQ_API_KEY`, `GROQ_MODEL` (default `llama-3.3-70b-versatile`), and optionally `GROQ_BASE_URL`.
- Without the key, research and generation return an honest `503`; no fake result is saved.
- Confirm current Groq API pricing and usage limits before enabling it.

### Resend approved email

- Verify a sending domain in Resend (SPF, DKIM, DMARC).
- Set `RESEND_API_KEY` and `RESEND_FROM_EMAIL` on the backend.
- Without these, the send endpoint returns `503`; no message is marked sent.
- For inbound replies, configure Resend’s supported inbound/forwarding route and set `RESEND_WEBHOOK_SECRET` to the Svix signing secret.
- Register the webhook URL:

```text
https://<backend-host>/api/v1/webhooks/resend
```

- Relay verifies `svix-id`, `svix-timestamp` and `svix-signature`, stores events idempotently, matches the sender to a lead, classifies intent, suppresses opt-outs/declines/bounces, and cancels pending follow-ups.
- Follow-ups remain disabled until a real inbound reply and bounce are verified end to end.

### Discovery (OpenStreetMap / Overpass)

- No API key is required.
- Default: `OVERPASS_API_URL=https://overpass-api.de/api/interpreter`.
- Public Overpass capacity can return `502`; Relay reports that honestly and creates no leads. Retry later or configure another permitted instance.
- Discovery is bounded to one Nigerian city and one category per request.

### Telegram

- Implemented: webhook secret verification, numeric allowlist, inline approve/reject, replay/expiry protection, approval notifications, approve-and-send, the morning digest, and commands (`/start`, `/help`, `/pending`, `/digest`, `/leads`, `/status`, `/stats`, `/agents`, `/pause`, `/resume`).
- Approving an inline card approves that exact snapshot and immediately attempts delivery through the normal approval-gated Resend path. If sending is blocked (paused, cap, no verified domain), Telegram reports that honestly and the approval stays visible in the dashboard.
- Create a bot with `@BotFather`, then set:
  - `TELEGRAM_BOT_TOKEN`
  - `TELEGRAM_WEBHOOK_SECRET`
  - `TELEGRAM_ALLOWED_USER_IDS` (comma-separated numeric IDs)
  - `TELEGRAM_DIGEST_TOKEN` (random scheduler token for the morning digest)
  - `FRONTEND_BASE_URL` (public dashboard URL used in “View lead” links)
- Register the webhook after the backend is publicly reachable:

```powershell
curl "https://api.telegram.org/bot<TELEGRAM_BOT_TOKEN>/setWebhook?url=https://<backend-host>/api/v1/telegram/webhook&secret_token=<TELEGRAM_WEBHOOK_SECRET>"
```

- **Morning digest.** `POST /api/v1/telegram/digest/scheduled` with header `X-Digest-Token: <TELEGRAM_DIGEST_TOKEN>` sends one summary and an APPROVE/REJECT card per pending approval to every allowlisted chat. The owner can also press **Send Telegram digest** on the Approvals page, which calls the session-authenticated `POST /api/v1/telegram/digest`.
- Schedule it from GitHub Actions (`.github/workflows/telegram-digest.yml`, 06:00 UTC = 07:00 Lagos) with repository secrets `RELAY_API_BASE_URL` and `TELEGRAM_DIGEST_TOKEN`, or from Render Cron with the same URL and header.
- **Local polling.** Without a public webhook, run the long-poll worker so the bot receives `/digest` and approval taps on your machine:

```powershell
cd C:\Users\USER\OneDrive\Desktop\relay\backend
.\.venv\Scripts\python.exe -m app.workers.telegram_poll
```

If a webhook is still registered, `getUpdates` returns 409; review it, then rerun with `--takeover` to delete it and poll locally. Set the webhook again before deploying.
- Inline editing is not implemented in Telegram; the EDIT button redirects to the dashboard.

### Local run commands

```powershell
# Backend
cd C:\Users\USER\OneDrive\Desktop\relay\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Frontend
cd C:\Users\USER\OneDrive\Desktop\relay\frontend
npm run dev    # http://localhost:5174
```

## 6. Pilot Gate

Check the current configuration (prints only missing variable names, never values):

```powershell
cd C:\Users\USER\OneDrive\Desktop\relay\backend
.\.venv\Scripts\python.exe -m app.security.cli check-config
```

Before a live pilot, complete every item in `docs/SECURITY_AUDIT.md`:

- Provision Supabase, apply the migration, and verify default-deny RLS.
- Configure Groq, a verified Resend domain, the Resend inbound webhook, and the Telegram bot/webhook.
- Enable TOTP and verify recovery-code behavior. Consumed recovery-code hashes are persisted in `used_recovery_codes`, so single use survives restarts after migration 002 is applied.
- Send one real approved email; verify one reply, decline, opt-out and bounce each stop follow-ups and suppress correctly.
- Run `pip-audit` and `npm audit`, and complete a Supabase backup/restore drill.
- Keep the pilot tightly capped and review every lead and message manually.
