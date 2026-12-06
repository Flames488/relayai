import { useEffect, useState } from "react";
import { useNavigate, useOutletContext } from "react-router-dom";
import {
  fetchHealth,
  fetchSystemReadiness,
  HealthStatus,
  logoutOwner,
  OwnerSession,
  SystemReadiness,
} from "../api/auth";

export function OverviewPage() {
  const session = useOutletContext<OwnerSession>();
  const navigate = useNavigate();

  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [readiness, setReadiness] = useState<SystemReadiness | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  async function loadStatus() {
    setLoading(true);
    setError(null);
    try {
      const [h, r] = await Promise.all([fetchHealth(), fetchSystemReadiness()]);
      setHealth(h);
      setReadiness(r);
    } catch {
      setError("Could not reach the backend API. Retry if the backend is waking up.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadStatus();
  }, []);

  async function handleLogout() {
    await logoutOwner();
    navigate("/login", { replace: true });
  }

  return (
    <main className="dashboard-shell">
      <header className="top-nav">
        <div className="brand">
          <span className="brand-dot" aria-hidden="true" />
          <span>Relay Command Centre</span>
        </div>
        <div className="nav-actions">
          <span className="pill">{session.owner_email}</span>
          <button className="btn btn-ghost" type="button" onClick={handleLogout}>
            Sign out
          </button>
        </div>
      </header>

      <section className="stack">
        <div className="card">
          <p className="eyebrow">PHASE 1 — SECURE FOUNDATION</p>
          <h1>Authenticated Owner Workspace</h1>
          <p className="muted">
            Leads, discovery, AI research, outreach drafts, Telegram approvals, and Resend email
            delivery are scheduled for Phases 2–8. No simulated production leads are shown here.
          </p>
        </div>

        {loading && (
          <div className="card">
            <p className="muted">Loading backend health and readiness...</p>
          </div>
        )}

        {error && (
          <div className="alert-error" role="alert">
            <span>{error}</span>
            <button className="btn btn-ghost" type="button" onClick={() => void loadStatus()}>
              Retry
            </button>
          </div>
        )}

        {!loading && !error && health && readiness && (
          <div className="grid-two">
            <article className="card">
              <p className="eyebrow">API HEALTH</p>
              <h2>Status: {health.status}</h2>
              <p className="muted">UTC timestamp: {health.timestamp}</p>
              <p className="muted">Environment: {readiness.environment}</p>
              <p className="muted">TOTP 2FA: {session.totp_enabled ? "Enabled" : "Disabled"}</p>
            </article>

            <article className="card">
              <p className="eyebrow">BACKEND INTEGRATION READINESS</p>
              <ul className="status-list">
                <li>
                  <span>Supabase</span>
                  <strong>{readiness.integrations.supabase_configured ? "Configured" : "Pending (Phase 2)"}</strong>
                </li>
                <li>
                  <span>xAI / Grok</span>
                  <strong>{readiness.integrations.xai_configured ? "Configured" : "Pending (Phase 4)"}</strong>
                </li>
                <li>
                  <span>Telegram Bot</span>
                  <strong>{readiness.integrations.telegram_configured ? "Configured" : "Pending (Phase 6)"}</strong>
                </li>
                <li>
                  <span>Resend Email</span>
                  <strong>{readiness.integrations.resend_configured ? "Configured" : "Pending (Phase 7)"}</strong>
                </li>
              </ul>
              <p className="muted">{readiness.render_notes}</p>
            </article>
          </div>
        )}
      </section>
    </main>
  );
}
