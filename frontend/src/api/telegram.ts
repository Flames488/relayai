import { apiRequest } from "./client";

export interface TelegramDigestResult {
  pending: number;
  chats: number;
  sent_summaries: number;
  sent_requests: number;
  reason?: string;
}

export function sendTelegramDigest(): Promise<TelegramDigestResult> {
  return apiRequest<TelegramDigestResult>("/api/v1/telegram/digest", {
    method: "POST",
    requireCsrf: true,
  });
}
