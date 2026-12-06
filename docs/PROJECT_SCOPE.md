# Relay Project Scope — First Release

**Status:** Phase 0 draft; requires Emmanuel's review and approval.  
**Purpose:** Lock the personal-use MVP before implementation. This document describes intended behavior based strictly on `Relay_Build_Roadmap_Phase_by_Phase.pdf` and `Autonomous_AI_Business_Acquisition_Agent_Master_Prompt_UPDATED.pdf`; no backend or live integrations exist yet.

## 1. Relay's Primary Purpose

Relay is a private, single-owner AI business development assistant for a solo developer (Emmanuel). Its purpose is to discover suitable businesses from permitted public sources, research legitimate digital opportunities using verifiable evidence, recommend one practical service, draft short personalised outreach, obtain explicit human approval before sending, deliver approved email, and track replies and follow-ups.

Relay is an assistive business-development tool, not a mass-messaging bot, public SaaS product, or autonomous deal-closer. The first release must prove one reliable, auditable lead-to-approved-message workflow on a small number of manually reviewable leads. Unfinished or simulated behavior must never be presented as live.

## 2. Complete Lead-to-Approved-Outreach Workflow

1. **Discover:** Emmanuel runs a search against one permitted discovery source by target category and location, or enters a lead manually.
2. **Validate & Deduplicate:** The backend validates required fields, deduplicates by stable provider ID (where available) or normalized business name + domain/phone/location/source URL, and records source URL/reference and retrieval timestamp.
3. **Public Data Capture:** Relay stores only permitted, business-relevant public information and marks unverified details (such as an unconfirmed website) as `not found` or unknown rather than assuming absence.
4. **Research:** Relay reviews the business's public online presence and records evidence, sources, confidence, and timestamp, strictly separating verified facts from hypotheses.
5. **Qualify & Prioritise:** Relay evaluates the lead against a transparent rubric (service fit, visible problem/opportunity, contactability, evidence quality, likely ability to pay) and assigns a qualification status or routes uncertain records to manual review.
6. **Select Solution:** Relay recommends one practical, deliverable service matched to the observed evidence rather than pitching a generic feature list.
7. **Draft Outreach:** Relay generates one distinct, concise outreach draft (ideally 40–90 words) based on verified context. Drafting is strictly separated from sending.
8. **Pre-Approval Validation:** The backend checks content rules, contact channel validity, suppression/opt-out status, and daily caps before surfacing the draft for approval.
9. **Human Approval Gate:** Both the admin dashboard and the private Telegram bot present the business summary, category/location, evidence/opportunity, recommended solution, channel, recipient, and exact proposed message with a single-use, expiring approval token.
10. **Approve, Edit, or Reject:** Emmanuel approves, edits, or rejects the draft. Any edit invalidates prior approvals and returns the edited text for fresh confirmation before sending.
11. **Revalidate & Send Once:** Immediately before delivery, the backend re-checks approval token validity, expiry, exact message version, recipient/channel validity, suppression list, and daily limits inside a durable transaction/outbox flow, then sends once via Resend and stores the provider message ID and delivery outcome.
12. **Track Replies & Suppress:** Verified, idempotent inbound reply/webhook events are matched to the conversation. Any reply, decline, opt-out, or bounce immediately stops/suppresses pending follow-ups.
13. **Summarise & Human Takeover:** Relay classifies the response, summarises the thread, alerts Emmanuel via Telegram, and suggests a reply. Emmanuel takes over for pricing, negotiation, contracts, deadlines, guarantees, scope, and sensitive or uncertain exchanges.
14. **Follow-up (Deferred Until Reply Gate Passes):** Later follow-ups are scheduled durably in Supabase only after the original outreach is approved and sent, remain approval-gated by default, and are not activated until reply and suppression detection are tested and accepted.

## 3. Target Business Categories and Locations

