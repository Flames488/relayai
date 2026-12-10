import { apiRequest } from "./client";

export interface EvidenceClaim {
  claim: string;
  source_url: string | null;
  confidence: "low" | "medium" | "high";
}

export interface ResearchRun {
  id: string;
  lead_id: string;
  model: string;
  prompt_version: string;
  inputs: Record<string, unknown>;
  verified_facts: EvidenceClaim[];
  hypotheses: EvidenceClaim[];
  opportunity_summary: string;
  recommended_service: string;
  confidence: number | null;
  rubric_breakdown: Record<string, number>;
  score: number | null;
  status: string;
  created_at: string;
}

export function runResearch(leadId: string): Promise<ResearchRun> {
  return apiRequest<ResearchRun>(`/api/v1/leads/${encodeURIComponent(leadId)}/research`, {
    method: "POST",
    requireCsrf: true,
  });
}

export function listResearch(leadId: string): Promise<{ items: ResearchRun[] }> {
  return apiRequest<{ items: ResearchRun[] }>(
    `/api/v1/leads/${encodeURIComponent(leadId)}/research`
  );
}
