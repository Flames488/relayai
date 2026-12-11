-- Supabase roles need table privileges even when RLS is enabled.
-- Run after 001 and 002 on both new and existing projects.

grant usage on schema public to service_role;

grant select, insert, update, delete on all tables in schema public to service_role;
grant usage, select on all sequences in schema public to service_role;

alter default privileges in schema public
  grant select, insert, update, delete on tables to service_role;
alter default privileges in schema public
  grant usage, select on sequences to service_role;

-- Deliberately no grants to anon/authenticated: browser keys remain default-deny.