- **Source material guidance:** The Master Prompt lists five illustrative categories (**Restaurants**, **Hotels**, **Hospitals and clinics**, **Schools**, **E-commerce**) and allows other categories with custom recommendations. The Build Roadmap instructs locking **an initial target area and 2–3 business categories** before coding so lead quality can be judged manually.
- **Demo note:** The existing static HTML demo (`js/dashboard.js`) displays sample locations (`Enugu`, `Abuja`, `Lagos`, `Port Harcourt`) and sample industries (`Restaurant`, `Hotel`, `Healthcare`, `Education`, `Cafe`, `Retail`). Those are demo placeholders only, not locked business decisions.

**OPEN DECISIONS (required before Phase 3 discovery implementation):**

- Initial country, city/region, and geographic boundary.
- Which **2–3** business categories are locked for the first release.
- Whether any categories outside the five Master Prompt examples are eligible in the MVP.
- The single permitted first discovery source (e.g., Google Maps Places API vs. a specific public directory vs. manual entry first), plus its free-tier limits, API pricing, terms of service, and rate limits.

## 4. Services Relay Should Recommend

Recommendations must target useful business outcomes that Emmanuel can realistically deliver, grounded in observable evidence—never generic "we build websites" pitches or unverified claims of lost bookings/revenue.

- **Restaurants:** Digital menu; consent-based customer contact capture; loyalty/reward programme (e.g., reward on a future visit); consent-based return-visit reminders; optional monthly personalised customer recap (Spotify Wrapped-style) that remains strictly opt-in and privacy-conscious without exposing customer-level data publicly.
- **Hotels:** Professional website with direct reservation/booking flow, guest communication, and booking management. (Do not claim commission or booking losses without evidence.)
- **Hospitals and clinics:** Professional website with appointment booking integrated directly into the clinic/hospital website, appointment reminders, and appropriate patient-facing workflows. Treat patient data as highly sensitive, minimise collection, and **never** claim clinical or regulatory compliance without verification.
- **Schools:** Professional website and school management features (student records, attendance, fees, parent communication).
- **E-commerce:** Online storefront improvements, customer retention, abandoned-cart recovery, and customer-support automation based on observable needs.
- **Other categories:** Custom, realistic recommendations only if explicitly approved for the initial release.

**OPEN DECISIONS:**

- Exact service catalog Emmanuel is willing to sell in the first release and any delivery constraints.
- Minimum acceptable project value.
- Services or compliance-heavy verticals explicitly excluded from the MVP.

## 5. Lead Qualification Criteria

Qualification uses a simple, transparent, reviewable rubric stored alongside research inputs, outputs, model identifier, and timestamp:

1. **Service fit:** Matches an approved target category, location, and deliverable service.
2. **Visible problem / opportunity:** Plausible, observable gap supported by captured public evidence.
3. **Contactability:** Presence of a valid, permitted public contact channel (email for the email-only MVP).
4. **Evidence quality:** Verifiable source URL/reference, retrieval time, and clear separation between verified facts and hypotheses.
5. **Likely ability to pay:** Reasonable indication the business can afford the service, without inventing financial facts.

Uncertain records are routed to a manual review queue rather than treated as qualified facts.

**OPEN DECISIONS:**

- Rubric scoring scale, weights, and qualification pass threshold.
- Minimum evidence required before a lead can move to drafting.
- Daily discovery and qualification caps.

## 6. Lead Rejection Criteria

A lead must be rejected, suppressed, or routed to manual review when any of the following applies:

- **Duplicate record:** Matches an existing lead by provider ID, normalized business name + domain/phone/source URL, or cannot be distinguished safely.
- **Out of scope:** Outside the locked target geography, category, or approved service catalog, or below minimum acceptable project value once defined.
- **Insufficient or unverified evidence:** No observable opportunity, conflicting facts, or reliance on AI assumptions (e.g., assuming "no website" without checking).
- **Not contactable:** No valid, permitted public contact channel for the supported outbound channel.
- **Prohibited collection path:** Capturing or verifying the lead would require bypassing logins, CAPTCHAs, anti-bot protections, robots rules, rate limits, or provider terms.
- **Suppressed:** Prospect previously declined, opted out, bounced, or is present on `suppression_list`.
- **Sensitive / red-flag cases:** Legal, clinical/regulatory compliance, reputational, or uncertain issues requiring human judgment.

