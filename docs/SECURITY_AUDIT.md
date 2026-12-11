# Relay Security Audit — Phase 9

**Date:** 2026-12-10
**Scope:** FastAPI backend, React dashboard, local configuration, approval/send/reply workflow.
**Evidence:** 66 backend tests pass; Ruff clean; TypeScript clean; production Vite build passes. No commit or deployment is implied.

This audit records what is implemented and what still blocks a live pilot. It does not contain secrets.

---

## 1. Controls Verified

| Control | State |
|---|---|
| Owner-only access | All admin routes require a signed session; tests confirm `401` without login |
| Password storage | Argon2id hashing; no plaintext password in source, docs or Git |
| Username/email login | Either configured owner identifier is accepted; display name returned |
| CSRF | Double-submit cookie + `X-CSRF-Token`; Origin checked when present |
| Session cookie | `HttpOnly`, `SameSite` configurable, `Secure` required in production |
| Login throttling | Sliding-window failures with lockout; in-memory |
| General API throttling | Per-IP sliding window; webhooks/health exempt; `429` + `Retry-After` |
| Security headers | `nosniff`, `DENY`, referrer policy, permissions policy, COOP/CORP, no-store, API CSP; HSTS when secure cookies are on |
| Approval gate | Exact recipient/channel/version snapshots; expiry; edit invalidates; single-use state transition |
| Send idempotency | Unique outbound idempotency key; Resend idempotency header; duplicate attempts return the existing record |
| Daily cap | Enforced from `app_settings` before send |
| Resend webhook | Svix signature + timestamp tolerance; idempotent `provider_event_id` |
| Telegram webhook | Secret header, numeric allowlist, replay/expiry protection, audit actor `telegram` |
| Suppression | Opt-out, decline and bounce add to `suppression_list`; sends re-check suppression |
| Follow-up safety | Any inbound reply cancels pending follow-up schedules (code path tested) |
| Emergency pause | Dashboard and Telegram `/pause`/`/resume` block discovery, research, drafting, sending and follow-up scheduling; reads/login remain available |
| Prompt injection | External evidence is delimited and labelled untrusted; model output is schema-validated; invented source URLs are stripped |
| Secrets in frontend | No backend secret is exposed in `VITE_*`, source or built bundle |
| Git hygiene | `.env` files are ignored; no secret file is tracked |

---

## 2. Findings

### High — production blockers

1. **Supabase is configured; read access and anon denial are verified.**
   - Migrations 001–003 have been applied to the configured project.
   - Service-role reads for leads, settings, metrics, conversations, source performance, recovery codes and agent tasks return `200`.
   - The anon key receives `401`, confirming browser access is denied.
   - Remaining: exercise live create/update/send write paths during the pilot and confirm data survives a backend restart.

2. **No live provider verification.**
   - Groq, Resend outbound, Resend inbound, and Telegram are tested only with mocked transports.
   - Required: configure `GROQ_API_KEY`, verified Resend domain, `RESEND_WEBHOOK_SECRET`, and the Telegram bot/webhook; then run one real research, one approved send, one real reply, one bounce, and one Telegram approval.

3. **Local secrets live in a OneDrive-synced directory.**
   - `backend/.env` is gitignored but may be synced to cloud storage.
   - Recommendation: move local secrets outside OneDrive or use a dedicated secret store; rotate any credential that was ever shared in chat.

### Medium

4. **TOTP is disabled locally.**
   - The code supports TOTP and recovery codes.
   - Required before pilot: generate `OWNER_TOTP_SECRET` and recovery-code hashes, set `TOTP_ENABLED=true`, verify login and code reuse rejection.

5. **Resolved — recovery-code consumption is durable.**
   - Consumed hashes are stored in `used_recovery_codes` (SQLite locally, Supabase via `002_used_recovery_codes.sql`), so reuse fails after restart.
   - Production still requires running migration 002 and enabling TOTP.

6. **Rate limiting is in-memory.**
   - Login and API throttles reset on restart and are not shared across instances.
   - Acceptable for a single free-tier instance; document the limitation. Use a durable/shared limiter if scaling.

7. **Approval token hash is stored but the dashboard authorizes by owner session + approval ID.**
   - The state machine is single-use and version-bound, but the token itself is not used by the dashboard path.
   - Telegram uses the allowlisted user plus approval ID. Recommendation: use the token for Telegram callbacks or explicitly document the session-authorised dashboard design.

8. **Resolved — frontend CSP and hardening headers added.**
   - `vercel.json` now sets CSP, HSTS, Permissions-Policy, COOP and CORP.
   - Re-check `connect-src` once the final Render API origin is fixed; the current policy allows self and HTTPS.

### Low

9. **Dependency audit partially complete.**
   - `npm audit --omit=dev` reports **0 vulnerabilities**.
   - Python dependencies are pinned but `pip-audit` has not been run before pilot.

10. **Backup/restore not exercised.**
    - Supabase backup settings and a restore drill are still required.

11. **Log redaction is pattern-based.**
    - Basic provider-token patterns are redacted; review logs after live calls.

---

## 3. Pilot Gate

Do not launch the pilot until:

- Supabase schema and default-deny RLS are verified.
- A real approved email is sent exactly once.
- A real reply, decline, opt-out and bounce each cancel follow-ups and suppress correctly.
- Telegram approval works only for the allowlisted numeric user ID.
- TOTP and recovery codes are enabled and tested.
- `pip-audit`/`npm audit` are reviewed.
- A backup/restore drill passes.

Phase 10 follow-up automation remains **blocked** until the reply/opt-out/bounce gate is proven live.
