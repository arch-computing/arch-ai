# backend/routers/harness.py
"""Foundational Agentic Harness, HITL approvals, and Hermes self-learning routes."""

from typing import Optional

from fastapi import APIRouter, HTTPException

from backend.agent_harness import agent_harness
from backend.schemas import (
    ApprovalDecisionRequest,
    HarnessScanRequest,
    MemoryCreateRequest,
    SkillCreateRequest,
    SkillToggleRequest,
    SubagentDelegateRequest,
)
from backend.self_learning import self_learning_engine

router = APIRouter(prefix="/api/harness", tags=["Agentic Harness & Self-Learning"])


@router.get("/overview")
def get_harness_overview():
    return agent_harness.get_overview()


@router.post("/scan")
def trigger_proactive_scan(payload: Optional[HarnessScanRequest] = None):
    max_actions = payload.max_actions if payload and payload.max_actions else 4
    return agent_harness.run_proactive_scan(max_actions=max_actions)


@router.post("/delegate")
def delegate_subagent_endpoint(payload: SubagentDelegateRequest):
    res = agent_harness.assign_subagent(
        subagent_type=payload.subagent_type,
        objective=payload.objective,
        conversation_id=payload.conversation_id,
        customer_name=payload.customer_name,
        customer_email=payload.customer_email,
        payload=payload.payload or {"force": True},
    )
    if not res.get("success"):
        raise HTTPException(status_code=400, detail=res.get("error", "Subagent delegation failed"))
    return res


@router.post("/learn")
def trigger_self_learning_cycle():
    return self_learning_engine.run_self_improvement_cycle()


@router.get("/skills")
def list_harness_skills():
    return {"skills": self_learning_engine.list_skills()}


@router.post("/skills")
def create_harness_skill(payload: SkillCreateRequest):
    res = self_learning_engine.create_skill(
        name=payload.name,
        category=payload.category or "resolution",
        trigger_patterns=payload.trigger_patterns,
        instructions=payload.instructions,
        source="manual",
    )
    if not res.get("success"):
        raise HTTPException(status_code=400, detail=res.get("error", "Could not create skill"))
    return res


@router.post("/skills/{skill_id}/toggle")
def toggle_harness_skill(skill_id: str, payload: Optional[SkillToggleRequest] = None):
    active_val = payload.active if payload else None
    res = self_learning_engine.toggle_skill(skill_id, active=active_val)
    if not res.get("success"):
        raise HTTPException(status_code=404, detail=res.get("error", "Skill not found"))
    return res


@router.get("/memories")
def list_harness_memories(scope: Optional[str] = None):
    return {"memories": self_learning_engine.list_memories(scope=scope)}


@router.post("/memories")
def create_harness_memory(payload: MemoryCreateRequest):
    res = self_learning_engine.store_memory(
        scope=payload.scope,
        subject_key=payload.subject_key,
        content=payload.content,
        confidence=payload.confidence or 0.88,
        source_conversation_id=payload.source_conversation_id,
    )
    if not res.get("success"):
        raise HTTPException(status_code=400, detail=res.get("error", "Unable to store memory"))
    return res


@router.post("/approvals/{approval_id}/approve")
def approve_harness_action_endpoint(approval_id: str, payload: Optional[ApprovalDecisionRequest] = None):
    reviewer = (payload.reviewed_by if payload else None) or "Admin"
    note = (payload.note if payload else None) or ""
    res = agent_harness.approve_queued_action(approval_id, reviewed_by=reviewer, note=note)
    if not res.get("success"):
        raise HTTPException(status_code=400, detail=res.get("error", "Unable to approve action"))
    return res


@router.post("/approvals/{approval_id}/reject")
def reject_harness_action_endpoint(approval_id: str, payload: Optional[ApprovalDecisionRequest] = None):
    reviewer = (payload.reviewed_by if payload else None) or "Admin"
    note = (payload.note if payload else None) or ""
    res = agent_harness.reject_queued_action(approval_id, reviewed_by=reviewer, note=note)
    if not res.get("success"):
        raise HTTPException(status_code=400, detail=res.get("error", "Unable to reject action"))
    return res