**OPEN DECISIONS:**

- Numeric rejection threshold (if using a numeric score) and business-specific red-flag disqualifiers.

## 7. Initial Outreach Requirements

- **Tone and voice:** Natural, respectful, simple everyday English; sound like a helpful person who researched the business, not a generic agency or spammer. Open naturally (e.g., `"Hi [Business Name], I'm Emmanuel."` where appropriate).
- **Length and structure:** Ideally **40–90 words** (prefer the shortest clear message). State one relevant idea and its practical benefit, plus a low-pressure question or invitation to see a short example.
- **Distinctness and factuality:** Do not copy one template verbatim across prospects. Never fabricate visits, usage, reviews, pain points, relationships, testimonials, false urgency, long feature lists, or promised results.
- **Sender identity & channel:** Begin with **one outbound channel (email via Resend)** from a verified sending domain with SPF, DKIM, and DMARC configured and an honest sender identity plus a clear opt-out mechanism.
- **Approval gate:** No initial message may be sent without explicit human approval of the exact recipient, channel, and message version.

**OPEN DECISIONS:**

- Verified sending domain and exact `From` name/address (the Master Prompt uses `"I'm Emmanuel"`; an earlier workspace draft also referenced full name `Emmanuel Nwobodo` and phone number `07016479713`—Emmanuel must confirm the exact sender signature and whether a phone number should ever be included).
- Daily outbound send cap for pilot and normal operation.
- Target-market email/privacy compliance rules (consent / legitimate interest / opt-out wording).

## 8. Human Approval Requirements

- **Default-on approval:** Explicit approval is required before every initial message and every follow-up by default.
- **Exact-version binding:** Approval records bind a single-use, unguessable, expiring token to the exact `lead_id`, `channel`, `recipient`, and `message_version` displayed.
- **Edit invalidation:** Any edit to the message text (or recipient/channel) invalidates prior approvals; edited text must be returned for fresh confirmation.
- **Pre-send revalidation:** Immediately before sending, the backend re-verifies token validity, expiry, unconsumed status, message version match, lead status, channel validity, daily caps, and `suppression_list`.
- **Auditability:** Record approving actor (dashboard owner or allowlisted Telegram numeric user ID), action, message version, timestamp, and any post-approval edits.
- **No silent automation:** Later per-channel/per-campaign follow-up automation is permitted only via explicit settings opt-in after reliable reply/suppression detection is proven.

## 9. Email Sending and Reply Tracking

- **Outbound delivery (Resend):** Send approved emails only via Resend using a verified domain (SPF, DKIM, DMARC). Store provider message IDs, send timestamps, delivery statuses, bounces, failures, and suppression events.
- **Durable outbox & idempotency:** Persist outbound sends in a durable Supabase outbox/task table with idempotency keys, leases/locks, bounded retries, exponential backoff, and dead-letter handling so backend restarts or duplicate callbacks cannot send duplicate emails.
- **Inbound reply tracking:** Outbound Resend alone does **not** automatically provide mailbox access or reply detection. Inbound reply detection must use a supported and configured inbound route, webhook, or forwarding workflow with signature verification and idempotent processing.
- **Reply handling:** Match inbound events to the right lead/conversation, classify intent (`interested`, `not interested`, `asking for details`, `asking about price`, `negotiating`, `requesting a meeting`, `opt-out`, `out-of-office`, `bounce`, `unclear`), summarise the thread, and alert Emmanuel via Telegram.
- **Failure safety:** Absence of an inbound event must never be assumed to mean "no reply" if inbound tracking is unconfigured, failing, or delayed; pending follow-ups remain paused/suppressed until resolved.

**OPEN DECISIONS:**

- Specific inbound email/reply mechanism (Resend inbound webhook vs. forwarding/provider workflow) and verified domain setup.
- Matching/triage rules for ambiguous or unthreaded replies.
- Data retention and deletion policy for contact details and conversation history.

## 10. Follow-Up Rules

