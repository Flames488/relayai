import { apiRequest } from "./client";

export type WebsiteStatus = "unknown" | "not_found" | "has_website" | "outdated" | "opportunity";
export type LeadStage =
  | "discovered"
  | "needs_review"
  | "researched"
  | "qualified"
  | "draft_ready"
  | "approved"
  | "contacted"
  | "replied"
  | "rejected"
  | "suppressed";

export interface Lead {
  id: string;
  business_name: string;
  normalized_name: string;
  category: string;
  location: string;
  source_name: string;
  source_url: string | null;
  provider_id: string | null;
  contact_channel: string;
  contact_email: string | null;
  contact_phone: string | null;
  website_url: string | null;
  domain: string | null;
  website_status: WebsiteStatus;
  evidence: Array<Record<string, unknown>>;
  score: number | null;
  stage: LeadStage;
  notes: string;
  created_at: string;
  updated_at: string;
}

export interface LeadListResponse {
  items: Lead[];
  total: number;
}

export interface AuditLogItem {
  id: string;
  actor_type: string;
  actor_id: string;
  action: string;
  entity_type: string;
  entity_id: string;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface InboundMessage {
  id: string;
  sender: string;
  recipient: string;
  subject: string;
  body: string;
  intent: string | null;
  classification_confidence: number | null;
  received_at: string;
  created_at: string;
}

export interface LeadDetailResponse {
  lead: Lead;
  drafts: Array<Record<string, unknown>>;
  approvals: Array<Record<string, unknown>>;
  activity: AuditLogItem[];
  conversation: {
    id: string;
    status: string;
    last_intent: string | null;
    last_message_at: string | null;
  } | null;
  inbound_messages: InboundMessage[];
}

export interface LeadCreateInput {
  business_name: string;
  category?: string;
  location?: string;
  source_name?: string;
  source_url?: string | null;
  contact_email?: string | null;
  contact_phone?: string | null;
  website_url?: string | null;
  website_status?: WebsiteStatus;
  notes?: string;
}

export interface LeadUpdateInput {
  business_name?: string;
  category?: string;
  location?: string;
  contact_email?: string | null;
  contact_phone?: string | null;
  website_url?: string | null;
  website_status?: WebsiteStatus;
  stage?: LeadStage;
  notes?: string;
}

export function listLeads(params: { q?: string; stage?: string } = {}): Promise<LeadListResponse> {
  const search = new URLSearchParams();
  if (params.q?.trim()) {
    search.set("q", params.q.trim());
  }
  if (params.stage && params.stage !== "all") {
    search.set("stage", params.stage);
  }
  const suffix = search.toString() ? `?${search.toString()}` : "";
  return apiRequest<LeadListResponse>(`/api/v1/leads${suffix}`);
}

export function createLead(input: LeadCreateInput): Promise<Lead> {
  return apiRequest<Lead>("/api/v1/leads", {
    method: "POST",
    requireCsrf: true,
    body: JSON.stringify(input),
  });
}

export function getLeadDetail(leadId: string): Promise<LeadDetailResponse> {
  return apiRequest<LeadDetailResponse>(`/api/v1/leads/${encodeURIComponent(leadId)}`);
}

export function updateLead(leadId: string, input: LeadUpdateInput): Promise<Lead> {
  return apiRequest<Lead>(`/api/v1/leads/${encodeURIComponent(leadId)}`, {
    method: "PATCH",
    requireCsrf: true,
    body: JSON.stringify(input),
  });
}

export function listActivity(): Promise<{ items: AuditLogItem[] }> {
  return apiRequest<{ items: AuditLogItem[] }>("/api/v1/activity");
}
