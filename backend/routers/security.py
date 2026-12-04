# backend/routers/security.py
"""Platform security posture, policy management, sentinel audits, and guardrail tester routes."""

from fastapi import APIRouter

from backend.agent_harness import agent_harness
from backend.schemas import GuardrailTestRequest, SecurityPolicyUpdate
from backend.security import security_engine

router = APIRouter(prefix="/api/security", tags=["Security & Governance"])


@router.get("/overview")
def get_security_overview():
    return security_engine.get_overview()


@router.post("/policy")
def update_security_policy(payload: SecurityPolicyUpdate):
    updates = {k: v for k, v in payload.model_dump().items() if v is not None}
    updated = security_engine.update_policy(updates, actor="dashboard_admin")
    return {"success": True, "policy": updated, "overview": security_engine.get_overview()}


@router.post("/audit")
def run_security_sentinel_audit():
    return agent_harness.assign_subagent(
        subagent_type="security_sentinel_agent",
        objective="On-demand platform security, Hermes skill integrity & transcript compliance audit",
        skip_hitl=True,
    )


@router.post("/test-guardrail")
def test_security_guardrail(payload: GuardrailTestRequest):
    scan = security_engine.scan_input(
        payload.text,
        context=payload.context or "redteam_simulator",
        log_on_hit=True,
    )
    redacted_preview = security_engine.redact_outbound(payload.text)
    return {
        "scan": scan,
        "outbound_redacted": redacted_preview,
    }
