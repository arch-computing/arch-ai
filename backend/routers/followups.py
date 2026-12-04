# backend/routers/followups.py
"""Automated follow-up scheduling, dispatch, and rule playbook routes."""

from typing import Optional

from fastapi import APIRouter, HTTPException

from backend.followup_engine import followup_engine
from backend.schemas import (
    FollowUpCreateRequest,
    FollowUpRuleCreateRequest,
    FollowUpRuleToggleRequest,
)

router = APIRouter(prefix="/api/followups", tags=["Follow-Ups"])


@router.get("")
def list_followups(status: Optional[str] = None):
    return followup_engine.list_followups(status=status)


@router.post("")
def schedule_followup_endpoint(payload: FollowUpCreateRequest):
    return followup_engine.schedule_followup(
        customer_name=payload.customer_name,
        message_content=payload.message_content,
        delay_minutes=payload.delay_minutes,
        channel=payload.channel,
        trigger_event=payload.trigger_event,
        conversation_id=payload.conversation_id,
        customer_email=payload.customer_email,
    )


@router.post("/dispatch")
def dispatch_due_followups_endpoint():
    return followup_engine.dispatch_due_followups()


@router.post("/{followup_id}/send-now")
def send_followup_now_endpoint(followup_id: str):
    res = followup_engine.deliver_followup(followup_id)
    if not res.get("success"):
        raise HTTPException(status_code=404, detail=res.get("error", "Follow-up not found"))
    return res


@router.post("/{followup_id}/cancel")
def cancel_followup_endpoint(followup_id: str):
    res = followup_engine.cancel_followup(followup_id)
    if not res.get("success"):
        raise HTTPException(status_code=404, detail=res.get("error", "Follow-up not found"))
    return res


@router.get("/rules")
def list_followup_rules_endpoint():
    return {"rules": followup_engine.list_rules()}


@router.post("/rules")
def create_followup_rule_endpoint(payload: FollowUpRuleCreateRequest):
    return followup_engine.create_rule(
        name=payload.name,
        trigger_event=payload.trigger_event,
        delay_minutes=payload.delay_minutes,
        channel=payload.channel,
        message_template=payload.message_template,
    )


@router.post("/rules/{rule_id}/toggle")
def toggle_followup_rule_endpoint(rule_id: str, payload: Optional[FollowUpRuleToggleRequest] = None):
    active_val = payload.active if payload else None
    res = followup_engine.toggle_rule(rule_id, active=active_val)
    if not res.get("success"):
        raise HTTPException(status_code=404, detail=res.get("error", "Rule not found"))
    return res
