import { apiRequest } from "./client";

export interface ConversationSummary {
  id: string;
  lead_id: string;
  channel: string;
  status: string;
  last_intent: string | null;
  last_message_at: string | null;
  business_name: string;
  category: string;
  location: string;
  inbound_count: number;
}

export interface InboundMessage {
  id: string;
  lead_id: string | null;
  conversation_id: string | null;
  channel: string;
  sender: string;
  recipient: string;
  subject: string;
  body: string;
  provider_event_id: string;
  intent: string | null;
  classification_confidence: number | null;
  received_at: string;
  created_at: string;
}

export function listConversations(): Promise<{ items: ConversationSummary[] }> {
  return apiRequest<{ items: ConversationSummary[] }>("/api/v1/conversations");
}

export function listConversationMessages(
  leadId: string
): Promise<{ items: InboundMessage[] }> {
  return apiRequest<{ items: InboundMessage[] }>(
    `/api/v1/conversations/${encodeURIComponent(leadId)}/messages`
  );
}

export interface ConversationAnalysis {
  summary: string;
  suggested_reply: string;
}

export function analyzeConversation(leadId: string): Promise<ConversationAnalysis> {
  return apiRequest<ConversationAnalysis>(
    `/api/v1/conversations/${encodeURIComponent(leadId)}/analyze`,
    {
      method: "POST",
      requireCsrf: true,
    }
  );
}
