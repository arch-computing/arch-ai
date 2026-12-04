# backend/followup_engine.py
import json
import re
import uuid
from datetime import datetime, timedelta
from backend.database import db_connection


class FollowUpEngine:
    """100% built-in automated follow-up queue, rule playbooks, and in-chat delivery engine."""

    def _generate_id(self, prefix="FUP"):
        return f"{prefix}-{uuid.uuid4().hex[:6].upper()}"

    def render_template(self, template: str, context: dict) -> str:
        """Replace {{key}} placeholders safely using context values."""
        context = context or {}

        def _replace(match):
            key = match.group(1).strip()
            val = context.get(key)
            if val is None or val == "":
                return f"[{key}]"
            return str(val)

        return re.sub(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}", _replace, template or "")

    def list_rules(self):
        with db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM followup_rules ORDER BY created_at ASC")
            return [dict(r) for r in cursor.fetchall()]

    def toggle_rule(self, rule_id: str, active=None):
        with db_connection(commit=True) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM followup_rules WHERE id = ?", (rule_id,))
            row = cursor.fetchone()
            if not row:
                return {"success": False, "error": f"Follow-up rule '{rule_id}' not found."}

            new_active = (1 if active else 0) if active is not None else (0 if row["active"] else 1)
            cursor.execute("UPDATE followup_rules SET active = ? WHERE id = ?", (new_active, rule_id))
            cursor.execute("SELECT * FROM followup_rules WHERE id = ?", (rule_id,))
            updated = dict(cursor.fetchone())
        return {"success": True, "rule": updated}

    def create_rule(
        self,
        name: str,
        trigger_event: str,
        delay_minutes: int,
        channel: str,
        message_template: str,
    ):
        rule_id = self._generate_id("RULE")
        with db_connection(commit=True) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO followup_rules (id, name, trigger_event, delay_minutes, channel, message_template, active)
                VALUES (?, ?, ?, ?, ?, ?, 1)
                """,
                (rule_id, name, trigger_event, int(delay_minutes), channel or "in_chat", message_template),
            )
            cursor.execute("SELECT * FROM followup_rules WHERE id = ?", (rule_id,))
            rule = dict(cursor.fetchone())
        return {"success": True, "rule": rule}

    def list_followups(self, status: str = None):
        with db_connection() as conn:
            cursor = conn.cursor()
            if status and status != "all":
                cursor.execute(
                    "SELECT * FROM followups WHERE status = ? ORDER BY scheduled_for DESC",
                    (status,),
                )
            else:
                cursor.execute("SELECT * FROM followups ORDER BY scheduled_for DESC")
            items = [dict(r) for r in cursor.fetchall()]

            cursor.execute("SELECT status, COUNT(*) FROM followups GROUP BY status")
            counts = {"scheduled": 0, "sent": 0, "cancelled": 0}
            for row in cursor.fetchall():
                counts[row[0]] = row[1]

        return {
            "followups": items,
            "summary": {
                "total": sum(counts.values()),
                "scheduled": counts.get("scheduled", 0),
                "sent": counts.get("sent", 0),
                "cancelled": counts.get("cancelled", 0),
            },
        }

    def schedule_followup(
        self,
        customer_name: str,
        message_content: str,
        delay_minutes: int = 30,
        channel: str = "in_chat",
        trigger_event: str = "manual",
        conversation_id: str = None,
        customer_email: str = "",
        rule_id: str = None,
    ):
        followup_id = self._generate_id("FUP")
        delay = max(0, int(delay_minutes or 0))
        scheduled_dt = datetime.now() + timedelta(minutes=delay)
        scheduled_iso = scheduled_dt.isoformat()

        with db_connection(commit=True) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO followups (
                    id, rule_id, conversation_id, customer_name, customer_email,
                    trigger_event, channel, message_content, scheduled_for, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'scheduled')
                """,
                (
                    followup_id,
                    rule_id,
                    conversation_id,
                    customer_name or "Valued Customer",
                    customer_email or "",
                    trigger_event or "manual",
                    channel or "in_chat",
                    message_content,
                    scheduled_iso,
                ),
            )
            cursor.execute("SELECT * FROM followups WHERE id = ?", (followup_id,))
            followup = dict(cursor.fetchone())

        return {
            "success": True,
            "followup_id": followup_id,
            "followup": followup,
            "scheduled_for": scheduled_iso,
            "delay_minutes": delay,
            "channel": channel or "in_chat",
            "message": f"Follow-up {followup_id} scheduled for {customer_name or 'Valued Customer'} in {delay} minute(s) via {channel or 'in_chat'}.",
        }

    def trigger_event(self, event_name: str, context: dict):
        """Find active playbooks for event_name and enqueue rendered follow-ups."""
        context = context or {}
        with db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM followup_rules WHERE trigger_event = ? AND active = 1",
                (event_name,),
            )
            rules = [dict(r) for r in cursor.fetchall()]

        created = []
        for rule in rules:
            rendered = self.render_template(rule["message_template"], context)
            res = self.schedule_followup(
                customer_name=context.get("customer_name", "Valued Customer"),
                message_content=rendered,
                delay_minutes=rule["delay_minutes"],
                channel=rule["channel"],
                trigger_event=event_name,
                conversation_id=context.get("conversation_id"),
                customer_email=context.get("customer_email", ""),
                rule_id=rule["id"],
            )
            if res.get("success"):
                created.append(res["followup"])
        return created

    def deliver_followup(self, followup_id: str):
        """Deliver a scheduled follow-up; injects in_chat messages directly into the conversation."""
        with db_connection(commit=True) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM followups WHERE id = ?", (followup_id,))
            row = cursor.fetchone()
            if not row:
                return {"success": False, "error": f"Follow-up '{followup_id}' not found."}

            if row["status"] == "sent":
                return {"success": True, "already_sent": True, "followup": dict(row)}

            row_dict = dict(row)
            now_iso = datetime.now().isoformat()
            cursor.execute(
                "UPDATE followups SET status = 'sent', sent_at = ? WHERE id = ?",
                (now_iso, followup_id),
            )

            delivered_to_chat = False
            conv_id = row_dict["conversation_id"]
            conv_channel = None
            conv_handle = None
            conv_unified_cid = None
            if conv_id:
                conv_row = cursor.execute(
                    "SELECT id, channel, external_handle, customer_email, unified_customer_id FROM conversations WHERE id = ?",
                    (conv_id,),
                ).fetchone()
                if conv_row:
                    conv_channel = conv_row["channel"]
                    conv_handle = conv_row["external_handle"] or conv_row["customer_email"] or conv_id
                    conv_unified_cid = conv_row["unified_customer_id"]
                    if row_dict["channel"] in ("in_chat", "web_widget", "whatsapp", "email", "sms", "instagram", "slack"):
                        tool_meta = {
                            "tool": "automated_followup",
                            "result": {
                                "followup_id": followup_id,
                                "trigger_event": row_dict["trigger_event"],
                                "channel": row_dict["channel"],
                            },
                        }
                        cursor.execute(
                            """
                            INSERT INTO messages (conversation_id, sender, content, channel, direction, tool_call_json, confidence_score)
                            VALUES (?, 'ai_agent', ?, ?, 'outbound', ?, 1.0)
                            """,
                            (conv_id, row_dict["message_content"], conv_channel or "web_widget", json.dumps(tool_meta)),
                        )
                        cursor.execute(
                            """
                            UPDATE conversations
                            SET total_messages = total_messages + 1, updated_at = CURRENT_TIMESTAMP
                            WHERE id = ?
                            """,
                            (conv_id,),
                        )
                        delivered_to_chat = True

            cursor.execute("SELECT * FROM followups WHERE id = ?", (followup_id,))
            updated = dict(cursor.fetchone())

        # Dispatch outbound through Omnichannel Gateway when targeting an external or native channel
        outbound_delivery = None
        target_ch = row_dict["channel"]
        if target_ch == "in_chat" and conv_channel and conv_channel not in ("web_widget", "mobile_sdk", "api"):
            target_ch = conv_channel
        if target_ch in ("whatsapp", "email", "sms", "instagram", "slack", "email_log", "sms_log"):
            try:
                from backend.omnichannel import omnichannel_engine
                recipient = conv_handle or row_dict["customer_email"] or row_dict["customer_name"]
                dlv = omnichannel_engine.dispatch_outbound(
                    channel=target_ch,
                    recipient_handle=recipient,
                    content=row_dict["message_content"],
                    conversation_id=conv_id,
                    customer_id=conv_unified_cid,
                    subject=f"Follow-up from Arch Support ({row_dict['trigger_event']})",
                )
                outbound_delivery = dlv.get("delivery")
            except Exception:
                outbound_delivery = None

        return {
            "success": True,
            "followup": updated,
            "delivered_to_chat": delivered_to_chat,
            "outbound_delivery": outbound_delivery,
        }

    def cancel_followup(self, followup_id: str):
        with db_connection(commit=True) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM followups WHERE id = ?", (followup_id,))
            row = cursor.fetchone()
            if not row:
                return {"success": False, "error": f"Follow-up '{followup_id}' not found."}

            cursor.execute("UPDATE followups SET status = 'cancelled' WHERE id = ?", (followup_id,))
            cursor.execute("SELECT * FROM followups WHERE id = ?", (followup_id,))
            updated = dict(cursor.fetchone())
        return {"success": True, "followup": updated}

    def dispatch_due_followups(self):
        """Deliver all scheduled follow-ups whose scheduled_for timestamp has passed."""
        now_iso = datetime.now().isoformat()
        with db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id FROM followups WHERE status = 'scheduled' AND scheduled_for <= ?",
                (now_iso,),
            )
            due_ids = [r["id"] for r in cursor.fetchall()]

        dispatched = []
        for fid in due_ids:
            res = self.deliver_followup(fid)
            if res.get("success"):
                dispatched.append(fid)

        return {"dispatched_count": len(dispatched), "dispatched_ids": dispatched}


followup_engine = FollowUpEngine()
