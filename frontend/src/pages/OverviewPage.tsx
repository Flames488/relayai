import { useEffect, useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import {
  DashboardMetrics,
  fetchHealth,
  fetchMetrics,
  fetchSystemReadiness,
  HealthStatus,
  OwnerSession,
  SystemReadiness,
} from "../api/auth";

export function OverviewPage() {
  const session = useOutletContext<OwnerSession>();

  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [readiness, setReadiness] = useState<SystemReadiness | null>(null);
  const [metrics, setMetrics] = useState<DashboardMetrics | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  async function loadStatus() {
    setLoading(true);
    setError(null);
    try {
      const [h, r, m] = await Promise.all([
        fetchHealth(),
        fetchSystemReadiness(),
        fetchMetrics(),
      ]);
      setHealth(h);
      setReadiness(r);
      setMetrics(m);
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
          <p className="eyebrow">OWNER WORKSPACE</p>
          <h1>Workspace overview</h1>
          <p className="muted">
            Leads, drafts, approvals, settings and audit records are served by the backend API.
            Integration status below reflects the server's actual configuration.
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

      {!loading && !error && metrics && (
        <div className="metric-grid">
          <div className="metric-card">
            <span className="muted small">Total leads</span>
            <strong>{metrics.leads_total}</strong>
          </div>
          <div className="metric-card">
            <span className="muted small">Qualified</span>
            <strong>{metrics.leads_qualified}</strong>
          </div>
          <div className="metric-card">
            <span className="muted small">Pending approvals</span>
            <strong>{metrics.approvals_pending}</strong>
          </div>
          <div className="metric-card">
            <span className="muted small">Approved, ready to send</span>
            <strong>{metrics.approvals_ready}</strong>
          </div>
          <div className="metric-card">
            <span className="muted small">Messages sent</span>
            <strong>{metrics.messages_sent}</strong>
          </div>
          <div className="metric-card">
            <span className="muted small">Replies received</span>
            <strong>{metrics.replies_received}</strong>
          </div>
          <div className="metric-card">
            <span className="muted small">Suppressed</span>
            <strong>{metrics.suppression_total}</strong>
          </div>
          <div className="metric-card">
            <span className="muted small">Pending follow-ups</span>
            <strong>{metrics.followups_pending}</strong>
          </div>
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
                <strong>{readiness.integrations.xai_configured ? "Configured" : "Not configured"}</strong>
              </li>
              <li>
                <span>Telegram Bot</span>
                <strong>{readiness.integrations.telegram_configured ? "Configured" : "Not configured"}</strong>
              </li>
              <li>
                <span>Resend Email</span>
                <strong>{readiness.integrations.resend_configured ? "Configured" : "Not configured"}</strong>
              </li>
            </ul>
            <p className="muted">{readiness.render_notes}</p>
          </article>
        </div>
      )}
    </section>
  );
}
