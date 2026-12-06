from __future__ import annotations

from typing import Any

from app.integrations.repository import RelayRepository


class DurableOutboxService:
    """Coordinates idempotent task queueing, lease claiming, retries, and cancellation."""

    def __init__(self, repo: RelayRepository, worker_id: str = "render-api-worker") -> None:
        self._repo = repo
        self._worker_id = worker_id

    def enqueue(
        self,
        *,
        task_type: str,
        idempotency_key: str,
        payload: dict[str, Any],
        lead_id: str | None = None,
        max_attempts: int = 3,
    ) -> dict[str, Any]:
        return self._repo.enqueue_task(
            task_type=task_type,
            idempotency_key=idempotency_key,
            payload=payload,
            lead_id=lead_id,
            max_attempts=max_attempts,
        )

    def recover_and_claim(self, *, limit: int = 10, lease_seconds: int = 60) -> list[dict[str, Any]]:
        """Claim due queued/retryable tasks and recover any expired leases after backend restart."""
        return self._repo.claim_due_tasks(
            worker_id=self._worker_id,
            limit=limit,
            lease_seconds=lease_seconds,
        )

    def complete(self, task_id: str) -> dict[str, Any]:
        return self._repo.complete_task(task_id=task_id, worker_id=self._worker_id)

    def fail(self, task_id: str, error: str) -> dict[str, Any]:
        return self._repo.fail_task(task_id=task_id, worker_id=self._worker_id, error=error)

    def cancel(self, task_id: str, reason: str) -> dict[str, Any]:
        return self._repo.cancel_task(task_id=task_id, reason=reason)
