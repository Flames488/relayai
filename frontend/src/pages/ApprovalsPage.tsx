import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Approval,
  createApproval,
  decideApproval,
  Draft,
  listApprovals,
  listDrafts,
  sendApprovedEmail,
} from "../api/approvals";
import { ApiError } from "../api/client";
import { sendTelegramDigest } from "../api/telegram";

export function ApprovalsPage() {
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [approved, setApproved] = useState<Approval[]>([]);
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [digestBusy, setDigestBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [pending, approvedRecords, needsReview] = await Promise.all([
        listApprovals({ status: "pending" }),
        listApprovals({ status: "approved" }),
        listDrafts({ status: "needs_review" }),
      ]);
      setApprovals(pending);
      setApproved(approvedRecords);
      setDrafts(needsReview);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load the approval queue.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleDecision(approvalId: string, decision: "approve" | "reject") {
    setBusyId(approvalId);
    setNotice(null);
    setError(null);
    try {
      const result = await decideApproval(approvalId, decision);
      setNotice(
        decision === "approve"
          ? `Approved exact version ${result.approved_message_version}. It is now ready to send once.`
          : "Draft rejected. No email will be sent."
      );
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The approval action failed.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleSend(approvalId: string) {
    setBusyId(approvalId);
    setNotice(null);
    setError(null);
    try {
      const outbound = await sendApprovedEmail(approvalId);
      setNotice(
        `Sent once via ${outbound.provider}. Provider message ID: ${outbound.provider_message_id ?? "pending"}. Status: ${outbound.delivery_status}.`
      );
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The approved email could not be sent.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleSendDigest() {
    setDigestBusy(true);
    setNotice(null);
    setError(null);
    try {
      const result = await sendTelegramDigest();
      setNotice(
        result.pending === 0
          ? "Morning digest sent to Telegram: no messages need approval right now."
          : `Morning digest sent to ${result.chats} chat(s) for ${result.pending} pending approval(s).`
      );
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "The Telegram digest could not be sent."
      );
    } finally {
      setDigestBusy(false);
    }
  }

  async function handleRequestApproval(draftId: string) {
    setBusyId(draftId);
    setNotice(null);
    setError(null);
    try {
      const approval = await createApproval(draftId, 60);
      setNotice(
        `Approval requested for version ${approval.approved_message_version}; it expires ${approval.expires_at}. ` +
          (approval.telegram_notified
            ? "Telegram was notified."
            : "Telegram is not configured; approve from this dashboard.")
      );
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not request approval.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section className="stack">
      <div className="card page-head">
        <div>
          <p className="eyebrow">HUMAN APPROVAL GATE</p>
          <h1>Approvals</h1>
          <p className="muted">
            Approvals bind to the exact recipient, channel and message version shown. Editing a draft
            invalidates its pending approval.
          </p>
        </div>
        <div className="hero-actions">
          <button
            className="btn btn-primary"
            type="button"
            disabled={digestBusy}
            onClick={() => void handleSendDigest()}
          >
            {digestBusy ? "Sending digest..." : "Send Telegram digest"}
          </button>
          <button className="btn btn-ghost" type="button" onClick={() => void load()}>
            Refresh
          </button>
        </div>
      </div>

      {notice && (
        <div className="notice-success" role="status">
          {notice}
        </div>
      )}
      {error && (
        <div className="alert-error" role="alert">
          <span>{error}</span>
          <button className="btn btn-ghost" type="button" onClick={() => void load()}>
            Retry
          </button>
        </div>
      )}

      <article className="card stack">
        <h2>Pending approvals ({approvals.length})</h2>
        {loading ? (
          <p className="muted">Loading approval queue...</p>
        ) : approvals.length === 0 ? (
          <p className="muted">
            No pending approvals. Create a draft from a lead record, then request approval here.
          </p>
        ) : (
          approvals.map((approval) => (
            <div className="approval-card" key={approval.id}>
              <div className="page-head">
                <div>
                  <p className="eyebrow">
                    {approval.channel.toUpperCase()} · VERSION {approval.approved_message_version}
                  </p>
                  <h3>{approval.exact_subject_snapshot || "(No subject)"}</h3>
                  <p className="muted small">
                    To: {approval.recipient} · Expires: {approval.expires_at}
                  </p>
                </div>
                <span className="pill">{approval.status}</span>
              </div>
              <div className="draft-snapshot">{approval.exact_body_snapshot}</div>
              <div className="hero-actions">
                <Link className="btn btn-ghost" to={`/app/leads/${approval.lead_id}`}>
                  View lead
                </Link>
                <button
                  className="btn btn-primary"
                  type="button"
                  disabled={busyId === approval.id}
                  onClick={() => void handleDecision(approval.id, "approve")}
                >
                  {busyId === approval.id ? "Working..." : "Approve exact version"}
                </button>
                <button
                  className="btn btn-ghost"
                  type="button"
                  disabled={busyId === approval.id}
                  onClick={() => void handleDecision(approval.id, "reject")}
                >
                  Reject
                </button>
              </div>
            </div>
          ))
        )}
      </article>

      <article className="card stack">
        <h2>Approved · ready to send ({approved.length})</h2>
        <p className="muted small">
          Delivery requires <code>RESEND_API_KEY</code> and a verified{" "}
          <code>RESEND_FROM_EMAIL</code>. Relay sends each approved version at most once; a
          repeat attempt returns the existing delivery record instead of sending again.
        </p>
        {loading ? (
          <p className="muted">Loading approved messages...</p>
        ) : approved.length === 0 ? (
          <p className="muted">No approved messages are waiting to send.</p>
        ) : (
          approved.map((approval) => (
            <div className="approval-card" key={approval.id}>
              <div className="page-head">
                <div>
                  <h3>{approval.exact_subject_snapshot || "(No subject)"}</h3>
                  <p className="muted small">
                    To: {approval.recipient} · Version {approval.approved_message_version} ·
                    Expires: {approval.expires_at}
                  </p>
                </div>
                <span className="pill">{approval.status}</span>
              </div>
              <div className="draft-snapshot">{approval.exact_body_snapshot}</div>
              <div className="hero-actions">
                <Link className="btn btn-ghost" to={`/app/leads/${approval.lead_id}`}>
                  View lead
                </Link>
                <button
                  className="btn btn-primary"
                  type="button"
                  disabled={busyId === approval.id}
                  onClick={() => void handleSend(approval.id)}
                >
                  {busyId === approval.id ? "Sending..." : "Send approved email once"}
                </button>
              </div>
            </div>
          ))
        )}
      </article>

      <article className="card stack">
        <h2>Drafts awaiting review ({drafts.length})</h2>
        {loading ? (
          <p className="muted">Loading drafts...</p>
        ) : drafts.length === 0 ? (
          <p className="muted">No drafts are waiting for an approval request.</p>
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
                <Link className="btn btn-ghost" to={`/app/leads/${draft.lead_id}`}>
                  Edit draft
                </Link>
                <button
                  className="btn btn-primary"
                  type="button"
                  disabled={busyId === draft.id}
                  onClick={() => void handleRequestApproval(draft.id)}
                >
                  {busyId === draft.id ? "Requesting..." : "Request approval"}
                </button>
              </div>
            </div>
          ))
        )}
      </article>
    </section>
  );
}
