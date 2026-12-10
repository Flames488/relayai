import { apiRequest } from "./client";

export interface Setting {
  key: string;
  value: Record<string, unknown>;
  updated_by: string;
  updated_at: string;
}

export function listSettings(): Promise<Setting[]> {
  return apiRequest<Setting[]>("/api/v1/settings");
}

export function updateSetting(key: string, value: Record<string, unknown>): Promise<Setting> {
  return apiRequest<Setting>(`/api/v1/settings/${encodeURIComponent(key)}`, {
    method: "PUT",
    requireCsrf: true,
    body: JSON.stringify({ value }),
  });
}
