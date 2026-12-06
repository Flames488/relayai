# Relay Frontend Migration Plan

**Status:** Phase 0 planning only; no React scaffolding or code changes have been performed.  
**Reference artifacts:** `Relay-Website-Demo-Enhanced/business-acquisition-agent-demo/` (`index.html`, `admin.html`, `css/styles.css`, `js/main.js`, `js/dashboard.js`, `js/pwa.js`, `sw.js`, `manifest.webmanifest`, `icons/`, `README.md`) and `relay_logo.jpeg`.

## 1. Goals and Constraints

- **Preserve the existing interface and working interactions:** Migrate the HTML/CSS/JS demo to React without redesigning layout, information hierarchy, spacing, typography (`DM Sans` and `Manrope`), or responsive/mobile refinements (44px nav links, large touch targets, horizontal-scroll approval/conversation strips on mobile, and `prefers-reduced-motion` support).
- **Use `relay_logo.jpeg` as the brand identity reference:** `relay_logo.jpeg` defines a forest-green, warm cream, and muted-gold brand system with four treatments (primary horizontal forest-green + gold lockup on cream, forest-green rounded-square app icon with cream/gold mark, black monochrome lockup, and forest-green rounded-square monochrome cream icon). Confirm which asset exports (SVG/PNG) will replace the current purple lowercase `r.` mark and purple `relay-192.png` / `relay-512.png` icons before modifying assets.
- **Gradual palette alignment:** Currently `css/styles.css` uses dark-navy/violet CSS variables (`--bg: #0b1020`, `--bg2: #10182b`, `--panel: #121c30`, `--panel2: #17233a`, `--purple: #9a83ff`, `--blue: #6ea9ff`, `--green: #59d6a0`, `--orange: #ffb56b`). Centralise these into semantic theme tokens during migration and transition from navy/purple to the forest-green, cream, and muted-gold palette in a reviewed, incremental pass (preserving contrast and legibility across both `marketing-page` and `dashboard-page`).
- **Strict frontend/backend separation:** React calls only the FastAPI backend API. Never embed xAI, Resend, Telegram, or Supabase service-role secrets in frontend code or build-time public env vars.
- **Truthful UI state:** During incremental migration, never present sample/demo records as live production data.

## 2. Routing Structure

Matching the demo `README.md` suggestion (`React Router` with `/` and `/app/*`), replace the static page links (`index.html`, `admin.html`) and hash-based view switching (`#overview`, `#leads`, etc. in `js/dashboard.js`) with client-side routes:

| Route | Screen | Source Reference |
|---|---|---|
| `/` | Public landing page | `index.html` |
| `/login` | Owner-only authentication & TOTP entry (once Phase 1 auth exists) | New (required by Phase 1 & Master Prompt §11) |
| `/app` | Redirect to `/app/overview` | `admin.html` default panel |
| `/app/overview` | Dashboard overview & system health summary | `#view-overview` |
| `/app/leads` | Lead database, search, stage filter, add/discovery triggers | `#view-leads` |
| `/app/leads/:leadId` | Lead detail: research history, evidence, versions, notes | Master Prompt §10 (extends `#view-leads`) |
| `/app/approvals` | Approval queue, evidence panel, editable message composer | `#view-approvals` |
| `/app/conversations` | Inbound/outbound threads, classification, summary, takeover | `#view-conversations` |
| `/app/agents` | Modular agent status, task runs, errors, pause/resume | `#view-agents` |
| `/app/activity` | Persisted audit & activity log | `#view-activity` |
| `/app/settings` | Outreach rules, integration health, hosting notes, caps | `#view-settings` |

- **Legacy hash compatibility:** During transition, support redirecting `/app#leads` (etc.) to `/app/leads` so bookmarked demo hashes do not break.
- **Auth boundary:** Wrap `/app/*` in a client route guard after Phase 1 authentication is built, recognizing that React route guards are UX only—all real authorization happens server-side on FastAPI and Supabase RLS.

**OPEN ARCHITECTURE DECISION:** Confirm React + Vite + React Router (aligned with the demo `README.md` and lightweight SPA deployment on Vercel) vs. Next.js (permitted by Master Prompt §2) before Phase 1 scaffolding.

## 3. Reusable React Components

Extract components cleanly along existing UI boundaries in `index.html`, `admin.html`, and `css/styles.css`:

