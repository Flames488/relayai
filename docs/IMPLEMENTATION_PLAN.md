# Relay Implementation Plan — Verified Status

**Snapshot:** 2026-12-10
**Authoritative sources:** `Relay_Build_Roadmap_Phase_by_Phase.pdf` and `Autonomous_AI_Business_Acquisition_Agent_Master_Prompt_UPDATED.pdf`.
**Verification:** 66 backend tests pass, Ruff clean, TypeScript clean, production Vite build passes. Servers started and verified locally.

This document tracks what is actually implemented. It does not claim an integration works until it has been exercised. No commit or push was performed.

---

## Status Summary

| Phase | Name | Status | Evidence / gap |
|---|---|---|---|
| 0 | Lock the first release | **PARTIAL** | Scope, migration and implementation docs exist; 2–3 categories, first city and discovery-source approval remain open |
| 1 | Project foundation | **PARTIAL** | FastAPI, config, logging, `/health`, versioned API, owner auth, CSRF, throttling, TOTP support, React shell. No production deployment or monitoring yet. TOTP disabled locally. |
| 2 | Database & core API | **PARTIAL** | Canonical Postgres migrations + SQLite dev repository; lead/draft/approval/activity/settings APIs; deduplication; audit logs; research/outbound tables. Supabase configured; service-role reads and anon denial verified. Live write paths still need pilot verification. |
| 3 | Lead discovery | **PARTIAL** | OpenStreetMap/Overpass adapter, bounded four-city search, evidence/provenance, dedup, React discovery form, mocked API tests. Live Overpass call not yet exercised against the public endpoint. |
| 4 | Research & qualification | **PARTIAL** | Groq adapter, strict JSON schema, evidence-only prompt, fabricated-source stripping, persisted research runs, score/stage update, React research panel. Requires `GROQ_API_KEY`; no live call tested. |
| 5 | Outreach drafts | **PARTIAL** | AI draft generator with word/placeholder guards, versioned drafts, editing UI. Requires research + verified contact email. Manual drafts also supported. |
| 6 | Human approval & Telegram | **PARTIAL** | Durable approvals, exact snapshots, expiry, version invalidation, dashboard approve/reject, single-use consumption. Telegram webhook, allowlist, inline approve/reject, replay protection and commands implemented; live bot configuration not yet tested. |
| 7 | Email sending & replies | **PARTIAL** | Resend send, idempotency, daily cap, outbound records and delivery UI. Inbound webhook (Svix), idempotent ingestion, lead matching, intent classification, suppression and follow-up cancellation implemented with tests. Live Resend domain/webhook configuration still required. |
| 8 | Dashboard & PWA | **PARTIAL** | Overview with real metrics, leads, detail, approvals, conversations with AI analysis, agents/tasks queue status, activity, settings; brand palette; manifest/icons/shell-only SW. Remaining: mobile/accessibility audit and live provider testing. |
| 9 | Test, secure, launch pilot | **PARTIAL** | Security headers, API throttling, full mocked E2E workflow, and `docs/SECURITY_AUDIT.md` complete. Live pilot blocked on Supabase/RLS, provider credentials, TOTP and real reply/bounce verification. |
| 10 | Improve from measured results | **PARTIAL** | Real per-source reporting and approval-pending follow-up scheduling infrastructure implemented. Scheduling is default-off behind two safety flags; no worker sends follow-ups. Blocked until live reply/opt-out/bounce verification; no pilot data yet. |

---

## Critical Dependency Gate: Reply Detection → Follow-Ups

Follow-up automation must remain **disabled** until all of the following are true:

1. A supported inbound reply route is configured and signature-verified.
2. Inbound events are processed idempotently and matched to the correct conversation.
3. A reply, decline, opt-out, bounce, or manual suppression **immediately cancels** all pending follow-ups.
4. Ambiguous/unmatched events route to human review.
5. Missing or failing inbound tracking pauses follow-ups instead of assuming “no reply.”
6. After the gate passes, follow-ups remain approval-gated by default and stored in durable Supabase schedules — never Render memory.

