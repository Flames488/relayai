import { API_BASE_URL } from "./client";

const CONNECT_URL = `${API_BASE_URL}/api/v1/integrations/gmail/connect`;

/**
 * Starts the backend Gmail OAuth flow using the existing cookie session.
 * Returns the URL the browser should navigate to (the Google consent URL when
 * readable same-origin, otherwise the backend connect URL which issues the 302).
 */
export async function startGmailConnection(): Promise<string> {
  let response: Response;
  try {
    // redirect: "manual" keeps the 302 from being followed by fetch (Google
    // blocks cross-origin reads, and the cookie must travel with a top-level
    // navigation instead).
    response = await fetch(CONNECT_URL, {
      method: "GET",
      credentials: "include",
      redirect: "manual",
    });
  } catch {
    throw new Error("Unable to reach the backend API.");
  }

  const isRedirect =
    response.type === "opaqueredirect" ||
    response.status === 0 ||
    (response.status >= 300 && response.status < 400);

  if (isRedirect) {
    const location = response.headers.get("Location");
    return location || CONNECT_URL;
  }

  let detail = `Could not start Gmail connection (${response.status}).`;
  try {
    const body = (await response.json()) as { detail?: string };
    if (body.detail) {
      detail = body.detail;
    }
  } catch {
    // Non-JSON error payload
  }
  throw new Error(detail);
}
