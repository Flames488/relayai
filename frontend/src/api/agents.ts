import { apiRequest } from "./client";

export interface AgentTask {
  id: string;
  task_type: string;
  lead_id: string | null;
  payload: Record<string, unknown>;
  status: string;
  idempotency_key: string;
  lease_owner: string | null;
  lease_expires_at: string | null;
  attempt_count: number;
  max_attempts: number;
  next_run_at: string;
  last_error: string | null;
  created_at: string;
  updated_at: string;
}

export interface AgentTaskSummary {
  total: number;
  queued: number;
  processing: number;
  completed: number;
  retryable_failed: number;
  permanently_failed: number;
  cancelled: number;
}

export interface AgentStatus {
  summary: AgentTaskSummary;
  tasks: AgentTask[];
  worker_enabled: boolean;
  note: string;
}

export function fetchAgentStatus(): Promise<AgentStatus> {
  return apiRequest<AgentStatus>("/api/v1/agents/status");
}
