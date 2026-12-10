from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

WebsiteStatus = Literal["unknown", "not_found", "has_website", "outdated", "opportunity"]
LeadStage = Literal[
    "discovered",
    "needs_review",
    "researched",
    "qualified",
    "draft_ready",
    "approved",
    "contacted",
    "replied",
    "rejected",
    "suppressed",
]
DraftStatus = Literal["draft", "needs_review", "approved", "rejected", "sent", "failed"]
ApprovalStatus = Literal["pending", "approved", "rejected", "expired", "invalidated", "consumed"]
TaskStatus = Literal[
    "queued",
    "processing",
    "completed",
    "retryable_failed",
    "permanently_failed",
    "cancelled",
]


class LeadCreate(BaseModel):
    business_name: str = Field(min_length=2, max_length=200)
    category: str = Field(default="", max_length=120)
    location: str = Field(default="", max_length=160)
    source_name: str = Field(default="manual", min_length=1, max_length=80)
    source_url: str | None = Field(default=None, max_length=500)
    provider_id: str | None = Field(default=None, max_length=200)
    contact_channel: Literal["email"] = "email"
    contact_email: str | None = Field(default=None, max_length=254)
    contact_phone: str | None = Field(default=None, max_length=40)
    website_url: str | None = Field(default=None, max_length=500)
    website_status: WebsiteStatus = "unknown"
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    score: float | None = Field(default=None, ge=0, le=100)
    stage: LeadStage = "discovered"
    notes: str = Field(default="", max_length=4000)


class LeadUpdate(BaseModel):
    business_name: str | None = Field(default=None, min_length=2, max_length=200)
    category: str | None = Field(default=None, max_length=120)
    location: str | None = Field(default=None, max_length=160)
    source_url: str | None = Field(default=None, max_length=500)
    contact_email: str | None = Field(default=None, max_length=254)
    contact_phone: str | None = Field(default=None, max_length=40)
    website_url: str | None = Field(default=None, max_length=500)
    website_status: WebsiteStatus | None = None
    evidence: list[dict[str, Any]] | None = None
    score: float | None = Field(default=None, ge=0, le=100)
    stage: LeadStage | None = None
    notes: str | None = Field(default=None, max_length=4000)


class LeadOut(BaseModel):
    id: str
    business_name: str
    normalized_name: str
    category: str
    location: str
    source_name: str
    source_url: str | None
    provider_id: str | None
    contact_channel: str
    contact_email: str | None
    contact_phone: str | None
    website_url: str | None
    domain: str | None
    website_status: WebsiteStatus
    evidence: list[dict[str, Any]]
    score: float | None
    stage: LeadStage
    notes: str
    created_at: str
    updated_at: str


class LeadListResponse(BaseModel):
    items: list[LeadOut]
    total: int


class DraftCreate(BaseModel):
    lead_id: str = Field(min_length=1, max_length=64)
    channel: Literal["email"] = "email"
    recipient: str = Field(min_length=3, max_length=254)
    subject: str = Field(default="", max_length=200)
    body: str = Field(min_length=1, max_length=4000)
    evidence_summary: str = Field(default="", max_length=2000)


class DraftUpdate(BaseModel):
    recipient: str | None = Field(default=None, min_length=3, max_length=254)
    subject: str | None = Field(default=None, max_length=200)
    body: str | None = Field(default=None, min_length=1, max_length=4000)
    evidence_summary: str | None = Field(default=None, max_length=2000)


class DraftOut(BaseModel):
    id: str
    lead_id: str
    research_run_id: str | None
    channel: str
    recipient: str
    subject: str
    body: str
    version: int
    evidence_summary: str
    status: DraftStatus
    created_at: str
    updated_at: str


class ApprovalCreate(BaseModel):
    draft_id: str = Field(min_length=1, max_length=64)
    expires_in_minutes: int = Field(default=60, ge=5, le=10080)


class ApprovalDecisionRequest(BaseModel):
    decision: Literal["approve", "reject"]


