# Relay Implementation Plan

**Status:** Phase 0 planning artifact; no application code, dependencies, or Git commits have been executed.  
**Authoritative sources:** `Relay_Build_Roadmap_Phase_by_Phase.pdf` (Phases 0–10, Milestones A–G) and `Autonomous_AI_Business_Acquisition_Agent_Master_Prompt_UPDATED.pdf` (Sections 1–17 & Render Health Addendum).  
**Commit policy:** Implement one phase at a time, verify all required tests and acceptance criteria, summarize results for Emmanuel, and wait for explicit approval before committing/pushing that milestone.

---

## Roadmap vs. Master Prompt Phase Mapping

| Roadmap Phase | Master Prompt Equivalent | Build Milestone |
|---|---|---|
| Phase 0 — Lock the first release | Pre-Phase 1 planning & scope lock | Scope & plans locked |
| Phase 1 — Project foundation | Phase 1 — Foundation (env, auth, health) | Milestone A: Secure foundation |
| Phase 2 — Database & core API | Phase 1 — Foundation (Supabase schema, RLS, CRUD, outbox) | Milestone B: Lead workspace |
| Phase 3 — Lead discovery | Phase 2 — Discovery | Milestone C (part 1) |
| Phase 4 — Research, qualify & prioritise | Phase 3 — AI Intelligence (Grok + research/solution) | Milestone C: Useful intelligence |
| Phase 5 — Generate outreach drafts | Phase 3 — AI Intelligence (message generation) | Milestone D (part 1) |
| Phase 6 — Human approval & Telegram | Phase 4 — Telegram and Email (Telegram gate) | Milestone D: Approval workflow |
| Phase 7 — Email sending & reply tracking | Phase 4 — Telegram and Email (Resend) + Phase 5 (reply parsing) | Milestone E: Safe email delivery |
| Phase 8 — Complete dashboard & PWA | Phase 1/6 — Dashboard & frontend integration | Milestone F: Production dashboard |
| Phase 9 — Test, secure & launch pilot | Phase 6 — Deployment and Hardening | Milestone G: Pilot and iterate |
| Phase 10 — Improve from measured results | Phase 5 — Follow-ups + post-pilot iteration | Milestone G+ |

---

## Phase 0 — Lock the First Release

