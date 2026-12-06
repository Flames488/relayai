import { useEffect, useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import {
  fetchHealth,
  fetchSystemReadiness,
  HealthStatus,
  OwnerSession,
  SystemReadiness,
} from "../api/auth";

export function OverviewPage() {
  const session = useOutletContext<OwnerSession>();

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

  return (
    <section className="stack">
      <div className="card page-head">
        <div>
          <p className="eyebrow">PHASE 2 — DATABASE & CORE API</p>
          <h1>Authenticated Owner Workspace</h1>
          <p className="muted">
            Leads, drafts, approvals, settings, and audit logs are backed by durable database APIs.
            Discovery, AI research, Telegram, and Resend delivery follow in Phases 3–7.
          </p>
        </div>
        <Link className="btn btn-primary" to="/app/leads">
          Open leads →
        </Link>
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
            <p className="eyebrow">API HEALTH & STORAGE</p>
            <h2>Status: {health.status}</h2>
            <p className="muted">UTC timestamp: {health.timestamp}</p>
            <p className="muted">Environment: {readiness.environment}</p>
            <p className="muted">Storage backend: {readiness.storage_backend}</p>
            <p className="muted">TOTP 2FA: {session.totp_enabled ? "Enabled" : "Disabled"}</p>
          </article>

          <article className="card">
            <p className="eyebrow">BACKEND INTEGRATION READINESS</p>
            <ul className="status-list">
              <li>
                <span>Supabase</span>
                <strong>{readiness.integrations.supabase_configured ? "Configured" : "Dev SQLite fallback"}</strong>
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
  );
}
