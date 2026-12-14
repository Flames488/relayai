import { API_BASE_URL } from "./client";

/**
 * Returns the backend URL that starts the Gmail OAuth flow.
 * The caller navigates the browser to it (top-level navigation, no CORS):
 * the browser sends the HttpOnly session cookie and follows the backend's
 * 302 redirect to Google's consent screen.
 */
export function getGmailConnectUrl(): string {
  return `${API_BASE_URL}/api/v1/integrations/gmail/connect`;
}
