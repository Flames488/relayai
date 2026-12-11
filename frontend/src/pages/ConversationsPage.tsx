import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError } from "../api/client";
import {
  analyzeConversation,
  ConversationAnalysis,
  ConversationSummary,
  InboundMessage,
  listConversationMessages,
  listConversations,
} from "../api/conversations";

export function ConversationsPage() {
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [selectedLeadId, setSelectedLeadId] = useState<string | null>(null);
  const [messages, setMessages] = useState<InboundMessage[]>([]);
  const [loading, setLoading] = useState(true);
  const [messagesLoading, setMessagesLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [analysis, setAnalysis] = useState<ConversationAnalysis | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [analysisError, setAnalysisError] = useState<string | null>(null);

  const loadConversations = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await listConversations();
      setConversations(data.items);
      setSelectedLeadId((current) => current ?? data.items[0]?.lead_id ?? null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load conversations.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadConversations();
  }, [loadConversations]);

  useEffect(() => {
    if (!selectedLeadId) {
      setMessages([]);
      return;
    }
    let active = true;
    setAnalysis(null);
    setAnalysisError(null);
    setMessagesLoading(true);
    listConversationMessages(selectedLeadId)
      .then((data) => {
        if (active) setMessages(data.items);
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof ApiError ? err.message : "Could not load the thread.");
        }
      })
      .finally(() => {
        if (active) setMessagesLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedLeadId]);

  async function handleAnalyze() {
    if (!selectedLeadId) return;
    setAnalyzing(true);
    setAnalysisError(null);
    try {
      setAnalysis(await analyzeConversation(selectedLeadId));
    } catch (err) {
      setAnalysisError(
        err instanceof ApiError
          ? err.message
          : "Could not analyse the conversation. Check GROQ_API_KEY configuration."
      );
    } finally {
      setAnalyzing(false);
    }
  }

  const selected = conversations.find((item) => item.lead_id === selectedLeadId) ?? null;

  return (
    <section className="stack">
      <div className="card page-head">
        <div>
          <p className="eyebrow">PROSPECT CONVERSATIONS</p>
          <h1>Conversations</h1>
          <p className="muted">
            Replies verified through the Resend webhook. Any reply cancels pending follow-ups;
            opt-outs and bounces are suppressed.
          </p>
        </div>
        <button className="btn btn-ghost" type="button" onClick={() => void loadConversations()}>
          Refresh
        </button>
      </div>

      {error && (
        <div className="alert-error" role="alert">
          <span>{error}</span>
          <button className="btn btn-ghost" type="button" onClick={() => void loadConversations()}>
            Retry
          </button>
        </div>
      )}

      <div className="conversation-layout">
        <article className="card stack">
          <h2>Threads ({conversations.length})</h2>
          {loading ? (
            <p className="muted">Loading conversations...</p>
          ) : conversations.length === 0 ? (
            <p className="muted">
              No replies yet. Conversations appear after the inbound email webhook receives a
              verified reply or bounce.
            </p>
          ) : (
            conversations.map((conversation) => (
              <button
                key={conversation.id}
                type="button"
                className={
                  conversation.lead_id === selectedLeadId
                    ? "conversation-item active"
                    : "conversation-item"
                }
                onClick={() => setSelectedLeadId(conversation.lead_id)}
              >
                <strong>{conversation.business_name}</strong>
                <small className="muted">
                  {conversation.status} · {conversation.last_intent ?? "unclear"} ·{" "}
                  {conversation.inbound_count} reply
                  {conversation.inbound_count === 1 ? "" : "ies"}
                </small>
              </button>
            ))
          )}
        </article>

        <article className="card stack">
          {!selected ? (
            <p className="muted">Select a conversation to view its replies.</p>
          ) : (
            <>
              <div className="page-head">
                <div>
                  <h2>{selected.business_name}</h2>
                  <p className="muted small">
                    {selected.category || "Uncategorized"} · {selected.location || "No location"} ·{" "}
                    {selected.status}
                  </p>
                </div>
                <Link className="btn btn-ghost" to={`/app/leads/${selected.lead_id}`}>
                  Open lead
                </Link>
              </div>

              <div className="hero-actions">
                <button
                  className="btn btn-primary"
                  type="button"
                  disabled={analyzing}
                  onClick={() => void handleAnalyze()}
                >
                  {analyzing ? "Analysing..." : "Summarise & suggest reply"}
                </button>
              </div>
              {analysisError && (
                <div className="alert-error" role="alert">
                  {analysisError}
                </div>
              )}
              {analysis && (
                <div className="stack">
                  <div>
                    <p className="eyebrow">THREAD SUMMARY</p>
                    <p>{analysis.summary}</p>
                  </div>
                  <div>
                    <p className="eyebrow">SUGGESTED REPLY · REVIEW BEFORE USE</p>
                    <div className="draft-snapshot">{analysis.suggested_reply}</div>
                  </div>
                </div>
              )}

              {messagesLoading ? (
                <p className="muted">Loading replies...</p>
              ) : messages.length === 0 ? (
                <p className="muted">No inbound messages stored for this conversation.</p>
              ) : (
                messages.map((message) => (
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
            </>
          )}
        </article>
      </div>
    </section>
  );
}