The inbound half of Phase 7 is **not implemented**, so Phase 10 follow-up automation is **BLOCKED**.

---

## What Is Implemented

### Backend
- `GET /health` — lightweight liveness, no DB or secrets.
- Owner auth: Argon2id, signed sessions, CSRF double-submit, login throttling, optional TOTP/recovery codes; email or username login.
- Leads CRUD/search, deduplication by provider ID or normalized name + domain/phone/source URL.
- Drafts with version increments; edits invalidate pending/approved approvals.
- Approvals with exact subject/body snapshots, expiry, version binding, dashboard decisions.
- Activity/audit log for lead, draft, research and email state changes.
- Settings: target scope, categories, first source, daily caps, approval rules.
- Discovery: Overpass/OpenStreetMap adapter, four bounded Nigerian cities, four categories, source URL/retrieved timestamp, honest `unknown` website status, dedup.
- Research: Groq JSON adapter, strict schema, untrusted-evidence isolation, fabricated source URLs stripped, research runs persisted, score/stage update.
- Draft generation: requires persisted research and a verified contact email; 20–120-word guard; placeholder rejection; evidence summary stored.
- Email: approval-gated Resend send, idempotency key, daily cap, outbound record, provider ID, failure record, approval consumed, draft marked sent, lead marked contacted.
- Durable outbox/task primitives for future workers.

### Frontend
- `/`, `/login` (email or username + TOTP).
- `/app/overview`, `/app/leads`, `/app/leads/:leadId`, `/app/approvals`, `/app/activity`, `/app/settings`.
- Real loading, empty, error and retry states.
- Real discovery, research, draft generation, edit, approval, rejection and send actions.
- PWA manifest, icons, and a service worker that caches only the shell/static build assets.
- Forest-green/cream/muted-gold theme.

### Tests
- `backend/tests/test_auth.py` — CSRF, protected routes, throttling, TOTP, recovery codes, username login.
- `test_leads_and_core_api.py` — CRUD, dedup, restart persistence, approval invalidation.
- `test_supabase_and_outbox.py` — Supabase REST contract (mocked), outbox leases/retries.
- `test_discovery.py` — bounded query, real lead creation, dedup, auth, honest source errors.
- `test_research.py` — persistence, fabricated-source stripping, schema rejection, 503 unconfigured.
- `test_outreach.py` — research/contact prerequisites, version-1 draft, word/placeholder guards.
- `test_email_delivery.py` — approved-only send, idempotency, daily cap, failure record, single consumption.
- `test_telegram.py` — webhook secret, allowlist, inline approve/reject, replay protection, commands, notification dispatch.
- `test_inbound_replies.py` — Svix signatures, intent classification, idempotency, suppression, follow-up cancellation, webhook flow.
- `test_conversation_intelligence.py` — analysis persistence/schema rejection, 503 unconfigured, real agent-task queue status.
- `test_security_hardening.py` — security headers, request limiter, 429 behavior and health exemption.
- `test_e2e_workflow.py` — lead → research → draft → approval → send-once → signed inbound opt-out → suppression/metrics.
- `test_followups.py` — default-off gate, sent-email prerequisite, reply/suppression blocks, step limit and cancellation.
- `test_system_pause.py` — persisted pause state, send blocking, Telegram `/pause`/`/resume`, Settings API.

**No real Supabase, Groq, Resend, Telegram, or live Overpass call has been verified yet.**

---

## Remaining Work by Phase

### Immediate next task — Phase 2 closeout
1. Create the Supabase project and run `database/migrations/001_initial_schema.sql`.
2. Set `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` on the backend.
3. Verify the Supabase REST paths, RLS default-deny behavior, dedup constraints, research/outbound tables, and restart persistence against the real project.
4. Add any missing SQL columns discovered during that verification.

### Phase 3 closeout
- Run one live Overpass query for a confirmed city/category and review result quality.
- Confirm the first city and 2–3 categories with Emmanuel before scaling.
- Add manual-review queue UI if live data shows ambiguous records.

