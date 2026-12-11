import { apiRequest, clearCachedCsrfToken } from "./client";

export interface LoginResult {
  authenticated: boolean;
  requires_totp: boolean;
  owner_email: string | null;
}

export interface OwnerSession {
  authenticated: boolean;
  owner_email: string;
  display_name: string;
  username: string;
  environment: string;
  totp_enabled: boolean;
}

export interface HealthStatus {
  status: string;
  timestamp: string;
}

export interface SystemReadiness {
  status: string;
  phase: string;
  environment: string;
  storage_backend: string;
  owner_email: string;
  timestamp: string;
  integrations: {
    supabase_configured: boolean;
    groq_configured: boolean;
    resend_configured: boolean;
    telegram_configured: boolean;
  };
  missing_config: string[];
  paused: boolean;
  render_notes: string;
}

export function fetchHealth(): Promise<HealthStatus> {
  return apiRequest<HealthStatus>("/health");
}

export function fetchCurrentOwner(): Promise<OwnerSession> {
  return apiRequest<OwnerSession>("/api/v1/auth/me");
}

export function loginOwner(identifier: string, password: string): Promise<LoginResult> {
  return apiRequest<LoginResult>("/api/v1/auth/login", {
    method: "POST",
    requireCsrf: true,
    body: JSON.stringify({ identifier, password }),
  });
}

export function verifyTwoFactor(code: string, isRecoveryCode: boolean): Promise<LoginResult> {
  return apiRequest<LoginResult>("/api/v1/auth/verify-2fa", {
    method: "POST",
    requireCsrf: true,
    body: JSON.stringify({ code, is_recovery_code: isRecoveryCode }),
  });
}

export async function logoutOwner(): Promise<void> {
  await apiRequest<void>("/api/v1/auth/logout", {
    method: "POST",
    requireCsrf: true,
  });
  clearCachedCsrfToken();
}

export function fetchSystemReadiness(): Promise<SystemReadiness> {
  return apiRequest<SystemReadiness>("/api/v1/system/readiness");
}

export interface DashboardMetrics {
  leads_total: number;
  leads_qualified: number;
  leads_suppressed: number;
  approvals_pending: number;
  approvals_ready: number;
  messages_sent: number;
  replies_received: number;
  suppression_total: number;
  followups_pending: number;
}

export function fetchMetrics(): Promise<DashboardMetrics> {
  return apiRequest<DashboardMetrics>("/api/v1/system/metrics");
}

export interface SourcePerformance {
  source_name: string;
  leads: number;
  qualified: number;
  replied: number;
  suppressed: number;
  sent: number;
  replies: number;
}

export function fetchSourcePerformance(): Promise<{ items: SourcePerformance[] }> {
  return apiRequest<{ items: SourcePerformance[] }>("/api/v1/system/source-performance");
}
