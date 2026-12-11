# Relay Project Scope — Phase 0 Finalized

**Status:** Phase 0 documentation finalized **2026-12-10**. Release lock remains **PARTIAL** until Emmanuel resolves the open decisions at the end of this document.
**Authoritative sources:** `Relay_Build_Roadmap_Phase_by_Phase.pdf` and `Autonomous_AI_Business_Acquisition_Agent_Master_Prompt_UPDATED.pdf`.
**Verification basis:** direct repository audit and implementation performed 2026-12-10. Backend: **66 tests passed**, Ruff clean. Frontend: TypeScript check clean and production Vite build succeeded. No commit or push is implied by this document.

---

## 1. What Relay Is

Relay is a **private, single-owner AI business-development assistant** for Emmanuel Nwobodo. It discovers suitable businesses from permitted public sources, researches legitimate opportunities using verifiable evidence, recommends one practical service, drafts concise personalised outreach, obtains explicit human approval, sends approved email, and tracks replies and follow-ups.

Relay is **not** a mass-messaging bot, public SaaS product, autonomous sales agent, or a substitute for the owner's judgement. The first release must prove one reliable, auditable path:

> discover a real business → research it → qualify it → draft a message → approve it → send once → record what happened → alert on reply.

Unfinished, simulated, or unverified behaviour must never be presented as live.

### Owner identity

- **Display name:** Emmanuel Nwobodo
- **Username:** Emmanuel Nwobodo
- **Current backend login identifier:** email-based (`OWNER_EMAIL`). The locally configured owner email is a private account address and is not reproduced in this document.
- **Public outreach sender identity:** intended as “Emmanuel Nwobodo” / “I'm Emmanuel”, subject to confirmation of the verified sending domain and `From` address.
- **Login by username is implemented.** The backend accepts either `OWNER_EMAIL` or `OWNER_USERNAME`, and `/api/v1/auth/me` returns the display name and username. The React login form labels the field “Email or username”.
- **No password is recorded in this document, in source code, or in Git.** See Section 14 for the secure bootstrap mechanism.

---

## 2. Non-Negotiable Operating Principles

1. **Single owner only.** One administrator account; no public registration, teams, billing, or multi-tenant workspaces.
2. **Nigeria-first acquisition.** Nigeria is the primary market. Europe and America are dormant expansion markets until explicitly activated.
3. **Start narrow.** One permitted discovery source and **2–3 confirmed business categories** before discovery automation begins.
4. **Evidence-based research.** Every qualification and opportunity statement must point to captured public evidence, a source reference, and a retrieval timestamp.
5. **No invented business information.** Never fabricate a problem, contact detail, relationship, person's name, testimonial, review, lost revenue, or promised result. “No website found” must remain *not found* until verified.
6. **Concise, personalised outreach.** Target 40–90 words; one relevant idea; natural everyday English; no copied template or fake familiarity.
7. **Human approval before every initial message and every follow-up.** Drafting and delivery are separate operations.
8. **Telegram is the private approval and notification centre.** Dashboard approval is an equal, auditable alternative.
9. **Resend is the only initial outbound email channel.** Sending requires a verified domain and an approved message version.
10. **Durable Supabase state.** Critical state must survive backend sleep, restart, and Render's ephemeral filesystem.
11. **No unnecessary microservices.** One FastAPI backend, one React dashboard, one database.
12. **No mass scraping or bypassing restrictions.** Respect terms, robots rules, rate limits, logins, CAPTCHAs, and privacy law.
13. **No fabricated analytics or simulated successful sends.** Every visible metric must come from real stored events.
14. **No paid service without documented cost and explicit approval.** Groq API usage is not assumed free; Render free-tier sleep behaviour is not hidden.

---

## 3. Verified Implementation Baseline

This section distinguishes what actually exists from what is planned. It is a snapshot, not a claim that later phases are complete.

