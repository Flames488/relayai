import { useCallback, useEffect, useState } from "react";
import { AgentStatus, fetchAgentStatus } from "../api/agents";
import { ApiError } from "../api/client";

export function AgentsPage() {
  const [status, setStatus] = useState<AgentStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setStatus(await fetchAgentStatus());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load agent status.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <section className="stack">
      <div className="card page-head">
        <div>
          <p className="eyebrow">DURABLE TASK QUEUE</p>
          <h1>Agents &amp; tasks</h1>
          <p className="muted">
            This page reports real queue state only. It does not claim an agent is running when no
            worker is enabled.
          </p>
        </div>
        <button className="btn btn-ghost" type="button" onClick={() => void load()}>
          Refresh
        </button>
      </div>

      {error && (
        <div className="alert-error" role="alert">
          <span>{error}</span>
          <button className="btn btn-ghost" type="button" onClick={() => void load()}>
            Retry
          </button>
        </div>
      )}

      {loading ? (
        <div className="card">
          <p className="muted">Loading task queue...</p>
        </div>
      ) : (
        status && (
          <>
            <div className="card stack">
              <div className="page-head">
                <div>
                  <h2>Worker status</h2>
                  <p className="muted">{status.note}</p>
                </div>
                <span className="pill">{status.worker_enabled ? "Enabled" : "Disabled"}</span>
              </div>
            </div>

            <div className="metric-grid">
              <div className="metric-card">
                <span className="muted small">Total tasks</span>
                <strong>{status.summary.total}</strong>
              </div>
              <div className="metric-card">
                <span className="muted small">Queued</span>
                <strong>{status.summary.queued}</strong>
              </div>
              <div className="metric-card">
                <span className="muted small">Processing</span>
                <strong>{status.summary.processing}</strong>
              </div>
              <div className="metric-card">
                <span className="muted small">Retryable failures</span>
                <strong>{status.summary.retryable_failed}</strong>
              </div>
              <div className="metric-card">
                <span className="muted small">Permanent failures</span>
                <strong>{status.summary.permanently_failed}</strong>
              </div>
              <div className="metric-card">
                <span className="muted small">Completed</span>
                <strong>{status.summary.completed}</strong>
              </div>
            </div>

            <article className="card stack">
              <h2>Recent tasks</h2>
              {status.tasks.length === 0 ? (
                <p className="muted">No durable tasks are queued or recorded.</p>
              ) : (
                status.tasks.map((task) => (
                  <div className="status-line" key={task.id}>
                    <span>
                      <strong>{task.task_type}</strong> · {task.status} · attempt{" "}
                      {task.attempt_count}/{task.max_attempts}
                      {task.lead_id ? ` · lead ${task.lead_id.slice(0, 8)}` : ""}
                    </span>
                    <span className="muted small">
                      next run {task.next_run_at}
                      {task.last_error ? ` · ${task.last_error}` : ""}
                    </span>
                  </div>
                ))
              )}
            </article>
          </>
        )
      )}
    </section>
  );
}
