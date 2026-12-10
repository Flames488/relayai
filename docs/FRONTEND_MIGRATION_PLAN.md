# Relay Frontend Migration Plan — Current State

**Snapshot:** 2026-12-10
**Status:** React/Vite/TypeScript dashboard is live locally on **http://localhost:5174**, backed by FastAPI on **http://127.0.0.1:8000**. The legacy HTML demo remains in the repository as the visual reference; it is not served by the React app.

---

## 1. Existing Demo Reference

`Relay-Website-Demo-Enhanced/business-acquisition-agent-demo/` contains:

- `index.html` — public marketing page.
- `admin.html` — static dashboard with overview, leads, approvals, conversations, agents, activity and settings panels.
- `css/styles.css` — navy/violet demo styling (not the final brand).
- `js/main.js`, `js/dashboard.js`, `js/pwa.js` — mobile nav, in-memory demo data, install prompt.
- `manifest.webmanifest`, `sw.js`, `icons/` — legacy PWA assets.
- `README.md` — explicit prototype disclaimer.

The demo contains sample businesses, hardcoded KPIs, fake approvals and simulated agents. Those records are **not** used by the React app.

---

## 2. Current React Structure

```text
frontend/
  public/
    manifest.webmanifest
    sw.js
    icons/relay-192.png
    icons/relay-512.png
  src/
    api/
      client.ts        # base URL, credentials, CSRF, typed errors
      auth.ts          # login, TOTP, session, readiness
      leads.ts         # leads CRUD/search/activity
      discovery.ts     # Overpass options/search
      research.ts      # research run/list
      approvals.ts     # drafts, approvals, send, generate
      settings.ts      # workspace settings
    components/ProtectedRoute.tsx
    layouts/DashboardLayout.tsx
    pages/
      LandingPage.tsx
      LoginPage.tsx
      OverviewPage.tsx
      LeadsPage.tsx
      LeadDetailPage.tsx
      ApprovalsPage.tsx
      ActivityPage.tsx
      SettingsPage.tsx
    styles/app.css
    App.tsx
    main.tsx
```

---

## 3. Brand System

`relay_logo.jpeg` defines four treatments: horizontal forest-green + gold lockup on cream, forest-green app icon with cream/gold mark, black monochrome lockup, and forest-green monochrome icon.

Current React tokens in `src/styles/app.css`:

| Token | Value | Use |
|---|---|---|
| `--bg` | `#f6f1e6` | cream page background |
| `--panel` | `#fffcf5` | card/panel surface |
| `--text` | `#14251f` | deep green-black text |
| `--muted` | `#5d6c64` | secondary text |
| `--accent` / `--primary` | `#0b3b2e` | forest green |
| `--gold` | `#b8893b` | muted gold accent |
| `--danger` | `#a33a3a` | error state |

The legacy purple `r.` mark and navy demo theme are **not** used in React. PWA icons still use the demo PNGs and should be replaced with exports from the final logo lockup when available.

---

## 4. Routing

| Route | Screen | State |
|---|---|---|
| `/` | Landing | Implemented |
| `/login` | Owner login + TOTP | Implemented |
| `/app` | Redirect to overview | Implemented |
| `/app/overview` | Health/readiness overview | Implemented with real API |
| `/app/leads` | Lead list, search, stage filter, manual add, discovery | Implemented with real API |
| `/app/leads/:leadId` | Lead edit, research, drafts, approvals, audit | Implemented with real API |
| `/app/approvals` | Pending/approved/drafts, approve, reject, send | Implemented with real API |
| `/app/activity` | Persisted audit log | Implemented with real API |
| `/app/settings` | Target scope, categories, caps, readiness | Implemented with real API |
| `/app/conversations` | Inbound/outbound threads | **Not implemented** (no inbound backend yet) |
| `/app/agents` | Agent/task status | **Not implemented** (no orchestrator state yet) |

No navigation item points to an unimplemented screen.

---

## 5. Reusable Components to Extract

The current pages are functional but still page-local. Extract these as the UI grows:

