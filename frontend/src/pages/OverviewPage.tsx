import { useCallback, useEffect, useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import {
  DashboardMetrics,
  fetchHealth,
  fetchMetrics,
  fetchSourcePerformance,
  fetchSystemReadiness,
  HealthStatus,
  OwnerSession,
  SourcePerformance,
  SystemReadiness,
} from "../api/auth";

export function OverviewPage() {
  const session = useOutletContext<OwnerSession>();

  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [readiness, setReadiness] = useState<SystemReadiness | null>(null);
  const [metrics, setMetrics] = useState<DashboardMetrics | null>(null);
  const [sources, setSources] = useState<SourcePerformance[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const loadStatus = useCallback(async (showLoading = true) => {
    if (showLoading) {
      setLoading(true);
    }
    setError(null);
    try {
      const [h, r, m, s] = await Promise.all([
        fetchHealth(),
        fetchSystemReadiness(),
        fetchMetrics(),
        fetchSourcePerformance(),
      ]);
      setHealth(h);
      setReadiness(r);
      setMetrics(m);
      setSources(s.items);
    } catch {
      setError("Could not reach the backend API. Retry if the backend is waking up.");
    } finally {
      if (showLoading) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    void loadStatus();
    const interval = window.setInterval(() => {
      void loadStatus(false);
    }, 60_000);
    return () => window.clearInterval(interval);
  }, [loadStatus]);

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
        <div className="hero-actions">
          <button
            className="btn btn-ghost"
            type="button"
            onClick={() => void loadStatus()}
            disabled={loading}
          >
            {loading ? "Refreshing..." : "Refresh status"}
          </button>
          <Link className="btn btn-primary" to="/app/leads">
            Open leads →
          </Link>
        </div>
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

      {!loading && !error && (
        <article className="card stack">
          <div>
            <p className="eyebrow">MEASURED SOURCE QUALITY</p>
            <h2>Source performance</h2>
            <p className="muted">
              Real counts by discovery source. Use this to judge which source deserves more effort.
            </p>
          </div>
          {sources.length === 0 ? (
            <p className="muted">No leads have been stored yet.</p>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Source</th>
                    <th>Leads</th>
                    <th>Qualified</th>
                    <th>Sent</th>
                    <th>Replies</th>
                    <th>Replied</th>
                    <th>Suppressed</th>
                  </tr>
                </thead>
                <tbody>
                  {sources.map((source) => (
                    <tr key={source.source_name}>
                      <td>{source.source_name || "unknown"}</td>
                      <td>{source.leads}</td>
                      <td>{source.qualified}</td>
                      <td>{source.sent}</td>
                      <td>{source.replies}</td>
                      <td>{source.replied}</td>
                      <td>{source.suppressed}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </article>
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
                <span>Groq</span>
                <strong>{readiness.integrations.groq_configured ? "Configured" : "Not configured"}</strong>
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