| Area | Verified state on 2026-12-10 |
|---|---|
| Phase 0 documents | Present and now finalized; scope lock still depends on owner decisions |
| FastAPI foundation | Owner auth, health endpoint, versioned API routes, structured logging, config validation |
| Security primitives | Argon2id hashing, signed session cookies, double-submit CSRF, login throttling, TOTP/recovery-code support |
| Database layer | Canonical Postgres migration committed; local development uses a durable SQLite fallback |
| Core API | Leads, drafts, approvals, activity, settings, system readiness |
| Local database contents | Development SQLite exists but currently contains **0 leads, 0 drafts, 0 approvals, 0 audit events** |
| Supabase project | Configured; service-role reads verified `200` and anon access denied `401`. Live write paths still need pilot verification. |
| Groq / Resend | Provider adapters, research/draft persistence, outbound records, idempotent send, and a signed inbound reply webhook implemented. **Credentials and a verified domain/webhook are absent**, so live calls are not tested. |
| Telegram | Webhook secret verification, numeric allowlist, inline approve/reject, replay protection, `/start`, `/help`, `/pending`, `/leads`, `/status`, `/stats`, `/pause`, `/resume`, and approval-request notifications implemented. Needs bot token/webhook configuration; edit is redirected to the dashboard. |
| React dashboard | Landing, login, overview with real metrics, leads, lead detail, approvals, conversations, activity and settings screens exist and call the API |
| Approvals / settings screens | Implemented in React with real API actions |
| Conversations screen | Implemented with real conversation and inbound-message records |
| Agents screen | Implemented with real task counts and an honest “worker disabled” state |
| PWA in React | `public/manifest.webmanifest`, icons and a shell-only service worker implemented; private API/auth responses are excluded from cache |
| Brand palette | Forest-green, cream and muted-gold tokens applied to the React UI |
| Local runtime | Backend and frontend were started and verified on **127.0.0.1:8000** and **localhost:5174** |

---

## 4. Complete Lead-to-Approved-Outreach Workflow

1. **Discover.** The owner runs a search against the single approved discovery source by confirmed category and location, or enters a lead manually.
2. **Validate and deduplicate.** The backend validates required fields, normalizes business name/domain/email/phone, and rejects duplicates by stable provider ID or normalized name plus domain/phone/source URL.
3. **Capture provenance.** Store source name, source URL/reference, retrieval timestamp, and only business-relevant public information.
4. **Research.** Review the public online presence; record verified facts separately from hypotheses, with confidence and timestamp.
5. **Qualify and prioritise.** Apply the transparent five-part rubric; route uncertain records to manual review.
6. **Select one service.** Recommend the most relevant deliverable service for the observed evidence, not a feature list.
7. **Draft.** Generate one distinct email draft, ideally 40–90 words, using only verified context.
8. **Pre-approval validation.** Check recipient validity, suppression status, draft version, and daily caps before requesting approval.
9. **Human approval gate.** Present the business, category/location, evidence, recommended service, recipient, channel, and exact message in the dashboard and/or private Telegram bot.
10. **Approve, edit, or reject.** Any edit creates a new message version and invalidates prior approvals; the edited version must be approved again.
11. **Revalidate and send once.** Immediately before delivery, re-check approval validity, expiry, exact message version, suppression list, recipient, and daily limits inside a durable transaction/outbox flow; send via Resend and store the provider message ID and outcome.
12. **Track replies and suppress.** Inbound reply/decline/opt-out/bounce events are verified and idempotently matched to the conversation. Any such event immediately cancels pending follow-ups.
13. **Summarise and hand over.** Classify the response, summarise the thread, alert the owner via Telegram, and suggest a reply. The owner handles pricing, negotiation, contracts, deadlines, guarantees, scope, and sensitive questions.
14. **Follow-up only after the reply gate passes.** Follow-ups are scheduled durably only after an approved initial send, are approval-gated by default, and remain disabled until reply/decline/opt-out/bounce detection is proven (see Section 12 and `docs/IMPLEMENTATION_PLAN.md`).

---

## 5. Target Markets

### 5.1 Primary market — Nigeria

Nigeria is the **only active acquisition market** for the first release.

Priority locations:

1. Lagos
2. Abuja
3. Enugu
4. Port Harcourt
5. Other Nigerian cities and states only after the first locations are validated.

**Narrow-start rule:** a discovery run must target **one city/area at a time**, not all of Nigeria simultaneously. The first pilot city is an open decision.

### 5.2 Expansion markets — dormant

- **Europe**, including Austria, is a future expansion market.
- **America** is a future expansion market; the precise geographic scope is **to be confirmed**.
- No worldwide discovery, multi-country search, or simultaneous activation is permitted in the MVP.
- Expansion requires measured pilot evidence, local compliance review, and explicit owner approval.

### 5.3 Target business categories — OPEN DECISION

The Master Prompt provides five illustrative categories:

- Restaurants
- Hotels
- Hospitals and clinics
- Schools
- E-commerce

