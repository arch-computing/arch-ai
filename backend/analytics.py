# backend/analytics.py
import json
from datetime import datetime, timedelta
from backend.database import db_connection

def get_analytics_summary():
    with db_connection() as conn:
        return _build_analytics_summary(conn.cursor())


def _build_analytics_summary(cursor):

    # 1. Total Conversations & Message Volume
    cursor.execute('SELECT COUNT(*), COALESCE(SUM(total_messages), 0), COALESCE(AVG(total_messages), 0) FROM conversations')
    conv_row = cursor.fetchone()
    total_convs = conv_row[0]
    conv_msg_sum = conv_row[1] or 0
    avg_messages_per_conv = round(float(conv_row[2] or 0.0), 1)

    cursor.execute('SELECT COUNT(*) FROM messages')
    msg_table_count = cursor.fetchone()[0]
    total_messages = max(msg_table_count, conv_msg_sum)

    # 2. Status Breakdown
    cursor.execute('SELECT COUNT(*) FROM conversations WHERE resolution_state = "resolved_autonomous"')
    autonomous_resolved = cursor.fetchone()[0]

    cursor.execute('SELECT COUNT(*) FROM conversations WHERE status = "escalated"')
    escalated_count = cursor.fetchone()[0]

    cursor.execute('SELECT COUNT(*) FROM conversations WHERE status = "closed"')
    closed_count = cursor.fetchone()[0]

    # Rates
    resolution_rate = round((autonomous_resolved / total_convs * 100), 1) if total_convs > 0 else 0.0
    escalation_rate = round((escalated_count / total_convs * 100), 1) if total_convs > 0 else 0.0

    # 3. Escalation Queue & AI Confidence Telemetry
    cursor.execute('SELECT COUNT(*) FROM escalations WHERE status != "resolved"')
    open_escalations = cursor.fetchone()[0]

    cursor.execute('SELECT COUNT(*) FROM escalations WHERE status != "resolved" AND priority = "high"')
    high_priority_escalations = cursor.fetchone()[0]

    cursor.execute('SELECT AVG(confidence_score) FROM messages WHERE sender = "ai_agent" AND confidence_score IS NOT NULL')
    conf_row = cursor.fetchone()
    avg_ai_confidence = round(float(conf_row[0]) * 100, 1) if conf_row and conf_row[0] is not None else 90.0

    # 4. Tool Executions Breakdown
    cursor.execute('SELECT tool_call_json FROM messages WHERE tool_call_json IS NOT NULL')
    tool_breakdown = {}
    tool_calls_total = 0
    for row in cursor.fetchall():
        try:
            tc = json.loads(row[0])
            tname = tc.get("tool") if isinstance(tc, dict) else None
            if tname:
                tool_breakdown[tname] = tool_breakdown.get(tname, 0) + 1
                tool_calls_total += 1
        except Exception:
            continue

    # 5. Channel Breakdown
    cursor.execute('SELECT COALESCE(channel, "web_widget"), COUNT(*) FROM conversations GROUP BY channel')
    channel_breakdown = {}
    for row in cursor.fetchall():
        channel_breakdown[row[0]] = row[1]

    # 6. Active Engine Configuration Status
    cursor.execute('''
    SELECT llm_provider, model_name, confidence_threshold,
           enable_orders_tool, enable_refunds_tool, enable_callbacks_tool,
           enable_escalation_tool, enable_booking_tool, enable_followup_tool,
           enable_proactive_harness, enable_self_learning
    FROM agent_config WHERE id = 1
    ''')
    cfg_row = cursor.fetchone()
    if cfg_row:
        enabled_tools_count = sum([
            1 if cfg_row["enable_orders_tool"] else 0,
            1 if cfg_row["enable_refunds_tool"] else 0,
            1 if cfg_row["enable_callbacks_tool"] else 0,
            1 if cfg_row["enable_escalation_tool"] else 0,
            1 if cfg_row["enable_booking_tool"] else 0,
            1 if cfg_row["enable_followup_tool"] else 0,
        ])
        engine_status = {
            "llm_provider": cfg_row["llm_provider"],
            "model_name": cfg_row["model_name"],
            "confidence_threshold": cfg_row["confidence_threshold"],
            "enabled_tools_count": enabled_tools_count,
            "enable_proactive_harness": bool(cfg_row["enable_proactive_harness"]),
            "enable_self_learning": bool(cfg_row["enable_self_learning"]),
        }
    else:
        engine_status = {
            "llm_provider": "builtin",
            "model_name": "llama-3.1-70b",
            "confidence_threshold": 0.65,
            "enabled_tools_count": 6,
            "enable_proactive_harness": True,
            "enable_self_learning": True,
        }

    # 7. CSAT Metrics
    cursor.execute('SELECT AVG(rating), COUNT(rating) FROM csat_ratings')
    csat_row = cursor.fetchone()
    avg_csat = round(csat_row[0], 2) if csat_row[0] is not None else 5.0
    total_ratings = csat_row[1]

    # CSAT Star Distribution
    cursor.execute('SELECT rating, COUNT(*) FROM csat_ratings GROUP BY rating')
    csat_dist = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}
    for row in cursor.fetchall():
        csat_dist[row[0]] = row[1]

    # 8. ROI & Cost Savings Calculation (retained for API compatibility)
    human_cost_per_ticket = 6.00
    arch_cost_per_ticket = 0.65
    net_savings_per_ticket = human_cost_per_ticket - arch_cost_per_ticket
    total_cost_savings = round(autonomous_resolved * net_savings_per_ticket, 2)
    estimated_billable = round(autonomous_resolved * arch_cost_per_ticket, 2)

    # 9. Knowledge Base Stats
    cursor.execute('SELECT COUNT(*) FROM knowledge_docs')
    total_docs = cursor.fetchone()[0]

    cursor.execute('SELECT COUNT(*) FROM knowledge_chunks')
    total_chunks = cursor.fetchone()[0]

    # 10. Orders & Tools Processed
    cursor.execute('SELECT COUNT(*) FROM orders')
    total_orders = cursor.fetchone()[0]

    cursor.execute('SELECT COUNT(*) FROM orders WHERE status = "Refunded"')
    refunded_orders = cursor.fetchone()[0]

    cursor.execute('SELECT COUNT(*) FROM callbacks')
    scheduled_callbacks = cursor.fetchone()[0]

    cursor.execute('SELECT COUNT(*) FROM bookings')
    total_bookings = cursor.fetchone()[0]

    cursor.execute('SELECT COUNT(*) FROM bookings WHERE status IN ("confirmed", "rescheduled")')
    confirmed_bookings = cursor.fetchone()[0]

    cursor.execute('SELECT COUNT(*) FROM followups WHERE status = "scheduled"')
    pending_followups = cursor.fetchone()[0]

    cursor.execute('SELECT COUNT(*) FROM followups WHERE status = "sent"')
    sent_followups = cursor.fetchone()[0]

    cursor.execute('SELECT COUNT(*) FROM followup_rules WHERE active = 1')
    active_followup_rules = cursor.fetchone()[0]

    # 10b. Agentic Harness & Self-Learning Telemetry
    cursor.execute('SELECT COUNT(*) FROM harness_runs')
    harness_runs_total = cursor.fetchone()[0]

    cursor.execute('SELECT COUNT(*) FROM subagent_tasks WHERE status = "completed"')
    subagents_completed = cursor.fetchone()[0]

    cursor.execute('SELECT COUNT(*) FROM agent_skills WHERE active = 1')
    active_skills_count = cursor.fetchone()[0]

    cursor.execute('SELECT COUNT(*) FROM agent_memories')
    agent_memories_count = cursor.fetchone()[0]

    cursor.execute('SELECT COUNT(*) FROM learning_episodes')
    learning_episodes_count = cursor.fetchone()[0]

    # 11. Recent Activity / Timeline
    cursor.execute('''
    SELECT c.id, c.customer_name, c.customer_email, c.channel, c.status,
           c.resolution_state, c.total_messages, c.created_at,
           (SELECT r.rating FROM csat_ratings r WHERE r.conversation_id = c.id ORDER BY r.id DESC LIMIT 1) as rating,
           (SELECT e.reason FROM escalations e WHERE e.conversation_id = c.id ORDER BY e.id DESC LIMIT 1) as escalation_reason
    FROM conversations c
    ORDER BY c.created_at DESC
    LIMIT 10
    ''')
    recent_activity = []
    for r in cursor.fetchall():
        recent_activity.append({
            "id": r["id"],
            "customer_name": r["customer_name"] or "Guest",
            "customer_email": r["customer_email"] or "N/A",
            "channel": r["channel"],
            "status": r["status"],
            "resolution_state": r["resolution_state"],
            "total_messages": r["total_messages"],
            "created_at": r["created_at"],
            "rating": r["rating"],
            "escalation_reason": r["escalation_reason"]
        })

    return {
        "metrics": {
            "total_conversations": total_convs,
            "total_messages": total_messages,
            "avg_messages_per_conv": avg_messages_per_conv,
            "autonomous_resolved": autonomous_resolved,
            "resolution_rate": f"{resolution_rate}%",
            "escalated_count": escalated_count,
            "closed_count": closed_count,
            "escalation_rate": f"{escalation_rate}%",
            "open_escalations": open_escalations,
            "high_priority_escalations": high_priority_escalations,
            "avg_ai_confidence": avg_ai_confidence,
            "tool_calls_total": tool_calls_total,
            "tool_breakdown": tool_breakdown,
            "channel_breakdown": channel_breakdown,
            "engine_status": engine_status,
            "avg_csat": avg_csat,
            "total_csat_reviews": total_ratings,
            "csat_breakdown": csat_dist,
            "total_cost_savings": f"${total_cost_savings:,.2f}",
            "billable_resolutions": autonomous_resolved,
            "estimated_billable_amount": f"${estimated_billable:,.2f}",
            "pricing_model": "Hybrid Usage-Based ($0.65 / resolved conversation)",
            "knowledge_docs": total_docs,
            "knowledge_chunks": total_chunks,
            "total_orders": total_orders,
            "refunded_orders": refunded_orders,
            "scheduled_callbacks": scheduled_callbacks,
            "total_bookings": total_bookings,
            "confirmed_bookings": confirmed_bookings,
            "pending_followups": pending_followups,
            "sent_followups": sent_followups,
            "active_followup_rules": active_followup_rules,
            "harness_runs": harness_runs_total,
            "subagents_completed": subagents_completed,
            "active_skills": active_skills_count,
            "agent_memories": agent_memories_count,
            "learning_episodes": learning_episodes_count
        },
        "recent_activity": recent_activity
    }
