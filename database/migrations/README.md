# Database Migrations

## Applying Phase 2 Schema to Supabase

1. Open your Supabase project's **SQL Editor** (do this separately for dev and prod projects).
2. Run [001_initial_schema.sql](file:///C:/Users/USER/OneDrive/Desktop/relay/database/migrations/001_initial_schema.sql).
3. Verify in **Authentication -> Policies** (or Database -> Tables) that **Row Level Security (RLS)** is enabled on all 13 tables (`leads`, `lead_sources`, `research_runs`, `message_drafts`, `approvals`, `conversations`, `outbound_messages`, `inbound_messages`, `suppression_list`, `agent_tasks`, `follow_up_schedules`, `audit_logs`, `app_settings`) with zero public `anon` policies.
4. Set `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` in `backend/.env` (local) or Render environment variables (production). Never expose `SUPABASE_SERVICE_ROLE_KEY` to `frontend/`.