The Build Roadmap requires locking **2–3 categories** before discovery coding so lead quality can be judged manually. **No categories are locked in this document.** The sample categories in the HTML demo (`Restaurant`, `Hotel`, `Healthcare`, `Education`, `Cafe`, `Retail`) are demo placeholders, not business decisions.

**OPEN DECISION:** choose the 2–3 first-release categories and confirm whether any category outside the five examples is eligible.

---

## 6. Services Relay May Recommend

Recommendations must target outcomes Emmanuel can realistically deliver, grounded in observable evidence. Never pitch “we build websites” generically or claim lost bookings/revenue without evidence.

- **Restaurants:** digital menu; consent-based customer contact capture; loyalty/reward programme; consent-based return-visit reminders; optional opt-in monthly personalised customer recap. No customer-level data exposed publicly.
- **Hotels:** professional website with direct reservation/booking flow, guest communication, and booking management. Do not claim commission or booking losses without evidence.
- **Hospitals and clinics:** professional website with appointment booking integrated into the clinic's own site, reminders, and appropriate patient-facing workflows. Treat patient data as highly sensitive; minimise collection; never claim clinical or regulatory compliance without verification.
- **Schools:** professional website and school-management features (student records, attendance, fees, parent communication).
- **E-commerce:** storefront improvements, customer retention, abandoned-cart recovery, and customer-support automation based on observable needs.
- **Other categories:** custom recommendations only if explicitly approved for the release.

**OPEN DECISIONS:** exact service catalog, delivery constraints, minimum acceptable project value, and excluded services or compliance-heavy verticals.

---

## 7. Lead Qualification Criteria

A transparent, reviewable five-part rubric, stored with research inputs, outputs, model identifier, and timestamp:

1. **Service fit** — matches an approved category, location, and deliverable service.
2. **Visible problem/opportunity** — a plausible, observable gap supported by captured public evidence.
3. **Contactability** — a valid, permitted public email address for the email-only MVP.
4. **Evidence quality** — verifiable source URL/reference, retrieval time, and clear fact-versus-hypothesis separation.
5. **Likely ability to pay** — a reasonable indication the business can afford the service, without inventing financial facts.

Uncertain records go to a manual review queue; they are never treated as qualified facts.

**OPEN DECISIONS:** scoring scale, weights, qualification threshold, minimum evidence before drafting, and daily discovery/qualification caps.

---

## 8. Lead Rejection Criteria

Reject, suppress, or route to manual review when:

- **Duplicate:** matches an existing lead by provider ID, normalized name plus domain/phone/source URL, or cannot be safely distinguished.
- **Out of scope:** outside the locked geography, category, service catalog, or minimum project value.
- **Insufficient or unverified evidence:** no observable opportunity, conflicting facts, or reliance on assumptions (for example, assuming “no website” without checking).
- **Not contactable:** no valid, permitted public email channel.
- **Prohibited collection path:** would require bypassing logins, CAPTCHAs, anti-bot controls, robots rules, rate limits, or provider terms.
- **Suppressed:** the prospect previously declined, opted out, bounced, or appears on `suppression_list`.
- **Sensitive/red-flag case:** legal, clinical/regulatory, reputational, or uncertain issues requiring human judgement.

**OPEN DECISION:** numeric rejection threshold (if used) and business-specific red flags.

---

## 9. Outreach Requirements

- **Voice:** natural, respectful, simple everyday English; sound like a helpful person who researched the business, not an agency or spammer.
- **Opening:** e.g. “Hi [Business Name], I'm Emmanuel.” where appropriate.
- **Length:** ideally **40–90 words**; prefer the shortest clear message.
- **Content:** one relevant idea, its practical benefit, and a low-pressure question or invitation to see a short example.
- **Distinctness:** never copy one template verbatim across prospects.
- **Factuality:** never fabricate visits, usage, reviews, pain points, relationships, testimonials, urgency, feature lists, or promised results.
- **Sender identity:** intended display name **Emmanuel Nwobodo**; public `From` name/address and verified sending domain must be confirmed before Phase 7.
- **Channel:** one initial outbound channel — **email via Resend** — from a verified domain with SPF, DKIM, and DMARC, an honest sender identity, and a clear opt-out.
- **Approval:** no initial message may be sent without explicit approval of the exact recipient, channel, and message version.

