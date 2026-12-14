-- Relay Gmail reply sync (Stage 2): cursor, atomic lease, thread correlation, indexes.
-- Run after 001-005. Only the service role may access these tables.

alter table public.gmail_connections
  add column if not exists history_id text;
alter table public.gmail_connections
  add column if not exists last_synced_at timestamptz;
alter table public.gmail_connections
  add column if not exists sync_lease_owner text;
alter table public.gmail_connections
  add column if not exists sync_lease_expires_at timestamptz;

alter table public.outbound_messages
  add column if not exists rfc_message_id text;

create table if not exists public.gmail_thread_links (
  thread_id text primary key,
  lead_id uuid not null references public.leads(id) on delete cascade,
  conversation_id uuid references public.conversations(id) on delete set null,
  created_at timestamptz not null default now()
);

alter table public.gmail_thread_links enable row level security;
grant select, insert, update, delete on public.gmail_thread_links to service_role;

create index if not exists idx_inbound_messages_lead_received
  on public.inbound_messages (lead_id, received_at desc);
create index if not exists idx_outbound_messages_rfc_message_id
  on public.outbound_messages (rfc_message_id)
  where rfc_message_id is not null;
