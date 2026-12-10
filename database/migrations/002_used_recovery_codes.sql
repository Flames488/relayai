-- Durable single-use recovery-code consumption.
-- Run after 001_initial_schema.sql.

create table if not exists public.used_recovery_codes (
  code_hash text primary key,
  consumed_at timestamptz not null default timezone('utc', now())
);

alter table public.used_recovery_codes enable row level security;
-- No anon/authenticated policies: only the backend service role may access this table.
