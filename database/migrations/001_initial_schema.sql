-- Relay Phase 2 Canonical Schema for Supabase Postgres
-- Reconciles Relay_Build_Roadmap_Phase_by_Phase.pdf (Phase 2)
-- and Autonomous_AI_Business_Acquisition_Agent_Master_Prompt_UPDATED.pdf (Section 12).
-- Security: Row Level Security (RLS) is enabled on all tables with zero anon/public policies.
-- Only backend server-side requests using the Supabase service role may read or write rows.

create extension if not exists pgcrypto;

-- 1. Leads
create table if not exists public.leads (
  id uuid primary key default gen_random_uuid(),
  business_name text not null,
  normalized_name text not null,
  category text not null default '',
  location text not null default '',
  source_name text not null default 'manual',
  source_url text,
  provider_id text,
  contact_channel text not null default 'email',
  contact_email text,
  contact_phone text,
  website_url text,
  domain text,
  website_status text not null default 'unknown'
    check (website_status in ('unknown', 'not_found', 'has_website', 'outdated', 'opportunity')),
  evidence jsonb not null default '[]'::jsonb,
  score numeric(5,2),
  stage text not null default 'discovered'
    check (stage in (
      'discovered', 'needs_review', 'researched', 'qualified',
      'draft_ready', 'approved', 'contacted', 'replied', 'rejected', 'suppressed'
    )),
  notes text not null default '',
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create index if not exists idx_leads_stage on public.leads (stage);
create index if not exists idx_leads_category_location on public.leads (category, location);
create index if not exists idx_leads_normalized_name on public.leads (normalized_name);
create index if not exists idx_leads_created_at on public.leads (created_at desc);

-- Duplicate-prevention partial unique indexes
create unique index if not exists uq_leads_source_provider
  on public.leads (source_name, provider_id)
  where provider_id is not null and provider_id <> '';

create unique index if not exists uq_leads_name_domain
  on public.leads (normalized_name, domain)
  where domain is not null and domain <> '';

create unique index if not exists uq_leads_name_phone
  on public.leads (normalized_name, contact_phone)
  where contact_phone is not null and contact_phone <> '';

create unique index if not exists uq_leads_name_source_url
  on public.leads (normalized_name, source_url)
  where source_url is not null and source_url <> '';

-- 2. Lead sources (raw discovery provenance)
create table if not exists public.lead_sources (
  id uuid primary key default gen_random_uuid(),
  lead_id uuid references public.leads(id) on delete cascade,
  source_name text not null,
  source_url text not null default '',
  provider_id text,
  confidence numeric(4,3),
  raw_payload jsonb not null default '{}'::jsonb,
  retrieved_at timestamptz not null default timezone('utc', now()),
  created_at timestamptz not null default timezone('utc', now())
);

create index if not exists idx_lead_sources_lead_id on public.lead_sources (lead_id);

-- 3. Research runs & opportunities (reconciles research_notes + research_runs + opportunities)
create table if not exists public.research_runs (
  id uuid primary key default gen_random_uuid(),
  lead_id uuid not null references public.leads(id) on delete cascade,
  model text not null default '',
  prompt_version text not null default 'v1',
  inputs jsonb not null default '{}'::jsonb,
  verified_facts jsonb not null default '[]'::jsonb,
  hypotheses jsonb not null default '[]'::jsonb,
  opportunity_summary text not null default '',
  recommended_service text not null default '',
  confidence numeric(4,3),
  rubric_breakdown jsonb not null default '{}'::jsonb,
  score numeric(5,2),
  status text not null default 'completed'
    check (status in ('queued', 'completed', 'failed', 'needs_review')),
  created_at timestamptz not null default timezone('utc', now())
);

create index if not exists idx_research_runs_lead_id on public.research_runs (lead_id, created_at desc);

-- 4. Message drafts (reconciles outreach_drafts + message_drafts)
create table if not exists public.message_drafts (
  id uuid primary key default gen_random_uuid(),
  lead_id uuid not null references public.leads(id) on delete cascade,
  research_run_id uuid references public.research_runs(id) on delete set null,
  channel text not null default 'email' check (channel in ('email')),
  recipient text not null default '',
  subject text not null default '',
  body text not null,
  version integer not null default 1 check (version >= 1),
  evidence_summary text not null default '',
  status text not null default 'draft'
    check (status in ('draft', 'needs_review', 'approved', 'rejected', 'sent', 'failed')),
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create index if not exists idx_message_drafts_lead_id on public.message_drafts (lead_id, created_at desc);
create index if not exists idx_message_drafts_status on public.message_drafts (status);

-- 5. Approvals (exact-version, single-use, expiring safety gate)
create table if not exists public.approvals (
  id uuid primary key default gen_random_uuid(),
  draft_id uuid not null references public.message_drafts(id) on delete cascade,
  lead_id uuid not null references public.leads(id) on delete cascade,
  token_hash text not null unique,
  channel text not null default 'email',
  recipient text not null,
  approved_message_version integer not null check (approved_message_version >= 1),
  exact_subject_snapshot text not null default '',
  exact_body_snapshot text not null,
  status text not null default 'pending'
    check (status in ('pending', 'approved', 'rejected', 'expired', 'invalidated', 'consumed')),
  approver_type text check (approver_type in ('dashboard', 'telegram')),
  approver_id text,
  expires_at timestamptz not null,
  decided_at timestamptz,
  created_at timestamptz not null default timezone('utc', now())
);

create index if not exists idx_approvals_draft_id on public.approvals (draft_id, created_at desc);
create index if not exists idx_approvals_status on public.approvals (status, expires_at);

-- 6. Conversations
create table if not exists public.conversations (
  id uuid primary key default gen_random_uuid(),
  lead_id uuid not null unique references public.leads(id) on delete cascade,
  channel text not null default 'email',
  status text not null default 'open'
    check (status in (
      'open', 'awaiting_reply', 'replied', 'interested',
      'not_interested', 'opted_out', 'bounced', 'human_takeover', 'closed'
    )),
  last_intent text,
  ai_summary text not null default '',
  suggested_reply text not null default '',
  human_takeover boolean not null default false,
  last_message_at timestamptz,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

-- 7. Outbound messages (idempotent send log)
create table if not exists public.outbound_messages (
  id uuid primary key default gen_random_uuid(),
  lead_id uuid not null references public.leads(id) on delete cascade,
  conversation_id uuid references public.conversations(id) on delete set null,
  draft_id uuid not null references public.message_drafts(id) on delete restrict,
  approval_id uuid not null references public.approvals(id) on delete restrict,
  channel text not null default 'email',
  recipient text not null,
  subject text not null default '',
  body text not null,
  message_version integer not null,
  idempotency_key text not null unique,
  provider text not null default 'resend',
  provider_message_id text,
  delivery_status text not null default 'queued'
    check (delivery_status in ('queued', 'sent', 'delivered', 'bounced', 'failed')),
  error_detail text,
  sent_at timestamptz,
  created_at timestamptz not null default timezone('utc', now())
);

create index if not exists idx_outbound_messages_lead_id on public.outbound_messages (lead_id, created_at desc);

-- 8. Inbound messages (idempotent webhook/reply log)
create table if not exists public.inbound_messages (
  id uuid primary key default gen_random_uuid(),
  lead_id uuid references public.leads(id) on delete set null,
  conversation_id uuid references public.conversations(id) on delete set null,
  channel text not null default 'email',
  sender text not null,
  recipient text not null default '',
  subject text not null default '',
  body text not null default '',
  provider_event_id text not null unique,
  intent text,
  classification_confidence numeric(4,3),
  raw_payload jsonb not null default '{}'::jsonb,
  received_at timestamptz not null default timezone('utc', now()),
  created_at timestamptz not null default timezone('utc', now())
);

-- 9. Suppression list
create table if not exists public.suppression_list (
  id uuid primary key default gen_random_uuid(),
  lead_id uuid references public.leads(id) on delete set null,
  channel text not null default 'email',
  identifier text not null,
  reason text not null check (reason in ('opt_out', 'bounce', 'declined', 'manual')),
  source_event_id text,
  created_at timestamptz not null default timezone('utc', now()),
  unique (channel, identifier)
);

-- 10. Durable agent tasks / notification outbox
create table if not exists public.agent_tasks (
  id uuid primary key default gen_random_uuid(),
  task_type text not null,
  lead_id uuid references public.leads(id) on delete set null,
  payload jsonb not null default '{}'::jsonb,
  status text not null default 'queued'
    check (status in ('queued', 'processing', 'completed', 'retryable_failed', 'permanently_failed', 'cancelled')),
  idempotency_key text not null unique,
  lease_owner text,
  lease_expires_at timestamptz,
  attempt_count integer not null default 0,
  max_attempts integer not null default 3,
  next_run_at timestamptz not null default timezone('utc', now()),
  last_error text,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create index if not exists idx_agent_tasks_due
  on public.agent_tasks (status, next_run_at)
  where status in ('queued', 'retryable_failed', 'processing');

-- 11. Follow-up schedules (inactive until Phase 7 reply gate passes)
create table if not exists public.follow_up_schedules (
  id uuid primary key default gen_random_uuid(),
  lead_id uuid not null references public.leads(id) on delete cascade,
  conversation_id uuid references public.conversations(id) on delete cascade,
  step_number integer not null default 1 check (step_number >= 1),
  due_at timestamptz not null,
  status text not null default 'scheduled'
    check (status in ('scheduled', 'approval_pending', 'approved', 'sent', 'cancelled', 'suppressed')),
  cancellation_reason text,
  idempotency_key text not null unique,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

-- 12. Audit logs (reconciles activity_logs + audit_logs)
create table if not exists public.audit_logs (
  id uuid primary key default gen_random_uuid(),
  actor_type text not null check (actor_type in ('owner', 'telegram', 'system', 'webhook')),
  actor_id text not null,
  action text not null,
  entity_type text not null,
  entity_id text not null,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default timezone('utc', now())
);

create index if not exists idx_audit_logs_created_at on public.audit_logs (created_at desc);
create index if not exists idx_audit_logs_entity on public.audit_logs (entity_type, entity_id);

-- 13. Application settings (reconciles app_settings + settings)
create table if not exists public.app_settings (
  key text primary key,
  value jsonb not null default '{}'::jsonb,
  updated_by text not null default 'system',
  updated_at timestamptz not null default timezone('utc', now())
);

-- Enable Row Level Security on every table (default deny to anon/authenticated browser keys)
alter table public.leads enable row level security;
alter table public.lead_sources enable row level security;
alter table public.research_runs enable row level security;
alter table public.message_drafts enable row level security;
alter table public.approvals enable row level security;
alter table public.conversations enable row level security;
alter table public.outbound_messages enable row level security;
alter table public.inbound_messages enable row level security;
alter table public.suppression_list enable row level security;
alter table public.agent_tasks enable row level security;
alter table public.follow_up_schedules enable row level security;
alter table public.audit_logs enable row level security;
alter table public.app_settings enable row level security;