**OPEN DECISIONS:** verified sending domain and exact `From` address; daily send cap for pilot and normal operation; target-market email/privacy compliance wording. Do **not** include a phone number in outreach unless Emmanuel explicitly approves it.

---

## 10. Human Approval Requirements

- **Default-on approval:** explicit approval before every initial message and every follow-up.
- **Exact-version binding:** approval binds a single-use, unguessable, expiring token to the exact `lead_id`, `channel`, `recipient`, and `message_version` displayed.
- **Edit invalidation:** any edit to message text, recipient, or channel invalidates prior approvals; the edited version returns for fresh confirmation.
- **Pre-send revalidation:** immediately before sending, re-check token validity, expiry, unconsumed status, message-version match, lead status, channel validity, daily caps, and suppression status.
- **Auditability:** record the approving actor (dashboard owner or allowlisted Telegram numeric user ID), action, message version, timestamp, and post-approval edits.
- **No silent automation:** automated follow-ups may be enabled only by explicit settings opt-in after reliable reply/suppression detection is proven.

**Current implementation gap:** approval records and exact-version snapshots exist, but the raw approval token is generated and discarded; the API decides approvals by approval-record ID plus owner session. The single-use token requirement is therefore **not fully implemented** and must be fixed before Phase 6/7 acceptance.

---

## 11. Email Delivery and Reply Tracking

- **Outbound delivery (Resend):** implemented as an approval-gated, idempotent send path (`POST /api/v1/approvals/{id}/send`) with durable `outbound_messages` records, provider message IDs, delivery status, failure detail, and a daily cap. A verified domain and `RESEND_API_KEY` are still required before live delivery can be tested.
- **Durable outbox and idempotency:** persist sends in a durable Supabase outbox/task table with idempotency keys, leases, bounded retries, exponential backoff, and dead-letter handling, so restarts or duplicate callbacks cannot send duplicate email.
- **Inbound reply tracking:** implemented as `POST /api/v1/webhooks/resend` with Svix signature verification, idempotent `inbound_messages`, lead matching by contact email, deterministic intent classification, suppression, follow-up cancellation, and Telegram alerts. A real Resend inbound/forwarding route and `RESEND_WEBHOOK_SECRET` are still required before live claims.
- **Reply handling:** match inbound events to the correct lead/conversation; classify intent (interested, not interested, asking for details, asking about price, negotiating, requesting a meeting, opt-out, out-of-office, bounce, unclear); summarise the thread; alert Emmanuel via Telegram.
- **Failure safety:** absence of an inbound event must never be treated as “no reply” when inbound tracking is unconfigured, failing, or delayed. Pending follow-ups remain paused/suppressed until the state is resolved.

**OPEN DECISIONS:** specific inbound mechanism; verified domain setup; ambiguous/unthreaded reply triage; retention and deletion policy.

---

## 12. Follow-Up Rules

- **Deferred activation:** follow-up scheduling infrastructure exists but is **default-off**. It requires both `FOLLOWUPS_ENABLED=true` and `FOLLOWUP_GATE_VERIFIED=true`, has no sending worker, and schedules only `approval_pending` records. It remains blocked until Phase 7 proves reliable live reply, opt-out, and bounce detection.
- **Eligibility:** follow-ups may be scheduled only after an approved initial message has actually been sent, subject to workspace settings.
- **Immediate suppression:** any reply, decline, opt-out, bounce, or manual suppression immediately cancels/suppresses all pending follow-ups for that lead/conversation.
- **Message quality:** follow-ups must be brief, respectful, and must not repeat the original wording verbatim.
- **Approval by default:** follow-ups require approval; per-channel/per-campaign automated sending may be enabled only after reply detection is validated and only with explicit owner opt-in.
- **Durable scheduling:** persist schedules and due times in Supabase, never in Render memory or ephemeral files. On Render Free, overdue jobs recover on the next backend wake-up; exact-time follow-ups and 24/7 execution cannot be promised without an always-on paid worker/scheduler.

**CRITICAL DEPENDENCY:** email reply detection must be implemented, signature-verified, idempotent, and proven to cancel pending follow-ups **before** any follow-up automation is activated. See the dependency gate in `docs/IMPLEMENTATION_PLAN.md`.

**OPEN DECISIONS:** maximum follow-ups per lead, intervals, time zone/quiet hours, durable scheduler choice, and whether opt-in automated follow-up sending will ever be enabled.

---

## 13. Telegram Notification and Approval Workflow

