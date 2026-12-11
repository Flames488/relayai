import { FormEvent, useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  Approval,
  createApproval,
  createDraft,
  Draft,
  generateDraft,
  updateDraft,
} from "../api/approvals";
import { ApiError } from "../api/client";
import {
  cancelFollowup,
  fetchFollowups,
  FollowupStatus,
  scheduleFollowup,
} from "../api/followups";
import { listResearch, ResearchRun, runResearch } from "../api/research";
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

  const [editingDraftId, setEditingDraftId] = useState<string | null>(null);
  const [draftRecipient, setDraftRecipient] = useState("");
  const [draftSubject, setDraftSubject] = useState("");
  const [draftBody, setDraftBody] = useState("");
  const [draftEvidence, setDraftEvidence] = useState("");
  const [draftBusy, setDraftBusy] = useState(false);
  const [draftError, setDraftError] = useState<string | null>(null);
  const [draftNotice, setDraftNotice] = useState<string | null>(null);

  const [research, setResearch] = useState<ResearchRun[]>([]);
  const [researchBusy, setResearchBusy] = useState(false);
  const [researchError, setResearchError] = useState<string | null>(null);
  const [researchNotice, setResearchNotice] = useState<string | null>(null);

  const [followupStatus, setFollowupStatus] = useState<FollowupStatus | null>(null);
  const [followupBusy, setFollowupBusy] = useState(false);
  const [followupError, setFollowupError] = useState<string | null>(null);
  const [followupNotice, setFollowupNotice] = useState<string | null>(null);

  const loadDetail = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await getLeadDetail(leadId);
      setDetail(data);
      setStage(data.lead.stage);
      setWebsiteStatus(data.lead.website_status);
      setContactEmail(data.lead.contact_email ?? "");
      setDraftRecipient((current) => current || data.lead.contact_email || "");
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

  const loadResearch = useCallback(async () => {
    try {
      const data = await listResearch(leadId);
      setResearch(data.items);
    } catch {
      setResearch([]);
    }
  }, [leadId]);

  useEffect(() => {
    void loadResearch();
  }, [loadResearch]);

  const loadFollowups = useCallback(async () => {
    try {
      setFollowupStatus(await fetchFollowups(leadId));
    } catch {
      setFollowupStatus(null);
    }
  }, [leadId]);

  useEffect(() => {
    void loadFollowups();
  }, [loadFollowups]);

  async function handleScheduleFollowup() {
    setFollowupBusy(true);
    setFollowupError(null);
    setFollowupNotice(null);
    try {
      const schedule = await scheduleFollowup(leadId);
      setFollowupNotice(
        `Follow-up step ${schedule.step_number} recorded for ${schedule.due_at}. It is approval-pending and is not sent automatically.`
      );
      await loadFollowups();
    } catch (err) {
      setFollowupError(
        err instanceof ApiError ? err.message : "Could not schedule a follow-up."
      );
    } finally {
      setFollowupBusy(false);
    }
  }

  async function handleCancelFollowup(scheduleId: string) {
    setFollowupBusy(true);
    setFollowupError(null);
    setFollowupNotice(null);
    try {
      await cancelFollowup(leadId, scheduleId);
      setFollowupNotice("Follow-up cancelled.");
      await loadFollowups();
    } catch (err) {
      setFollowupError(
        err instanceof ApiError ? err.message : "Could not cancel the follow-up."
      );
    } finally {
      setFollowupBusy(false);
    }
  }

  async function handleRunResearch() {
    setResearchBusy(true);
    setResearchError(null);
    setResearchNotice(null);
    try {
      const run = await runResearch(leadId);
      setResearch((current) => [run, ...current]);
      setResearchNotice(
        `Research saved with score ${run.score ?? "n/a"}. Review the evidence before qualifying the lead.`
      );
      await loadDetail();
    } catch (err) {
      setResearchError(
        err instanceof ApiError
          ? err.message
          : "Research failed. No result was saved. Check GROQ_API_KEY configuration."
      );
    } finally {
      setResearchBusy(false);
    }
  }

  async function handleGenerateDraft() {
    setDraftBusy(true);
    setDraftError(null);
    setDraftNotice(null);
    try {
      const generated = await generateDraft(leadId);
      setDraftNotice(
        `Generated draft version ${generated.version}. Review and edit it before requesting approval.`
      );
      await loadDetail();
    } catch (err) {
      setDraftError(
        err instanceof ApiError
          ? err.message
          : "Draft generation failed. No draft was saved."
      );
    } finally {
      setDraftBusy(false);
    }
  }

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

  function resetDraftForm() {
    setEditingDraftId(null);
    setDraftSubject("");
    setDraftBody("");
    setDraftEvidence("");
  }

  async function handleDraftSubmit(event: FormEvent) {
    event.preventDefault();
    setDraftBusy(true);
    setDraftError(null);
    setDraftNotice(null);
    try {
      if (editingDraftId) {
        const updated = await updateDraft(editingDraftId, {
          recipient: draftRecipient,
          subject: draftSubject,
          body: draftBody,
          evidence_summary: draftEvidence,
        });
        setDraftNotice(
          `Saved version ${updated.version}. Any previous approval is now invalid; request a fresh approval.`
        );
      } else {
        const created = await createDraft({
          lead_id: leadId,
          recipient: draftRecipient,
          subject: draftSubject,
          body: draftBody,
          evidence_summary: draftEvidence,
        });
        setDraftNotice(`Draft version ${created.version} created and awaiting review.`);
      }
      resetDraftForm();
      await loadDetail();
    } catch (err) {
      setDraftError(err instanceof ApiError ? err.message : "Could not save the draft.");
    } finally {
      setDraftBusy(false);
    }
  }

  function startEditingDraft(draft: Draft) {
    setEditingDraftId(draft.id);
    setDraftRecipient(draft.recipient);
    setDraftSubject(draft.subject);
    setDraftBody(draft.body);
    setDraftEvidence(draft.evidence_summary);
    setDraftNotice(null);
    setDraftError(null);
  }

  async function handleRequestApproval(draftId: string) {
    setDraftBusy(true);
    setDraftError(null);
    setDraftNotice(null);
    try {
      const approval = await createApproval(draftId, 60);
      setDraftNotice(
        `Approval requested for exact version ${approval.approved_message_version}; expires ${approval.expires_at}.`
      );
      await loadDetail();
    } catch (err) {
      setDraftError(err instanceof ApiError ? err.message : "Could not request approval.");
    } finally {
      setDraftBusy(false);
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
  const drafts = detail.drafts as unknown as Draft[];
  const approvals = detail.approvals as unknown as Approval[];
  const latestResearch = research[0];
  const inboundMessages = detail.inbound_messages;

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
        <div className="page-head">
          <div>
            <h2>Evidence research</h2>
            <p className="muted">
              AI research uses only stored public evidence. It requires{" "}
              <code>GROQ_API_KEY</code> on the backend and never sends messages.
            </p>
          </div>
          <button
            className="btn btn-ghost"
            type="button"
            disabled={researchBusy}
            onClick={() => void handleRunResearch()}
          >
            {researchBusy ? "Researching..." : latestResearch ? "Re-run research" : "Run AI research"}
          </button>
        </div>

        {researchError && (
          <div className="alert-error" role="alert">
            {researchError}
          </div>
        )}
        {researchNotice && (
          <div className="notice-success" role="status">
            {researchNotice}
          </div>
        )}

        {!latestResearch ? (
          <p className="muted">
            No research saved yet. Run research to generate an evidence-backed opportunity and
            service recommendation.
          </p>
        ) : (
          <div className="stack">
            <div className="status-line">
              <span>Rubric score</span>
              <strong>{latestResearch.score ?? "—"}</strong>
            </div>
            <div className="status-line">
              <span>Model confidence</span>
              <strong>
                {latestResearch.confidence === null
                  ? "—"
                  : `${Math.round(latestResearch.confidence * 100)}%`}
              </strong>
            </div>
            <div>
              <p className="eyebrow">OPPORTUNITY</p>
              <p>{latestResearch.opportunity_summary}</p>
            </div>
            <div>
              <p className="eyebrow">RECOMMENDED SERVICE</p>
              <p>
                <strong>{latestResearch.recommended_service}</strong>
              </p>
            </div>
            <div>
              <p className="eyebrow">VERIFIED FACTS</p>
              {latestResearch.verified_facts.length === 0 ? (
                <p className="muted">No verified facts were recorded.</p>
              ) : (
                <ul className="status-list">
                  {latestResearch.verified_facts.map((claim, index) => (
                    <li key={`${claim.claim}-${index}`}>
                      <span>{claim.claim}</span>
                      <span className="muted small">
                        {claim.confidence}
                        {claim.source_url && (
                          <>
                            {" · "}
                            <a href={claim.source_url} target="_blank" rel="noreferrer">
                              source ↗
                            </a>
                          </>
                        )}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            {latestResearch.hypotheses.length > 0 && (
              <div>
                <p className="eyebrow">HYPOTHESES (NOT FACTS)</p>
                <ul className="status-list">
                  {latestResearch.hypotheses.map((claim, index) => (
                    <li key={`${claim.claim}-${index}`}>
                      <span>{claim.claim}</span>
                      <span className="muted small">{claim.confidence}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <div className="hero-actions">
              <button
                className="btn btn-primary"
                type="button"
                disabled={draftBusy || !lead.contact_email}
                onClick={() => void handleGenerateDraft()}
              >
                {draftBusy ? "Generating..." : "Generate draft with Groq"}
              </button>
              {!lead.contact_email && (
                <span className="muted small">
                  Add a verified contact email before generating outreach.
                </span>
              )}
            </div>
          </div>
        )}
        {research.length > 1 && (
          <p className="muted small">{research.length} research runs are stored for audit.</p>
        )}
      </article>

      <article className="card stack">
        <div className="page-head">
          <div>
            <h2>Outreach drafts</h2>
            <p className="muted">
              Drafting is separate from sending. Any edit creates a new version and invalidates
              earlier approvals.
            </p>
          </div>
        </div>

        {draftNotice && (
          <div className="notice-success" role="status">
            {draftNotice}
          </div>
        )}
        {draftError && (
          <div className="alert-error" role="alert">
            {draftError}
          </div>
        )}

        <form className="stack" onSubmit={handleDraftSubmit}>
          <div className="grid-two">
            <label className="field">
              <span>Recipient email *</span>
              <input
                type="email"
                required
                value={draftRecipient}
                onChange={(event) => setDraftRecipient(event.target.value)}
              />
            </label>
            <label className="field">
              <span>Subject</span>
              <input
                value={draftSubject}
                onChange={(event) => setDraftSubject(event.target.value)}
              />
            </label>
          </div>
          <label className="field">
            <span>Message body *</span>
            <textarea
              rows={6}
              required
              value={draftBody}
              onChange={(event) => setDraftBody(event.target.value)}
              placeholder="Write a short, specific message based only on verified evidence."
            />
          </label>
          <label className="field">
            <span>Evidence / personalisation basis</span>
            <textarea
              rows={3}
              value={draftEvidence}
              onChange={(event) => setDraftEvidence(event.target.value)}
              placeholder="Cite the public evidence this message relies on."
            />
          </label>
          <div className="hero-actions">
            <button className="btn btn-primary" type="submit" disabled={draftBusy}>
              {draftBusy
                ? "Saving..."
                : editingDraftId
                  ? "Save new version"
                  : "Create draft"}
            </button>
            {editingDraftId && (
              <button className="btn btn-ghost" type="button" onClick={resetDraftForm}>
                Cancel edit
              </button>
            )}
          </div>
        </form>

        {drafts.length === 0 ? (
          <p className="muted">No drafts yet for this lead.</p>
        ) : (
          drafts.map((draft) => (
            <div className="approval-card" key={draft.id}>
              <div className="page-head">
                <div>
                  <h3>{draft.subject || "(No subject)"}</h3>
                  <p className="muted small">
                    To: {draft.recipient} · Version {draft.version}
                  </p>
                </div>
                <span className="pill">{draft.status}</span>
              </div>
              <div className="draft-snapshot">{draft.body}</div>
              <div className="hero-actions">
                <button
                  className="btn btn-ghost"
                  type="button"
                  onClick={() => startEditingDraft(draft)}
                >
                  Edit
                </button>
                <button
                  className="btn btn-primary"
                  type="button"
                  disabled={draftBusy}
                  onClick={() => void handleRequestApproval(draft.id)}
                >
                  Request approval
                </button>
              </div>
            </div>
          ))
        )}

        {approvals.length > 0 && (
          <div className="stack">
            <h3>Approval history</h3>
            {approvals.map((approval) => (
              <div className="status-line" key={approval.id}>
                <span>
                  Version {approval.approved_message_version} · {approval.status}
                </span>
                <span className="muted small">
                  {approval.approver_id ?? "Not decided"} · {approval.expires_at}
                </span>
              </div>
            ))}
          </div>
        )}
      </article>

      <article className="card stack">
        <div className="page-head">
          <div>
            <h2>Replies</h2>
            <p className="muted">
              Inbound replies are verified through the Resend webhook. Any reply stops pending
              follow-ups; opt-outs and bounces are suppressed.
            </p>
          </div>
          {detail.conversation && <span className="pill">{detail.conversation.status}</span>}
        </div>
        {inboundMessages.length === 0 ? (
          <p className="muted">No inbound replies recorded for this lead.</p>
        ) : (
          inboundMessages.map((message) => (
            <div className="approval-card" key={message.id}>
              <div className="page-head">
                <div>
                  <h3>{message.subject || "(No subject)"}</h3>
                  <p className="muted small">
                    From: {message.sender} · {message.received_at}
                  </p>
                </div>
                <span className="pill">{message.intent ?? "unclear"}</span>
              </div>
              <div className="draft-snapshot">{message.body || "(Empty body)"}</div>
            </div>
          ))
        )}
      </article>

      <article className="card stack">
        <div className="page-head">
          <div>
            <h2>Follow-ups</h2>
            <p className="muted">
              Approval-gated and disabled by default until live reply, opt-out and bounce
              verification is complete. Scheduling never sends a message.
            </p>
          </div>
          {followupStatus && (
            <span className="pill">{followupStatus.enabled ? "Enabled" : "Disabled"}</span>
          )}
        </div>

        {followupError && (
          <div className="alert-error" role="alert">
            {followupError}
          </div>
        )}
        {followupNotice && (
          <div className="notice-success" role="status">
            {followupNotice}
          </div>
        )}

        {!followupStatus ? (
          <p className="muted">Loading follow-up status...</p>
        ) : !followupStatus.enabled ? (
          <p className="muted">
            Follow-up scheduling requires both <code>FOLLOWUPS_ENABLED=true</code> and{" "}
            <code>FOLLOWUP_GATE_VERIFIED=true</code>. Any reply, opt-out or bounce cancels
            pending follow-ups.
          </p>
        ) : (
          <div className="hero-actions">
            <button
              className="btn btn-primary"
              type="button"
              disabled={followupBusy}
              onClick={() => void handleScheduleFollowup()}
            >
              {followupBusy ? "Scheduling..." : "Schedule follow-up"}
            </button>
            <span className="muted small">
              Max {followupStatus.max_followups} · every {followupStatus.interval_days} day(s)
            </span>
          </div>
        )}

        {followupStatus && followupStatus.items.length > 0 && (
          <div className="stack">
            {followupStatus.items.map((schedule) => (
              <div className="status-line" key={schedule.id}>
                <span>
                  Step {schedule.step_number} · {schedule.status}
                </span>
                <span className="muted small">
                  Due {schedule.due_at}
                  {["scheduled", "approval_pending", "approved"].includes(schedule.status) && (
                    <button
                      className="btn btn-ghost"
                      type="button"
                      disabled={followupBusy}
                      onClick={() => void handleCancelFollowup(schedule.id)}
                    >
                      Cancel
                    </button>
                  )}
                </span>
              </div>
            ))}
          </div>
        )}
      </article>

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
