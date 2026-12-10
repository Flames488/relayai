import { apiRequest } from "./client";

export type DraftStatus =
  | "draft"
  | "needs_review"
  | "approved"
  | "rejected"
  | "sent"
  | "failed";

export type ApprovalStatus =
  | "pending"
  | "approved"
  | "rejected"
  | "expired"
  | "invalidated"
  | "consumed";

export interface OutboundMessage {
  id: string;
  lead_id: string;
  draft_id: string;
  approval_id: string;
  channel: string;
  recipient: string;
  subject: string;
  body: string;
  message_version: number;
  idempotency_key: string;
  provider: string;
  provider_message_id: string | null;
  delivery_status: string;
  error_detail: string | null;
  sent_at: string | null;
  created_at: string;
}

export interface Draft {
  id: string;
  lead_id: string;
  research_run_id: string | null;
  channel: string;
  recipient: string;
  subject: string;
  body: string;
  version: number;
  evidence_summary: string;
  status: DraftStatus;
  created_at: string;
  updated_at: string;
}

export interface Approval {
  id: string;
  draft_id: string;
  lead_id: string;
  channel: string;
  recipient: string;
  approved_message_version: number;
  exact_subject_snapshot: string;
  exact_body_snapshot: string;
  status: ApprovalStatus;
  approver_type: string | null;
  approver_id: string | null;
  expires_at: string;
  decided_at: string | null;
  created_at: string;
  telegram_notified: boolean;
}

export function listDrafts(params: { leadId?: string; status?: DraftStatus } = {}): Promise<Draft[]> {
  const search = new URLSearchParams();
  if (params.leadId) search.set("lead_id", params.leadId);
  if (params.status) search.set("status", params.status);
  const suffix = search.toString() ? `?${search.toString()}` : "";
  return apiRequest<Draft[]>(`/api/v1/drafts${suffix}`);
}

export function createDraft(input: {
  lead_id: string;
  recipient: string;
  subject: string;
  body: string;
  evidence_summary?: string;
}): Promise<Draft> {
  return apiRequest<Draft>("/api/v1/drafts", {
    method: "POST",
    requireCsrf: true,
    body: JSON.stringify(input),
  });
}

export function generateDraft(leadId: string): Promise<Draft> {
  return apiRequest<Draft>("/api/v1/drafts/generate", {
    method: "POST",
    requireCsrf: true,
    body: JSON.stringify({ lead_id: leadId }),
  });
}

export function updateDraft(
  draftId: string,
  input: { recipient?: string; subject?: string; body?: string; evidence_summary?: string }
): Promise<Draft> {
  return apiRequest<Draft>(`/api/v1/drafts/${encodeURIComponent(draftId)}`, {
    method: "PATCH",
    requireCsrf: true,
    body: JSON.stringify(input),
  });
}

export function listApprovals(
  params: { leadId?: string; status?: ApprovalStatus } = {}
): Promise<Approval[]> {
  const search = new URLSearchParams();
  if (params.leadId) search.set("lead_id", params.leadId);
  if (params.status) search.set("status", params.status);
  const suffix = search.toString() ? `?${search.toString()}` : "";
  return apiRequest<Approval[]>(`/api/v1/approvals${suffix}`);
}

export function createApproval(draftId: string, expiresInMinutes = 60): Promise<Approval> {
  return apiRequest<Approval>("/api/v1/approvals", {
    method: "POST",
    requireCsrf: true,
    body: JSON.stringify({ draft_id: draftId, expires_in_minutes: expiresInMinutes }),
  });
}

export function sendApprovedEmail(approvalId: string): Promise<OutboundMessage> {
  return apiRequest<OutboundMessage>(
    `/api/v1/approvals/${encodeURIComponent(approvalId)}/send`,
    {
      method: "POST",
      requireCsrf: true,
    }
  );
}

export function decideApproval(
  approvalId: string,
  decision: "approve" | "reject"
): Promise<Approval> {
  return apiRequest<Approval>(`/api/v1/approvals/${encodeURIComponent(approvalId)}/decide`, {
    method: "POST",
    requireCsrf: true,
    body: JSON.stringify({ decision }),
  });
}
