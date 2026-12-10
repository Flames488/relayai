import { apiRequest } from "./client";

export interface DiscoveryCategory {
  value: string;
  label: string;
}

export interface DiscoveryOptions {
  source: string;
  source_label: string;
  source_url: string;
  terms_url: string;
  cities: string[];
  categories: DiscoveryCategory[];
  max_results: number;
}

export interface DiscoveryLead {
  id: string;
  business_name: string;
  category: string;
  location: string;
  website_status: string;
  contact_email: string | null;
  source_url: string | null;
}

export interface DiscoveryResult {
  source: string;
  source_url: string;
  city: string;
  category: string;
  retrieved_at: string;
  discovered_count: number;
  created_count: number;
  skipped_duplicate_count: number;
  leads: DiscoveryLead[];
  message: string;
}

export function fetchDiscoveryOptions(): Promise<DiscoveryOptions> {
  return apiRequest<DiscoveryOptions>("/api/v1/discovery/options");
}

export function searchPublicListings(input: {
  city: string;
  category: string;
  limit: number;
}): Promise<DiscoveryResult> {
  return apiRequest<DiscoveryResult>("/api/v1/discovery/search", {
    method: "POST",
    requireCsrf: true,
    body: JSON.stringify(input),
  });
}
