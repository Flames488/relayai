-- Relay Gmail integration — Stage 1: OAuth connection + encrypted refresh token.
-- Singleton row (id = 'owner'). Run after 001-003. Only the service role may access it.

create table if not exists public.gmail_connections (
  id text primary key,
  account_email text not null default '',
  refresh_token_encrypted text not null,
  scopes text not null default '',
  status text not null default 'connected'
    check (status in ('connected', 'needs_reauth', 'disconnected')),
  connected_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

alter table public.gmail_connections enable row level security;

grant select, insert, update, delete on public.gmail_connections to service_role;