- **Objectives:** Define the single primary lead-to-approved-outreach workflow, initial target geography and 2–3 business categories, deliverable services, qualification/rejection criteria, MVP exclusions, frontend migration approach, and phase dependencies while keeping the existing demo as UI reference.
- **Dependencies:** Inspection of `Relay-Website-Demo-Enhanced/`, `relay_logo.jpeg`, and both authoritative PDFs; Git repository initialization/remote setup (currently missing in workspace) and Emmanuel's review of the Open Decisions Register in `docs/PROJECT_SCOPE.md`.
- **Files / modules affected:** `docs/PROJECT_SCOPE.md`, `docs/FRONTEND_MIGRATION_PLAN.md`, `docs/IMPLEMENTATION_PLAN.md`. No application code or dependency changes.
- **Acceptance criteria:** Scope document, frontend migration plan, and phase implementation plan are complete, consistent with both PDFs, and explicitly surface unresolved business decisions as `OPEN DECISIONS` without inventing answers.
- **Required tests:** Documentation cross-check against both PDFs and existing demo files; verify no application code, packages, or runtime files were modified.
- **Git commit milestone:** Proposed `docs: lock phase 0 release scope and plans` (only after workspace Git setup and Emmanuel's approval).

---

## Phase 1 — Set Up the Project Foundation (Milestone A)

- **Objectives:** Separate dev and prod environments across Vercel, Render, and Supabase; initialize the FastAPI backend with config management, structured logging (no secret leakage), lightweight `GET /health` endpoint (separate from deeper readiness checks), and versioned API routes (`/api/v1`); implement owner-only authentication (plus TOTP 2FA + single-use recovery codes where supported by chosen auth architecture); establish repository layout, dependency pinning/lockfiles, and basic error monitoring (optionally UptimeRobot external `/health` monitoring, without self-ping loops).
- **Dependencies:** Phase 0 approved; Git repo initialized and linked to `https://github.com/Flames488/relayai`; frontend framework choice (Vite/React vs. Next.js), auth/TOTP mechanism, and verified free-tier limits for Vercel, Render, Supabase, xAI, and Resend confirmed.
- **Files / modules affected:**
  - `frontend/` (initial React shell, `/login` entry point)
  - `backend/app/core/` (settings/env validation, structured logging)
  - `backend/app/api/v1/health.py`, `backend/app/api/v1/auth.py`
  - `backend/app/security/` (password hashing, session/CSRF, login throttling, TOTP/recovery codes, route guards)
  - `backend/tests/`, `.env.example`, pinned requirements/lockfiles, deployment docs (`docs/runbook.md`).
- **Acceptance criteria:** Owner can authenticate (and complete 2FA if enabled); every protected backend route rejects unauthenticated requests; `GET /health` returns status + UTC timestamp quickly without exposing secrets or DB contents; zero secret keys exist in frontend bundles or Git history; Render free-tier sleep/restart constraints are documented and not bypassed.
- **Required tests:** Auth/session/CSRF and login-throttling tests; unauthorized-access rejection tests on protected routes; `/health` contract and secret-leakage test; config validation tests; frontend production bundle secret scan.
- **Git commit milestone:** Proposed `feat: establish secure foundation, auth, and health endpoint`.

---

## Phase 2 — Design the Database and Core API (Milestone B)

- **Objectives:** Create the durable Supabase Postgres schema with timestamps, unique constraints, indexes, and Row Level Security (RLS); reconcile Roadmap table names (`research_notes`, `outreach_drafts`, `activity_logs`, `app_settings`) with Master Prompt structures (`research_runs`, `opportunities`, `agent_tasks`, `message_drafts`, `outbound_messages`, `inbound_messages`, `follow_up_schedules`, `suppression_list`, `notification_outbox`, `settings`, `audit_logs`); build validated CRUD APIs for leads, drafts, approvals, activity/audit logs, and settings; implement duplicate detection and durable task/outbox primitives (idempotency keys, leases, retries, dead-letter states).
- **Dependencies:** Phase 1 approved; canonical schema vocabulary and data-retention rules confirmed; Supabase project and RLS policy model ready.
- **Files / modules affected:**
  - `database/migrations/` (initial schema, indexes, unique constraints, RLS policies)
  - `backend/app/models/`, `backend/app/schemas/`
  - `backend/app/integrations/supabase.py`
  - `backend/app/services/` (deduplication, audit logging, durable outbox/task queue)
  - `backend/app/api/v1/` (`leads.py`, `drafts.py`, `approvals.py`, `activity.py`, `settings.py`)
  - `backend/tests/` (CRUD, dedup, RLS, outbox persistence tests).
- **Acceptance criteria:** Owner can create, view, update, and search leads via the API/dashboard; duplicates (by provider ID or normalized name + domain/phone/source URL) are flagged/prevented; audit events and outbox state survive Render backend restarts; RLS blocks direct unauthorized browser access.
- **Required tests:** Schema validation & error-response tests; duplicate-detection edge-case tests; Supabase RLS & auth-boundary tests; backend restart persistence test; outbox lease/idempotency unit tests; migration apply/rollback verification.
- **Git commit milestone:** Proposed `feat: add durable Supabase schema, RLS, and core CRUD API`.

---

## Phase 3 — Build Lead Discovery

- **Objectives:** Implement **one** permitted discovery source (e.g., Google Maps Places API or an approved public directory) plus manual lead entry; search by locked target area and 2–3 categories; capture only business-relevant public data with source URL/reference and retrieval timestamp; classify website presence (`has_website`, `outdated_or_weak`, `not_found`—never assuming "no website" without checking); route uncertain records to a manual review queue.
- **Dependencies:** Phases 1–2 approved; Open Decisions #1 (geography + 2–3 categories) and #3 (first discovery source, terms, robots/rate limits, free-tier quotas) resolved.
- **Files / modules affected:**
  - `backend/app/integrations/discovery_<source>.py`
  - `backend/app/services/discovery.py` (orchestrator contract, rate-limit guard, dedup integration, website verification)
  - `backend/app/api/v1/discovery.py`
  - `backend/tests/test_discovery.py`.
- **Acceptance criteria:** A small batch of real, verifiable leads appears in the database/dashboard with source URL, retrieval time, website status, and manual-review flags for uncertain fields; duplicates are handled; no login walls, CAPTCHAs, robots rules, or rate limits are bypassed.
- **Required tests:** Discovery adapter fixture/contract tests; source/timestamp attribution tests; website-check `not_found` vs. confirmed-absent tests; deduplication tests; rate-limit/timeout/error-handling tests; manual-review queue routing tests.
- **Git commit milestone:** Proposed `feat: add single approved lead discovery source and review queue`.

---

## Phase 4 — Research, Qualify, and Prioritise Leads (Milestone C)

- **Objectives:** Build a provider-agnostic AI adapter using Grok via the official xAI API (with server-side credentials, configurable model, timeouts, bounded retries, token caps, caching, and usage logging); implement Business Intelligence / Research and Solution Architect modular agent functions with strict JSON schema validation; separate verified facts from hypotheses; score leads via a transparent 5-part rubric; generate an evidence-backed opportunity statement and single practical service recommendation; provide manual qualify/reject/needs-research overrides.
- **Dependencies:** Phases 1–3 approved; Open Decisions #2 (approved services & disqualifiers), #4 (rubric weights/threshold/minimum evidence), and #10 (xAI API pricing & quota verification) resolved.
- **Files / modules affected:**
  - `backend/app/integrations/xai_client.py` (provider adapter)
  - `backend/app/services/research_agent.py`, `backend/app/services/solution_architect.py`, `backend/app/services/qualification.py`
  - `backend/app/schemas/ai_outputs.py` (strict JSON contracts)
  - `backend/app/api/v1/research.py`
  - `backend/tests/test_ai_research.py`.
- **Acceptance criteria:** Every qualified lead records research inputs, model, timestamp, supporting evidence, fact-vs-hypothesis separation, rubric breakdown, recommended service, and next action; AI never fabricates contact details, lost revenue, or clinical compliance claims; external webpage/directory text is treated as untrusted data (prompt-injection safe); xAI failures fail cleanly without marking research complete.
- **Required tests:** Provider adapter timeout/retry/token-limit/usage-logging tests; strict JSON schema validation tests; prompt-injection isolation tests with untrusted HTML/text fixtures; fact-vs-hypothesis & unsupported-claim rejection tests; manual override persistence tests.
- **Git commit milestone:** Proposed `feat: add xAI research, qualification rubric, and solution selection`.

---

## Phase 5 — Generate Outreach Drafts (Milestone D, Part 1)

- **Objectives:** Implement the Outreach Agent and message templates for email; generate one short, natural, distinct personalised draft per qualified lead (target 40–90 words) using only verified evidence and one recommended service; display supporting personalisation evidence beside the draft; allow owner editing (creating a new `message_version`) with draft statuses (`draft`, `needs_review`, `approved`, `rejected`, `sent`, `failed`). Drafting must remain strictly decoupled from delivery.
- **Dependencies:** Phases 1–4 approved; Open Decision #5 (sender signature confirmation—default `"I'm Emmanuel"` per Master Prompt, with full name/optional phone rules confirmed—and content compliance rules) resolved.
- **Files / modules affected:**
  - `backend/app/services/outreach_agent.py`, `backend/app/services/drafts.py`
  - `backend/app/api/v1/drafts.py`
  - `backend/tests/test_outreach_drafts.py`.
- **Acceptance criteria:** Qualified leads produce editable, non-verbatim, evidence-linked drafts within word/tone constraints; editing creates a new message version; missing/invalid email or suppressed status blocks progression; draft generation never triggers outbound sending.
- **Required tests:** Word-count guidance and non-verbatim distinctness tests; factuality/no-fabricated-visit checks; sender config tests; edit-creates-new-version tests; suppression/missing-contact block tests; assertion that drafting invokes zero delivery adapters.
- **Git commit milestone:** Proposed `feat: add evidence-linked outreach drafting and versioning`.

---

## Phase 6 — Add Human Approval and Telegram (Milestone D)

- **Objectives:** Implement the private Telegram bot control centre and backend approval state machine; bind each approval record to an unguessable, single-use, expiring token, `lead_id`, `channel`, `recipient`, and exact `message_version`; send private Telegram notifications with lead summary, evidence, recommended service, and inline buttons (`APPROVE & SEND`, `EDIT MESSAGE`, `REJECT`, `VIEW BUSINESS`); enforce server-side numeric Telegram user ID allowlist and webhook secret token verification; implement core bot commands (`/start`, `/status`, `/leads`, `/pending`, `/pause`, `/resume`, `/stats`, `/agents`, `/help`); invalidate prior approvals on any edit and enforce reconfirmation.
- **Dependencies:** Phases 1–5 approved; Open Decision #7 (Telegram bot token, webhook secret, Emmanuel's numeric user ID(s), approval expiry window) resolved.
- **Files / modules affected:**
  - `backend/app/integrations/telegram_bot.py`
  - `backend/app/security/telegram_auth.py`, `backend/app/security/approval_gate.py`
  - `backend/app/services/approvals.py`
  - `backend/app/api/v1/telegram_webhook.py`, `backend/app/api/v1/approvals.py`
  - `backend/tests/test_telegram_approvals.py`.
- **Acceptance criteria:** Allowlisted owner can approve, edit-and-reconfirm, or reject drafts from Telegram and the dashboard; non-allowlisted Telegram users, invalid webhook secrets, expired tokens, replayed callbacks, and stale message versions are rejected and audited; edits invalidate prior approvals; audit log records actor, version, action, and timestamp.
- **Required tests:** Telegram numeric allowlist & webhook-secret rejection tests; single-use/replay/expiry callback tests; stale-version & post-approval edit invalidation tests; edit-then-reconfirm flow tests; concurrent double-click approval race tests; audit-log completeness tests.
- **Git commit milestone:** Proposed `feat: add secure Telegram approval gate and command centre`.

---

## Phase 7 — Connect Email Sending and Reply Tracking (Milestone E)

- **Objectives:** Integrate Resend with a verified sending domain (SPF, DKIM, DMARC); execute one-at-a-time approved email sends via a durable Supabase outbox (`queued`, `processing`, `completed`, `retryable_failed`, `permanently_failed`, `cancelled`) with idempotency keys, leases, bounded retries, and strict pre-send revalidation (approval, exact version, recipient, suppression, daily cap); record provider message IDs, delivery status, bounces, and opt-outs; configure and verify a supported inbound reply workflow (webhook/forwarding) with signature verification, idempotent ingestion, conversation matching, basic Conversation Intelligence classification/summary, immediate suppression of pending work on reply/decline/opt-out/bounce, and Telegram reply alerts.
- **Dependencies:** Phases 1–6 approved; Open Decisions #5 (verified sending domain & daily caps) and #6 (supported Resend/provider inbound reply mechanism & ambiguous-reply handling) resolved.
- **Files / modules affected:**
  - `backend/app/integrations/resend_client.py`
  - `backend/app/workers/outbox_worker.py` (with startup/wake-up recovery for Render restarts)
  - `backend/app/services/email_delivery.py`, `backend/app/services/inbound_replies.py`, `backend/app/services/suppression.py`
  - `backend/app/api/v1/webhooks_resend.py`, `backend/app/api/v1/conversations.py`
  - `backend/tests/test_email_and_replies.py`.
- **Acceptance criteria:** Approved email is sent at most once despite retries or Render restarts; unapproved, edited, expired, or suppressed drafts cannot be sent; provider message ID and delivery/bounce statuses persist; verified inbound replies link to the correct conversation, update suppression state, and alert Emmanuel on Telegram; unavailable or failing inbound routes are surfaced honestly.
- **Required tests:** Pre-send approval/suppression/cap gate tests; outbox idempotency & crash/restart retry tests (proving zero duplicate sends); Resend webhook signature verification & duplicate/out-of-order event tests; bounce & opt-out auto-suppression tests; inbound reply matching (including unmatched/ambiguous triage) tests.
- **Git commit milestone:** Proposed `feat: integrate Resend outbox delivery and inbound reply tracking`.

> ### CRITICAL DEPENDENCY GATE: Email Reply Detection -> Follow-Up Automation
>
> **Phase 10 follow-up reminders and any follow-up automation are strictly blocked until Phase 7 passes full automated and end-to-end acceptance for reply, decline, opt-out, and bounce detection.**
>
> Specifically, before any follow-up scheduling or sending may be activated:
> 1. Outbound Resend alone must **not** be treated as sufficient; a supported inbound reply route/webhook must be configured, signature-verified, and idempotently processed.
> 2. Inbound replies, declines, opt-outs, and bounces must reliably match their conversation/lead and **immediately cancel/suppress** all pending follow-ups.
> 3. Ambiguous or unmatched inbound events must route to human review rather than being ignored.
> 4. Missing, delayed, or failing inbound webhooks must pause/suppress pending follow-ups rather than assuming "no reply."
> 5. Even after passing this gate, follow-ups remain **approval-required by default** and backed by durable Supabase schedules (never Render in-memory timers).

---

## Phase 8 — Complete the Dashboard and PWA (Milestone F)

- **Objectives:** Migrate the full HTML/CSS/JS demo (`index.html`, `admin.html`, `css/styles.css`, `js/*`) into React per `docs/FRONTEND_MIGRATION_PLAN.md`; connect all screens (`overview`, `leads`, `leads/:leadId`, `approvals`, `conversations`, `agents`, `activity`, `settings`, plus system health visibility) to the verified FastAPI endpoints; implement explicit loading, empty, error, and cold-start wake-up retry states; gradually align styling with `relay_logo.jpeg` (forest-green, cream, muted-gold); preserve PWA installability while hardening `sw.js` so only static app-shell assets are cached and private API data/tokens are never cached.
- **Dependencies:** Phase 1 auth/layout shell and backend endpoints from Phases 2–7 accepted; logo asset exports and palette tokens reviewed.
- **Files / modules affected:**
  - `frontend/src/api/`, `frontend/src/layouts/`, `frontend/src/components/`, `frontend/src/pages/`, `frontend/src/styles/`
  - `frontend/public/manifest.webmanifest`, `frontend/public/icons/`, `frontend/src/sw.ts` (or `public/sw.js`)
  - `frontend/tests/` (component, route, auth-guard, and SW cache tests).
- **Acceptance criteria:** Desktop and mobile layouts preserve demo usability with zero horizontal overflow; every visible metric and status reflects live Supabase/FastAPI state; no sample data masquerades as live; PWA installs cleanly over HTTPS and reopens the static shell offline without caching `/api/*` responses, lead records, drafts, or auth tokens.
- **Required tests:** Route, deep-link refresh, and auth-redirect tests; UI state tests (loading, empty, backend error/cold-start retry); interactive tests (lead search/filter, draft edit/version warning, approval/reject, pause/resume); mobile viewport & accessibility checks; service-worker cache inspection proving zero private/API data caching.
- **Git commit milestone:** Proposed `feat: complete React dashboard migration and hardened PWA`.

---

## Phase 9 — Test, Secure, and Launch a Small Pilot (Milestone G)

- **Objectives:** Verify the full end-to-end workflow in production-like environments (Vercel + Render + Supabase + xAI + Resend + Telegram) starting with a few manually verified leads before enabling discovery automation; run comprehensive failure-mode, restart/sleep recovery, and security audits (RLS, auth, TOTP, webhooks, rate limits, secret scan, prompt injection); launch a tightly capped pilot with manual review of every lead and message; track real funnel metrics (verified leads, qualified leads, drafts accepted, messages sent, replies, meetings, paid work).
- **Dependencies:** Phases 1–8 accepted; production accounts, verified sending domain, Telegram bot, and backup/recovery runbook complete.
- **Files / modules affected:**
  - `backend/tests/e2e/` and security audit checks
  - `docs/runbook.md` (deployment, backup/restore, incident/emergency pause, Render sleep/wake behavior)
  - Minimal blocker fixes only (no unapproved scope additions).
- **Acceptance criteria:** End-to-end path succeeds with real leads, zero unauthorized sends, and zero duplicate sends; expired/replayed Telegram callbacks, failed sends, bounces, opt-outs, inbound replies, and Render sleep/restarts all recover safely; secret scan and RLS audit pass; pilot metrics are recorded from real database events.
- **Required tests:** Full E2E pilot dry-run; chaos/failure tests (Render restart mid-outbox, xAI timeout, Resend bounce/5xx, duplicate Telegram & Resend webhooks); Supabase RLS penetration check; repository & bundle secret scan; manual review sign-off on pilot messages.
- **Git commit milestone:** Proposed `test: verify security, recovery, and launch controlled pilot`.

---

## Phase 10 — Improve Only from Measured Results

- **Objectives:** Iterate strictly from observed pilot conversion bottlenecks: refine discovery sources and qualification thresholds; activate durable, approval-gated follow-up reminders (only if Phase 7's reply/suppression gate is proven); add simple source-quality performance reporting; evaluate a second discovery source, second outreach channel, or paid always-on worker/scheduler only when justified by measured pilot evidence and explicit cost approval.
- **Dependencies:** Phase 9 pilot completed with real reply/conversion data; **Phase 7 reply/opt-out/bounce detection gate passed**; Open Decisions #8 (follow-up limits, intervals, quiet hours, durable scheduler/worker plan, opt-in policy) and #10 (any paid worker/API budget) resolved by Emmanuel.
- **Files / modules affected:** Targeted updates to `backend/app/services/followups.py`, `backend/app/workers/`, `backend/app/services/qualification.py`, `frontend/src/pages/` (reporting/follow-up settings), `backend/tests/test_followups.py`, and cost/ops documentation.
- **Acceptance criteria:** Every added change addresses a measured pilot bottleneck; follow-up jobs persist durably in Supabase, enforce lease/idempotency/retry/dead-letter rules, cancel immediately on reply/decline/opt-out/bounce (including race conditions), remain approval-gated by default, and honestly report any delay if running on a sleeping Render free instance.
- **Required tests:** Durable follow-up scheduling & overdue wake-up recovery tests; lease/concurrency & idempotency tests; reply-vs-scheduled-send cancellation race tests; opt-out/bounce suppression edge cases; default approval enforcement tests; uncertainty-holds-follow-up tests.
- **Git commit milestone:** Proposed `feat: add measured pilot improvements and durable follow-up reminders`.