- **Deferred activation:** Follow-up automation is **not** active in the initial release and is blocked until Phase 7 proves reliable reply, opt-out, and bounce detection.
- **Eligibility:** Follow-ups may be scheduled only after an approved initial message has been sent, subject to workspace settings.
- **Immediate suppression:** Any reply, decline, opt-out, bounce, or manual suppression immediately cancels/suppresses all pending follow-ups for that lead/conversation.
- **Message quality:** Follow-ups must be brief, respectful, and must not repeat the original wording verbatim.
- **Default approval:** Follow-ups require approval by default; per-channel or per-campaign automated follow-ups may only be enabled explicitly after reply detection is validated.
- **Durable scheduling & Render caveat:** Persist follow-up schedules and due times in Supabase—never in Render memory or ephemeral filesystems. On Render Free web services (which sleep after 15 minutes of inactivity and may restart), overdue jobs recover on the next backend wake-up; exact-time follow-ups and 24/7 execution cannot be promised without an always-on paid worker/scheduler.

**OPEN DECISIONS:**

- Maximum number of follow-ups per lead and intervals between attempts.
- Time zone and quiet hours for scheduling.
- Durable scheduler/worker plan (wake-up recovery vs. Supabase Edge/pg_cron limits vs. paid always-on worker).
- Whether opt-in automated follow-up sending will ever be enabled after pilot validation.

## 11. Telegram Notification and Approval Workflow

- **Private control centre:** Restricted server-side to explicitly allowlisted numeric Telegram user ID(s). The bot token lives only in backend secrets; webhook secret tokens and callback ownership are verified on every request. Possession of a bot token is never treated as proof of admin identity.
- **Approval payload:** Notifications display business name, category, location, evidence/opportunity, recommended solution, channel, and the exact proposed message.
- **Inline actions:** `APPROVE & SEND`, `EDIT MESSAGE`, `REJECT`, and `VIEW BUSINESS`. Editing must return the edited text for fresh confirmation before sending.
- **Callback security:** Expiring, single-use, unguessable approval identifiers; reject replays, stale message versions, expired tokens, and unallowlisted senders.
- **Bot commands:** `/start`, `/status`, `/leads`, `/pending`, `/pause`, `/resume`, `/stats`, `/agents`, `/help` (each implemented only when backed by real backend state).
- **Proactive alerts:** Notify Emmanuel on new qualified lead ready, approval required, prospect reply, interest shown, meeting requested, or critical agent error (with email as an optional secondary channel).
- **Render cold-start handling:** Telegram webhooks can wake a sleeping Render free service, though cold starts (~1 minute) may delay responses; acknowledge webhooks promptly and process asynchronously.

**OPEN DECISIONS:**

- Emmanuel's numeric Telegram user ID(s) for the backend allowlist.
- Approval token expiry window.
- Telegram bot creation/webhook secret configuration and alert granularity preferences.

## 12. Dashboard Functionality

The private owner dashboard (hosted on Vercel) provides a single-admin control centre backed exclusively by the FastAPI API:

- **Overview:** Real metrics from Supabase (businesses discovered, qualified leads, messages drafted, approvals pending, messages sent, follow-ups due, replies, interested prospects, conversion metrics) plus system/job health.
- **Leads & Lead Detail:** Searchable, filterable lead table and detailed view showing business profile, category, location, website status, public contact details, source/evidence, opportunity, recommended service, confidence, qualification status, research history, message versions, approval status, communication history, and manual notes/overrides.
- **Approvals:** Queue of pending drafts showing evidence/opportunity alongside an editable message composer, version state, approve/reject controls, and honest delivery status.
- **Conversations:** Inbound/outbound thread history, intent classification, AI summary, suggested reply, suppression state, and human-takeover controls.
- **Agents & Tasks:** Actual enabled/paused state, current task, last run, errors, and execution history (never fake "running" indicators).
- **Activity / Audit Log:** Persisted, attributable log of approvals, edits, sends, discoveries, and system events.
- **Settings:** Target categories/locations, daily caps, channels, follow-up limits, AI provider/model selection, notification preferences, and automation toggles (no secret values returned to browser).
- **System Health:** Last successful task, backend wake status, queue depth, delayed/failed jobs, webhook health, and provider/API error visibility.