### Phase 4–5
- Configure `GROQ_API_KEY`; run one research and one draft generation against a real lead.
- Validate prompt-injection behavior with hostile webpage text fixtures.
- Add a website-content fetcher with robots.txt and SSRF protections only if evidence quality requires it.

### Phase 6 — Telegram
- Implemented: webhook secret verification, numeric allowlist, inline approve/reject, callback expiry/replay protection, approval-request notification, audit actor `telegram`, and `/start`, `/help`, `/pending`, `/leads`, `/status`, `/stats`.
- Remaining: configure a real bot token, webhook secret, numeric user ID and public webhook URL; test against Telegram; add inline editing if required.

### Phase 7 — Inbound replies
- Implemented: `POST /api/v1/webhooks/resend`, Svix signature verification, idempotent `inbound_messages`, lead matching by contact email, deterministic intent classification, conversation creation, suppression for opt-out/decline/bounce, follow-up cancellation, and Telegram reply alerts.
- Remaining: configure Resend inbound/forwarding and `RESEND_WEBHOOK_SECRET`, register the public webhook, and verify a real reply and bounce end to end.
- Follow-ups remain blocked until the live gate is proven; the code path is ready and tested with signed fixtures.

### Phase 8 — Remaining dashboard
- Agents/tasks screen is implemented with real queue counts; it honestly reports that no worker is enabled.
- Remaining: mobile/accessibility pass, service-worker cache inspection in DevTools, and live provider tests.
- Remove the remaining “phase” wording in `system.py` readiness if desired.

### Phase 9–10
- Phase 9 code hardening and the mocked end-to-end workflow are implemented; see `docs/SECURITY_AUDIT.md` for the pilot gate.
- Phase 10 source-quality reporting is implemented: `GET /api/v1/system/source-performance` and an Overview table show real leads, qualified, sent, replies and suppression by source.
- Remaining: provision Supabase and verify RLS, configure live providers, enable TOTP, run a real approved send/reply/bounce, run dependency audits and a backup/restore drill, then launch a strictly capped pilot.
- Emergency pause is implemented in Settings and Telegram; it blocks discovery, research, drafting, sending and follow-up scheduling while keeping reads/login available.
- Phase 10 follow-up scheduling endpoints and UI exist but are **default-off** behind `FOLLOWUPS_ENABLED` and `FOLLOWUP_GATE_VERIFIED`; there is no sending worker. Follow-up automation remains blocked until the live reply/opt-out/bounce gate passes; no per-source improvement decisions should be made without pilot data.

---

## Required Environment Variables

| Variable | Purpose | Status |
|---|---|---|
| `SESSION_SECRET`, `CSRF_SECRET` | Signed sessions / CSRF | Present locally |
| `OWNER_EMAIL`, `OWNER_DISPLAY_NAME`, `OWNER_USERNAME`, `OWNER_PASSWORD_HASH` | Owner identity/auth | Identity configured; password hash already present locally |
| `TOTP_ENABLED`, `OWNER_TOTP_SECRET`, `OWNER_RECOVERY_CODE_HASHES` | 2FA | TOTP disabled locally |
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` | Durable storage | **Missing** |
| `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_BASE_URL` | Research/drafting | **Missing** |
| `RESEND_API_KEY`, `RESEND_FROM_EMAIL` | Approved email | **Missing** |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `TELEGRAM_ALLOWED_USER_IDS` | Telegram (not implemented) | **Missing** |
| `OVERPASS_API_URL`, `OVERPASS_USER_AGENT` | Discovery | Defaults work; no key |

---

## Commands

```powershell
# Backend
cd C:\Users\USER\OneDrive\Desktop\relay\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check app tests

# Frontend
cd C:\Users\USER\OneDrive\Desktop\relay\frontend
npm run dev        # http://localhost:5174
npm run build
```

---

## Commit Milestones (not executed)

- `feat: add permitted discovery, research, drafting and approval-gated delivery`
- `docs: record verified implementation status`
- Commit and push only with Emmanuel's explicit approval.
