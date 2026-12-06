import { useCallback, useEffect, useState } from "react";
import { ApiError } from "../api/client";
import { AuditLogItem, listActivity } from "../api/leads";

export function ActivityPage() {
  const [items, setItems] = useState<AuditLogItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await listActivity();
      setItems(res.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load activity log.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <section className="stack">
      <div className="card">
        <p className="eyebrow">TRANSPARENCY · PERSISTED AUDIT LOG</p>
        <h1>Activity Log</h1>
        <p className="muted">Real server-recorded actions across leads, drafts, approvals, and settings.</p>
      </div>

      {error && (
        <div className="alert-error" role="alert">
          <span>{error}</span>
          <button className="btn btn-ghost" type="button" onClick={() => void load()}>
            Retry
          </button>
        </div>
      )}

      <div className="card">
        {loading ? (
          <p className="muted">Loading activity...</p>
        ) : items.length === 0 ? (
          <p className="muted">No persisted activity recorded yet.</p>
        ) : (
          <ul className="status-list">
            {items.map((item) => (
              <li key={item.id}>
                <span>
                  <strong>{item.action}</strong> · {item.entity_type}:{item.entity_id} ·{" "}
                  <span className="muted">{item.actor_id}</span>
                </span>
                <span className="muted">{item.created_at}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
