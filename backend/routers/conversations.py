# backend/routers/conversations.py
"""Live inbox conversation listing, detail, human takeover replies, CSAT, and closure routes."""

import json
from typing import Optional

from fastapi import APIRouter, HTTPException

from backend.agent_harness import agent_harness
from backend.database import db_connection
from backend.omnichannel import omnichannel_engine
from backend.schemas import CSATRequest, HumanReplyRequest

router = APIRouter(prefix="/api/conversations", tags=["Conversations"])


@router.get("")
def list_conversations(status: Optional[str] = None):
    query = """
    SELECT c.*,
           (SELECT r.rating FROM csat_ratings r WHERE r.conversation_id = c.id ORDER BY r.id DESC LIMIT 1) as rating,
           (SELECT r.feedback FROM csat_ratings r WHERE r.conversation_id = c.id ORDER BY r.id DESC LIMIT 1) as feedback,
           (SELECT e.reason FROM escalations e WHERE e.conversation_id = c.id ORDER BY e.id DESC LIMIT 1) as escalation_reason,
           (SELECT e.priority FROM escalations e WHERE e.conversation_id = c.id ORDER BY e.id DESC LIMIT 1) as escalation_priority
    FROM conversations c
    """
    params = []
    if status:
        query += " WHERE c.status = ?"
        params.append(status)
    query += " ORDER BY c.updated_at DESC"

    with db_connection() as conn:
        rows = conn.execute(query, params).fetchall()

    return {"conversations": [dict(r) for r in rows]}


@router.get("/{cid}")
def get_conversation_detail(cid: str):
    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM conversations WHERE id = ?", (cid,))
        conv = cursor.fetchone()
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found")

        cursor.execute(
            """
            SELECT id, sender, content, channel, direction, tool_call_json, confidence_score, created_at
            FROM messages
            WHERE conversation_id = ?
            ORDER BY created_at ASC
            """,
            (cid,),
        )
        messages = []
        for m in cursor.fetchall():
            tool_call = json.loads(m["tool_call_json"]) if m["tool_call_json"] else None
            messages.append({
                "id": m["id"],
                "sender": m["sender"],
                "content": m["content"],
                "channel": m["channel"] or conv["channel"] or "web_widget",
                "direction": m["direction"] or ("inbound" if m["sender"] == "customer" else "outbound"),
                "tool_call": tool_call,
                "confidence_score": m["confidence_score"],
                "created_at": m["created_at"],
            })

        cursor.execute("SELECT * FROM csat_ratings WHERE conversation_id = ?", (cid,))
        csat = cursor.fetchone()

        cursor.execute("SELECT * FROM escalations WHERE conversation_id = ?", (cid,))
        escalation = cursor.fetchone()

        conv_dict = dict(conv)
        csat_dict = dict(csat) if csat else None
        esc_dict = dict(escalation) if escalation else None

    handoff_brief = None
    raw_brief = (esc_dict.get("handoff_brief_json") if esc_dict else None) or conv_dict.get("handoff_brief_json")
    if raw_brief:
        try:
            handoff_brief = json.loads(raw_brief)
        except Exception:
            handoff_brief = None

    unified_customer = None
    if conv_dict.get("unified_customer_id"):
        c360 = omnichannel_engine.get_customer_360(conv_dict["unified_customer_id"])
        if c360.get("success"):
            unified_customer = c360["customer"]

    return {
        "conversation": conv_dict,
        "messages": messages,
        "csat": csat_dict,
        "escalation": esc_dict,
        "handoff_brief": handoff_brief,
        "unified_customer": unified_customer,
    }


@router.post("/{cid}/reply")
def reply_as_human(cid: str, payload: HumanReplyRequest):
    """Allows human agent in the dashboard inbox to take over and reply directly over the originating channel."""
    with db_connection(commit=True) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, status, channel, external_handle, customer_email, unified_customer_id, subject FROM conversations WHERE id = ?",
            (cid,),
        )
        conv = cursor.fetchone()
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found")

        conv_dict = dict(conv)
        ch = conv_dict["channel"] or "web_widget"
        cursor.execute(
            """
            INSERT INTO messages (conversation_id, sender, content, channel, direction)
            VALUES (?, 'human_agent', ?, ?, 'outbound')
            """,
            (cid, payload.content, ch),
        )
        cursor.execute(
            """
            UPDATE conversations
            SET status = 'escalated', resolution_state = 'resolved_human', total_messages = total_messages + 1, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (cid,),
        )
        cursor.execute(
            """
            UPDATE escalations
            SET status = 'in_progress', assigned_to = ?
            WHERE conversation_id = ?
            """,
            (payload.agent_name, cid),
        )

    # Dispatch reply back to customer's native omnichannel transport (WhatsApp, Email, SMS, IG, Slack, Web)
    dlv = omnichannel_engine.dispatch_outbound(
        channel=ch,
        recipient_handle=conv_dict["external_handle"] or conv_dict["customer_email"] or cid,
        content=payload.content,
        conversation_id=cid,
        customer_id=conv_dict["unified_customer_id"],
        subject=f"Re: {conv_dict['subject']}" if conv_dict["subject"] else None,
    )

    # Hermes Self-Learning Loop: distill specialist resolution into skill + memory + KB
    learning_result = agent_harness.handle_human_takeover(cid, payload.content, payload.agent_name or "Human Specialist")

    return {"success": True, "message": "Reply delivered", "delivery": dlv.get("delivery"), "learning": learning_result}


@router.post("/{cid}/csat")
def submit_csat(cid: str, payload: CSATRequest):
    with db_connection(commit=True) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM conversations WHERE id = ?", (cid,))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="Conversation not found")

        cursor.execute(
            """
            INSERT INTO csat_ratings (conversation_id, rating, feedback)
            VALUES (?, ?, ?)
            """,
            (cid, payload.rating, payload.feedback),
        )

    # Hermes Self-Learning + Proactive Recovery Subagent hook on CSAT
    harness_feedback = agent_harness.handle_csat_feedback(cid, payload.rating, payload.feedback or "")

    return {"success": True, "rating": payload.rating, "harness_feedback": harness_feedback}


@router.post("/{cid}/close")
def close_conversation(cid: str):
    with db_connection(commit=True) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE conversations
            SET status = 'closed', updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (cid,),
        )
        cursor.execute(
            """
            UPDATE escalations
            SET status = 'resolved', resolved_at = CURRENT_TIMESTAMP
            WHERE conversation_id = ?
            """,
            (cid,),
        )
    return {"success": True, "status": "closed"}
