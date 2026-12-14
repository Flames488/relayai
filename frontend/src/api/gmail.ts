import { API_BASE_URL, apiRequest } from "./client";

export type GmailStatus = {
  connected: boolean;
  status: string;
  account_email: string;
};

export function getGmailConnectUrl(): string {
  return `${API_BASE_URL}/api/v1/integrations/gmail/connect`;
}

export function fetchGmailStatus(): Promise<GmailStatus> {
  return apiRequest<GmailStatus>("/api/v1/integrations/gmail/status");
}
