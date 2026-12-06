import { FormEvent, useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError } from "../api/client";
import {
  getLeadDetail,
  LeadDetailResponse,
  LeadStage,
  updateLead,
  WebsiteStatus,
} from "../api/leads";

export function LeadDetailPage() {
  const { leadId = "" } = useParams();
  const [detail, setDetail] = useState<LeadDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [stage, setStage] = useState<LeadStage>("discovered");
  const [websiteStatus, setWebsiteStatus] = useState<WebsiteStatus>("unknown");
  const [contactEmail, setContactEmail] = useState("");
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);

  const loadDetail = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await getLeadDetail(leadId);
      setDetail(data);
      setStage(data.lead.stage);
      setWebsiteStatus(data.lead.website_status);
      setContactEmail(data.lead.contact_email ?? "");
      setNotes(data.lead.notes);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to load lead.");
    } finally {
      setLoading(false);
    }
  }, [leadId]);

  useEffect(() => {
    void loadDetail();
  }, [loadDetail]);

  async function handleSave(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setSaveMessage(null);
    setError(null);
    try {
      await updateLead(leadId, {
        stage,
        website_status: websiteStatus,
        contact_email: contactEmail || null,
        notes,
      });
      setSaveMessage("Lead updated.");
      await loadDetail();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update lead.");
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return (
      <div className="card">
        <p className="muted">Loading lead details...</p>
      </div>
    );
  }

  if (error && !detail) {
    return (
      <div className="card stack">
        <div className="alert-error" role="alert">
          {error}
        </div>
        <Link className="btn btn-ghost" to="/app/leads">
          ← Back to leads
        </Link>
      </div>
    );
  }

  if (!detail) {
    return null;
  }

  const { lead, activity } = detail;

  return (
    <section className="stack">
      <div className="card page-head">
        <div>
          <p className="eyebrow">LEAD RECORD · {lead.source_name.toUpperCase()}</p>
          <h1>{lead.business_name}</h1>
          <p className="muted">
            {lead.category || "Uncategorized"} · {lead.location || "No location"} · ID: {lead.id}
          </p>
        </div>
        <Link className="btn btn-ghost" to="/app/leads">
          ← Back to leads
        </Link>
      </div>

      {error && (
        <div className="alert-error" role="alert">
          {error}
        </div>
      )}
      {saveMessage && <div className="pill">{saveMessage}</div>}

      <form className="card stack" onSubmit={handleSave}>
        <h2>Edit Lead</h2>
        <div className="grid-two">
          <label className="field">
            <span>Stage</span>
            <select value={stage} onChange={(e) => setStage(e.target.value as LeadStage)}>
              <option value="discovered">discovered</option>
              <option value="needs_review">needs_review</option>
              <option value="researched">researched</option>
              <option value="qualified">qualified</option>
              <option value="draft_ready">draft_ready</option>
              <option value="approved">approved</option>
              <option value="contacted">contacted</option>
              <option value="replied">replied</option>
              <option value="rejected">rejected</option>
              <option value="suppressed">suppressed</option>
            </select>
          </label>
          <label className="field">
            <span>Website status</span>
            <select
              value={websiteStatus}
              onChange={(e) => setWebsiteStatus(e.target.value as WebsiteStatus)}
            >
              <option value="unknown">unknown</option>
              <option value="not_found">not_found</option>
              <option value="has_website">has_website</option>
              <option value="outdated">outdated</option>
              <option value="opportunity">opportunity</option>
            </select>
          </label>
          <label className="field">
            <span>Contact email</span>
            <input
              type="email"
              value={contactEmail}
              onChange={(e) => setContactEmail(e.target.value)}
            />
          </label>
          <label className="field">
            <span>Domain</span>
            <input disabled value={lead.domain ?? "—"} />
          </label>
        </div>
        <label className="field">
          <span>Notes</span>
          <textarea rows={4} value={notes} onChange={(e) => setNotes(e.target.value)} />
        </label>
        <div className="hero-actions">
          <button className="btn btn-primary" type="submit" disabled={saving}>
            {saving ? "Saving..." : "Save changes"}
          </button>
        </div>
      </form>

      <article className="card stack">
        <h2>Audit Activity</h2>
        {activity.length === 0 ? (
          <p className="muted">No audit events recorded for this lead yet.</p>
        ) : (
          <ul className="status-list">
            {activity.map((event) => (
              <li key={event.id}>
                <span>
                  <strong>{event.action}</strong> ({event.actor_id})
                </span>
                <span className="muted">{event.created_at}</span>
              </li>
            ))}
          </ul>
        )}
      </article>
    </section>
  );
}
