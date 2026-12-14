-- Relay Gmail OAuth single-use state nonces (replay protection).
-- Only hashes of state tokens are stored. Run after 001-004.

create table if not exists public.gmail_oauth_states (
  state_hash text primary key,
  created_at timestamptz not null default now(),
  expires_at timestamptz not null,
  consumed_at timestamptz
);

alter table public.gmail_oauth_states enable row level security;

grant select, insert, update, delete on public.gmail_oauth_states to service_role;
