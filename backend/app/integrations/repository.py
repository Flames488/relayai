from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Lock
from typing import Any, Protocol

import httpx

from app.core.config import Settings
from app.services.normalization import (
    extract_domain,
    normalize_business_name,
    normalize_email,
    normalize_phone,
    normalize_url,
)


class RepositoryError(Exception):
    """Base error for repository operations."""


class NotFoundError(RepositoryError):
    """Raised when a requested record does not exist."""


class ConflictError(RepositoryError):
    """Raised on state or approval conflicts."""


class DuplicateLeadError(ConflictError):
    """Raised when a lead matches an existing record."""

    def __init__(self, existing_lead_id: str, match_reason: str) -> None:
        super().__init__(f"Duplicate lead detected ({match_reason}).")
        self.existing_lead_id = existing_lead_id
        self.match_reason = match_reason


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _utc_iso(dt: datetime | None = None) -> str:
    return (dt or _utc_now()).isoformat()


def _parse_iso(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


class RelayRepository(Protocol):
    def list_leads(
        self,
        *,
        q: str = "",
        stage: str | None = None,
        category: str | None = None,
        location: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]: ...

    def get_lead(self, lead_id: str) -> dict[str, Any]: ...
    def create_lead(self, data: dict[str, Any], *, actor_id: str) -> dict[str, Any]: ...
    def update_lead(self, lead_id: str, data: dict[str, Any], *, actor_id: str) -> dict[str, Any]: ...

    def list_drafts(
        self, *, lead_id: str | None = None, status: str | None = None, limit: int = 50
    ) -> list[dict[str, Any]]: ...
    def get_draft(self, draft_id: str) -> dict[str, Any]: ...
    def create_draft(self, data: dict[str, Any], *, actor_id: str) -> dict[str, Any]: ...
    def update_draft(self, draft_id: str, data: dict[str, Any], *, actor_id: str) -> dict[str, Any]: ...

    def list_approvals(
        self, *, lead_id: str | None = None, status: str | None = None, limit: int = 50
    ) -> list[dict[str, Any]]: ...
    def create_approval(
        self, *, draft_id: str, expires_in_minutes: int, actor_id: str
    ) -> dict[str, Any]: ...
    def decide_approval(
        self,
        *,
        approval_id: str,
        decision: str,
        approver_type: str,
        approver_id: str,
    ) -> dict[str, Any]: ...

    def create_research_run(self, data: dict[str, Any], *, actor_id: str) -> dict[str, Any]: ...
    def list_research_runs(self, *, lead_id: str, limit: int = 20) -> list[dict[str, Any]]: ...

    def find_lead_by_email(self, email: str) -> dict[str, Any] | None: ...
    def get_or_create_conversation(self, *, lead_id: str, channel: str = "email") -> dict[str, Any]: ...
    def get_conversation(self, lead_id: str) -> dict[str, Any] | None: ...
    def record_inbound_message(
        self, data: dict[str, Any], *, actor_id: str
    ) -> dict[str, Any]: ...
    def list_inbound_messages(
        self, *, lead_id: str, limit: int = 50
    ) -> list[dict[str, Any]]: ...
    def add_suppression(
        self,
        *,
        channel: str,
        identifier: str,
        reason: str,
        lead_id: str | None,
        source_event_id: str | None,
        actor_id: str,
    ) -> bool: ...
    def has_sent_outbound(self, lead_id: str) -> bool: ...
    def list_followup_schedules(
        self, *, lead_id: str, limit: int = 20
    ) -> list[dict[str, Any]]: ...
    def create_followup_schedule(
        self, data: dict[str, Any], *, actor_id: str
    ) -> dict[str, Any]: ...
    def cancel_followup_schedule(
        self, schedule_id: str, *, reason: str, actor_id: str
    ) -> dict[str, Any]: ...
    def count_active_followups(self, lead_id: str) -> int: ...
    def cancel_followups_for_lead(self, *, lead_id: str, reason: str) -> int: ...
    def update_conversation(
        self,
        *,
        conversation_id: str,
        status: str,
        last_intent: str | None,
        last_message_at: str | None,
        actor_id: str,
    ) -> dict[str, Any]: ...
    def update_conversation_analysis(
        self,
        *,
        conversation_id: str,
        ai_summary: str,
        suggested_reply: str,
        actor_id: str,
    ) -> dict[str, Any]: ...
    def list_conversations(self, *, limit: int = 50) -> list[dict[str, Any]]: ...
    def get_metrics(self) -> dict[str, int]: ...
    def get_source_performance(self) -> list[dict[str, Any]]: ...
    def list_agent_tasks(self, *, limit: int = 50) -> list[dict[str, Any]]: ...
    def agent_task_summary(self) -> dict[str, int]: ...

    def get_approval(self, approval_id: str) -> dict[str, Any]: ...
    def consume_approval(self, approval_id: str, *, actor_id: str) -> dict[str, Any]: ...
    def mark_draft_sent(self, draft_id: str, *, actor_id: str) -> dict[str, Any]: ...
    def get_outbound_by_idempotency_key(self, key: str) -> dict[str, Any] | None: ...
    def create_outbound_message(self, data: dict[str, Any], *, actor_id: str) -> dict[str, Any]: ...
    def update_outbound_message(
        self,
        outbound_id: str,
        *,
        delivery_status: str,
        provider_message_id: str | None,
        error_detail: str | None,
        sent_at: str | None,
        actor_id: str,
    ) -> dict[str, Any]: ...
    def count_outbound_sent_since(self, since_iso: str) -> int: ...
    def set_outbound_rfc_message_id(
        self, outbound_id: str, rfc_message_id: str
    ) -> None: ...

    def is_recovery_code_used(self, code_hash: str) -> bool: ...
    def consume_recovery_code(self, code_hash: str, *, actor_id: str) -> bool: ...

    def is_suppressed(self, *, channel: str, identifier: str) -> bool: ...
    def list_audit_logs(
        self,
        *,
        entity_type: str | None = None,
        entity_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]: ...
    def write_audit_log(
        self,
        *,
        actor_type: str,
        actor_id: str,
        action: str,
        entity_type: str,
        entity_id: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]: ...

    def list_settings(self) -> list[dict[str, Any]]: ...
    def upsert_setting(self, *, key: str, value: dict[str, Any], updated_by: str) -> dict[str, Any]: ...
    def get_gmail_connection(self) -> dict[str, Any] | None: ...
    def upsert_gmail_connection(
        self, data: dict[str, Any], *, actor_id: str
    ) -> dict[str, Any]: ...
    def create_gmail_oauth_state(
        self, *, state_hash: str, expires_at: str
    ) -> dict[str, Any]: ...
    def consume_gmail_oauth_state(self, *, state_hash: str, now_iso: str) -> bool: ...

    def acquire_gmail_sync_lease(
        self, *, owner: str, now_iso: str, lease_expires_at: str
    ) -> bool: ...
    def release_gmail_sync_lease(self, *, owner: str) -> None: ...
    def update_gmail_sync_state(
        self, *, history_id: str, last_synced_at: str, owner: str
    ) -> bool: ...
    def set_gmail_connection_status(
        self, *, status_value: str, actor_id: str
    ) -> None: ...
    def get_gmail_thread_link(self, thread_id: str) -> dict[str, Any] | None: ...
    def save_gmail_thread_link(
        self, *, thread_id: str, lead_id: str, conversation_id: str | None
    ) -> dict[str, Any]: ...
    def find_lead_id_by_rfc_message_id(self, message_id: str) -> str | None: ...
    def list_outbound_messages_for_lead(
        self, lead_id: str, limit: int = 20
    ) -> list[dict[str, Any]]: ...
    def is_system_paused(self) -> bool: ...
    def set_system_paused(
        self, *, paused: bool, reason: str, actor_id: str
    ) -> dict[str, Any]: ...

    def enqueue_task(
        self,
        *,
        task_type: str,
        idempotency_key: str,
        payload: dict[str, Any],
        lead_id: str | None = None,
        max_attempts: int = 3,
    ) -> dict[str, Any]: ...
    def claim_due_tasks(
        self, *, worker_id: str, limit: int = 10, lease_seconds: int = 60
    ) -> list[dict[str, Any]]: ...
    def complete_task(self, *, task_id: str, worker_id: str) -> dict[str, Any]: ...
    def fail_task(self, *, task_id: str, worker_id: str, error: str) -> dict[str, Any]: ...
    def cancel_task(self, *, task_id: str, reason: str) -> dict[str, Any]: ...


def _prepare_lead_fields(data: dict[str, Any], existing: dict[str, Any] | None = None) -> dict[str, Any]:
    merged = dict(existing or {})
    merged.update({k: v for k, v in data.items() if v is not None})

    business_name = str(merged["business_name"]).strip()
    website_url = normalize_url(merged.get("website_url"))
    source_url = normalize_url(merged.get("source_url"))
    contact_phone = normalize_phone(merged.get("contact_phone"))
    contact_email = normalize_email(merged.get("contact_email"))
    provider_id = (str(merged["provider_id"]).strip() or None) if merged.get("provider_id") else None

    return {
        "business_name": business_name,
        "normalized_name": normalize_business_name(business_name),
        "category": str(merged.get("category", "")).strip(),
        "location": str(merged.get("location", "")).strip(),
        "source_name": str(merged.get("source_name", "manual")).strip() or "manual",
        "source_url": source_url,
        "provider_id": provider_id,
        "contact_channel": str(merged.get("contact_channel", "email")),
        "contact_email": contact_email,
        "contact_phone": contact_phone,
        "website_url": website_url,
        "domain": extract_domain(website_url),
        "website_status": merged.get("website_status", "unknown"),
        "evidence": list(merged.get("evidence", [])),
        "score": merged.get("score"),
        "stage": merged.get("stage", "discovered"),
        "notes": str(merged.get("notes", "")),
    }


class SqliteDevRepository:
    """Development-only durable SQLite repository matching the Supabase schema."""

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path
        self._lock = Lock()
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS leads (
                  id TEXT PRIMARY KEY,
                  business_name TEXT NOT NULL,
                  normalized_name TEXT NOT NULL,
                  category TEXT NOT NULL DEFAULT '',
                  location TEXT NOT NULL DEFAULT '',
                  source_name TEXT NOT NULL DEFAULT 'manual',
                  source_url TEXT,
                  provider_id TEXT,
                  contact_channel TEXT NOT NULL DEFAULT 'email',
                  contact_email TEXT,
                  contact_phone TEXT,
                  website_url TEXT,
                  domain TEXT,
                  website_status TEXT NOT NULL DEFAULT 'unknown',
                  evidence TEXT NOT NULL DEFAULT '[]',
                  score REAL,
                  stage TEXT NOT NULL DEFAULT 'discovered',
                  notes TEXT NOT NULL DEFAULT '',
                  created_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS uq_leads_source_provider
                  ON leads (source_name, provider_id)
                  WHERE provider_id IS NOT NULL AND provider_id <> '';
                CREATE UNIQUE INDEX IF NOT EXISTS uq_leads_name_domain
                  ON leads (normalized_name, domain)
                  WHERE domain IS NOT NULL AND domain <> '';
                CREATE UNIQUE INDEX IF NOT EXISTS uq_leads_name_phone
                  ON leads (normalized_name, contact_phone)
                  WHERE contact_phone IS NOT NULL AND contact_phone <> '';
                CREATE UNIQUE INDEX IF NOT EXISTS uq_leads_name_source_url
                  ON leads (normalized_name, source_url)
                  WHERE source_url IS NOT NULL AND source_url <> '';

                CREATE TABLE IF NOT EXISTS message_drafts (
                  id TEXT PRIMARY KEY,
                  lead_id TEXT NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
                  research_run_id TEXT,
                  channel TEXT NOT NULL DEFAULT 'email',
                  recipient TEXT NOT NULL DEFAULT '',
                  subject TEXT NOT NULL DEFAULT '',
                  body TEXT NOT NULL,
                  version INTEGER NOT NULL DEFAULT 1,
                  evidence_summary TEXT NOT NULL DEFAULT '',
                  status TEXT NOT NULL DEFAULT 'draft',
                  created_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS research_runs (
                  id TEXT PRIMARY KEY,
                  lead_id TEXT NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
                  model TEXT NOT NULL DEFAULT '',
                  prompt_version TEXT NOT NULL DEFAULT 'v1',
                  inputs TEXT NOT NULL DEFAULT '{}',
                  verified_facts TEXT NOT NULL DEFAULT '[]',
                  hypotheses TEXT NOT NULL DEFAULT '[]',
                  opportunity_summary TEXT NOT NULL DEFAULT '',
                  recommended_service TEXT NOT NULL DEFAULT '',
                  confidence REAL,
                  rubric_breakdown TEXT NOT NULL DEFAULT '{}',
                  score REAL,
                  status TEXT NOT NULL DEFAULT 'completed',
                  created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS approvals (
                  id TEXT PRIMARY KEY,
                  draft_id TEXT NOT NULL REFERENCES message_drafts(id) ON DELETE CASCADE,
                  lead_id TEXT NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
                  token_hash TEXT NOT NULL UNIQUE,
                  channel TEXT NOT NULL DEFAULT 'email',
                  recipient TEXT NOT NULL,
                  approved_message_version INTEGER NOT NULL,
                  exact_subject_snapshot TEXT NOT NULL DEFAULT '',
                  exact_body_snapshot TEXT NOT NULL,
                  status TEXT NOT NULL DEFAULT 'pending',
                  approver_type TEXT,
                  approver_id TEXT,
                  expires_at TEXT NOT NULL,
                  decided_at TEXT,
                  created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS outbound_messages (
                  id TEXT PRIMARY KEY,
                  lead_id TEXT NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
                  conversation_id TEXT,
                  draft_id TEXT NOT NULL REFERENCES message_drafts(id) ON DELETE RESTRICT,
                  approval_id TEXT NOT NULL REFERENCES approvals(id) ON DELETE RESTRICT,
                  channel TEXT NOT NULL DEFAULT 'email',
                  recipient TEXT NOT NULL,
                  subject TEXT NOT NULL DEFAULT '',
                  body TEXT NOT NULL,
                  message_version INTEGER NOT NULL,
                  idempotency_key TEXT NOT NULL UNIQUE,
                  provider TEXT NOT NULL DEFAULT 'resend',
                  provider_message_id TEXT,
                  delivery_status TEXT NOT NULL DEFAULT 'queued',
                  error_detail TEXT,
                  sent_at TEXT,
                  rfc_message_id TEXT,
                  created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS conversations (
                  id TEXT PRIMARY KEY,
                  lead_id TEXT NOT NULL UNIQUE REFERENCES leads(id) ON DELETE CASCADE,
                  channel TEXT NOT NULL DEFAULT 'email',
                  status TEXT NOT NULL DEFAULT 'open',
                  last_intent TEXT,
                  ai_summary TEXT NOT NULL DEFAULT '',
                  suggested_reply TEXT NOT NULL DEFAULT '',
                  human_takeover INTEGER NOT NULL DEFAULT 0,
                  last_message_at TEXT,
                  created_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS inbound_messages (
                  id TEXT PRIMARY KEY,
                  lead_id TEXT REFERENCES leads(id) ON DELETE SET NULL,
                  conversation_id TEXT REFERENCES conversations(id) ON DELETE SET NULL,
                  channel TEXT NOT NULL DEFAULT 'email',
                  sender TEXT NOT NULL,
                  recipient TEXT NOT NULL DEFAULT '',
                  subject TEXT NOT NULL DEFAULT '',
                  body TEXT NOT NULL DEFAULT '',
                  provider_event_id TEXT NOT NULL UNIQUE,
                  intent TEXT,
                  classification_confidence REAL,
                  raw_payload TEXT NOT NULL DEFAULT '{}',
                  received_at TEXT NOT NULL,
                  created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS follow_up_schedules (
                  id TEXT PRIMARY KEY,
                  lead_id TEXT NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
                  conversation_id TEXT REFERENCES conversations(id) ON DELETE CASCADE,
                  step_number INTEGER NOT NULL DEFAULT 1,
                  due_at TEXT NOT NULL,
                  status TEXT NOT NULL DEFAULT 'scheduled',
                  cancellation_reason TEXT,
                  idempotency_key TEXT NOT NULL UNIQUE,
                  created_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS suppression_list (
                  id TEXT PRIMARY KEY,
                  lead_id TEXT REFERENCES leads(id) ON DELETE SET NULL,
                  channel TEXT NOT NULL DEFAULT 'email',
                  identifier TEXT NOT NULL,
                  reason TEXT NOT NULL,
                  source_event_id TEXT,
                  created_at TEXT NOT NULL,
                  UNIQUE (channel, identifier)
                );

                CREATE TABLE IF NOT EXISTS agent_tasks (
                  id TEXT PRIMARY KEY,
                  task_type TEXT NOT NULL,
                  lead_id TEXT REFERENCES leads(id) ON DELETE SET NULL,
                  payload TEXT NOT NULL DEFAULT '{}',
                  status TEXT NOT NULL DEFAULT 'queued',
                  idempotency_key TEXT NOT NULL UNIQUE,
                  lease_owner TEXT,
                  lease_expires_at TEXT,
                  attempt_count INTEGER NOT NULL DEFAULT 0,
                  max_attempts INTEGER NOT NULL DEFAULT 3,
                  next_run_at TEXT NOT NULL,
                  last_error TEXT,
                  created_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS used_recovery_codes (
                  code_hash TEXT PRIMARY KEY,
                  consumed_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS audit_logs (
                  id TEXT PRIMARY KEY,
                  actor_type TEXT NOT NULL,
                  actor_id TEXT NOT NULL,
                  action TEXT NOT NULL,
                  entity_type TEXT NOT NULL,
                  entity_id TEXT NOT NULL,
                  metadata TEXT NOT NULL DEFAULT '{}',
                  created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS app_settings (
                  key TEXT PRIMARY KEY,
                  value TEXT NOT NULL DEFAULT '{}',
                  updated_by TEXT NOT NULL,
                  updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS gmail_connections (
                  id TEXT PRIMARY KEY,
                  account_email TEXT NOT NULL DEFAULT '',
                  refresh_token_encrypted TEXT NOT NULL,
                  scopes TEXT NOT NULL DEFAULT '',
                  status TEXT NOT NULL DEFAULT 'connected',
                  connected_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL,
                  history_id TEXT,
                  last_synced_at TEXT,
                  sync_lease_owner TEXT,
                  sync_lease_expires_at TEXT
                );

                CREATE TABLE IF NOT EXISTS gmail_thread_links (
                  thread_id TEXT PRIMARY KEY,
                  lead_id TEXT NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
                  conversation_id TEXT REFERENCES conversations(id) ON DELETE SET NULL,
                  created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS gmail_oauth_states (
                  state_hash TEXT PRIMARY KEY,
                  created_at TEXT NOT NULL,
                  expires_at TEXT NOT NULL,
                  consumed_at TEXT
                );
                """
            )
            for table, column, decl in (
                ("gmail_connections", "history_id", "TEXT"),
                ("gmail_connections", "last_synced_at", "TEXT"),
                ("gmail_connections", "sync_lease_owner", "TEXT"),
                ("gmail_connections", "sync_lease_expires_at", "TEXT"),
                ("outbound_messages", "rfc_message_id", "TEXT"),
            ):
                columns = {
                    row[1] for row in self._conn.execute(f"PRAGMA table_info({table})").fetchall()
                }
                if column not in columns:
                    self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
            self._conn.commit()

    @staticmethod
    def _row_to_lead(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["evidence"] = json.loads(d.get("evidence") or "[]")
        return d

    @staticmethod
    def _row_to_task(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["payload"] = json.loads(d.get("payload") or "{}")
        return d

    @staticmethod
    def _row_to_research(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        for key in ("inputs", "rubric_breakdown"):
            d[key] = json.loads(d.get(key) or "{}")
        for key in ("verified_facts", "hypotheses"):
            d[key] = json.loads(d.get(key) or "[]")
        return d

    @staticmethod
    def _row_to_inbound(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["raw_payload"] = json.loads(d.get("raw_payload") or "{}")
        return d

    def _find_duplicate_lead(
        self, fields: dict[str, Any], *, exclude_lead_id: str | None = None
    ) -> tuple[str, str] | None:
        checks: list[tuple[str, str, tuple[Any, ...]]] = []
        if fields.get("provider_id"):
            checks.append(
                (
                    "provider_id",
                    "SELECT id FROM leads WHERE source_name = ? AND provider_id = ?",
                    (fields["source_name"], fields["provider_id"]),
                )
            )
        if fields.get("domain"):
            checks.append(
                (
                    "normalized_name+domain",
                    "SELECT id FROM leads WHERE normalized_name = ? AND domain = ?",
                    (fields["normalized_name"], fields["domain"]),
                )
            )
        if fields.get("contact_phone"):
            checks.append(
                (
                    "normalized_name+contact_phone",
                    "SELECT id FROM leads WHERE normalized_name = ? AND contact_phone = ?",
                    (fields["normalized_name"], fields["contact_phone"]),
                )
            )
        if fields.get("source_url"):
            checks.append(
                (
                    "normalized_name+source_url",
                    "SELECT id FROM leads WHERE normalized_name = ? AND source_url = ?",
                    (fields["normalized_name"], fields["source_url"]),
                )
            )

        for reason, sql, params in checks:
            row = self._conn.execute(sql, params).fetchone()
            if row and row["id"] != exclude_lead_id:
                return row["id"], reason
        return None

    def _insert_audit_unlocked(
        self,
        *,
        actor_type: str,
        actor_id: str,
        action: str,
        entity_type: str,
        entity_id: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        record = {
            "id": str(uuid.uuid4()),
            "actor_type": actor_type,
            "actor_id": actor_id,
            "action": action,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "metadata": metadata or {},
            "created_at": _utc_iso(),
        }
        self._conn.execute(
            """
            INSERT INTO audit_logs (
              id, actor_type, actor_id, action, entity_type, entity_id, metadata, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record["id"],
                record["actor_type"],
                record["actor_id"],
                record["action"],
                record["entity_type"],
                record["entity_id"],
                json.dumps(record["metadata"]),
                record["created_at"],
            ),
        )
        return record

    def list_leads(
        self,
        *,
        q: str = "",
        stage: str | None = None,
        category: str | None = None,
        location: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        where: list[str] = []
        params: list[Any] = []
        if q.strip():
            like = f"%{q.strip().lower()}%"
            where.append(
                "(lower(business_name) LIKE ? OR lower(category) LIKE ? "
                "OR lower(location) LIKE ? OR lower(coalesce(domain,'')) LIKE ?)"
            )
            params.extend([like, like, like, like])
        if stage:
            where.append("stage = ?")
            params.append(stage)
        if category:
            where.append("lower(category) = ?")
            params.append(category.strip().lower())
        if location:
            where.append("lower(location) LIKE ?")
            params.append(f"%{location.strip().lower()}%")

        clause = f"WHERE {' AND '.join(where)}" if where else ""
        with self._lock:
            total = int(self._conn.execute(f"SELECT COUNT(*) FROM leads {clause}", params).fetchone()[0])
            rows = self._conn.execute(
                f"SELECT * FROM leads {clause} ORDER BY created_at DESC LIMIT ? OFFSET ?",
                [*params, limit, offset],
            ).fetchall()
            return [self._row_to_lead(r) for r in rows], total

    def get_lead(self, lead_id: str) -> dict[str, Any]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
            if not row:
                raise NotFoundError("Lead not found.")
            return self._row_to_lead(row)

    def create_lead(self, data: dict[str, Any], *, actor_id: str) -> dict[str, Any]:
        fields = _prepare_lead_fields(data)
        now = _utc_iso()
        lead_id = str(uuid.uuid4())
        with self._lock:
            dup = self._find_duplicate_lead(fields)
            if dup:
                raise DuplicateLeadError(dup[0], dup[1])
            try:
                self._conn.execute(
                    """
                    INSERT INTO leads (
                      id, business_name, normalized_name, category, location, source_name,
                      source_url, provider_id, contact_channel, contact_email, contact_phone,
                      website_url, domain, website_status, evidence, score, stage, notes,
                      created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        lead_id,
                        fields["business_name"],
                        fields["normalized_name"],
                        fields["category"],
                        fields["location"],
                        fields["source_name"],
                        fields["source_url"],
                        fields["provider_id"],
                        fields["contact_channel"],
                        fields["contact_email"],
                        fields["contact_phone"],
                        fields["website_url"],
                        fields["domain"],
                        fields["website_status"],
                        json.dumps(fields["evidence"]),
                        fields["score"],
                        fields["stage"],
                        fields["notes"],
                        now,
                        now,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise DuplicateLeadError("unknown", "unique_constraint") from exc
            self._insert_audit_unlocked(
                actor_type="owner",
                actor_id=actor_id,
                action="lead.created",
                entity_type="lead",
                entity_id=lead_id,
                metadata={"business_name": fields["business_name"], "stage": fields["stage"]},
            )
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
            return self._row_to_lead(row)

    def update_lead(self, lead_id: str, data: dict[str, Any], *, actor_id: str) -> dict[str, Any]:
        with self._lock:
            existing_row = self._conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
            if not existing_row:
                raise NotFoundError("Lead not found.")
            existing = self._row_to_lead(existing_row)
            fields = _prepare_lead_fields(data, existing=existing)
            dup = self._find_duplicate_lead(fields, exclude_lead_id=lead_id)
            if dup:
                raise DuplicateLeadError(dup[0], dup[1])
            now = _utc_iso()
            try:
                self._conn.execute(
                    """
                    UPDATE leads SET
                      business_name = ?, normalized_name = ?, category = ?, location = ?,
                      source_url = ?, contact_email = ?, contact_phone = ?, website_url = ?,
                      domain = ?, website_status = ?, evidence = ?, score = ?, stage = ?,
                      notes = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        fields["business_name"],
                        fields["normalized_name"],
                        fields["category"],
                        fields["location"],
                        fields["source_url"],
                        fields["contact_email"],
                        fields["contact_phone"],
                        fields["website_url"],
                        fields["domain"],
                        fields["website_status"],
                        json.dumps(fields["evidence"]),
                        fields["score"],
                        fields["stage"],
                        fields["notes"],
                        now,
                        lead_id,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise DuplicateLeadError("unknown", "unique_constraint") from exc
            self._insert_audit_unlocked(
                actor_type="owner",
                actor_id=actor_id,
                action="lead.updated",
                entity_type="lead",
                entity_id=lead_id,
                metadata={"changed_fields": sorted(data.keys()), "stage": fields["stage"]},
            )
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
            return self._row_to_lead(row)

    def list_drafts(
        self, *, lead_id: str | None = None, status: str | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        where: list[str] = []
        params: list[Any] = []
        if lead_id:
            where.append("lead_id = ?")
            params.append(lead_id)
        if status:
            where.append("status = ?")
            params.append(status)
        clause = f"WHERE {' AND '.join(where)}" if where else ""
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM message_drafts {clause} ORDER BY created_at DESC LIMIT ?",
                [*params, limit],
            ).fetchall()
            return [dict(r) for r in rows]

    def get_draft(self, draft_id: str) -> dict[str, Any]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM message_drafts WHERE id = ?", (draft_id,)).fetchone()
            if not row:
                raise NotFoundError("Draft not found.")
            return dict(row)

    def create_draft(self, data: dict[str, Any], *, actor_id: str) -> dict[str, Any]:
        now = _utc_iso()
        draft_id = str(uuid.uuid4())
        recipient = normalize_email(data["recipient"]) or data["recipient"].strip().lower()
        with self._lock:
            lead = self._conn.execute("SELECT id FROM leads WHERE id = ?", (data["lead_id"],)).fetchone()
            if not lead:
                raise NotFoundError("Lead not found.")
            self._conn.execute(
                """
                INSERT INTO message_drafts (
                  id, lead_id, research_run_id, channel, recipient, subject, body,
                  version, evidence_summary, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, 'needs_review', ?, ?)
                """,
                (
                    draft_id,
                    data["lead_id"],
                    None,
                    data.get("channel", "email"),
                    recipient,
                    data.get("subject", "").strip(),
                    data["body"].strip(),
                    data.get("evidence_summary", "").strip(),
                    now,
                    now,
                ),
            )
            self._insert_audit_unlocked(
                actor_type="owner",
                actor_id=actor_id,
                action="draft.created",
                entity_type="draft",
                entity_id=draft_id,
                metadata={"lead_id": data["lead_id"], "version": 1},
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM message_drafts WHERE id = ?", (draft_id,)
            ).fetchone()
            return dict(row)

    def update_draft(self, draft_id: str, data: dict[str, Any], *, actor_id: str) -> dict[str, Any]:
        now = _utc_iso()
        with self._lock:
            row = self._conn.execute("SELECT * FROM message_drafts WHERE id = ?", (draft_id,)).fetchone()
            if not row:
                raise NotFoundError("Draft not found.")
            existing = dict(row)
            if existing["status"] == "sent":
                raise ConflictError("Sent drafts cannot be edited.")

            new_version = int(existing["version"]) + 1
            recipient = (
                normalize_email(data["recipient"]) or data["recipient"].strip().lower()
                if data.get("recipient") is not None
                else existing["recipient"]
            )
            subject = data["subject"].strip() if data.get("subject") is not None else existing["subject"]
            body = data["body"].strip() if data.get("body") is not None else existing["body"]
            evidence_summary = (
                data["evidence_summary"].strip()
                if data.get("evidence_summary") is not None
                else existing["evidence_summary"]
            )

            self._conn.execute(
                """
                UPDATE message_drafts
                SET recipient = ?, subject = ?, body = ?, evidence_summary = ?,
                    version = ?, status = 'needs_review', updated_at = ?
                WHERE id = ?
                """,
                (recipient, subject, body, evidence_summary, new_version, now, draft_id),
            )
            # Invalidate any prior pending/approved approvals because message content/version changed
            self._conn.execute(
                """
                UPDATE approvals
                SET status = 'invalidated'
                WHERE draft_id = ? AND status IN ('pending', 'approved')
                """,
                (draft_id,),
            )
            self._insert_audit_unlocked(
                actor_type="owner",
                actor_id=actor_id,
                action="draft.edited",
                entity_type="draft",
                entity_id=draft_id,
                metadata={"new_version": new_version, "prior_approvals_invalidated": True},
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM message_drafts WHERE id = ?", (draft_id,)
            ).fetchone()
            return dict(row)

    def find_lead_by_email(self, email: str) -> dict[str, Any] | None:
        normalized = email.strip().lower()
        if not normalized:
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM leads WHERE lower(contact_email) = ? ORDER BY created_at DESC LIMIT 1",
                (normalized,),
            ).fetchone()
            return self._row_to_lead(row) if row else None

    def get_or_create_conversation(self, *, lead_id: str, channel: str = "email") -> dict[str, Any]:
        now = _utc_iso()
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM conversations WHERE lead_id = ?", (lead_id,)
            ).fetchone()
            if row:
                return dict(row)
            conversation_id = str(uuid.uuid4())
            self._conn.execute(
                """
                INSERT INTO conversations (
                  id, lead_id, channel, status, created_at, updated_at
                ) VALUES (?, ?, ?, 'open', ?, ?)
                """,
                (conversation_id, lead_id, channel, now, now),
            )
            self._conn.commit()
            created = self._conn.execute(
                "SELECT * FROM conversations WHERE id = ?", (conversation_id,)
            ).fetchone()
            return dict(created)

    def get_conversation(self, lead_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM conversations WHERE lead_id = ?", (lead_id,)
            ).fetchone()
            return dict(row) if row else None

    def record_inbound_message(
        self, data: dict[str, Any], *, actor_id: str
    ) -> dict[str, Any]:
        now = _utc_iso()
        with self._lock:
            existing = self._conn.execute(
                "SELECT * FROM inbound_messages WHERE provider_event_id = ?",
                (data["provider_event_id"],),
            ).fetchone()
            if existing:
                return {"message": self._row_to_inbound(existing), "created": False}

            message_id = str(uuid.uuid4())
            try:
                self._conn.execute(
                    """
                    INSERT INTO inbound_messages (
                      id, lead_id, conversation_id, channel, sender, recipient, subject,
                      body, provider_event_id, intent, classification_confidence,
                      raw_payload, received_at, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        message_id,
                        data.get("lead_id"),
                        data.get("conversation_id"),
                        data.get("channel", "email"),
                        data["sender"],
                        data.get("recipient", ""),
                        data.get("subject", ""),
                        data.get("body", ""),
                        data["provider_event_id"],
                        data.get("intent"),
                        data.get("classification_confidence"),
                        json.dumps(data.get("raw_payload", {})),
                        data.get("received_at") or now,
                        now,
                    ),
                )
            except sqlite3.IntegrityError:
                existing = self._conn.execute(
                    "SELECT * FROM inbound_messages WHERE provider_event_id = ?",
                    (data["provider_event_id"],),
                ).fetchone()
                if existing:
                    return {"message": self._row_to_inbound(existing), "created": False}
                raise
            self._insert_audit_unlocked(
                actor_type="webhook",
                actor_id=actor_id,
                action="inbound.received",
                entity_type="inbound_message",
                entity_id=message_id,
                metadata={
                    "provider_event_id": data["provider_event_id"],
                    "intent": data.get("intent"),
                },
            )
            self._conn.commit()
            created = self._conn.execute(
                "SELECT * FROM inbound_messages WHERE id = ?", (message_id,)
            ).fetchone()
            return {"message": self._row_to_inbound(created), "created": True}

    def list_inbound_messages(self, *, lead_id: str, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM inbound_messages WHERE lead_id = ? "
                "ORDER BY received_at DESC LIMIT ?",
                (lead_id, limit),
            ).fetchall()
            return [self._row_to_inbound(row) for row in rows]

    def add_suppression(
        self,
        *,
        channel: str,
        identifier: str,
        reason: str,
        lead_id: str | None,
        source_event_id: str | None,
        actor_id: str,
    ) -> bool:
        normalized = identifier.strip().lower()
        with self._lock:
            cursor = self._conn.execute(
                """
                INSERT OR IGNORE INTO suppression_list (
                  id, lead_id, channel, identifier, reason, source_event_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (str(uuid.uuid4()), lead_id, channel, normalized, reason, source_event_id, _utc_iso()),
            )
            inserted = cursor.rowcount > 0
            if inserted:
                self._insert_audit_unlocked(
                    actor_type="webhook",
                    actor_id=actor_id,
                    action="lead.suppressed",
                    entity_type="lead",
                    entity_id=lead_id or normalized,
                    metadata={"reason": reason, "channel": channel},
                )
            self._conn.commit()
            return inserted

    def has_sent_outbound(self, lead_id: str) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM outbound_messages WHERE lead_id = ? "
                "AND delivery_status IN ('sent', 'delivered') LIMIT 1",
                (lead_id,),
            ).fetchone()
            return row is not None

    def list_followup_schedules(
        self, *, lead_id: str, limit: int = 20
    ) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM follow_up_schedules WHERE lead_id = ? "
                "ORDER BY due_at ASC LIMIT ?",
                (lead_id, limit),
            ).fetchall()
            return [dict(row) for row in rows]

    def create_followup_schedule(
        self, data: dict[str, Any], *, actor_id: str
    ) -> dict[str, Any]:
        schedule_id = str(uuid.uuid4())
        now = _utc_iso()
        with self._lock:
            try:
                self._conn.execute(
                    """
                    INSERT INTO follow_up_schedules (
                      id, lead_id, conversation_id, step_number, due_at, status,
                      idempotency_key, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, 'approval_pending', ?, ?, ?)
                    """,
                    (
                        schedule_id,
                        data["lead_id"],
                        data.get("conversation_id"),
                        data["step_number"],
                        data["due_at"],
                        data["idempotency_key"],
                        now,
                        now,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise ConflictError("A follow-up schedule already exists.") from exc
            self._insert_audit_unlocked(
                actor_type="owner",
                actor_id=actor_id,
                action="followup.scheduled",
                entity_type="followup",
                entity_id=schedule_id,
                metadata={"lead_id": data["lead_id"], "step_number": data["step_number"]},
            )
            self._conn.commit()
            created = self._conn.execute(
                "SELECT * FROM follow_up_schedules WHERE id = ?", (schedule_id,)
            ).fetchone()
            return dict(created)

    def cancel_followup_schedule(
        self, schedule_id: str, *, reason: str, actor_id: str
    ) -> dict[str, Any]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM follow_up_schedules WHERE id = ?", (schedule_id,)
            ).fetchone()
            if not row:
                raise NotFoundError("Follow-up schedule not found.")
            self._conn.execute(
                """
                UPDATE follow_up_schedules
                SET status = 'cancelled', cancellation_reason = ?, updated_at = ?
                WHERE id = ?
                """,
                (reason, _utc_iso(), schedule_id),
            )
            self._insert_audit_unlocked(
                actor_type="owner",
                actor_id=actor_id,
                action="followup.cancelled",
                entity_type="followup",
                entity_id=schedule_id,
                metadata={"reason": reason},
            )
            self._conn.commit()
            updated = self._conn.execute(
                "SELECT * FROM follow_up_schedules WHERE id = ?", (schedule_id,)
            ).fetchone()
            return dict(updated)

    def count_active_followups(self, lead_id: str) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS total FROM follow_up_schedules WHERE lead_id = ? "
                "AND status IN ('scheduled', 'approval_pending', 'approved')",
                (lead_id,),
            ).fetchone()
            return int(row["total"])

    def cancel_followups_for_lead(self, *, lead_id: str, reason: str) -> int:
        now = _utc_iso()
        with self._lock:
            cursor = self._conn.execute(
                """
                UPDATE follow_up_schedules
                SET status = 'cancelled', cancellation_reason = ?, updated_at = ?
                WHERE lead_id = ?
                  AND status IN ('scheduled', 'approval_pending', 'approved')
                """,
                (reason, now, lead_id),
            )
            count = cursor.rowcount
            self._conn.commit()
            return int(count)

    def update_conversation(
        self,
        *,
        conversation_id: str,
        status: str,
        last_intent: str | None,
        last_message_at: str | None,
        actor_id: str,
    ) -> dict[str, Any]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM conversations WHERE id = ?", (conversation_id,)
            ).fetchone()
            if not row:
                raise NotFoundError("Conversation not found.")
            self._conn.execute(
                """
                UPDATE conversations
                SET status = ?, last_intent = ?, last_message_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (status, last_intent, last_message_at, _utc_iso(), conversation_id),
            )
            self._conn.commit()
            updated = self._conn.execute(
                "SELECT * FROM conversations WHERE id = ?", (conversation_id,)
            ).fetchone()
            return dict(updated)

    def update_conversation_analysis(
        self,
        *,
        conversation_id: str,
        ai_summary: str,
        suggested_reply: str,
        actor_id: str,
    ) -> dict[str, Any]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM conversations WHERE id = ?", (conversation_id,)
            ).fetchone()
            if not row:
                raise NotFoundError("Conversation not found.")
            self._conn.execute(
                """
                UPDATE conversations
                SET ai_summary = ?, suggested_reply = ?, updated_at = ?
                WHERE id = ?
                """,
                (ai_summary, suggested_reply, _utc_iso(), conversation_id),
            )
            self._insert_audit_unlocked(
                actor_type="owner",
                actor_id=actor_id,
                action="conversation.analyzed",
                entity_type="conversation",
                entity_id=conversation_id,
                metadata={},
            )
            self._conn.commit()
            updated = self._conn.execute(
                "SELECT * FROM conversations WHERE id = ?", (conversation_id,)
            ).fetchone()
            return dict(updated)

    def list_conversations(self, *, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT c.*, l.business_name, l.category, l.location,
                  (SELECT COUNT(*) FROM inbound_messages i
                   WHERE i.conversation_id = c.id) AS inbound_count
                FROM conversations c
                JOIN leads l ON l.id = c.lead_id
                ORDER BY c.updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(row) for row in rows]

    def get_metrics(self) -> dict[str, int]:
        with self._lock:
            def count(sql: str, params: tuple[Any, ...] = ()) -> int:
                row = self._conn.execute(sql, params).fetchone()
                return int(row[0])

            return {
                "leads_total": count("SELECT COUNT(*) FROM leads"),
                "leads_qualified": count("SELECT COUNT(*) FROM leads WHERE stage = 'qualified'"),
                "leads_suppressed": count("SELECT COUNT(*) FROM leads WHERE stage = 'suppressed'"),
                "approvals_pending": count(
                    "SELECT COUNT(*) FROM approvals WHERE status = 'pending'"
                ),
                "approvals_ready": count(
                    "SELECT COUNT(*) FROM approvals WHERE status = 'approved'"
                ),
                "messages_sent": count(
                    "SELECT COUNT(*) FROM outbound_messages "
                    "WHERE delivery_status IN ('sent', 'delivered')"
                ),
                "replies_received": count("SELECT COUNT(*) FROM inbound_messages"),
                "suppression_total": count("SELECT COUNT(*) FROM suppression_list"),
                "followups_pending": count(
                    "SELECT COUNT(*) FROM follow_up_schedules "
                    "WHERE status IN ('scheduled', 'approval_pending', 'approved')"
                ),
            }

    def get_source_performance(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT
                  l.source_name,
                  COUNT(*) AS leads,
                  SUM(CASE WHEN l.stage IN
                    ('qualified', 'draft_ready', 'approved', 'contacted', 'replied')
                    THEN 1 ELSE 0 END) AS qualified,
                  SUM(CASE WHEN l.stage = 'replied' THEN 1 ELSE 0 END) AS replied,
                  SUM(CASE WHEN l.stage = 'suppressed' THEN 1 ELSE 0 END) AS suppressed,
                  (SELECT COUNT(*) FROM outbound_messages o
                   JOIN leads ls ON ls.id = o.lead_id
                   WHERE ls.source_name = l.source_name
                     AND o.delivery_status IN ('sent', 'delivered')) AS sent,
                  (SELECT COUNT(*) FROM inbound_messages i
                   JOIN leads lr ON lr.id = i.lead_id
                   WHERE lr.source_name = l.source_name) AS replies
                FROM leads l
                GROUP BY l.source_name
                ORDER BY leads DESC, l.source_name ASC
                """
            ).fetchall()
            results: list[dict[str, Any]] = []
            for row in rows:
                item = dict(row)
                item["sent"] = int(item.get("sent") or 0)
                item["replies"] = int(item.get("replies") or 0)
                results.append(item)
            return results

    def list_agent_tasks(self, *, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM agent_tasks ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [self._row_to_task(row) for row in rows]

    def agent_task_summary(self) -> dict[str, int]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT status, COUNT(*) AS total FROM agent_tasks GROUP BY status"
            ).fetchall()
            counts = {str(row["status"]): int(row["total"]) for row in rows}
            total = sum(counts.values())
            return {
                "total": total,
                "queued": counts.get("queued", 0),
                "processing": counts.get("processing", 0),
                "completed": counts.get("completed", 0),
                "retryable_failed": counts.get("retryable_failed", 0),
                "permanently_failed": counts.get("permanently_failed", 0),
                "cancelled": counts.get("cancelled", 0),
            }

    def get_approval(self, approval_id: str) -> dict[str, Any]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
            if not row:
                raise NotFoundError("Approval record not found.")
            return dict(row)

    def consume_approval(self, approval_id: str, *, actor_id: str) -> dict[str, Any]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
            if not row:
                raise NotFoundError("Approval record not found.")
            if row["status"] != "approved":
                raise ConflictError("Only an approved record can be consumed.")
            self._conn.execute(
                "UPDATE approvals SET status = 'consumed' WHERE id = ?", (approval_id,)
            )
            self._insert_audit_unlocked(
                actor_type="owner",
                actor_id=actor_id,
                action="approval.consumed",
                entity_type="approval",
                entity_id=approval_id,
                metadata={},
            )
            self._conn.commit()
            return dict(self._conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone())

    def mark_draft_sent(self, draft_id: str, *, actor_id: str) -> dict[str, Any]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM message_drafts WHERE id = ?", (draft_id,)).fetchone()
            if not row:
                raise NotFoundError("Draft not found.")
            now = _utc_iso()
            self._conn.execute(
                "UPDATE message_drafts SET status = 'sent', updated_at = ? WHERE id = ?",
                (now, draft_id),
            )
            self._insert_audit_unlocked(
                actor_type="owner",
                actor_id=actor_id,
                action="draft.sent",
                entity_type="draft",
                entity_id=draft_id,
                metadata={},
            )
            self._conn.commit()
            updated = self._conn.execute(
                "SELECT * FROM message_drafts WHERE id = ?", (draft_id,)
            ).fetchone()
            return dict(updated)

    def get_outbound_by_idempotency_key(self, key: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM outbound_messages WHERE idempotency_key = ?", (key,)
            ).fetchone()
            return dict(row) if row else None

    def create_outbound_message(self, data: dict[str, Any], *, actor_id: str) -> dict[str, Any]:
        outbound_id = str(uuid.uuid4())
        now = _utc_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO outbound_messages (
                  id, lead_id, conversation_id, draft_id, approval_id, channel, recipient,
                  subject, body, message_version, idempotency_key, provider,
                  provider_message_id, delivery_status, error_detail, sent_at,
                  rfc_message_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    outbound_id,
                    data["lead_id"],
                    data.get("conversation_id"),
                    data["draft_id"],
                    data["approval_id"],
                    data.get("channel", "email"),
                    data["recipient"],
                    data.get("subject", ""),
                    data["body"],
                    data["message_version"],
                    data["idempotency_key"],
                    data.get("provider", "resend"),
                    data.get("provider_message_id"),
                    data.get("delivery_status", "queued"),
                    data.get("error_detail"),
                    data.get("sent_at"),
                    data.get("rfc_message_id"),
                    now,
                ),
            )
            self._insert_audit_unlocked(
                actor_type="owner",
                actor_id=actor_id,
                action="email.queued",
                entity_type="outbound_message",
                entity_id=outbound_id,
                metadata={"approval_id": data["approval_id"], "version": data["message_version"]},
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM outbound_messages WHERE id = ?", (outbound_id,)
            ).fetchone()
            return dict(row)

    def update_outbound_message(
        self,
        outbound_id: str,
        *,
        delivery_status: str,
        provider_message_id: str | None,
        error_detail: str | None,
        sent_at: str | None,
        actor_id: str,
    ) -> dict[str, Any]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM outbound_messages WHERE id = ?", (outbound_id,)
            ).fetchone()
            if not row:
                raise NotFoundError("Outbound message not found.")
            self._conn.execute(
                """
                UPDATE outbound_messages
                SET delivery_status = ?, provider_message_id = ?, error_detail = ?, sent_at = ?
                WHERE id = ?
                """,
                (delivery_status, provider_message_id, error_detail, sent_at, outbound_id),
            )
            self._insert_audit_unlocked(
                actor_type="owner",
                actor_id=actor_id,
                action=f"email.{delivery_status}",
                entity_type="outbound_message",
                entity_id=outbound_id,
                metadata={"provider_message_id": provider_message_id},
            )
            self._conn.commit()
            updated = self._conn.execute(
                "SELECT * FROM outbound_messages WHERE id = ?", (outbound_id,)
            ).fetchone()
            return dict(updated)

    def count_outbound_sent_since(self, since_iso: str) -> int:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT COUNT(*) AS total FROM outbound_messages
                WHERE created_at >= ? AND delivery_status IN ('sent', 'delivered')
                """,
                (since_iso,),
            ).fetchone()
            return int(row["total"])

    def set_outbound_rfc_message_id(
        self, outbound_id: str, rfc_message_id: str
    ) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE outbound_messages SET rfc_message_id = ? WHERE id = ?",
                (rfc_message_id, outbound_id),
            )
            self._conn.commit()

    def create_research_run(self, data: dict[str, Any], *, actor_id: str) -> dict[str, Any]:
        run_id = str(uuid.uuid4())
        now = _utc_iso()
        with self._lock:
            lead = self._conn.execute("SELECT id FROM leads WHERE id = ?", (data["lead_id"],)).fetchone()
            if not lead:
                raise NotFoundError("Lead not found.")
            self._conn.execute(
                """
                INSERT INTO research_runs (
                  id, lead_id, model, prompt_version, inputs, verified_facts, hypotheses,
                  opportunity_summary, recommended_service, confidence, rubric_breakdown,
                  score, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    data["lead_id"],
                    data.get("model", ""),
                    data.get("prompt_version", "v1"),
                    json.dumps(data.get("inputs", {})),
                    json.dumps(data.get("verified_facts", [])),
                    json.dumps(data.get("hypotheses", [])),
                    data.get("opportunity_summary", ""),
                    data.get("recommended_service", ""),
                    data.get("confidence"),
                    json.dumps(data.get("rubric_breakdown", {})),
                    data.get("score"),
                    data.get("status", "completed"),
                    now,
                ),
            )
            self._insert_audit_unlocked(
                actor_type="owner",
                actor_id=actor_id,
                action="research.completed",
                entity_type="lead",
                entity_id=data["lead_id"],
                metadata={"research_run_id": run_id, "model": data.get("model", "")},
            )
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM research_runs WHERE id = ?", (run_id,)).fetchone()
            return self._row_to_research(row)

    def list_research_runs(self, *, lead_id: str, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM research_runs WHERE lead_id = ? ORDER BY created_at DESC LIMIT ?",
                (lead_id, limit),
            ).fetchall()
            return [self._row_to_research(row) for row in rows]

    def list_approvals(
        self, *, lead_id: str | None = None, status: str | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        where: list[str] = []
        params: list[Any] = []
        if lead_id:
            where.append("lead_id = ?")
            params.append(lead_id)
        if status:
            where.append("status = ?")
            params.append(status)
        clause = f"WHERE {' AND '.join(where)}" if where else ""
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM approvals {clause} ORDER BY created_at DESC LIMIT ?",
                [*params, limit],
            ).fetchall()
            return [dict(r) for r in rows]

    def is_recovery_code_used(self, code_hash: str) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM used_recovery_codes WHERE code_hash = ?",
                (code_hash.lower(),),
            ).fetchone()
            return row is not None

    def consume_recovery_code(self, code_hash: str, *, actor_id: str) -> bool:
        normalized = code_hash.lower()
        with self._lock:
            cursor = self._conn.execute(
                "INSERT OR IGNORE INTO used_recovery_codes (code_hash, consumed_at) VALUES (?, ?)",
                (normalized, _utc_iso()),
            )
            inserted = cursor.rowcount > 0
            if inserted:
                self._insert_audit_unlocked(
                    actor_type="owner",
                    actor_id=actor_id,
                    action="auth.recovery_code_consumed",
                    entity_type="owner",
                    entity_id=actor_id,
                    metadata={},
                )
            self._conn.commit()
            return inserted

    def is_suppressed(self, *, channel: str, identifier: str) -> bool:
        norm = identifier.strip().lower()
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM suppression_list WHERE channel = ? AND identifier = ?",
                (channel, norm),
            ).fetchone()
            return row is not None

    def create_approval(
        self, *, draft_id: str, expires_in_minutes: int, actor_id: str
    ) -> dict[str, Any]:
        now = _utc_now()
        expires_at = _utc_iso(now + timedelta(minutes=expires_in_minutes))
        approval_id = str(uuid.uuid4())
        raw_token = secrets.token_urlsafe(32)
        token_hash = _hash_token(raw_token)
        with self._lock:
            draft_row = self._conn.execute(
                "SELECT * FROM message_drafts WHERE id = ?", (draft_id,)
            ).fetchone()
            if not draft_row:
                raise NotFoundError("Draft not found.")
            draft = dict(draft_row)
            sup = self._conn.execute(
                "SELECT 1 FROM suppression_list WHERE channel = ? AND identifier = ?",
                (draft["channel"], draft["recipient"].strip().lower()),
            ).fetchone()
            if sup:
                raise ConflictError("Recipient is suppressed and cannot be queued for approval.")

            self._conn.execute(
                """
                INSERT INTO approvals (
                  id, draft_id, lead_id, token_hash, channel, recipient,
                  approved_message_version, exact_subject_snapshot, exact_body_snapshot,
                  status, expires_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
                """,
                (
                    approval_id,
                    draft_id,
                    draft["lead_id"],
                    token_hash,
                    draft["channel"],
                    draft["recipient"],
                    draft["version"],
                    draft["subject"],
                    draft["body"],
                    expires_at,
                    _utc_iso(now),
                ),
            )
            self._insert_audit_unlocked(
                actor_type="owner",
                actor_id=actor_id,
                action="approval.requested",
                entity_type="approval",
                entity_id=approval_id,
                metadata={"draft_id": draft_id, "version": draft["version"]},
            )
            self._conn.commit()
            return dict(self._conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone())

    def decide_approval(
        self,
        *,
        approval_id: str,
        decision: str,
        approver_type: str,
        approver_id: str,
    ) -> dict[str, Any]:
        now = _utc_now()
        with self._lock:
            app_row = self._conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
            if not app_row:
                raise NotFoundError("Approval record not found.")
            approval = dict(app_row)
            if approval["status"] != "pending":
                raise ConflictError(f"Approval is already {approval['status']}.")
            if _parse_iso(approval["expires_at"]) <= now:
                self._conn.execute(
                    "UPDATE approvals SET status = 'expired' WHERE id = ?",
                    (approval_id,),
                )
                self._conn.commit()
                raise ConflictError("Approval token has expired.")

            draft_row = self._conn.execute(
                "SELECT * FROM message_drafts WHERE id = ?", (approval["draft_id"],)
            ).fetchone()
            if not draft_row:
                raise NotFoundError("Draft not found.")
            draft = dict(draft_row)
            if int(draft["version"]) != int(approval["approved_message_version"]):
                self._conn.execute(
                    "UPDATE approvals SET status = 'invalidated' WHERE id = ?",
                    (approval_id,),
                )
                self._conn.commit()
                raise ConflictError("Draft was edited after approval request; approval invalidated.")

            new_status = "approved" if decision == "approve" else "rejected"
            draft_status = "approved" if decision == "approve" else "rejected"
            decided_at = _utc_iso(now)

            self._conn.execute(
                """
                UPDATE approvals
                SET status = ?, approver_type = ?, approver_id = ?, decided_at = ?
                WHERE id = ?
                """,
                (new_status, approver_type, approver_id, decided_at, approval_id),
            )
            self._conn.execute(
                "UPDATE message_drafts SET status = ?, updated_at = ? WHERE id = ?",
                (draft_status, decided_at, draft["id"]),
            )
            self._insert_audit_unlocked(
                actor_type=approver_type,
                actor_id=approver_id,
                action=f"approval.{new_status}",
                entity_type="approval",
                entity_id=approval_id,
                metadata={"draft_id": draft["id"], "version": draft["version"]},
            )
            self._conn.commit()
            return dict(self._conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone())

    def list_audit_logs(
        self,
        *,
        entity_type: str | None = None,
        entity_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        where: list[str] = []
        params: list[Any] = []
        if entity_type:
            where.append("entity_type = ?")
            params.append(entity_type)
        if entity_id:
            where.append("entity_id = ?")
            params.append(entity_id)
        clause = f"WHERE {' AND '.join(where)}" if where else ""
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM audit_logs {clause} ORDER BY created_at DESC LIMIT ? OFFSET ?",
                [*params, limit, offset],
            ).fetchall()
            items: list[dict[str, Any]] = []
            for row in rows:
                d = dict(row)
                d["metadata"] = json.loads(d.get("metadata") or "{}")
                items.append(d)
            return items

    def write_audit_log(
        self,
        *,
        actor_type: str,
        actor_id: str,
        action: str,
        entity_type: str,
        entity_id: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            rec = self._insert_audit_unlocked(
                actor_type=actor_type,
                actor_id=actor_id,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                metadata=metadata,
            )
            self._conn.commit()
            return rec

    def list_settings(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM app_settings ORDER BY key ASC").fetchall()
            out: list[dict[str, Any]] = []
            for row in rows:
                d = dict(row)
                d["value"] = json.loads(d.get("value") or "{}")
                out.append(d)
            return out

    def upsert_setting(self, *, key: str, value: dict[str, Any], updated_by: str) -> dict[str, Any]:
        now = _utc_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO app_settings (key, value, updated_by, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                  value = excluded.value,
                  updated_by = excluded.updated_by,
                  updated_at = excluded.updated_at
                """,
                (key, json.dumps(value), updated_by, now),
            )
            self._insert_audit_unlocked(
                actor_type="owner",
                actor_id=updated_by,
                action="settings.updated",
                entity_type="setting",
                entity_id=key,
                metadata={"key": key},
            )
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM app_settings WHERE key = ?", (key,)).fetchone()
            d = dict(row)
            d["value"] = json.loads(d["value"])
            return d

    def get_gmail_connection(self) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM gmail_connections WHERE id = 'owner'"
            ).fetchone()
            return dict(row) if row else None

    def upsert_gmail_connection(
        self, data: dict[str, Any], *, actor_id: str
    ) -> dict[str, Any]:
        now = _utc_iso()
        account_email = str(data.get("account_email") or "").strip().lower()
        status_value = str(data.get("status") or "connected").strip()
        with self._lock:
            existing = self._conn.execute(
                "SELECT connected_at FROM gmail_connections WHERE id = 'owner'"
            ).fetchone()
            connected_at = existing["connected_at"] if existing else now
            self._conn.execute(
                """
                INSERT INTO gmail_connections (
                  id, account_email, refresh_token_encrypted, scopes, status,
                  connected_at, updated_at
                ) VALUES ('owner', ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                  account_email = excluded.account_email,
                  refresh_token_encrypted = excluded.refresh_token_encrypted,
                  scopes = excluded.scopes,
                  status = excluded.status,
                  updated_at = excluded.updated_at
                """,
                (
                    account_email,
                    str(data["refresh_token_encrypted"]),
                    str(data.get("scopes") or ""),
                    status_value,
                    connected_at,
                    now,
                ),
            )
            self._insert_audit_unlocked(
                actor_type="owner",
                actor_id=actor_id,
                action="gmail.connected",
                entity_type="gmail_connection",
                entity_id="owner",
                metadata={"account_email": account_email, "status": status_value},
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM gmail_connections WHERE id = 'owner'"
            ).fetchone()
            return dict(row)

    def create_gmail_oauth_state(
        self, *, state_hash: str, expires_at: str
    ) -> dict[str, Any]:
        now = _utc_iso()
        with self._lock:
            self._conn.execute(
                "DELETE FROM gmail_oauth_states WHERE expires_at <= ?", (now,)
            )
            self._conn.execute(
                """
                INSERT INTO gmail_oauth_states (state_hash, created_at, expires_at, consumed_at)
                VALUES (?, ?, ?, NULL)
                """,
                (state_hash, now, expires_at),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM gmail_oauth_states WHERE state_hash = ?", (state_hash,)
            ).fetchone()
            return dict(row)

    def consume_gmail_oauth_state(self, *, state_hash: str, now_iso: str) -> bool:
        # Single atomic conditional UPDATE: concurrent callbacks cannot both win.
        with self._lock:
            cursor = self._conn.execute(
                """
                UPDATE gmail_oauth_states
                SET consumed_at = ?
                WHERE state_hash = ? AND consumed_at IS NULL AND expires_at > ?
                """,
                (now_iso, state_hash, now_iso),
            )
            self._conn.commit()
            return cursor.rowcount == 1

    def acquire_gmail_sync_lease(
        self, *, owner: str, now_iso: str, lease_expires_at: str
    ) -> bool:
        with self._lock:
            cursor = self._conn.execute(
                """
                UPDATE gmail_connections
                SET sync_lease_owner = ?, sync_lease_expires_at = ?
                WHERE id = 'owner' AND status = 'connected'
                  AND (sync_lease_expires_at IS NULL OR sync_lease_expires_at <= ?)
                """,
                (owner, lease_expires_at, now_iso),
            )
            self._conn.commit()
            return cursor.rowcount == 1

    def release_gmail_sync_lease(self, *, owner: str) -> None:
        with self._lock:
            self._conn.execute(
                """
                UPDATE gmail_connections
                SET sync_lease_owner = NULL, sync_lease_expires_at = NULL
                WHERE id = 'owner' AND sync_lease_owner = ?
                """,
                (owner,),
            )
            self._conn.commit()

    def update_gmail_sync_state(
        self, *, history_id: str, last_synced_at: str, owner: str
    ) -> bool:
        with self._lock:
            cursor = self._conn.execute(
                """
                UPDATE gmail_connections
                SET history_id = ?, last_synced_at = ?, sync_lease_owner = NULL,
                    sync_lease_expires_at = NULL, updated_at = ?
                WHERE id = 'owner' AND sync_lease_owner = ?
                """,
                (history_id, last_synced_at, _utc_iso(), owner),
            )
            self._conn.commit()
            return cursor.rowcount == 1

    def set_gmail_connection_status(self, *, status_value: str, actor_id: str) -> None:
        with self._lock:
            self._conn.execute(
                """
                UPDATE gmail_connections
                SET status = ?, sync_lease_owner = NULL, sync_lease_expires_at = NULL,
                    updated_at = ?
                WHERE id = 'owner'
                """,
                (status_value, _utc_iso()),
            )
            self._insert_audit_unlocked(
                actor_type="owner",
                actor_id=actor_id,
                action="gmail.status_changed",
                entity_type="gmail_connection",
                entity_id="owner",
                metadata={"status": status_value},
            )
            self._conn.commit()

    def get_gmail_thread_link(self, thread_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM gmail_thread_links WHERE thread_id = ?", (thread_id,)
            ).fetchone()
            return dict(row) if row else None

    def save_gmail_thread_link(
        self, *, thread_id: str, lead_id: str, conversation_id: str | None
    ) -> dict[str, Any]:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO gmail_thread_links (thread_id, lead_id, conversation_id, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(thread_id) DO UPDATE SET
                  conversation_id = COALESCE(gmail_thread_links.conversation_id, excluded.conversation_id)
                """,
                (thread_id, lead_id, conversation_id, _utc_iso()),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM gmail_thread_links WHERE thread_id = ?", (thread_id,)
            ).fetchone()
            return dict(row)

    def find_lead_id_by_rfc_message_id(self, message_id: str) -> str | None:
        normalized = message_id.strip().strip("<>").strip()
        if not normalized:
            return None
        with self._lock:
            row = self._conn.execute(
                """
                SELECT lead_id FROM outbound_messages
                WHERE lower(rfc_message_id) = lower(?) OR provider_message_id = ?
                ORDER BY created_at DESC LIMIT 1
                """,
                (normalized, normalized),
            ).fetchone()
            return str(row["lead_id"]) if row else None

    def list_outbound_messages_for_lead(
        self, lead_id: str, limit: int = 20
    ) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM outbound_messages WHERE lead_id = ? ORDER BY created_at DESC LIMIT ?",
                (lead_id, limit),
            ).fetchall()
            return [dict(row) for row in rows]

    def is_system_paused(self) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM app_settings WHERE key = 'system_control'"
            ).fetchone()
            if not row:
                return False
            try:
                value = json.loads(row["value"] or "{}")
            except (TypeError, ValueError):
                return False
            return bool(value.get("paused"))

    def set_system_paused(
        self, *, paused: bool, reason: str, actor_id: str
    ) -> dict[str, Any]:
        result = self.upsert_setting(
            key="system_control",
            value={"paused": paused, "reason": reason},
            updated_by=actor_id,
        )
        self.write_audit_log(
            actor_type="owner",
            actor_id=actor_id,
            action="system.paused" if paused else "system.resumed",
            entity_type="system",
            entity_id="relay",
            metadata={"reason": reason},
        )
        return result

    def enqueue_task(
        self,
        *,
        task_type: str,
        idempotency_key: str,
        payload: dict[str, Any],
        lead_id: str | None = None,
        max_attempts: int = 3,
    ) -> dict[str, Any]:
        now = _utc_iso()
        task_id = str(uuid.uuid4())
        with self._lock:
            existing = self._conn.execute(
                "SELECT * FROM agent_tasks WHERE idempotency_key = ?", (idempotency_key,)
            ).fetchone()
            if existing:
                return self._row_to_task(existing)
            self._conn.execute(
                """
                INSERT INTO agent_tasks (
                  id, task_type, lead_id, payload, status, idempotency_key,
                  attempt_count, max_attempts, next_run_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'queued', ?, 0, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    task_type,
                    lead_id,
                    json.dumps(payload),
                    idempotency_key,
                    max_attempts,
                    now,
                    now,
                    now,
                ),
            )
            self._conn.commit()
            return self._row_to_task(
                self._conn.execute("SELECT * FROM agent_tasks WHERE id = ?", (task_id,)).fetchone()
            )

    def claim_due_tasks(
        self, *, worker_id: str, limit: int = 10, lease_seconds: int = 60
    ) -> list[dict[str, Any]]:
        now = _utc_now()
        now_iso = _utc_iso(now)
        lease_until = _utc_iso(now + timedelta(seconds=lease_seconds))
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM agent_tasks
                WHERE (
                  (status IN ('queued', 'retryable_failed') AND next_run_at <= ?)
                  OR (status = 'processing' AND lease_expires_at IS NOT NULL AND lease_expires_at <= ?)
                )
                ORDER BY next_run_at ASC
                LIMIT ?
                """,
                (now_iso, now_iso, limit),
            ).fetchall()
            claimed: list[dict[str, Any]] = []
            for row in rows:
                self._conn.execute(
                    """
                    UPDATE agent_tasks
                    SET status = 'processing', lease_owner = ?, lease_expires_at = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (worker_id, lease_until, now_iso, row["id"]),
                )
                updated = self._conn.execute(
                    "SELECT * FROM agent_tasks WHERE id = ?", (row["id"],)
                ).fetchone()
                claimed.append(self._row_to_task(updated))
            self._conn.commit()
            return claimed

    def complete_task(self, *, task_id: str, worker_id: str) -> dict[str, Any]:
        now = _utc_iso()
        with self._lock:
            row = self._conn.execute("SELECT * FROM agent_tasks WHERE id = ?", (task_id,)).fetchone()
            if not row:
                raise NotFoundError("Task not found.")
            if row["lease_owner"] != worker_id:
                raise ConflictError("Task lease is held by another worker.")
            self._conn.execute(
                """
                UPDATE agent_tasks
                SET status = 'completed', lease_owner = NULL, lease_expires_at = NULL, updated_at = ?
                WHERE id = ?
                """,
                (now, task_id),
            )
            self._conn.commit()
            return self._row_to_task(
                self._conn.execute("SELECT * FROM agent_tasks WHERE id = ?", (task_id,)).fetchone()
            )

    def fail_task(self, *, task_id: str, worker_id: str, error: str) -> dict[str, Any]:
        now = _utc_now()
        now_iso = _utc_iso(now)
        with self._lock:
            row = self._conn.execute("SELECT * FROM agent_tasks WHERE id = ?", (task_id,)).fetchone()
            if not row:
                raise NotFoundError("Task not found.")
            if row["lease_owner"] != worker_id:
                raise ConflictError("Task lease is held by another worker.")
            attempts = int(row["attempt_count"]) + 1
            max_attempts = int(row["max_attempts"])
            if attempts >= max_attempts:
                new_status = "permanently_failed"
                next_run = now_iso
            else:
                new_status = "retryable_failed"
                backoff = min(3600, 15 * (2 ** (attempts - 1)))
                next_run = _utc_iso(now + timedelta(seconds=backoff))
            self._conn.execute(
                """
                UPDATE agent_tasks
                SET status = ?, attempt_count = ?, next_run_at = ?, last_error = ?,
                    lease_owner = NULL, lease_expires_at = NULL, updated_at = ?
                WHERE id = ?
                """,
                (new_status, attempts, next_run, error[:1000], now_iso, task_id),
            )
            self._conn.commit()
            return self._row_to_task(
                self._conn.execute("SELECT * FROM agent_tasks WHERE id = ?", (task_id,)).fetchone()
            )

    def cancel_task(self, *, task_id: str, reason: str) -> dict[str, Any]:
        now = _utc_iso()
        with self._lock:
            row = self._conn.execute("SELECT * FROM agent_tasks WHERE id = ?", (task_id,)).fetchone()
            if not row:
                raise NotFoundError("Task not found.")
            self._conn.execute(
                """
                UPDATE agent_tasks
                SET status = 'cancelled', last_error = ?, lease_owner = NULL,
                    lease_expires_at = NULL, updated_at = ?
                WHERE id = ?
                """,
                (reason[:1000], now, task_id),
            )
            self._conn.commit()
            return self._row_to_task(
                self._conn.execute("SELECT * FROM agent_tasks WHERE id = ?", (task_id,)).fetchone()
            )


class SupabaseRestRepository:
    """Server-side Supabase PostgREST repository using the service role key."""

    def __init__(
        self,
        *,
        supabase_url: str,
        service_role_key: str,
        client: httpx.Client | None = None,
    ) -> None:
        self._rest_base = f"{supabase_url.rstrip('/')}/rest/v1"
        self._headers = {
            "apikey": service_role_key,
            "Authorization": f"Bearer {service_role_key}",
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        }
        self._client = client or httpx.Client(timeout=15.0)

    def _request(
        self,
        method: str,
        table: str,
        *,
        params: dict[str, str] | None = None,
        json_body: Any = None,
        extra_headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        headers = dict(self._headers)
        if extra_headers:
            headers.update(extra_headers)
        resp = self._client.request(
            method,
            f"{self._rest_base}/{table}",
            params=params,
            json=json_body,
            headers=headers,
        )
        if resp.status_code == 409:
            if table == "leads":
                raise DuplicateLeadError("unknown", "unique_constraint")
            raise ConflictError(f"Supabase conflict on {table}.")
        if resp.status_code >= 400:
            raise RepositoryError(f"Supabase error ({resp.status_code}): {resp.text[:300]}")
        return resp

    def _count(self, table: str, params: dict[str, str] | None = None) -> int:
        query = {"select": "id", "limit": "1"}
        if params:
            query.update(params)
        response = self._request(
            "GET", table, params=query, extra_headers={"Prefer": "count=exact"}
        )
        content_range = response.headers.get("content-range", "")
        if "/" in content_range:
            suffix = content_range.split("/")[-1]
            if suffix.isdigit():
                return int(suffix)
        return len(response.json())

    def _find_duplicate_lead(
        self, fields: dict[str, Any], *, exclude_lead_id: str | None = None
    ) -> tuple[str, str] | None:
        checks: list[tuple[str, dict[str, str]]] = []
        if fields.get("provider_id"):
            checks.append(
                (
                    "provider_id",
                    {
                        "select": "id",
                        "source_name": f"eq.{fields['source_name']}",
                        "provider_id": f"eq.{fields['provider_id']}",
                        "limit": "2",
                    },
                )
            )
        if fields.get("domain"):
            checks.append(
                (
                    "normalized_name+domain",
                    {
                        "select": "id",
                        "normalized_name": f"eq.{fields['normalized_name']}",
                        "domain": f"eq.{fields['domain']}",
                        "limit": "2",
                    },
                )
            )
        if fields.get("contact_phone"):
            checks.append(
                (
                    "normalized_name+contact_phone",
                    {
                        "select": "id",
                        "normalized_name": f"eq.{fields['normalized_name']}",
                        "contact_phone": f"eq.{fields['contact_phone']}",
                        "limit": "2",
                    },
                )
            )
        if fields.get("source_url"):
            checks.append(
                (
                    "normalized_name+source_url",
                    {
                        "select": "id",
                        "normalized_name": f"eq.{fields['normalized_name']}",
                        "source_url": f"eq.{fields['source_url']}",
                        "limit": "2",
                    },
                )
            )
        for reason, params in checks:
            rows = self._request("GET", "leads", params=params).json()
            for row in rows:
                if row["id"] != exclude_lead_id:
                    return row["id"], reason
        return None

    def list_leads(
        self,
        *,
        q: str = "",
        stage: str | None = None,
        category: str | None = None,
        location: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        params: dict[str, str] = {
            "select": "*",
            "order": "created_at.desc",
            "limit": str(limit),
            "offset": str(offset),
        }
        if stage:
            params["stage"] = f"eq.{stage}"
        if category:
            params["category"] = f"ilike.{category.strip()}"
        if location:
            params["location"] = f"ilike.*{location.strip()}*"
        if q.strip():
            term = q.strip().replace(",", " ")
            params["or"] = (
                f"(business_name.ilike.*{term}*,category.ilike.*{term}*,"
                f"location.ilike.*{term}*,domain.ilike.*{term}*)"
            )
        resp = self._request(
            "GET", "leads", params=params, extra_headers={"Prefer": "count=exact"}
        )
        items = resp.json()
        content_range = resp.headers.get("content-range", "")
        total = len(items)
        if "/" in content_range:
            suffix = content_range.split("/")[-1]
            if suffix.isdigit():
                total = int(suffix)
        return items, total

    def get_lead(self, lead_id: str) -> dict[str, Any]:
        rows = self._request("GET", "leads", params={"id": f"eq.{lead_id}", "limit": "1"}).json()
        if not rows:
            raise NotFoundError("Lead not found.")
        return rows[0]

    def create_lead(self, data: dict[str, Any], *, actor_id: str) -> dict[str, Any]:
        fields = _prepare_lead_fields(data)
        dup = self._find_duplicate_lead(fields)
        if dup:
            raise DuplicateLeadError(dup[0], dup[1])
        created = self._request("POST", "leads", json_body=fields).json()[0]
        self.write_audit_log(
            actor_type="owner",
            actor_id=actor_id,
            action="lead.created",
            entity_type="lead",
            entity_id=created["id"],
            metadata={"business_name": created["business_name"], "stage": created["stage"]},
        )
        return created

    def update_lead(self, lead_id: str, data: dict[str, Any], *, actor_id: str) -> dict[str, Any]:
        existing = self.get_lead(lead_id)
        fields = _prepare_lead_fields(data, existing=existing)
        dup = self._find_duplicate_lead(fields, exclude_lead_id=lead_id)
        if dup:
            raise DuplicateLeadError(dup[0], dup[1])
        fields["updated_at"] = _utc_iso()
        updated = self._request(
            "PATCH", "leads", params={"id": f"eq.{lead_id}"}, json_body=fields
        ).json()
        if not updated:
            raise NotFoundError("Lead not found.")
        self.write_audit_log(
            actor_type="owner",
            actor_id=actor_id,
            action="lead.updated",
            entity_type="lead",
            entity_id=lead_id,
            metadata={"changed_fields": sorted(data.keys()), "stage": updated[0]["stage"]},
        )
        return updated[0]

    def list_drafts(
        self, *, lead_id: str | None = None, status: str | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        params: dict[str, str] = {"select": "*", "order": "created_at.desc", "limit": str(limit)}
        if lead_id:
            params["lead_id"] = f"eq.{lead_id}"
        if status:
            params["status"] = f"eq.{status}"
        return self._request("GET", "message_drafts", params=params).json()

    def get_draft(self, draft_id: str) -> dict[str, Any]:
        rows = self._request(
            "GET", "message_drafts", params={"id": f"eq.{draft_id}", "limit": "1"}
        ).json()
        if not rows:
            raise NotFoundError("Draft not found.")
        return rows[0]

    def create_draft(self, data: dict[str, Any], *, actor_id: str) -> dict[str, Any]:
        self.get_lead(data["lead_id"])
        recipient = normalize_email(data["recipient"]) or data["recipient"].strip().lower()
        body = {
            "lead_id": data["lead_id"],
            "channel": data.get("channel", "email"),
            "recipient": recipient,
            "subject": data.get("subject", "").strip(),
            "body": data["body"].strip(),
            "version": 1,
            "evidence_summary": data.get("evidence_summary", "").strip(),
            "status": "needs_review",
        }
        created = self._request("POST", "message_drafts", json_body=body).json()[0]
        self.write_audit_log(
            actor_type="owner",
            actor_id=actor_id,
            action="draft.created",
            entity_type="draft",
            entity_id=created["id"],
            metadata={"lead_id": data["lead_id"], "version": 1},
        )
        return created

    def update_draft(self, draft_id: str, data: dict[str, Any], *, actor_id: str) -> dict[str, Any]:
        existing = self.get_draft(draft_id)
        if existing["status"] == "sent":
            raise ConflictError("Sent drafts cannot be edited.")
        new_version = int(existing["version"]) + 1
        patch: dict[str, Any] = {
            "version": new_version,
            "status": "needs_review",
            "updated_at": _utc_iso(),
        }
        if data.get("recipient") is not None:
            patch["recipient"] = normalize_email(data["recipient"]) or data["recipient"].strip().lower()
        if data.get("subject") is not None:
            patch["subject"] = data["subject"].strip()
        if data.get("body") is not None:
            patch["body"] = data["body"].strip()
        if data.get("evidence_summary") is not None:
            patch["evidence_summary"] = data["evidence_summary"].strip()

        updated = self._request(
            "PATCH", "message_drafts", params={"id": f"eq.{draft_id}"}, json_body=patch
        ).json()[0]
        self._request(
            "PATCH",
            "approvals",
            params={"draft_id": f"eq.{draft_id}", "status": "in.(pending,approved)"},
            json_body={"status": "invalidated"},
        )
        self.write_audit_log(
            actor_type="owner",
            actor_id=actor_id,
            action="draft.edited",
            entity_type="draft",
            entity_id=draft_id,
            metadata={"new_version": new_version, "prior_approvals_invalidated": True},
        )
        return updated

    def list_approvals(
        self, *, lead_id: str | None = None, status: str | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        params: dict[str, str] = {"select": "*", "order": "created_at.desc", "limit": str(limit)}
        if lead_id:
            params["lead_id"] = f"eq.{lead_id}"
        if status:
            params["status"] = f"eq.{status}"
        return self._request("GET", "approvals", params=params).json()

    def get_approval(self, approval_id: str) -> dict[str, Any]:
        rows = self._request(
            "GET", "approvals", params={"id": f"eq.{approval_id}", "limit": "1"}
        ).json()
        if not rows:
            raise NotFoundError("Approval record not found.")
        return rows[0]

    def find_lead_by_email(self, email: str) -> dict[str, Any] | None:
        normalized = email.strip().lower()
        if not normalized:
            return None
        rows = self._request(
            "GET",
            "leads",
            params={
                "select": "*",
                "contact_email": f"eq.{normalized}",
                "order": "created_at.desc",
                "limit": "1",
            },
        ).json()
        return rows[0] if rows else None

    def get_or_create_conversation(self, *, lead_id: str, channel: str = "email") -> dict[str, Any]:
        existing = self.get_conversation(lead_id)
        if existing:
            return existing
        try:
            return self._request(
                "POST",
                "conversations",
                json_body={"lead_id": lead_id, "channel": channel, "status": "open"},
            ).json()[0]
        except ConflictError:
            existing = self.get_conversation(lead_id)
            if existing:
                return existing
            raise

    def get_conversation(self, lead_id: str) -> dict[str, Any] | None:
        rows = self._request(
            "GET", "conversations", params={"lead_id": f"eq.{lead_id}", "limit": "1"}
        ).json()
        return rows[0] if rows else None

    def record_inbound_message(
        self, data: dict[str, Any], *, actor_id: str
    ) -> dict[str, Any]:
        existing = self._request(
            "GET",
            "inbound_messages",
            params={"provider_event_id": f"eq.{data['provider_event_id']}", "limit": "1"},
        ).json()
        if existing:
            return {"message": existing[0], "created": False}

        try:
            created = self._request(
                "POST",
                "inbound_messages",
                json_body={
                    "lead_id": data.get("lead_id"),
                    "conversation_id": data.get("conversation_id"),
                    "channel": data.get("channel", "email"),
                    "sender": data["sender"],
                    "recipient": data.get("recipient", ""),
                    "subject": data.get("subject", ""),
                    "body": data.get("body", ""),
                    "provider_event_id": data["provider_event_id"],
                    "intent": data.get("intent"),
                    "classification_confidence": data.get("classification_confidence"),
                    "raw_payload": data.get("raw_payload", {}),
                    "received_at": data.get("received_at"),
                },
            ).json()[0]
        except ConflictError:
            existing = self._request(
                "GET",
                "inbound_messages",
                params={"provider_event_id": f"eq.{data['provider_event_id']}", "limit": "1"},
            ).json()
            if existing:
                return {"message": existing[0], "created": False}
            raise

        self.write_audit_log(
            actor_type="webhook",
            actor_id=actor_id,
            action="inbound.received",
            entity_type="inbound_message",
            entity_id=created["id"],
            metadata={
                "provider_event_id": data["provider_event_id"],
                "intent": data.get("intent"),
            },
        )
        return {"message": created, "created": True}

    def list_inbound_messages(self, *, lead_id: str, limit: int = 50) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            "inbound_messages",
            params={
                "select": "*",
                "lead_id": f"eq.{lead_id}",
                "order": "received_at.desc",
                "limit": str(limit),
            },
        ).json()

    def add_suppression(
        self,
        *,
        channel: str,
        identifier: str,
        reason: str,
        lead_id: str | None,
        source_event_id: str | None,
        actor_id: str,
    ) -> bool:
        normalized = identifier.strip().lower()
        existing = self._request(
            "GET",
            "suppression_list",
            params={
                "channel": f"eq.{channel}",
                "identifier": f"eq.{normalized}",
                "limit": "1",
            },
        ).json()
        if existing:
            return False
        try:
            self._request(
                "POST",
                "suppression_list",
                json_body={
                    "lead_id": lead_id,
                    "channel": channel,
                    "identifier": normalized,
                    "reason": reason,
                    "source_event_id": source_event_id,
                },
            )
        except ConflictError:
            return False
        self.write_audit_log(
            actor_type="webhook",
            actor_id=actor_id,
            action="lead.suppressed",
            entity_type="lead",
            entity_id=lead_id or normalized,
            metadata={"reason": reason, "channel": channel},
        )
        return True

    def has_sent_outbound(self, lead_id: str) -> bool:
        return (
            self._count(
                "outbound_messages",
                {
                    "lead_id": f"eq.{lead_id}",
                    "delivery_status": "in.(sent,delivered)",
                },
            )
            > 0
        )

    def list_followup_schedules(
        self, *, lead_id: str, limit: int = 20
    ) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            "follow_up_schedules",
            params={
                "select": "*",
                "lead_id": f"eq.{lead_id}",
                "order": "due_at.asc",
                "limit": str(limit),
            },
        ).json()

    def create_followup_schedule(
        self, data: dict[str, Any], *, actor_id: str
    ) -> dict[str, Any]:
        try:
            created = self._request(
                "POST",
                "follow_up_schedules",
                json_body={
                    "lead_id": data["lead_id"],
                    "conversation_id": data.get("conversation_id"),
                    "step_number": data["step_number"],
                    "due_at": data["due_at"],
                    "status": "approval_pending",
                    "idempotency_key": data["idempotency_key"],
                },
            ).json()[0]
        except ConflictError as exc:
            raise ConflictError("A follow-up schedule already exists.") from exc
        self.write_audit_log(
            actor_type="owner",
            actor_id=actor_id,
            action="followup.scheduled",
            entity_type="followup",
            entity_id=created["id"],
            metadata={"lead_id": data["lead_id"], "step_number": data["step_number"]},
        )
        return created

    def cancel_followup_schedule(
        self, schedule_id: str, *, reason: str, actor_id: str
    ) -> dict[str, Any]:
        updated = self._request(
            "PATCH",
            "follow_up_schedules",
            params={"id": f"eq.{schedule_id}"},
            json_body={
                "status": "cancelled",
                "cancellation_reason": reason,
                "updated_at": _utc_iso(),
            },
        ).json()
        if not updated:
            raise NotFoundError("Follow-up schedule not found.")
        self.write_audit_log(
            actor_type="owner",
            actor_id=actor_id,
            action="followup.cancelled",
            entity_type="followup",
            entity_id=schedule_id,
            metadata={"reason": reason},
        )
        return updated[0]

    def count_active_followups(self, lead_id: str) -> int:
        return self._count(
            "follow_up_schedules",
            {
                "lead_id": f"eq.{lead_id}",
                "status": "in.(scheduled,approval_pending,approved)",
            },
        )

    def cancel_followups_for_lead(self, *, lead_id: str, reason: str) -> int:
        updated = self._request(
            "PATCH",
            "follow_up_schedules",
            params={
                "lead_id": f"eq.{lead_id}",
                "status": "in.(scheduled,approval_pending,approved)",
            },
            json_body={
                "status": "cancelled",
                "cancellation_reason": reason,
                "updated_at": _utc_iso(),
            },
        ).json()
        return len(updated)

    def update_conversation(
        self,
        *,
        conversation_id: str,
        status: str,
        last_intent: str | None,
        last_message_at: str | None,
        actor_id: str,
    ) -> dict[str, Any]:
        updated = self._request(
            "PATCH",
            "conversations",
            params={"id": f"eq.{conversation_id}"},
            json_body={
                "status": status,
                "last_intent": last_intent,
                "last_message_at": last_message_at,
                "updated_at": _utc_iso(),
            },
        ).json()
        if not updated:
            raise NotFoundError("Conversation not found.")
        return updated[0]

    def update_conversation_analysis(
        self,
        *,
        conversation_id: str,
        ai_summary: str,
        suggested_reply: str,
        actor_id: str,
    ) -> dict[str, Any]:
        updated = self._request(
            "PATCH",
            "conversations",
            params={"id": f"eq.{conversation_id}"},
            json_body={
                "ai_summary": ai_summary,
                "suggested_reply": suggested_reply,
                "updated_at": _utc_iso(),
            },
        ).json()
        if not updated:
            raise NotFoundError("Conversation not found.")
        self.write_audit_log(
            actor_type="owner",
            actor_id=actor_id,
            action="conversation.analyzed",
            entity_type="conversation",
            entity_id=conversation_id,
            metadata={},
        )
        return updated[0]

    def list_conversations(self, *, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._request(
            "GET",
            "conversations",
            params={
                "select": "*,leads(business_name,category,location)",
                "order": "updated_at.desc",
                "limit": str(limit),
            },
        ).json()
        inbound_rows = self._request(
            "GET",
            "inbound_messages",
            params={"select": "conversation_id", "limit": "1000"},
        ).json()
        inbound_counts: dict[str, int] = {}
        for inbound in inbound_rows:
            conversation_id = inbound.get("conversation_id")
            if conversation_id:
                inbound_counts[conversation_id] = inbound_counts.get(conversation_id, 0) + 1

        results: list[dict[str, Any]] = []
        for row in rows:
            lead = row.pop("leads", None) or {}
            results.append(
                {
                    **row,
                    "business_name": lead.get("business_name", ""),
                    "category": lead.get("category", ""),
                    "location": lead.get("location", ""),
                    "inbound_count": inbound_counts.get(row.get("id"), 0),
                }
            )
        return results

    def get_metrics(self) -> dict[str, int]:
        return {
            "leads_total": self._count("leads"),
            "leads_qualified": self._count("leads", {"stage": "eq.qualified"}),
            "leads_suppressed": self._count("leads", {"stage": "eq.suppressed"}),
            "approvals_pending": self._count("approvals", {"status": "eq.pending"}),
            "approvals_ready": self._count("approvals", {"status": "eq.approved"}),
            "messages_sent": self._count(
                "outbound_messages", {"delivery_status": "in.(sent,delivered)"}
            ),
            "replies_received": self._count("inbound_messages"),
            "suppression_total": self._count("suppression_list"),
            "followups_pending": self._count(
                "follow_up_schedules", {"status": "in.(scheduled,approval_pending,approved)"}
            ),
        }

    def get_source_performance(self) -> list[dict[str, Any]]:
        leads = self._request(
            "GET",
            "leads",
            params={"select": "id,source_name,stage", "limit": "1000"},
        ).json()
        outbound = self._request(
            "GET",
            "outbound_messages",
            params={
                "select": "lead_id,delivery_status",
                "delivery_status": "in.(sent,delivered)",
                "limit": "1000",
            },
        ).json()
        inbound = self._request(
            "GET",
            "inbound_messages",
            params={"select": "lead_id", "limit": "1000"},
        ).json()

        lead_sources = {row["id"]: row.get("source_name", "") for row in leads}
        buckets: dict[str, dict[str, Any]] = {}
        qualified_stages = {"qualified", "draft_ready", "approved", "contacted", "replied"}
        for lead in leads:
            source = lead.get("source_name", "") or "unknown"
            bucket = buckets.setdefault(
                source,
                {
                    "source_name": source,
                    "leads": 0,
                    "qualified": 0,
                    "replied": 0,
                    "suppressed": 0,
                    "sent": 0,
                    "replies": 0,
                },
            )
            bucket["leads"] += 1
            if lead.get("stage") in qualified_stages:
                bucket["qualified"] += 1
            if lead.get("stage") == "replied":
                bucket["replied"] += 1
            if lead.get("stage") == "suppressed":
                bucket["suppressed"] += 1

        for row in outbound:
            source = lead_sources.get(row.get("lead_id"))
            if source in buckets:
                buckets[source]["sent"] += 1
        for row in inbound:
            source = lead_sources.get(row.get("lead_id"))
            if source in buckets:
                buckets[source]["replies"] += 1

        return sorted(buckets.values(), key=lambda item: (-item["leads"], item["source_name"]))

    def list_agent_tasks(self, *, limit: int = 50) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            "agent_tasks",
            params={"select": "*", "order": "created_at.desc", "limit": str(limit)},
        ).json()

    def agent_task_summary(self) -> dict[str, int]:
        statuses = [
            "queued",
            "processing",
            "completed",
            "retryable_failed",
            "permanently_failed",
            "cancelled",
        ]
        summary = {status: self._count("agent_tasks", {"status": f"eq.{status}"}) for status in statuses}
        summary["total"] = self._count("agent_tasks")
        return summary

    def mark_draft_sent(self, draft_id: str, *, actor_id: str) -> dict[str, Any]:
        updated = self._request(
            "PATCH",
            "message_drafts",
            params={"id": f"eq.{draft_id}"},
            json_body={"status": "sent", "updated_at": _utc_iso()},
        ).json()
        if not updated:
            raise NotFoundError("Draft not found.")
        self.write_audit_log(
            actor_type="owner",
            actor_id=actor_id,
            action="draft.sent",
            entity_type="draft",
            entity_id=draft_id,
            metadata={},
        )
        return updated[0]

    def consume_approval(self, approval_id: str, *, actor_id: str) -> dict[str, Any]:
        approval = self.get_approval(approval_id)
        if approval["status"] != "approved":
            raise ConflictError("Only an approved record can be consumed.")
        updated = self._request(
            "PATCH",
            "approvals",
            params={"id": f"eq.{approval_id}"},
            json_body={"status": "consumed"},
        ).json()[0]
        self.write_audit_log(
            actor_type="owner",
            actor_id=actor_id,
            action="approval.consumed",
            entity_type="approval",
            entity_id=approval_id,
            metadata={},
        )
        return updated

    def get_outbound_by_idempotency_key(self, key: str) -> dict[str, Any] | None:
        rows = self._request(
            "GET",
            "outbound_messages",
            params={"idempotency_key": f"eq.{key}", "limit": "1"},
        ).json()
        return rows[0] if rows else None

    def create_outbound_message(self, data: dict[str, Any], *, actor_id: str) -> dict[str, Any]:
        created = self._request(
            "POST",
            "outbound_messages",
            json_body={
                "lead_id": data["lead_id"],
                "conversation_id": data.get("conversation_id"),
                "draft_id": data["draft_id"],
                "approval_id": data["approval_id"],
                "channel": data.get("channel", "email"),
                "recipient": data["recipient"],
                "subject": data.get("subject", ""),
                "body": data["body"],
                "message_version": data["message_version"],
                "idempotency_key": data["idempotency_key"],
                "provider": data.get("provider", "resend"),
                "delivery_status": data.get("delivery_status", "queued"),
            },
        ).json()[0]
        self.write_audit_log(
            actor_type="owner",
            actor_id=actor_id,
            action="email.queued",
            entity_type="outbound_message",
            entity_id=created["id"],
            metadata={"approval_id": data["approval_id"], "version": data["message_version"]},
        )
        return created

    def update_outbound_message(
        self,
        outbound_id: str,
        *,
        delivery_status: str,
        provider_message_id: str | None,
        error_detail: str | None,
        sent_at: str | None,
        actor_id: str,
    ) -> dict[str, Any]:
        updated = self._request(
            "PATCH",
            "outbound_messages",
            params={"id": f"eq.{outbound_id}"},
            json_body={
                "delivery_status": delivery_status,
                "provider_message_id": provider_message_id,
                "error_detail": error_detail,
                "sent_at": sent_at,
            },
        ).json()[0]
        self.write_audit_log(
            actor_type="owner",
            actor_id=actor_id,
            action=f"email.{delivery_status}",
            entity_type="outbound_message",
            entity_id=outbound_id,
            metadata={"provider_message_id": provider_message_id},
        )
        return updated

    def count_outbound_sent_since(self, since_iso: str) -> int:
        response = self._request(
            "GET",
            "outbound_messages",
            params={
                "select": "id",
                "created_at": f"gte.{since_iso}",
                "delivery_status": "in.(sent,delivered)",
                "limit": "1000",
            },
            extra_headers={"Prefer": "count=exact"},
        )
        content_range = response.headers.get("content-range", "")
        if "/" in content_range:
            suffix = content_range.split("/")[-1]
            if suffix.isdigit():
                return int(suffix)
        return len(response.json())

    def set_outbound_rfc_message_id(
        self, outbound_id: str, rfc_message_id: str
    ) -> None:
        self._request(
            "PATCH",
            "outbound_messages",
            params={"id": f"eq.{outbound_id}"},
            json_body={"rfc_message_id": rfc_message_id},
        )

    def create_research_run(self, data: dict[str, Any], *, actor_id: str) -> dict[str, Any]:
        created = self._request(
            "POST",
            "research_runs",
            json_body={
                "lead_id": data["lead_id"],
                "model": data.get("model", ""),
                "prompt_version": data.get("prompt_version", "v1"),
                "inputs": data.get("inputs", {}),
                "verified_facts": data.get("verified_facts", []),
                "hypotheses": data.get("hypotheses", []),
                "opportunity_summary": data.get("opportunity_summary", ""),
                "recommended_service": data.get("recommended_service", ""),
                "confidence": data.get("confidence"),
                "rubric_breakdown": data.get("rubric_breakdown", {}),
                "score": data.get("score"),
                "status": data.get("status", "completed"),
            },
        ).json()[0]
        self.write_audit_log(
            actor_type="owner",
            actor_id=actor_id,
            action="research.completed",
            entity_type="lead",
            entity_id=data["lead_id"],
            metadata={"research_run_id": created["id"], "model": data.get("model", "")},
        )
        return created

    def list_research_runs(self, *, lead_id: str, limit: int = 20) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            "research_runs",
            params={
                "select": "*",
                "lead_id": f"eq.{lead_id}",
                "order": "created_at.desc",
                "limit": str(limit),
            },
        ).json()

    def is_recovery_code_used(self, code_hash: str) -> bool:
        rows = self._request(
            "GET",
            "used_recovery_codes",
            params={"code_hash": f"eq.{code_hash.lower()}", "limit": "1"},
        ).json()
        return bool(rows)

    def consume_recovery_code(self, code_hash: str, *, actor_id: str) -> bool:
        normalized = code_hash.lower()
        if self.is_recovery_code_used(normalized):
            return False
        try:
            self._request(
                "POST",
                "used_recovery_codes",
                json_body={"code_hash": normalized},
            )
        except ConflictError:
            return False
        self.write_audit_log(
            actor_type="owner",
            actor_id=actor_id,
            action="auth.recovery_code_consumed",
            entity_type="owner",
            entity_id=actor_id,
            metadata={},
        )
        return True

    def is_suppressed(self, *, channel: str, identifier: str) -> bool:
        rows = self._request(
            "GET",
            "suppression_list",
            params={
                "select": "id",
                "channel": f"eq.{channel}",
                "identifier": f"eq.{identifier.strip().lower()}",
            },
        ).json()
        return bool(rows)

    def create_approval(
        self, *, draft_id: str, expires_in_minutes: int, actor_id: str
    ) -> dict[str, Any]:
        draft = self.get_draft(draft_id)
        if self.is_suppressed(channel=draft["channel"], identifier=draft["recipient"]):
            raise ConflictError("Recipient is suppressed and cannot be queued for approval.")
        expires_at = _utc_iso(_utc_now() + timedelta(minutes=expires_in_minutes))
        token_hash = _hash_token(secrets.token_urlsafe(32))
        created = self._request(
            "POST",
            "approvals",
            json_body={
                "draft_id": draft_id,
                "lead_id": draft["lead_id"],
                "token_hash": token_hash,
                "channel": draft["channel"],
                "recipient": draft["recipient"],
                "approved_message_version": draft["version"],
                "exact_subject_snapshot": draft["subject"],
                "exact_body_snapshot": draft["body"],
                "status": "pending",
                "expires_at": expires_at,
            },
        ).json()[0]
        self.write_audit_log(
            actor_type="owner",
            actor_id=actor_id,
            action="approval.requested",
            entity_type="approval",
            entity_id=created["id"],
            metadata={"draft_id": draft_id, "version": draft["version"]},
        )
        return created

    def decide_approval(
        self,
        *,
        approval_id: str,
        decision: str,
        approver_type: str,
        approver_id: str,
    ) -> dict[str, Any]:
        rows = self._request("GET", "approvals", params={"id": f"eq.{approval_id}", "limit": "1"}).json()
        if not rows:
            raise NotFoundError("Approval record not found.")
        approval = rows[0]
        if approval["status"] != "pending":
            raise ConflictError(f"Approval is already {approval['status']}.")
        now = _utc_now()
        if _parse_iso(approval["expires_at"]) <= now:
            self._request(
                "PATCH",
                "approvals",
                params={"id": f"eq.{approval_id}"},
                json_body={"status": "expired"},
            )
            raise ConflictError("Approval token has expired.")
        draft = self.get_draft(approval["draft_id"])
        if int(draft["version"]) != int(approval["approved_message_version"]):
            self._request(
                "PATCH", "approvals", params={"id": f"eq.{approval_id}"}, json_body={"status": "invalidated"}
            )
            raise ConflictError("Draft was edited after approval request; approval invalidated.")

        new_status = "approved" if decision == "approve" else "rejected"
        decided_at = _utc_iso(now)
        updated = self._request(
            "PATCH",
            "approvals",
            params={"id": f"eq.{approval_id}"},
            json_body={
                "status": new_status,
                "approver_type": approver_type,
                "approver_id": approver_id,
                "decided_at": decided_at,
            },
        ).json()[0]
        self._request(
            "PATCH",
            "message_drafts",
            params={"id": f"eq.{draft['id']}"},
            json_body={"status": new_status, "updated_at": decided_at},
        )
        self.write_audit_log(
            actor_type=approver_type,
            actor_id=approver_id,
            action=f"approval.{new_status}",
            entity_type="approval",
            entity_id=approval_id,
            metadata={"draft_id": draft["id"], "version": draft["version"]},
        )
        return updated

    def list_audit_logs(
        self,
        *,
        entity_type: str | None = None,
        entity_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        params: dict[str, str] = {
            "select": "*",
            "order": "created_at.desc",
            "limit": str(limit),
            "offset": str(offset),
        }
        if entity_type:
            params["entity_type"] = f"eq.{entity_type}"
        if entity_id:
            params["entity_id"] = f"eq.{entity_id}"
        return self._request("GET", "audit_logs", params=params).json()

    def write_audit_log(
        self,
        *,
        actor_type: str,
        actor_id: str,
        action: str,
        entity_type: str,
        entity_id: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "audit_logs",
            json_body={
                "actor_type": actor_type,
                "actor_id": actor_id,
                "action": action,
                "entity_type": entity_type,
                "entity_id": entity_id,
                "metadata": metadata or {},
            },
        ).json()[0]

    def list_settings(self) -> list[dict[str, Any]]:
        return self._request("GET", "app_settings", params={"select": "*", "order": "key.asc"}).json()

    def upsert_setting(self, *, key: str, value: dict[str, Any], updated_by: str) -> dict[str, Any]:
        row = self._request(
            "POST",
            "app_settings",
            params={"on_conflict": "key"},
            extra_headers={"Prefer": "resolution=merge-duplicates,return=representation"},
            json_body={
                "key": key,
                "value": value,
                "updated_by": updated_by,
                "updated_at": _utc_iso(),
            },
        ).json()[0]
        self.write_audit_log(
            actor_type="owner",
            actor_id=updated_by,
            action="settings.updated",
            entity_type="setting",
            entity_id=key,
            metadata={"key": key},
        )
        return row

    def get_gmail_connection(self) -> dict[str, Any] | None:
        rows = self._request(
            "GET",
            "gmail_connections",
            params={"id": "eq.owner", "select": "*", "limit": "1"},
        ).json()
        return rows[0] if rows else None

    def upsert_gmail_connection(
        self, data: dict[str, Any], *, actor_id: str
    ) -> dict[str, Any]:
        now = _utc_iso()
        account_email = str(data.get("account_email") or "").strip().lower()
        status_value = str(data.get("status") or "connected").strip()
        existing = self._request(
            "GET",
            "gmail_connections",
            params={"id": "eq.owner", "select": "connected_at", "limit": "1"},
        ).json()
        connected_at = existing[0]["connected_at"] if existing else now
        row = self._request(
            "POST",
            "gmail_connections",
            params={"on_conflict": "id"},
            extra_headers={"Prefer": "resolution=merge-duplicates,return=representation"},
            json_body={
                "id": "owner",
                "account_email": account_email,
                "refresh_token_encrypted": str(data["refresh_token_encrypted"]),
                "scopes": str(data.get("scopes") or ""),
                "status": status_value,
                "connected_at": connected_at,
                "updated_at": now,
            },
        ).json()[0]
        self.write_audit_log(
            actor_type="owner",
            actor_id=actor_id,
            action="gmail.connected",
            entity_type="gmail_connection",
            entity_id="owner",
            metadata={"account_email": account_email, "status": status_value},
        )
        return row

    def create_gmail_oauth_state(
        self, *, state_hash: str, expires_at: str
    ) -> dict[str, Any]:
        now = _utc_iso()
        self._request(
            "DELETE",
            "gmail_oauth_states",
            params={"expires_at": f"lte.{now}"},
        )
        row = self._request(
            "POST",
            "gmail_oauth_states",
            extra_headers={"Prefer": "return=representation"},
            json_body={
                "state_hash": state_hash,
                "created_at": now,
                "expires_at": expires_at,
                "consumed_at": None,
            },
        ).json()
        return row[0] if isinstance(row, list) and row else {"state_hash": state_hash}

    def consume_gmail_oauth_state(self, *, state_hash: str, now_iso: str) -> bool:
        # PostgREST PATCH is one conditional UPDATE, so only one concurrent
        # callback can change consumed_at from NULL.
        updated = self._request(
            "PATCH",
            "gmail_oauth_states",
            params={
                "state_hash": f"eq.{state_hash}",
                "consumed_at": "is.null",
                "expires_at": f"gt.{now_iso}",
            },
            extra_headers={"Prefer": "return=representation"},
            json_body={"consumed_at": now_iso},
        ).json()
        return isinstance(updated, list) and len(updated) == 1

    def acquire_gmail_sync_lease(
        self, *, owner: str, now_iso: str, lease_expires_at: str
    ) -> bool:
        updated = self._request(
            "PATCH",
            "gmail_connections",
            params={
                "id": "eq.owner",
                "status": "eq.connected",
                "or": (
                    "(sync_lease_expires_at.is.null,"
                    f"sync_lease_expires_at.lte.{now_iso})"
                ),
            },
            extra_headers={"Prefer": "return=representation"},
            json_body={
                "sync_lease_owner": owner,
                "sync_lease_expires_at": lease_expires_at,
            },
        ).json()
        return isinstance(updated, list) and len(updated) == 1

    def release_gmail_sync_lease(self, *, owner: str) -> None:
        self._request(
            "PATCH",
            "gmail_connections",
            params={"id": "eq.owner", "sync_lease_owner": f"eq.{owner}"},
            json_body={"sync_lease_owner": None, "sync_lease_expires_at": None},
        )

    def update_gmail_sync_state(
        self, *, history_id: str, last_synced_at: str, owner: str
    ) -> bool:
        updated = self._request(
            "PATCH",
            "gmail_connections",
            params={"id": "eq.owner", "sync_lease_owner": f"eq.{owner}"},
            extra_headers={"Prefer": "return=representation"},
            json_body={
                "history_id": history_id,
                "last_synced_at": last_synced_at,
                "sync_lease_owner": None,
                "sync_lease_expires_at": None,
                "updated_at": _utc_iso(),
            },
        ).json()
        return isinstance(updated, list) and len(updated) == 1

    def set_gmail_connection_status(self, *, status_value: str, actor_id: str) -> None:
        self._request(
            "PATCH",
            "gmail_connections",
            params={"id": "eq.owner"},
            json_body={
                "status": status_value,
                "sync_lease_owner": None,
                "sync_lease_expires_at": None,
                "updated_at": _utc_iso(),
            },
        )
        self.write_audit_log(
            actor_type="owner",
            actor_id=actor_id,
            action="gmail.status_changed",
            entity_type="gmail_connection",
            entity_id="owner",
            metadata={"status": status_value},
        )

    def get_gmail_thread_link(self, thread_id: str) -> dict[str, Any] | None:
        rows = self._request(
            "GET",
            "gmail_thread_links",
            params={"thread_id": f"eq.{thread_id}", "select": "*", "limit": "1"},
        ).json()
        return rows[0] if rows else None

    def save_gmail_thread_link(
        self, *, thread_id: str, lead_id: str, conversation_id: str | None
    ) -> dict[str, Any]:
        rows = self._request(
            "POST",
            "gmail_thread_links",
            params={"on_conflict": "thread_id"},
            extra_headers={"Prefer": "resolution=merge-duplicates,return=representation"},
            json_body={
                "thread_id": thread_id,
                "lead_id": lead_id,
                "conversation_id": conversation_id,
                "created_at": _utc_iso(),
            },
        ).json()
        if isinstance(rows, list) and rows:
            return rows[0]
        existing = self.get_gmail_thread_link(thread_id)
        return existing or {"thread_id": thread_id, "lead_id": lead_id}

    def find_lead_id_by_rfc_message_id(self, message_id: str) -> str | None:
        normalized = message_id.strip().strip("<>").strip()
        if not normalized:
            return None
        rows = self._request(
            "GET",
            "outbound_messages",
            params={
                "select": "lead_id",
                "or": (
                    f"(rfc_message_id.ilike.{normalized},"
                    f"provider_message_id.eq.{normalized})"
                ),
                "order": "created_at.desc",
                "limit": "1",
            },
        ).json()
        return str(rows[0]["lead_id"]) if rows and isinstance(rows[0], dict) else None

    def list_outbound_messages_for_lead(
        self, lead_id: str, limit: int = 20
    ) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            "outbound_messages",
            params={
                "lead_id": f"eq.{lead_id}",
                "select": "*",
                "order": "created_at.desc",
                "limit": str(limit),
            },
        ).json()

    def is_system_paused(self) -> bool:
        rows = self._request(
            "GET",
            "app_settings",
            params={"key": "eq.system_control", "select": "value", "limit": "1"},
        ).json()
        if not rows:
            return False
        value = rows[0].get("value") if isinstance(rows[0], dict) else None
        return bool(value.get("paused")) if isinstance(value, dict) else False

    def set_system_paused(
        self, *, paused: bool, reason: str, actor_id: str
    ) -> dict[str, Any]:
        result = self.upsert_setting(
            key="system_control",
            value={"paused": paused, "reason": reason},
            updated_by=actor_id,
        )
        self.write_audit_log(
            actor_type="owner",
            actor_id=actor_id,
            action="system.paused" if paused else "system.resumed",
            entity_type="system",
            entity_id="relay",
            metadata={"reason": reason},
        )
        return result

    def enqueue_task(
        self,
        *,
        task_type: str,
        idempotency_key: str,
        payload: dict[str, Any],
        lead_id: str | None = None,
        max_attempts: int = 3,
    ) -> dict[str, Any]:
        existing = self._request(
            "GET",
            "agent_tasks",
            params={"idempotency_key": f"eq.{idempotency_key}", "limit": "1"},
        ).json()
        if existing:
            return existing[0]
        return self._request(
            "POST",
            "agent_tasks",
            json_body={
                "task_type": task_type,
                "lead_id": lead_id,
                "payload": payload,
                "status": "queued",
                "idempotency_key": idempotency_key,
                "max_attempts": max_attempts,
                "next_run_at": _utc_iso(),
            },
        ).json()[0]

    def claim_due_tasks(
        self, *, worker_id: str, limit: int = 10, lease_seconds: int = 60
    ) -> list[dict[str, Any]]:
        now = _utc_now()
        now_iso = _utc_iso(now)
        lease_until = _utc_iso(now + timedelta(seconds=lease_seconds))
        due = self._request(
            "GET",
            "agent_tasks",
            params={
                "select": "*",
                "or": (
                    f"(and(status.in.(queued,retryable_failed),next_run_at.lte.{now_iso}),"
                    f"and(status.eq.processing,lease_expires_at.lte.{now_iso}))"
                ),
                "order": "next_run_at.asc",
                "limit": str(limit),
            },
        ).json()
        claimed: list[dict[str, Any]] = []
        for task in due:
            updated = self._request(
                "PATCH",
                "agent_tasks",
                params={"id": f"eq.{task['id']}"},
                json_body={
                    "status": "processing",
                    "lease_owner": worker_id,
                    "lease_expires_at": lease_until,
                    "updated_at": now_iso,
                },
            ).json()
            if updated:
                claimed.append(updated[0])
        return claimed

    def complete_task(self, *, task_id: str, worker_id: str) -> dict[str, Any]:
        rows = self._request(
            "PATCH",
            "agent_tasks",
            params={"id": f"eq.{task_id}", "lease_owner": f"eq.{worker_id}"},
            json_body={
                "status": "completed",
                "lease_owner": None,
                "lease_expires_at": None,
                "updated_at": _utc_iso(),
            },
        ).json()
        if not rows:
            raise ConflictError("Task not found or lease held by another worker.")
        return rows[0]

    def fail_task(self, *, task_id: str, worker_id: str, error: str) -> dict[str, Any]:
        rows = self._request("GET", "agent_tasks", params={"id": f"eq.{task_id}", "limit": "1"}).json()
        if not rows:
            raise NotFoundError("Task not found.")
        task = rows[0]
        if task.get("lease_owner") != worker_id:
            raise ConflictError("Task lease is held by another worker.")
        now = _utc_now()
        attempts = int(task["attempt_count"]) + 1
        max_attempts = int(task["max_attempts"])
        if attempts >= max_attempts:
            new_status = "permanently_failed"
            next_run = _utc_iso(now)
        else:
            new_status = "retryable_failed"
            backoff = min(3600, 15 * (2 ** (attempts - 1)))
            next_run = _utc_iso(now + timedelta(seconds=backoff))
        return self._request(
            "PATCH",
            "agent_tasks",
            params={"id": f"eq.{task_id}"},
            json_body={
                "status": new_status,
                "attempt_count": attempts,
                "next_run_at": next_run,
                "last_error": error[:1000],
                "lease_owner": None,
                "lease_expires_at": None,
                "updated_at": _utc_iso(now),
            },
        ).json()[0]

    def cancel_task(self, *, task_id: str, reason: str) -> dict[str, Any]:
        rows = self._request(
            "PATCH",
            "agent_tasks",
            params={"id": f"eq.{task_id}"},
            json_body={
                "status": "cancelled",
                "last_error": reason[:1000],
                "lease_owner": None,
                "lease_expires_at": None,
                "updated_at": _utc_iso(),
            },
        ).json()
        if not rows:
            raise NotFoundError("Task not found.")
        return rows[0]


def build_repository(settings: Settings) -> RelayRepository:
    if settings.storage_backend == "supabase":
        return SupabaseRestRepository(
            supabase_url=settings.supabase_url,
            service_role_key=settings.supabase_service_role_key,
        )
    if settings.environment == "production":
        raise RuntimeError("Supabase configuration is required in production.")
    return SqliteDevRepository(settings.dev_sqlite_path)
