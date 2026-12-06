from __future__ import annotations

import json
import sqlite3

import httpx
import pytest

from app.integrations.repository import (
    DuplicateLeadError,
    SqliteDevRepository,
    SupabaseRestRepository,
)
from app.services.outbox import DurableOutboxService


def test_outbox_idempotency_lease_recovery_and_backoff(tmp_path) -> None:
    db_path = str(tmp_path / "outbox.db")
    repo = SqliteDevRepository(db_path)
    outbox_a = DurableOutboxService(repo, worker_id="worker-1")

    t1 = outbox_a.enqueue(
        task_type="send_email",
        idempotency_key="send:draft-1:v1",
        payload={"draft_id": "draft-1"},
        max_attempts=2,
    )
    t2 = outbox_a.enqueue(
        task_type="send_email",
        idempotency_key="send:draft-1:v1",
        payload={"draft_id": "draft-1"},
        max_attempts=2,
    )
    assert t1["id"] == t2["id"]

    claimed = outbox_a.recover_and_claim(limit=5, lease_seconds=60)
    assert len(claimed) == 1
    assert claimed[0]["status"] == "processing"

    # Simulate worker crash with expired lease
    conn = sqlite3.connect(db_path)
    conn.execute(
        "UPDATE agent_tasks SET lease_expires_at = '2020-01-01T00:00:00+00:00' WHERE id = ?",
        (t1["id"],),
    )
    conn.commit()
    conn.close()

    outbox_b = DurableOutboxService(repo, worker_id="worker-2")
    recovered = outbox_b.recover_and_claim(limit=5, lease_seconds=60)
    assert len(recovered) == 1
    assert recovered[0]["lease_owner"] == "worker-2"

    failed_once = outbox_b.fail(t1["id"], "Temporary SMTP error")
    assert failed_once["status"] == "retryable_failed"
    assert failed_once["attempt_count"] == 1

    # Make task immediately due and fail a second time -> permanently_failed
    conn = sqlite3.connect(db_path)
    conn.execute(
        "UPDATE agent_tasks SET next_run_at = '2020-01-01T00:00:00+00:00' WHERE id = ?",
        (t1["id"],),
    )
    conn.commit()
    conn.close()

    reclaimed = outbox_b.recover_and_claim(limit=5, lease_seconds=60)
    assert len(reclaimed) == 1
    failed_twice = outbox_b.fail(t1["id"], "Permanent failure")
    assert failed_twice["status"] == "permanently_failed"


def test_supabase_rest_repository_contract() -> None:
    seen_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append(request)
        if request.method == "GET" and request.url.path.endswith("/leads"):
            return httpx.Response(200, json=[], headers={"content-range": "0-0/0"})
        if request.method == "POST" and request.url.path.endswith("/leads"):
            body = json.loads(request.content.decode("utf-8"))
            if body.get("business_name") == "Conflict Cafe":
                return httpx.Response(409, json={"message": "duplicate key"})
            return httpx.Response(
                201,
                json=[
                    {
                        **body,
                        "id": "11111111-1111-1111-1111-111111111111",
                        "created_at": "2026-12-07T00:00:00+00:00",
                        "updated_at": "2026-12-07T00:00:00+00:00",
                    }
                ],
            )
        if request.method == "POST" and request.url.path.endswith("/audit_logs"):
            return httpx.Response(201, json=[{"id": "audit-1"}])
        return httpx.Response(404, json={"message": "not found"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    repo = SupabaseRestRepository(
        supabase_url="https://demo.supabase.co",
        service_role_key="service-role-secret",
        client=client,
    )

    created = repo.create_lead(
        {"business_name": "Fresh Bistro", "website_url": "https://freshbistro.example"},
        actor_id="owner@relay.local",
    )
    assert created["id"] == "11111111-1111-1111-1111-111111111111"
    assert seen_requests[0].headers["apikey"] == "service-role-secret"
    assert seen_requests[0].headers["authorization"] == "Bearer service-role-secret"

    with pytest.raises(DuplicateLeadError):
        repo.create_lead({"business_name": "Conflict Cafe"}, actor_id="owner@relay.local")
