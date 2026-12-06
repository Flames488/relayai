# Relay — Business Acquisition Agent Demo

A mobile-first, installable PWA prototype for the private AI Business Acquisition Agent.

## Preview
- Open `index.html` for the public homepage.
- Open `admin.html` for the private admin dashboard demo.
- For PWA testing, serve the folder over HTTPS or localhost (for example: `python -m http.server 8000`) and visit `http://localhost:8000`. Opening files directly with `file://` will not enable PWA installation or offline caching.

## Structure
```text
business-acquisition-agent-demo/
├── index.html
├── admin.html
├── css/
│   └── styles.css
├── js/
│   ├── main.js
│   └── dashboard.js
└── README.md
```

## What works in this demo
- Responsive public homepage and dashboard layout, with larger readable dashboard typography.
- PWA manifest, app icons, install prompt, service worker and cached app shell for offline reopening.
- Sidebar navigation between dashboard sections.
- Lead search and stage filtering.
- Selecting outreach drafts, editing sample text, and demo approve/reject actions.
- Conversation preview selection.
- Simulated pause/resume control.
- Toast feedback for demo interactions.

## PWA installation
- Deploy the folder to an HTTPS host (Vercel works) or run it on `localhost`.
- Open the site in Chrome/Edge and use **Install app** in the dashboard header when offered. On iPhone/iPad, use Share → Add to Home Screen.
- The service worker caches the interface so the shell can reopen offline. Demo records and actions remain browser-local and are not synchronised.

## What is not connected
This is a frontend-only prototype. PWA installation does not turn it into a live backend or secure production admin system. It does not call Grok/xAI, Resend, Telegram, Supabase, Google Maps, or a live Render API. Sample leads, messages, activity and metrics are local demo data. Approving a draft does **not** send an email.

## Suggested React migration
- `index.html` → `src/pages/LandingPage.jsx`
- `admin.html` → `src/pages/DashboardLayout.jsx` plus route pages
- `css/styles.css` → split into `src/styles/` or convert to CSS modules
- `js/dashboard.js` → React state/hooks and service modules
- Use React Router for `/` and `/app/*`.
- Keep API calls in a separate `src/services/` layer; do not place secrets in frontend code.

## Production integrations to add
1. Authentication and owner-only access (server-side session, secure cookies, 2FA).
2. Backend API for leads, agents, approvals, conversations and audit events.
3. Supabase RLS and durable job/outbox tables.
4. Telegram approval callbacks validated server-side and bound to the authorised Telegram user ID.
5. Resend send pipeline with idempotency and verified sender domain.
6. Grok/xAI API calls from the backend only; never expose API keys in browser code.
7. Rate limits, opt-out suppression, deduplication and audit logging.