- `Button`, `Eyebrow`, `StatusPill`, `StageBadge`, `EmptyState`, `ErrorRetryState`, `Notice`.
- `PageHead`, `Field`, `CheckboxRow`.
- `LeadTable`, `LeadToolbar`, `BusinessCell`.
- `ResearchPanel`, `EvidenceList`, `DraftEditor`, `DraftVersionWarning`.
- `ApprovalCard`, `ApprovalDecisionActions`, `SendStatus`.
- `SettingsSection`, `IntegrationStatusRow`, `DailyCapField`.

Keep API calls out of presentational components and keep typed responses in `src/api/`.

---

## 6. API Integration

- `client.ts` uses `VITE_API_BASE_URL` when set; otherwise Vite proxies `/api` and `/health` to `127.0.0.1:8000`.
- Requests use `credentials: "include"` for HttpOnly session cookies.
- State-changing requests call `ensureCsrfToken()` and send `X-CSRF-Token`.
- Errors are surfaced as `ApiError` with status and optional `Retry-After`.
- No secret keys exist in `VITE_*` variables, source, or the built bundle.
- Render cold starts are handled with explicit error/retry states; the UI never falls back to mock data.

**Dev port:** `vite.config.ts` binds **5174** with `strictPort: true` because port 5173 is used by an unrelated local application. Backend CORS allows both 5173 and 5174 locally.

---

## 7. PWA

Implemented in React:

- `public/manifest.webmanifest` — standalone, cream/green theme, start at `/app/overview`, 192/512 icons.
- `public/icons/relay-192.png`, `relay-512.png` — copied from the demo pending final brand exports.
- `public/sw.js` — versioned shell cache; caches `/`, `/index.html`, manifest, icons, and versioned `/assets/*` only.
- `main.tsx` registers the worker after load.
- Service worker explicitly does **not** cache `/api/*`, `/health`, auth/session responses, lead records, drafts, conversations, or tokens.
- Navigation requests are network-first with an offline shell fallback.

Remaining: replace demo icons with final brand exports; test install flow on Chrome/Edge and iOS; inspect the cache in DevTools after a real session.

---

## 8. Real Data vs Remaining Simulation

| Area | Current state |
|---|---|
| Landing copy | Static marketing copy; no fake metrics presented as live |
| Overview | Real `/health`, environment, storage backend, TOTP state and integration-readiness booleans |
| Leads | Real database records; no sample businesses seeded |
| Discovery | Real Overpass request; results persisted; duplicates skipped; source URL stored |
| Research | Real xAI call when configured; otherwise honest 503 with no saved result |
| Drafts | Real AI or manual drafts; versioning and approval invalidation server-side |
| Approvals | Real records; pending/approved lists; decisions and single-use send |
| Email | Real Resend call when configured; idempotent outbound record; failure recorded |
| Activity | Real persisted audit events |
| Settings | Real `app_settings` values and caps |
| Conversations | Not present; no simulated thread |
| Agents | Not present; no fake “running” indicators |

No demo labels, sample leads, fake analytics or non-functional controls were carried into React.

---

## 9. Screen-by-Screen Remaining Plan

1. **Conversations** — build only after inbound reply ingestion exists. Show real messages, intent, summary, suggested reply, suppression and takeover.
2. **Agents/Tasks** — build when the orchestrator/worker state is real. Show enabled/paused state, last run, errors and execution history.
3. **Approval editing from queue** — currently edit happens on lead detail; add inline editing with an explicit “new version invalidates approval” warning.
4. **Settings** — add automation toggles only when the corresponding backend behaviour exists.
5. **Accessibility/mobile** — keyboard focus states, touch targets, table overflow, and screen-reader labels.
6. **Brand assets** — export SVG/PNG icon set from `relay_logo.jpeg` and replace demo PNGs.

---

## 10. Guardrails

- Every visible control must call a real endpoint or be removed.
- Never display sample data as production data.
- Never cache private data in the service worker.
- Keep secrets server-side.
- Preserve the approval-first workflow: drafting, approval and delivery are separate operations.