class ApprovalOut(BaseModel):
    id: str
    draft_id: str
    lead_id: str
    channel: str
    recipient: str
    approved_message_version: int
    exact_subject_snapshot: str
    exact_body_snapshot: str
    status: ApprovalStatus
    approver_type: str | None
    approver_id: str | None
    expires_at: str
    decided_at: str | None
    created_at: str
    telegram_notified: bool = False


class SourcePerformanceOut(BaseModel):
    source_name: str
    leads: int
    qualified: int
    replied: int
    suppressed: int
    sent: int
    replies: int


class SourcePerformanceResponse(BaseModel):
    items: list[SourcePerformanceOut]


class FollowupScheduleOut(BaseModel):
    id: str
    lead_id: str
    conversation_id: str | None
    step_number: int
    due_at: str
    status: str
    cancellation_reason: str | None
    idempotency_key: str
    created_at: str
    updated_at: str


class FollowupStatusResponse(BaseModel):
    enabled: bool
    gate_verified: bool
    max_followups: int
    interval_days: int
    items: list[FollowupScheduleOut]


class DashboardMetrics(BaseModel):
    leads_total: int
    leads_qualified: int
    leads_suppressed: int
    approvals_pending: int
    approvals_ready: int
    messages_sent: int
    replies_received: int
    suppression_total: int
    followups_pending: int


class ConversationSummaryOut(BaseModel):
    id: str
    lead_id: str
    channel: str
    status: str
    last_intent: str | None
    last_message_at: str | None
    business_name: str
    category: str
    location: str
    inbound_count: int


class ConversationListResponse(BaseModel):
    items: list[ConversationSummaryOut]


class ConversationOut(BaseModel):
    id: str
    lead_id: str
    channel: str
    status: str
    last_intent: str | None
    last_message_at: str | None
    created_at: str
    updated_at: str


class InboundMessageOut(BaseModel):
    id: str
    lead_id: str | None
    conversation_id: str | None
    channel: str
    sender: str
    recipient: str
    subject: str
    body: str
    provider_event_id: str
    intent: str | None
    classification_confidence: float | None
    received_at: str
    created_at: str


class InboundMessageListResponse(BaseModel):
    items: list[InboundMessageOut]


class OutboundMessageOut(BaseModel):
    id: str
    lead_id: str
    draft_id: str
    approval_id: str
    channel: str
    recipient: str
    subject: str
    body: str
    message_version: int
    idempotency_key: str
    provider: str
    provider_message_id: str | None
    delivery_status: str
    error_detail: str | None
    sent_at: str | None
    created_at: str


class LeadDetailResponse(BaseModel):
    lead: LeadOut
    drafts: list[DraftOut]
    approvals: list[ApprovalOut]
    activity: list[AuditLogOut]
    conversation: ConversationOut | None = None
    inbound_messages: list[InboundMessageOut] = Field(default_factory=list)


class AuditLogOut(BaseModel):
    id: str
    actor_type: str
    actor_id: str
    action: str
    entity_type: str
    entity_id: str
    metadata: dict[str, Any]
    created_at: str


class AuditLogListResponse(BaseModel):
    items: list[AuditLogOut]


class SettingUpdate(BaseModel):
    value: dict[str, Any]


class SettingOut(BaseModel):
    key: str
    value: dict[str, Any]
    updated_by: str
    updated_at: str


class AgentTaskOut(BaseModel):
    id: str
    task_type: str
    lead_id: str | None
    payload: dict[str, Any]
    status: TaskStatus
    idempotency_key: str
    lease_owner: str | None
    lease_expires_at: str | None
    attempt_count: int
    max_attempts: int
    next_run_at: str
    last_error: str | None
    created_at: str
    updated_at: str


class AgentTaskSummaryOut(BaseModel):
    total: int
    queued: int
    processing: int
    completed: int
    retryable_failed: int
    permanently_failed: int
    cancelled: int


class AgentStatusResponse(BaseModel):
    summary: AgentTaskSummaryOut
    tasks: list[AgentTaskOut]
    worker_enabled: bool
    note: str