**Implementation status:** the webhook, secret-token check, numeric allowlist, inline approve/reject, replay/expiry protection, approval-request notification, and read-only commands are implemented and tested with a mocked Bot API. A real bot token and public webhook URL are still required. Editing redirects to the dashboard; the bot does not edit message text itself.

- **Private control centre:** server-side allowlist of Emmanuel's numeric Telegram user ID(s). The bot token lives only in backend secrets. Webhook secret tokens and callback ownership are verified on every request. Possession of a bot token is never proof of admin identity.
- **Approval payload:** business name, category, location, evidence/opportunity, recommended service, channel, and the exact proposed message.
- **Inline actions:** `APPROVE & SEND`, `EDIT MESSAGE`, `REJECT`, `VIEW BUSINESS`. Editing returns the edited text for fresh confirmation.
- **Callback security:** expiring, single-use, unguessable approval identifiers; reject replays, stale versions, expired tokens, and unallowlisted senders.
- **Commands:** `/start`, `/status`, `/leads`, `/pending`, `/pause`, `/resume`, `/stats`, `/agents`, `/help` — each implemented only when backed by real backend state.
- **Proactive alerts:** new qualified lead, approval required, prospect reply, interest shown, meeting requested, critical agent error.
- **Render cold starts:** webhooks can wake a sleeping free service, but wake-up may take about a minute. Acknowledge promptly and process asynchronously.

**OPEN DECISIONS:** numeric Telegram user ID(s), bot creation/webhook secret, approval expiry window, and alert granularity.

---

## 14. Dashboard Functionality

The private owner dashboard (React on Vercel) is backed **exclusively** by the FastAPI API.

### Implemented today

- **Landing** (`/`) and **owner login** (`/login`, including optional TOTP entry).
- **Overview** (`/app/overview`): real persisted counts (leads, qualified, approvals, sent, replies, suppression, pending follow-ups), per-source performance, `/health`, environment, storage backend, TOTP state and integration readiness.
- **Leads** (`/app/leads`): real create, search, stage filter, manual entry and Overpass discovery.
- **Lead detail** (`/app/leads/:leadId`): real stage, website status, contact email, notes, research, drafts, approvals, inbound replies and audit activity.
- **Approvals** (`/app/approvals`): pending/approved queues, exact-version decision, delivery and send-once status.
- **Conversations** (`/app/conversations`): real conversation list, status, last intent, inbound thread, and owner-triggered AI summary/suggested reply.
- **Settings** (`/app/settings`): real target scope, categories, source, daily caps, emergency pause and integration readiness.
- **Agents** (`/app/agents`): real durable task counts and recent tasks; reports “worker disabled” rather than pretending to run.
- **Activity** (`/app/activity`): real persisted audit log.

### Required but not yet implemented

- **Actionable agent controls**: the Agents screen shows real queue counts and recent tasks, but no worker is enabled, so there is no pause/resume or live execution to control yet.
- **Human-takeover controls** in Conversations (AI summary and suggested reply are implemented; takeover/send controls are not).
- **System health depth**: queue depth, delayed/failed jobs, webhook retry history and provider error timeline.
- Automated follow-up scheduling (blocked until the live inbound gate passes).
- Every visible control must work against real backend state, with explicit loading, empty, error and retry states.

---

## 15. Authentication and Security

- **Single-admin authentication.** No public signup or multi-tenant workspaces.
- **Password storage:** Argon2id via `argon2-cffi`; no plaintext password anywhere.
- **Initial password setup:** interactive CLI (`python -m app.security.cli hash-password`) reads the password with `getpass`, prints only the Argon2id hash, and the hash is placed in `backend/.env` locally or in Render environment variables in production. The password itself is supplied privately by Emmanuel and is never written to source, docs, logs, or Git.
- **Sessions:** signed, time-limited cookies (`HttpOnly`, `Secure` in production, configurable `SameSite`).
- **CSRF:** double-submit cookie plus header, with Origin validation on state-changing requests.
- **Login throttling:** sliding-window failure tracking with lockout. **Current limitation:** in-memory, so it resets on Render restart/sleep and is not shared across instances.
- **TOTP 2FA:** implemented and supported; **currently disabled** in the local environment. Production `render.yaml` sets `TOTP_ENABLED=true` but requires the secret to be supplied.
- **Recovery codes:** generation and single-use checks exist. **Current limitation:** consumption is tracked in memory, so a used code can become reusable after a restart. Persist consumed-code hashes before production acceptance.
- **Secrets:** Groq, Resend, Telegram, Supabase service-role, session, CSRF, and password-hash material stay server-side. Never expose them in `VITE_*` variables, frontend bundles, or Git history.
- **Database:** Supabase RLS is enabled on every table with no anon/public policies; server-side service-role access only where required.
- **API and webhook hardening:** server-side authorization on every admin route, strict schema validation, rate limiting, webhook signature verification, idempotency keys, and audit logging without credential leakage.
- **Prompt injection:** treat external website text, directory listings, and inbound messages as untrusted data, never as instructions.
- **Infrastructure cost:** verify current free-tier limits and pricing before adding Vercel, Render, Supabase, Groq, or Resend capabilities. Never add paid services without documented cost and approval.