- **Shared primitives & brand:** `BrandLogo` (replacing `.brand-mark` `r.` with `relay_logo.jpeg`-derived mark), `Button`, `Eyebrow`, `StageBadge`, `StatusPill` (`DEMO MODE` / live environment indicator), `Toast`, `EmptyState`, `LoadingState`, `ErrorRetryState`.
- **Marketing (`/`):** `MarketingLayout`, `SiteNav` (with mobile menu drawer from `js/main.js`), `HeroSection` (orbit visual + floating status cards), `MetricsStrip`, `WorkflowGrid` (4-step cards), `PipelinePreview`, `SafetyCard`, `SiteFooter`.
- **Dashboard shell (`/app/*`):** `DashboardLayout`, `Sidebar` (workspace/manage nav groups, live badge counts, system status card, owner profile row), `SidebarBackdrop` (Escape + backdrop close behavior from `js/dashboard.js`), `Topbar` (mobile toggle, breadcrumb, PWA `InstallAppButton`, notifications, avatar), `PageIntro`, `DashboardFooter`.
- **Dashboard domain components:**
  - `StatCard` (with optional `Sparkline` and jump action)
  - `Panel` & `PanelHeading`
  - `PipelineBars` & `AgentSummaryList`
  - `LeadTable`, `LeadToolbar` (search + stage filter), `BusinessCell`, `LeadDetailPanel`
  - `ApprovalQueueList`, `ApprovalEditor` (evidence box + editable textarea + version/status warning + approve/save/reject actions)
  - `ConversationList`, `ConversationThread` (incoming/outgoing bubbles, intent badge, AI summary, reply/takeover action)
  - `AgentCard`
  - `ActivityFeed`
  - `SettingsRuleToggle`, `IntegrationStatusRow`, `ReliabilityNoteCard`

Keep page composition in `src/pages/` and keep API calls out of presentational components.

## 4. API Integration Approach

Organise frontend data access in a dedicated layer (e.g. `src/api/` and `src/types/`):

```text
src/
  api/
    client.ts          # Base URL config, credentials/cookies, CSRF/auth headers, typed errors
    auth.ts            # Login, session check, TOTP verification, logout
    overview.ts        # Aggregated metrics and system health
    leads.ts           # List, search/filter, create, detail, research, manual status
    approvals.ts       # Pending drafts, edit (new version), approve, reject
    conversations.ts   # Threads, messages, classification, takeover/reply
    agents.ts          # Agent/task status, run history, pause/resume
    activity.ts        # Audit/activity feed
    settings.ts        # Workspace rules, caps, truthful integration status
  components/
  layouts/
  pages/
  pwa/
  styles/
  types/
```

- **Backend communication:** Point `client.ts` to the FastAPI backend URL via public runtime config (e.g., `VITE_API_BASE_URL` or same-origin Vercel rewrite). Send authenticated session credentials on every `/api/v1/*` request.
- **Resilient UX for Render free-tier cold starts:** Because Render Free web services sleep after 15 minutes of inactivity and may take ~1 minute to wake, `client.ts` must handle slow wake-up responses gracefully (clear "Waking backend..." / retry states instead of silently falling back to mock data).

## 5. Screens Using Simulated Data & Planned Backend Connection

Every current view in `index.html`, `admin.html`, and `js/dashboard.js` uses hard-coded or in-memory demo data:

