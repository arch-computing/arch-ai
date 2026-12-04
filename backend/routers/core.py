# backend/routers/core.py
"""Core health, agent/widget configuration, chat, analytics, orders, and tools routes."""

from datetime import datetime, timezone
import json

from fastapi import APIRouter

from backend.agent_core import agent_core
from backend.analytics import get_analytics_summary
from backend.database import db_connection
from backend.schemas import AgentConfigUpdate, ChatRequest, ToolExecRequest
from backend.tools import AVAILABLE_TOOLS_SPEC, execute_tool_call

router = APIRouter(tags=["Core"])


@router.get("/api/health")
def health_check():
    return {
        "status": "healthy",
        "service": "Arch Agent Autonomous Support API",
        "version": "1.0.0",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/api/agent/config")
def get_config():
    return agent_core.get_public_agent_config()


@router.get("/api/widget/config")
def get_widget_config():
    cfg = agent_core.get_public_agent_config()
    return {
        "agent_name": cfg.get("agent_name"),
        "agent_title": cfg.get("agent_title"),
        "organization_name": cfg.get("organization_name"),
        "greeting_message": cfg.get("greeting_message"),
        "proactive_message": cfg.get("proactive_message"),
        "brand_color": cfg.get("brand_color"),
        "avatar_url": cfg.get("avatar_url"),
        "industry_profile": cfg.get("industry_profile", "general"),
    }


@router.post("/api/agent/config")
def update_config(payload: AgentConfigUpdate):
    updates = {k: v for k, v in payload.model_dump().items() if v is not None}
    updated = agent_core.update_agent_config(updates)
    return {"success": True, "config": updated}


@router.post("/api/chat")
def chat(payload: ChatRequest):
    return agent_core.process_message(
        conversation_id=payload.conversation_id,
        message=payload.message,
        customer_info=payload.customer_info,
    )


@router.get("/api/analytics")
def get_analytics():
    return get_analytics_summary()


@router.get("/api/orders")
def get_orders():
    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM orders ORDER BY order_date DESC")
        orders = []
        for r in cursor.fetchall():
            d = dict(r)
            d["items"] = json.loads(d["items_json"]) if d["items_json"] else []
            orders.append(d)
    return {"orders": orders}


@router.post("/api/tools/execute")
def direct_tool_execute(payload: ToolExecRequest):
    result = execute_tool_call(payload.tool_name, payload.arguments, payload.conversation_id)
    return {"tool": payload.tool_name, "result": result}


@router.get("/api/tools/specs")
def get_tools_specs():
    return {"tools": AVAILABLE_TOOLS_SPEC}