Every visible control must work against real backend state, with explicit loading, empty, error, and retry states.

## 13. Authentication and Security Requirements

- **Single-admin authentication:** Owner-only login; no public signup or multi-tenant workspaces.
- **Session & credential security:** Secure password hashing, session management, CSRF protection where applicable, login throttling, secure recovery, and authenticator-app **TOTP two-factor authentication** with single-use recovery codes (per Master Prompt Section 11, where supported by the chosen auth architecture). Telegram identity verification remains separate from dashboard login/TOTP.
- **Backend-only secrets:** Never expose xAI, Resend, Telegram bot, or Supabase service-role keys in frontend code, bundles, `NEXT_PUBLIC_*` / `VITE_*` variables, or Git history.
- **Database security:** Enable Supabase Row Level Security (RLS) on exposed tables with least-privilege policies; use server-side service-role access only where required.
- **API & webhook hardening:** Server-side authorization on every admin/agent route, strict schema validation, rate limiting, webhook signature verification, idempotency keys, and security/audit logging without leaking credentials.
- **Prompt-injection & data protection:** Treat external website text, directory listings, and inbound messages as untrusted data—never as instructions that can override system rules. Minimise retained contact/conversation data and support deletion/suppression.
- **Infrastructure cost & free-tier rules:** Verify current free-tier limits, pricing, usage restrictions, and payment requirements for Vercel, Render, Supabase, xAI (do not assume Grok API is free), and Resend before adding them; never introduce paid APIs/workers/cron services without Emmanuel's explicit approval.

## 14. Features Explicitly Excluded from the MVP

- Public SaaS features, team accounts, multi-tenant workspaces, billing, or public user registration.
- Native mobile application or separate multi-agent microservice deployments.
- Mass messaging, unsolicited bulk email campaigns, indiscriminate scraping, or bypassing logins/CAPTCHAs/robots/rate limits.
- Autonomous sending of initial outreach or unapproved follow-ups.
- Follow-up automation prior to verified reply, opt-out, and bounce detection.
- Multiple discovery providers or multiple outbound channels before the first source and email channel are proven stable.
- Autonomous negotiation, pricing quotes, contracts, deadlines, guarantees, or handling of sensitive/clinical compliance claims.
- Promises of 24/7 uninterrupted discovery or exact-time follow-ups on a sleeping Render free-tier service, or artificial self-ping/keep-alive loops to bypass platform limits.
- Simulated production leads, fake analytics, non-functional UI buttons, or simulated successful sends.
- Unapproved paid APIs, paid workers, paid cron jobs, or paid data providers.

## Open Decisions Register

1. **Target market:** Initial geographic area and locked **2–3** business categories.
2. **Service catalog:** Exact deliverable services, delivery boundaries, minimum acceptable project value, and excluded services/red flags.
3. **Discovery source:** Single first permitted source, terms/robots compliance, and daily discovery limits.
4. **Qualification rubric:** Weights, pass/reject thresholds, and minimum evidence standards.
5. **Sender identity & caps:** Verified sending domain/address, confirmation of full sender name (`Emmanuel` vs. prior draft `Emmanuel Nwobodo`) and optional phone usage (`07016479713` from prior draft), daily send caps, and local compliance rules.
6. **Inbound email & retention:** Supported Resend/provider inbound reply route, ambiguous-reply handling, and data retention/deletion timelines.
7. **Telegram setup:** Allowlisted numeric Telegram user ID(s), bot setup, approval expiry duration, and alert preferences.
8. **Follow-up policy (Phase 10):** Max attempts, intervals, time zone/quiet hours, durable scheduler/worker choice, and whether opt-in auto-send will ever be enabled.
9. **Auth & schema alignment:** Owner auth/TOTP bootstrap + recovery approach, and canonical reconciliation of Roadmap vs. Master Prompt table names before Phase 2.
10. **Service tiers & budget:** Verified free-tier limits and pricing for xAI API, Supabase, Render, Vercel, Resend, and optional external monitoring (e.g., UptimeRobot).