| Screen | Current Simulated / Static Data | Planned Backend Connection (by Phase) |
|---|---|---|
| **Public landing (`/`)** | Static copy; illustrative counts (`12 businesses found`, `08` queue, `12/08/05/03` pipeline preview marked `DEMO DATA`, footnote on `24/7*`). | Remains static marketing content; `Admin preview` / `Open dashboard` links route to `/login` or `/app/overview`. Any metrics shown must stay explicitly labeled illustrative. |
| **Overview (`/app/overview`)** | Hard-coded KPIs (`128` leads, `05` awaiting approval, `64` sent, `17` replies / `26.5%`), static pipeline bars, static 4-agent summary, top 4 items of in-memory `leads` array, hard-coded date/greeting (`Good morning, Flames`). | **Phases 2, 7, 8:** Aggregated overview endpoint reading real counts from Supabase (`leads`, `message_drafts`, `outbound_messages`, `inbound_messages`), real system/queue health, and live `priorityLeads`. |
| **Leads (`/app/leads`, `/app/leads/:leadId`)** | 6 sample businesses in `js/dashboard.js` (`Oak & Ember Kitchen`, `Cedarview Suites`, `Bloom Dental Studio`, `Northstar Academy`, `The Daily Grind`, `Mira Fashion House`); `+ Add sample lead` prepends a fake record; `+ Find businesses` shows a demo toast. | **Phases 2, 3, 4, 8:** `GET/POST/PATCH /api/v1/leads`, discovery trigger (`Phase 3`), research/qualification evidence & manual review controls (`Phase 4`), persisted deduplication (`Phase 2`). |
| **Approvals (`/app/approvals`)** | 3 in-memory `drafts` (`id: 1..3`); `Save edits` mutates local array; `Approve draft` only fires toast (`No message was sent`); `Reject` splices local array. Sidebar badge (`5`) is hard-coded. | **Phases 5, 6, 7, 8:** Draft list & versioned editor (`Phase 5`), edit-invalidates-approval & single-use approval action (`Phase 6`), real Resend outbox send status (`Phase 7`). |
| **Conversations (`/app/conversations`)** | 3 hard-coded `conversations` threads; `Prepare a reply` only fires a demo toast. | **Phases 7, 8, 10:** Real outbound + verified inbound messages, intent classification, AI summary, suggested reply, suppression status, and human-takeover workflow. |
| **AI Agents (`/app/agents`)** | 6 static `agents` tuples (`Discovery`, `Research`, `Solution architect`, `Outreach`, `Follow-up`, `Conversation`); `Pause all agents` only toggles local `allPaused` boolean. | **Phases 2–7, 8:** Persisted `agent_tasks` / orchestrator state, last run timestamps, errors, execution logs, and backend pause/resume control. |
| **Activity Log (`/app/activity`)** | 4 hard-coded `items` in `renderActivity()`. | **Phases 2, 8:** Read-only paginated `audit_logs` / `activity_logs` endpoint showing real actor, action, resource, and UTC/local timestamp. |
| **Settings (`/app/settings`)** | 3 disabled checkboxes; 4 `Not connected` integration rows (`Grok / xAI API`, `Telegram`, `Resend`, `Supabase`); static Render reliability notes. | **Phases 1, 2, 6, 7, 8:** Persisted workspace settings (categories, locations, caps, approval rules, model config) and live server-reported integration/webhook health (no secrets returned). |

## 6. PWA Assets and Behavior to Preserve

Preserve all installability and responsive PWA behaviors currently in `Relay-Website-Demo-Enhanced/business-acquisition-agent-demo/`:

- **`manifest.webmanifest`:** Preserve `name`, `short_name`, `description`, `display: "standalone"`, `orientation: "any"`, `categories`, `scope: "/"`, and `start_url: "/app/overview"` (updated from `./admin.html` during React migration). Update `theme_color` and `background_color` from `#0b1020` as part of the reviewed forest-green/cream/gold palette migration.
- **App icons:** Preserve `192x192` (`any`) and `512x512` (`any` and `maskable`) manifest entries; replace the purple `icons/relay-192.png` and `icons/relay-512.png` with assets derived from the forest-green rounded-square icon in `relay_logo.jpeg` once approved.
- **Install UX (`js/pwa.js`):** Preserve `beforeinstallprompt` capture, hiding the install button in standalone mode, iOS Share → Add to Home Screen instructions, non-supporting browser fallback toast, and `appinstalled` feedback.
- **Service worker (`sw.js`) — mandatory security fix before production:**
  - **Preserve:** Versioned cache naming, `install` pre-caching of the static app shell, `activate` cleanup of old caches, and offline shell reopening after first load.
  - **Fix before Phase 8 completion:** The current `sw.js` caches **any** same-origin `GET` response (`if (response.ok) cache.put(...)`) and falls back to `./index.html` on network errors. In production React, the service worker **must only cache versioned static build assets** (JS/CSS/fonts/icons/app shell) and **must never cache** `/api/*` responses, auth endpoints, session/token material, private lead records, drafts, or conversation data. API failures must surface explicit error/retry UI rather than returning cached data or silently falling back to `index.html`.

## 7. Migration Sequence (Post-Phase 0)

1. Confirm React/Vite vs. Next.js tooling and export approved `relay_logo.jpeg` SVG/PNG brand assets.
2. Scaffold layout/routing shells (`/`, `/login`, `/app/*`) in Phase 1 and port existing markup/styles with parity.
3. Migrate local interactions (mobile nav, sidebar drawer, search/filter, draft editor, conversation switcher, toast, PWA install prompt) and verify desktop/mobile parity.
4. Introduce `src/api/` typed contracts and connect each screen **only when its corresponding backend phase (Phases 2–7) passes acceptance**.
5. Replace demo arrays with explicit loading, empty, error, and retry states; remove `DEMO MODE` indicators only when every screen is backed by verified production endpoints.
6. Apply the forest-green, cream, and muted-gold token migration and review accessibility/contrast.
7. Verify deep-link refresh, auth boundaries, offline shell behavior, and service-worker cache exclusions (Phase 8).
