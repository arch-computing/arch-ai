# backend/schemas.py
"""Pydantic request payload models for Arch Agent REST API endpoints."""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


# --- Core Chat, Config & Tools ---

class ChatRequest(BaseModel):
    conversation_id: str
    message: str
    customer_info: Optional[Dict[str, Any]] = None


class AgentConfigUpdate(BaseModel):
    agent_name: Optional[str] = None
    agent_title: Optional[str] = None
    greeting_message: Optional[str] = None
    proactive_message: Optional[str] = None
    brand_color: Optional[str] = None
    avatar_url: Optional[str] = None
    system_prompt: Optional[str] = None
    llm_provider: Optional[str] = None
    api_key: Optional[str] = None
    model_name: Optional[str] = None
    confidence_threshold: Optional[float] = None
    enable_orders_tool: Optional[int] = None
    enable_refunds_tool: Optional[int] = None
    enable_callbacks_tool: Optional[int] = None
    enable_escalation_tool: Optional[int] = None
    enable_booking_tool: Optional[int] = None
    enable_followup_tool: Optional[int] = None
    enable_proactive_harness: Optional[int] = None
    enable_self_learning: Optional[int] = None
    industry_profile: Optional[str] = None
    organization_name: Optional[str] = None
    human_notification_email: Optional[str] = None
    security_mode: Optional[str] = None
    enable_pii_redaction: Optional[int] = None
    enable_prompt_injection_shield: Optional[int] = None
    require_harness_approval: Optional[int] = None
    harness_max_actions_per_hour: Optional[int] = None
    harness_circuit_open: Optional[int] = None
    require_webhook_signatures: Optional[int] = None
    api_rate_limit_per_min: Optional[int] = None


class ToolExecRequest(BaseModel):
    tool_name: str
    arguments: Dict[str, Any]
    conversation_id: Optional[str] = None


# --- Conversations & Knowledge Base ---

class HumanReplyRequest(BaseModel):
    content: str
    agent_name: Optional[str] = "Human Specialist"


class CSATRequest(BaseModel):
    rating: int = Field(..., ge=1, le=5)
    feedback: Optional[str] = ""


class KnowledgeDocCreate(BaseModel):
    title: str
    source_type: str = "faq"
    source_url: Optional[str] = ""
    content: str


# --- Security & Governance ---

class SecurityPolicyUpdate(BaseModel):
    security_mode: Optional[str] = None
    enable_pii_redaction: Optional[int] = None
    enable_prompt_injection_shield: Optional[int] = None
    require_harness_approval: Optional[int] = None
    harness_max_actions_per_hour: Optional[int] = None
    harness_circuit_open: Optional[int] = None
    require_webhook_signatures: Optional[int] = None
    api_rate_limit_per_min: Optional[int] = None


class GuardrailTestRequest(BaseModel):
    text: str
    context: Optional[str] = "redteam_simulator"


class ApprovalDecisionRequest(BaseModel):
    reviewed_by: Optional[str] = "Admin"
    note: Optional[str] = ""


# --- Operator Notifications ---

class NotificationSettingsUpdate(BaseModel):
    human_notification_email: Optional[str] = None
    notify_on_escalation: Optional[int] = None
    notify_on_booking: Optional[int] = None
    notify_booking_reminder: Optional[int] = None
    booking_reminder_minutes: Optional[int] = None
    notify_sound_enabled: Optional[int] = None
    alert_phone_number: Optional[str] = None
    alert_webhook_url: Optional[str] = None


class NotificationTestRequest(BaseModel):
    alert_type: Optional[str] = "escalation"


# --- Bookings & Follow-Ups ---

class BookingCreateRequest(BaseModel):
    service_id: Optional[str] = "SVC-DEMO"
    customer_name: str
    booking_date: Optional[str] = None
    start_time: Optional[str] = None
    customer_email: Optional[str] = ""
    customer_phone: Optional[str] = ""
    notes: Optional[str] = ""
    conversation_id: Optional[str] = None
    timezone: Optional[str] = "UTC"


class BookingStatusUpdateRequest(BaseModel):
    status: str
    new_date: Optional[str] = None
    new_time: Optional[str] = None
    notes: Optional[str] = None


class FollowUpCreateRequest(BaseModel):
    customer_name: str
    message_content: str
    delay_minutes: Optional[int] = 30
    channel: Optional[str] = "in_chat"
    trigger_event: Optional[str] = "manual"
    conversation_id: Optional[str] = None
    customer_email: Optional[str] = ""


class FollowUpRuleCreateRequest(BaseModel):
    name: str
    trigger_event: str
    delay_minutes: int = 30
    channel: str = "in_chat"
    message_template: str


class FollowUpRuleToggleRequest(BaseModel):
    active: Optional[int] = None


# --- Agentic Harness & Self-Learning ---

class HarnessScanRequest(BaseModel):
    max_actions: Optional[int] = 4


class SubagentDelegateRequest(BaseModel):
    subagent_type: str
    objective: str
    conversation_id: Optional[str] = None
    customer_name: Optional[str] = None
    customer_email: Optional[str] = None
    payload: Optional[Dict[str, Any]] = None


class SkillCreateRequest(BaseModel):
    name: str
    category: Optional[str] = "resolution"
    trigger_patterns: List[str] = Field(default_factory=list)
    instructions: str


class SkillToggleRequest(BaseModel):
    active: Optional[int] = None


class MemoryCreateRequest(BaseModel):
    scope: str = "operational"
    subject_key: str
    content: str
    confidence: Optional[float] = 0.88
    source_conversation_id: Optional[str] = None


# --- Omnichannel & Connectors ---

class OmnichannelIngestRequest(BaseModel):
    channel: str
    external_handle: str
    message: str
    customer_name: Optional[str] = None
    customer_email: Optional[str] = None
    customer_phone: Optional[str] = None
    subject: Optional[str] = None
    conversation_id: Optional[str] = None
    external_message_id: Optional[str] = None


class ConnectorUpdateRequest(BaseModel):
    enabled: Optional[int] = None
    sender_address: Optional[str] = None
    verify_token: Optional[str] = None
    provider: Optional[str] = None
    config: Optional[Dict[str, Any]] = None


# --- Multi-Industry Blueprints & Universal Records ---

class IndustryApplyRequest(BaseModel):
    industry_id: str
    organization_name: Optional[str] = None
    load_starter_pack: Optional[bool] = True


class DomainRecordCreateRequest(BaseModel):
    title: str
    customer_name: str
    record_type: Optional[str] = "service_request"
    industry_id: Optional[str] = None
    customer_email: Optional[str] = ""
    status: Optional[str] = "Open"
    priority: Optional[str] = "medium"
    assigned_team: Optional[str] = "Operations"
    reference_code: Optional[str] = ""
    due_or_eta: Optional[str] = "Within 24 hours"
    notes: Optional[str] = ""


class DomainRecordStatusRequest(BaseModel):
    status: str
    notes: Optional[str] = None