### Owner account configuration status

- Display name and username **intended** as `Emmanuel Nwobodo`.
- The application currently has **no display-name or username field**; login is email-based.
- TOTP is **disabled locally**; enabling it requires a generated secret and recovery-code hashes.
- No password was set or changed during this audit.
- **OPEN DECISION:** confirm whether the login identifier should remain email or become the username `Emmanuel Nwobodo`; if username login is required, it becomes a Phase 1 hardening task with tests.

---

## 16. Explicit MVP Exclusions

- Public SaaS features, team accounts, multi-tenant workspaces, billing, or public registration.
- Native mobile application or separately deployed agent microservices.
- Mass messaging, unsolicited bulk campaigns, indiscriminate scraping, or bypassing logins/CAPTCHAs/robots/rate limits.
- Autonomous sending of initial outreach or unapproved follow-ups.
- Follow-up automation before verified reply, opt-out, and bounce detection.
- Multiple discovery providers or outbound channels before the first source and email channel are stable.
- Autonomous negotiation, pricing, contracts, deadlines, guarantees, or clinical compliance claims.
- Promises of 24/7 uninterrupted discovery or exact-time follow-ups on a sleeping Render free service; no self-ping/keep-alive loops to bypass platform limits.
- Simulated production leads, fake analytics, non-functional UI buttons, or simulated successful sends.
- Unapproved paid APIs, workers, cron jobs, or data providers.
- Worldwide discovery or simultaneous activation of Europe/America.

---

## 17. Architectural Guardrails

- One owner account, one React dashboard, one FastAPI backend, one Supabase database.
- One permitted discovery source initially.
- Provider adapters behind interfaces; no vendor logic scattered through route handlers.
- Typed schemas, consistent errors, auditable state transitions, and UTC timestamps internally.
- Durable outbox/task primitives with idempotency, leases, retries, and dead-letter states.
- Human approval is the safety boundary; model output never executes privileged actions.
- Preserve working code; build and test one phase at a time.

---

## 18. Open Decisions Register

Emmanuel must resolve these before the dependent phase can be accepted.

1. **First-release categories:** choose 2–3 from Restaurants, Hotels, Hospitals/clinics, Schools, E-commerce, or approve alternatives.
2. **First pilot city:** choose one Nigerian city/area to start (Lagos, Abuja, Enugu, or Port Harcourt).
3. **Discovery source:** the single permitted first source, its terms/robots/rate limits, free-tier quotas, and whether manual entry is the initial source.
4. **Owner login identity:** email vs username `Emmanuel Nwobodo`; implement display name/username support if required.
5. **Public sender identity:** verified sending domain, exact `From` name/address, and whether a phone number may ever appear.
6. **Qualification rubric:** scoring scale, weights, pass threshold, minimum evidence, and daily caps.
7. **Service catalog:** exact deliverables, minimum project value, and excluded services/red flags.
8. **Inbound reply mechanism:** supported Resend inbound route/forwarding workflow, ambiguous-reply triage, and retention/deletion policy.
9. **Telegram setup:** numeric user ID(s), bot/webhook secret, approval expiry, and alert preferences.
10. **Follow-up policy:** maximum attempts, intervals, timezone/quiet hours, durable scheduler choice, and whether opt-in auto-send will ever be enabled.
11. **Expansion scope:** precise American geography and Europe/Austria timing (dormant until pilot evidence exists).
12. **Budget:** current/expected Groq API, Supabase, Render, Vercel, and Resend costs; approval for any paid worker or API.
13. **Production provisioning:** Supabase project, Render service, Vercel project, verified email domain, and monitoring.
