# backend/notifications.py
"""
Operator Notification, Escalation Alert & Booked Appointment Reminder Engine.

Automatically notifies human operators/admins when:
1. The AI agent escalates a conversation to a human specialist (with collected context & brief hints)
2. A new appointment is booked or rescheduled (via widget, chat, or proactive subagent)
3. A booked appointment is approaching within the configured reminder lead window (default 30 min)

Supports in-dashboard real-time alerts (Bell + Badge + Live Toast + Sound + Browser Notification)
plus multi-channel operator fan-out (Email, SMS, Webhook / Slack / Teams).
"""

import json
import os
import smtplib
import urllib.request
import uuid
from datetime import datetime, timedelta
from email.message import EmailMessage
from typing import Any, Dict, List, Optional

from backend.database import db_connection


NOTIFICATION_SETTINGS_COLUMNS = {
    "human_notification_email",
    "notify_on_escalation",
    "notify_on_booking",
    "notify_booking_reminder",
    "booking_reminder_minutes",
    "notify_sound_enabled",
    "alert_phone_number",
    "alert_webhook_url",
}


class NotificationEngine:
    def _gen_id(self, prefix: str = "NTF") -> str:
        return f"{prefix}-{uuid.uuid4().hex[:6].upper()}"

    # ------------------------------------------------------------------
    # Settings Read / Update
    # ------------------------------------------------------------------
    def get_settings(self) -> Dict[str, Any]:
        with db_connection() as conn:
            row = conn.execute("SELECT * FROM agent_config WHERE id = 1").fetchone()
        d = dict(row) if row else {}
        return {
            "human_notification_email": d.get("human_notification_email") or "",
            "notify_on_escalation": int(d.get("notify_on_escalation") if d.get("notify_on_escalation") is not None else 1),
            "notify_on_booking": int(d.get("notify_on_booking") if d.get("notify_on_booking") is not None else 1),
            "notify_booking_reminder": int(d.get("notify_booking_reminder") if d.get("notify_booking_reminder") is not None else 1),
            "booking_reminder_minutes": int(d.get("booking_reminder_minutes") or 30),
            "notify_sound_enabled": int(d.get("notify_sound_enabled") if d.get("notify_sound_enabled") is not None else 1),
            "alert_phone_number": d.get("alert_phone_number") or "",
            "alert_webhook_url": d.get("alert_webhook_url") or "",
        }

    def update_settings(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        clean: Dict[str, Any] = {}
        for k, v in updates.items():
            if k not in NOTIFICATION_SETTINGS_COLUMNS or v is None:
                continue
            if k == "booking_reminder_minutes":
                clean[k] = max(5, min(1440, int(v)))
            elif k in ("human_notification_email", "alert_phone_number", "alert_webhook_url"):
                clean[k] = str(v).strip()
            else:
                clean[k] = 1 if int(bool(v)) else 0

        if clean:
            with db_connection(commit=True) as conn:
                fields = [f"{k} = ?" for k in clean.keys()]
                vals = list(clean.values()) + [1]
                conn.execute(
                    f"UPDATE agent_config SET {', '.join(fields)}, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    tuple(vals),
                )
        return self.get_settings()

    # ------------------------------------------------------------------
    # Multi-Channel Outbound Fan-Out (Dashboard + Email + SMS + Webhook)
    # ------------------------------------------------------------------
    def _fanout_external_channels(
        self,
        title: str,
        message: str,
        alert_type: str,
        severity: str,
        conversation_id: Optional[str],
        booking_id: Optional[str],
        settings: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        deliveries = [{"channel": "dashboard_bell", "status": "delivered"}]

        # 1. Email Alert (via Omnichannel ledger + real SMTP if SMTP_HOST configured)
        email_to = (settings.get("human_notification_email") or "").strip()
        if email_to:
            email_status = "recorded_omnichannel"
            try:
                from backend.omnichannel import omnichannel_engine
                omnichannel_engine.dispatch_outbound(
                    channel="email",
                    recipient_handle=email_to,
                    content=f"{title}\n\n{message}",
                    conversation_id=conversation_id,
                    subject=f"[Arch Agent {severity.upper()}] {title}",
                )
            except Exception:
                pass

            smtp_host = os.environ.get("SMTP_HOST", "").strip()
            if smtp_host:
                try:
                    smtp_port = int(os.environ.get("SMTP_PORT", "587"))
                    smtp_user = os.environ.get("SMTP_USER", "")
                    smtp_pass = os.environ.get("SMTP_PASS", "")
                    msg = EmailMessage()
                    msg["Subject"] = f"[Arch Agent Alert] {title}"
                    msg["From"] = os.environ.get("SMTP_FROM", smtp_user or "alerts@arch-agent.local")
                    msg["To"] = email_to
                    msg.set_content(f"{title}\n\n{message}")
                    with smtplib.SMTP(smtp_host, smtp_port, timeout=4) as srv:
                        if os.environ.get("SMTP_TLS", "1") == "1":
                            srv.starttls()
                        if smtp_user and smtp_pass:
                            srv.login(smtp_user, smtp_pass)
                        srv.send_message(msg)
                    email_status = "sent_smtp"
                except Exception as exc:
                    email_status = f"smtp_error:{str(exc)[:60]}"
            deliveries.append({"channel": "email", "target": email_to, "status": email_status})

        # 2. SMS / Phone Alert (via Omnichannel SMS ledger)
        phone_to = (settings.get("alert_phone_number") or "").strip()
        if phone_to:
            try:
                from backend.omnichannel import omnichannel_engine
                omnichannel_engine.dispatch_outbound(
                    channel="sms",
                    recipient_handle=phone_to,
                    content=f"[{severity.upper()}] {title}: {message[:220]}",
                    conversation_id=conversation_id,
                )
                deliveries.append({"channel": "sms", "target": phone_to, "status": "delivered"})
            except Exception as exc:
                deliveries.append({"channel": "sms", "target": phone_to, "status": f"error:{str(exc)[:50]}"})

        # 3. Webhook / Slack / Discord / Teams Outbound POST
        webhook_url = (settings.get("alert_webhook_url") or "").strip()
        if webhook_url.startswith("http://") or webhook_url.startswith("https://"):
            payload = {
                "event": alert_type,
                "severity": severity,
                "title": title,
                "text": f"*{title}*\n{message}",
                "message": message,
                "conversation_id": conversation_id,
                "booking_id": booking_id,
                "timestamp": datetime.utcnow().isoformat() + "Z",
            }
            try:
                req = urllib.request.Request(
                    webhook_url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json", "User-Agent": "ArchAgent-Alerts/1.0"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=3) as resp:
                    deliveries.append({"channel": "webhook", "target": webhook_url, "status": f"http_{resp.status}"})
            except Exception as exc:
                deliveries.append({"channel": "webhook", "target": webhook_url, "status": f"failed:{str(exc)[:50]}"})

        return deliveries

    # ------------------------------------------------------------------
    # Core Notification Persistence
    # ------------------------------------------------------------------
    def create_notification(
        self,
        alert_type: str,
        severity: str,
        title: str,
        message: str,
        conversation_id: Optional[str] = None,
        booking_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        settings = self.get_settings()
        deliveries = self._fanout_external_channels(
            title=title,
            message=message,
            alert_type=alert_type,
            severity=severity,
            conversation_id=conversation_id,
            booking_id=booking_id,
            settings=settings,
        )

        nid = self._gen_id("NTF")
        with db_connection(commit=True) as conn:
            conn.execute(
                """
                INSERT INTO operator_notifications (
                    id, alert_type, severity, title, message,
                    conversation_id, booking_id, metadata_json, delivery_channels_json, is_read
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                """,
                (
                    nid,
                    alert_type,
                    severity,
                    title[:180],
                    message[:600],
                    conversation_id,
                    booking_id,
                    json.dumps(metadata or {}),
                    json.dumps(deliveries),
                ),
            )
            row = dict(conn.execute("SELECT * FROM operator_notifications WHERE id = ?", (nid,)).fetchone())

        row["metadata"] = metadata or {}
        row["delivery_channels"] = deliveries
        return row

    # ------------------------------------------------------------------
    # Event-Specific Notification Builders
    # ------------------------------------------------------------------
    def notify_escalation(
        self,
        conversation_id: str,
        customer_name: str,
        reason: str,
        priority: str = "medium",
        handoff_brief: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        settings = self.get_settings()
        if not settings.get("notify_on_escalation", 1):
            return None

        brief = handoff_brief or {}
        name = brief.get("customer_name") or customer_name or "Valued Customer"
        contact = brief.get("contact") or brief.get("email") or brief.get("phone") or ""
        ref_id = brief.get("reference_id") or ""
        summary = brief.get("issue_summary") or reason or "Human specialist requested"
        top_hint = (brief.get("specialist_hints") or [""])[0]

        parts = [f"Customer: {name}"]
        if contact and contact != "Not provided":
            parts.append(f"Contact: {contact}")
        if ref_id:
            parts.append(f"Ref: {ref_id}")
        parts.append(f"Issue: {summary[:180]}")
        if top_hint:
            parts.append(f"Hint: {top_hint[:140]}")

        severity = "urgent" if priority in ("high", "urgent") else "warning"
        title = f"Human Escalation Needed — {name}" + (f" ({ref_id})" if ref_id else "")
        return self.create_notification(
            alert_type="escalation",
            severity=severity,
            title=title,
            message=" · ".join(parts),
            conversation_id=conversation_id,
            metadata={
                "priority": priority,
                "customer_name": name,
                "contact": contact,
                "reference_id": ref_id,
                "reason": reason,
            },
        )

    def notify_booking_created(self, booking: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        settings = self.get_settings()
        if not settings.get("notify_on_booking", 1):
            return None

        bid = booking.get("id", "")
        cname = booking.get("customer_name") or "Valued Customer"
        svc = booking.get("service_name") or "Consultation"
        bdate = booking.get("booking_date") or ""
        btime = booking.get("start_time") or ""
        tz = booking.get("timezone") or "UTC"
        cemail = booking.get("customer_email") or ""

        msg = f"{cname} booked '{svc}' for {bdate} at {btime} ({tz})."
        if cemail:
            msg += f" Contact: {cemail}."
        if booking.get("notes"):
            msg += f" Notes: {str(booking['notes'])[:120]}"

        return self.create_notification(
            alert_type="booking_created",
            severity="info",
            title=f"New Appointment Booked ({bid}) — {cname}",
            message=msg,
            conversation_id=booking.get("conversation_id"),
            booking_id=bid,
            metadata={
                "booking_id": bid,
                "service_name": svc,
                "booking_date": bdate,
                "start_time": btime,
                "customer_name": cname,
                "customer_email": cemail,
            },
        )

    def notify_booking_rescheduled(self, booking: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        settings = self.get_settings()
        if not settings.get("notify_on_booking", 1):
            return None

        bid = booking.get("id", "")
        cname = booking.get("customer_name") or "Valued Customer"
        svc = booking.get("service_name") or "Consultation"
        bdate = booking.get("booking_date") or ""
        btime = booking.get("start_time") or ""

        return self.create_notification(
            alert_type="booking_rescheduled",
            severity="warning",
            title=f"Appointment Rescheduled ({bid}) — {cname}",
            message=f"'{svc}' with {cname} moved to {bdate} at {btime} ({booking.get('timezone') or 'UTC'}).",
            conversation_id=booking.get("conversation_id"),
            booking_id=bid,
            metadata={
                "booking_id": bid,
                "service_name": svc,
                "booking_date": bdate,
                "start_time": btime,
            },
        )

    # ------------------------------------------------------------------
    # Upcoming Booked Appointment Reminder Scanner (Background + On-Demand)
    # ------------------------------------------------------------------
    def dispatch_due_booking_reminders(self, window_minutes: Optional[int] = None) -> Dict[str, Any]:
        """
        Scan upcoming confirmed/rescheduled bookings starting within `booking_reminder_minutes`
        (default 30 min) and fire a reminder alert once per appointment.
        """
        settings = self.get_settings()
        if not settings.get("notify_booking_reminder", 1) and window_minutes is None:
            return {"checked": 0, "reminders_sent": 0, "notifications": [], "disabled": True}

        lead_mins = int(window_minutes if window_minutes is not None else (settings.get("booking_reminder_minutes") or 30))
        now = datetime.now()
        window_end = now + timedelta(minutes=lead_mins)
        window_start = now - timedelta(minutes=10)

        with db_connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM bookings
                WHERE status IN ('confirmed', 'rescheduled')
                  AND COALESCE(operator_reminder_sent, 0) = 0
                ORDER BY booking_date ASC, start_time ASC
                """
            ).fetchall()

        sent: List[Dict[str, Any]] = []
        for r in rows:
            b = dict(r)
            bdate = (b.get("booking_date") or "").strip()
            btime = (b.get("start_time") or "").strip()
            if not bdate or not btime:
                continue
            try:
                # Parse HH:MM or HH:MM:SS
                time_part = btime[:5]
                start_dt = datetime.strptime(f"{bdate} {time_part}", "%Y-%m-%d %H:%M")
            except ValueError:
                continue

            if window_start <= start_dt <= window_end:
                mins_away = max(0, int((start_dt - now).total_seconds() // 60))
                timing_label = f"in ~{mins_away} min" if mins_away > 0 else "starting now"
                ntf = self.create_notification(
                    alert_type="booking_reminder",
                    severity="urgent" if mins_away <= 15 else "warning",
                    title=f"Upcoming Appointment Reminder ({b['id']}) — {timing_label}",
                    message=(
                        f"{b['service_name']} with {b['customer_name']} is scheduled for "
                        f"{bdate} at {btime} ({b.get('timezone') or 'UTC'})."
                    ),
                    conversation_id=b.get("conversation_id"),
                    booking_id=b["id"],
                    metadata={
                        "booking_id": b["id"],
                        "minutes_until_start": mins_away,
                        "service_name": b["service_name"],
                        "customer_name": b["customer_name"],
                        "booking_date": bdate,
                        "start_time": btime,
                    },
                )
                with db_connection(commit=True) as conn2:
                    conn2.execute(
                        "UPDATE bookings SET operator_reminder_sent = 1, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                        (b["id"],),
                    )
                sent.append(ntf)

        return {
            "checked": len(rows),
            "reminders_sent": len(sent),
            "lead_minutes": lead_mins,
            "notifications": sent,
        }

    # ------------------------------------------------------------------
    # Query & Acknowledgement Methods
    # ------------------------------------------------------------------
    def list_notifications(
        self,
        unread_only: bool = False,
        alert_type: Optional[str] = None,
        limit: int = 50,
    ) -> Dict[str, Any]:
        clauses = []
        params: List[Any] = []
        if unread_only:
            clauses.append("is_read = 0")
        if alert_type and alert_type != "all":
            clauses.append("alert_type = ?")
            params.append(alert_type)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with db_connection() as conn:
            rows = conn.execute(
                f"SELECT * FROM operator_notifications {where_sql} ORDER BY created_at DESC, rowid DESC LIMIT ?",
                tuple(params + [limit]),
            ).fetchall()

            total = conn.execute("SELECT COUNT(*) FROM operator_notifications").fetchone()[0]
            unread = conn.execute("SELECT COUNT(*) FROM operator_notifications WHERE is_read = 0").fetchone()[0]
            urgent_unread = conn.execute(
                "SELECT COUNT(*) FROM operator_notifications WHERE is_read = 0 AND severity = 'urgent'"
            ).fetchone()[0]
            esc_count = conn.execute(
                "SELECT COUNT(*) FROM operator_notifications WHERE alert_type = 'escalation' AND is_read = 0"
            ).fetchone()[0]
            bkg_count = conn.execute(
                "SELECT COUNT(*) FROM operator_notifications WHERE alert_type IN ('booking_created', 'booking_rescheduled', 'booking_reminder') AND is_read = 0"
            ).fetchone()[0]

        items = []
        for r in rows:
            d = dict(r)
            try:
                d["metadata"] = json.loads(d.get("metadata_json") or "{}")
            except Exception:
                d["metadata"] = {}
            try:
                d["delivery_channels"] = json.loads(d.get("delivery_channels_json") or "[]")
            except Exception:
                d["delivery_channels"] = []
            items.append(d)

        return {
            "notifications": items,
            "summary": {
                "total": total,
                "unread": unread,
                "urgent_unread": urgent_unread,
                "unread_escalations": esc_count,
                "unread_bookings": bkg_count,
            },
            "settings": self.get_settings(),
        }

    def mark_read(self, notification_id: str) -> Dict[str, Any]:
        with db_connection(commit=True) as conn:
            cur = conn.execute(
                "UPDATE operator_notifications SET is_read = 1, acknowledged_at = CURRENT_TIMESTAMP WHERE id = ?",
                (notification_id,),
            )
            found = cur.rowcount > 0
        return {"success": found, "id": notification_id}

    def mark_all_read(self) -> Dict[str, Any]:
        with db_connection(commit=True) as conn:
            cur = conn.execute(
                "UPDATE operator_notifications SET is_read = 1, acknowledged_at = CURRENT_TIMESTAMP WHERE is_read = 0"
            )
            updated = cur.rowcount
        return {"success": True, "marked_read": updated}

    def send_test_notification(self, alert_type: str = "escalation") -> Dict[str, Any]:
        if alert_type == "booking_reminder":
            return self.create_notification(
                alert_type="booking_reminder",
                severity="warning",
                title="Test Reminder: Appointment Starting in 15 min",
                message="Upcoming Consultation with Demo Client at scheduled slot — alert delivery verified.",
                metadata={"test": True},
            )
        if alert_type == "booking_created":
            return self.create_notification(
                alert_type="booking_created",
                severity="info",
                title="Test Alert: New Appointment Booked",
                message="Demo Client booked a Specialist Consultation — operator alert channel verified.",
                metadata={"test": True},
            )
        return self.create_notification(
            alert_type="escalation",
            severity="urgent",
            title="Test Alert: Agent Escalation Triggered",
            message="Customer requested a live human specialist — escalation alert, bell badge, and external fan-out verified.",
            metadata={"test": True},
        )


notification_engine = NotificationEngine()
