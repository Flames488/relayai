import { apiRequest } from "./client";

export interface FollowupSchedule {
  id: string;
  lead_id: string;
  conversation_id: string | null;
  step_number: number;
  due_at: string;
  status: string;
  cancellation_reason: string | null;
  idempotency_key: string;
  created_at: string;
  updated_at: string;
}

export interface FollowupStatus {
  enabled: boolean;
  gate_verified: boolean;
  max_followups: number;
  interval_days: number;
  items: FollowupSchedule[];
}

export function fetchFollowups(leadId: string): Promise<FollowupStatus> {
  return apiRequest<FollowupStatus>(
    `/api/v1/leads/${encodeURIComponent(leadId)}/followups`
  );
}

export function scheduleFollowup(leadId: string): Promise<FollowupSchedule> {
  return apiRequest<FollowupSchedule>(
    `/api/v1/leads/${encodeURIComponent(leadId)}/followups`,
    { method: "POST", requireCsrf: true }
  );
}

export function cancelFollowup(
  leadId: string,
  scheduleId: string
): Promise<FollowupSchedule> {
  return apiRequest<FollowupSchedule>(
    `/api/v1/leads/${encodeURIComponent(leadId)}/followups/${encodeURIComponent(scheduleId)}/cancel`,
    { method: "POST", requireCsrf: true }
  );
}
