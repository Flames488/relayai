from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS = [
    ROOT / "database" / "migrations" / "001_initial_schema.sql",
    ROOT / "database" / "migrations" / "002_used_recovery_codes.sql",
    ROOT / "database" / "migrations" / "003_service_role_grants.sql",
]


def _sql() -> str:
    return "\n".join(path.read_text(encoding="utf-8") for path in MIGRATIONS)


def test_every_table_has_row_level_security_and_no_browser_policies() -> None:
    sql = _sql().lower()
    tables = set(
        re.findall(r"create table if not exists public\.([a-z0-9_]+)", sql)
    )
    rls_tables = set(
        re.findall(r"alter table public\.([a-z0-9_]+) enable row level security", sql)
    )

    expected = {
        "leads",
        "lead_sources",
        "research_runs",
        "message_drafts",
        "approvals",
        "conversations",
        "outbound_messages",
        "inbound_messages",
        "suppression_list",
        "agent_tasks",
        "follow_up_schedules",
        "audit_logs",
        "app_settings",
        "used_recovery_codes",
    }
    assert expected <= tables
    assert tables == rls_tables
    assert "create policy" not in sql


def test_idempotency_and_recovery_constraints_exist() -> None:
    sql = _sql().lower()
    assert "provider_event_id text not null unique" in sql
    assert "idempotency_key text not null unique" in sql
    assert "token_hash text not null unique" in sql
    assert "code_hash text primary key" in sql
    assert (
        "grant select, insert, update, delete on all tables in schema public to service_role"
        in sql
    )
