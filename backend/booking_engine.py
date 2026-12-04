# backend/booking_engine.py
import json
import uuid
from datetime import datetime, timedelta
from backend.database import db_connection
from backend.followup_engine import followup_engine


STANDARD_SLOTS = ["09:00", "10:00", "11:00", "13:00", "14:00", "15:00", "16:00"]


class BookingEngine:
    """100% built-in appointment scheduling, slot availability, and booking lifecycle engine."""

    def _generate_id(self):
        return f"BKG-{uuid.uuid4().hex[:6].upper()}"

    def _default_date(self):
        return (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")

    def _resolve_service(self, service_hint: str = None):
        with db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM booking_services WHERE active = 1 ORDER BY created_at ASC")
            services = [dict(r) for r in cursor.fetchall()]

        if not services:
            return {
                "id": "SVC-DEMO",
                "name": "Product Onboarding & Demo",
                "duration_minutes": 30,
                "specialist_team": "Solutions Concierge",
            }

        if service_hint:
            hint_lower = service_hint.strip().lower()
            for s in services:
                if s["id"].lower() == hint_lower or hint_lower in s["name"].lower():
                    return s
            if any(k in hint_lower for k in ["tech", "sdk", "api", "integrat", "flutter", "react"]):
                for s in services:
                    if s["id"] == "SVC-TECH":
                        return s
            if any(k in hint_lower for k in ["enterprise", "vip", "architect", "sla"]):
                for s in services:
                    if s["id"] == "SVC-VIP":
                        return s
            if any(k in hint_lower for k in ["size", "sizing", "fit", "apparel", "order"]):
                for s in services:
                    if s["id"] == "SVC-FIT":
                        return s

        return services[0]

    def list_services(self):
        with db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM booking_services WHERE active = 1 ORDER BY id ASC")
            return [dict(r) for r in cursor.fetchall()]

    def get_available_slots(self, booking_date: str = None, service_id: str = None):
        target_date = (booking_date or self._default_date()).strip()
        service = self._resolve_service(service_id)

        with db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT start_time FROM bookings
                WHERE booking_date = ? AND status IN ('confirmed', 'rescheduled')
                """,
                (target_date,),
            )
            booked = sorted({r["start_time"] for r in cursor.fetchall()})

        available = [slot for slot in STANDARD_SLOTS if slot not in booked]
        return {
            "success": True,
            "booking_date": target_date,
            "service": service,
            "available_slots": available,
            "booked_slots": booked,
            "timezone": "UTC",
        }

    def create_booking(
        self,
        service_id: str = None,
        customer_name: str = "Valued Customer",
        booking_date: str = None,
        start_time: str = None,
        customer_email: str = "",
        customer_phone: str = "",
        notes: str = "",
        conversation_id: str = None,
        timezone: str = "UTC",
    ):
        target_date = (booking_date or self._default_date()).strip()
        service = self._resolve_service(service_id)

        slots_info = self.get_available_slots(target_date, service["id"])
        available_slots = slots_info["available_slots"]

        chosen_time = (start_time or "").strip()
        if not chosen_time:
            if not available_slots:
                return {
                    "success": False,
                    "error": f"No available time slots left on {target_date}. Please choose another date.",
                    "available_slots": [],
                }
            chosen_time = available_slots[0]

        # Check slot conflict on (booking_date, start_time)
        with db_connection(commit=True) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id FROM bookings
                WHERE booking_date = ? AND start_time = ? AND status IN ('confirmed', 'rescheduled')
                """,
                (target_date, chosen_time),
            )
            conflict = cursor.fetchone()
            if conflict:
                return {
                    "success": False,
                    "error": f"Time slot {chosen_time} on {target_date} is already booked.",
                    "available_slots": available_slots,
                    "booking_date": target_date,
                }

            booking_id = self._generate_id()
            cursor.execute(
                """
                INSERT INTO bookings (
                    id, service_id, service_name, conversation_id, customer_name,
                    customer_email, customer_phone, booking_date, start_time,
                    duration_minutes, timezone, status, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'confirmed', ?)
                """,
                (
                    booking_id,
                    service["id"],
                    service["name"],
                    conversation_id,
                    customer_name or "Valued Customer",
                    customer_email or "",
                    customer_phone or "",
                    target_date,
                    chosen_time,
                    int(service.get("duration_minutes", 30)),
                    timezone or "UTC",
                    notes or "",
                ),
            )
            if conversation_id:
                cursor.execute(
                    """
                    INSERT OR IGNORE INTO conversations (
                        id, customer_name, customer_email, channel, status, resolution_state, total_messages
                    ) VALUES (?, ?, ?, 'web_widget', 'autonomous', 'Booking Confirmed', 0)
                    """,
                    (conversation_id, customer_name or "Valued Customer", customer_email or ""),
                )
                cursor.execute(
                    """
                    INSERT INTO messages (conversation_id, sender, content, channel, direction, tool_call_json)
                    VALUES (?, 'ai_agent', ?, 'web_widget', 'outbound', ?)
                    """,
                    (
                        conversation_id,
                        f"📅 **Appointment Confirmed ({booking_id})**\n\n• **Service:** {service['name']}\n• **Date & Time:** {target_date} at `{chosen_time}` {timezone or 'UTC'}\n• **Reminder:** Automated confirmation follow-up queued.",
                        json.dumps({"tool": "create_booking", "booking_id": booking_id}),
                    ),
                )
                cursor.execute(
                    "UPDATE conversations SET total_messages = COALESCE(total_messages, 0) + 1, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (conversation_id,),
                )

            cursor.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,))
            booking = dict(cursor.fetchone())

        # Automatically trigger built-in booking_created follow-up playbooks
        followups_created = followup_engine.trigger_event(
            "booking_created",
            {
                "booking_id": booking_id,
                "service_name": service["name"],
                "customer_name": booking["customer_name"],
                "customer_email": booking["customer_email"],
                "booking_date": target_date,
                "start_time": chosen_time,
                "conversation_id": conversation_id,
            },
        )

        # Notify human operators of newly booked appointment
        try:
            from backend.notifications import notification_engine
            notification_engine.notify_booking_created(booking)
        except Exception:
            pass

        return {
            "success": True,
            "booking_id": booking_id,
            "booking": booking,
            "followups_scheduled": len(followups_created),
            "message": (
                f"Booking {booking_id} confirmed for {booking['customer_name']}: "
                f"{service['name']} on {target_date} at {chosen_time} ({timezone or 'UTC'})."
            ),
        }

    def list_bookings(self, status: str = None):
        with db_connection() as conn:
            cursor = conn.cursor()
            if status and status != "all":
                cursor.execute(
                    "SELECT * FROM bookings WHERE status = ? ORDER BY booking_date ASC, start_time ASC",
                    (status,),
                )
            else:
                cursor.execute("SELECT * FROM bookings ORDER BY booking_date ASC, start_time ASC")
            items = [dict(r) for r in cursor.fetchall()]

            cursor.execute("SELECT status, COUNT(*) FROM bookings GROUP BY status")
            counts = {"confirmed": 0, "rescheduled": 0, "completed": 0, "cancelled": 0}
            for row in cursor.fetchall():
                counts[row[0]] = row[1]

        return {
            "bookings": items,
            "summary": {
                "total": sum(counts.values()),
                "confirmed": counts.get("confirmed", 0) + counts.get("rescheduled", 0),
                "rescheduled": counts.get("rescheduled", 0),
                "completed": counts.get("completed", 0),
                "cancelled": counts.get("cancelled", 0),
            },
        }

    def update_booking_status(
        self,
        booking_id: str,
        status: str,
        new_date: str = None,
        new_time: str = None,
        notes: str = None,
    ):
        clean_id = booking_id.strip().upper()
        conflict_service_id = None
        target_status = (status or "").strip().lower()
        target_date = ""
        target_time = ""
        with db_connection(commit=True) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM bookings WHERE UPPER(id) = ?", (clean_id,))
            existing = cursor.fetchone()
            if not existing:
                return {"success": False, "error": f"Booking '{booking_id}' not found."}

            if target_status not in ("confirmed", "rescheduled", "completed", "cancelled"):
                return {"success": False, "error": f"Invalid booking status '{status}'."}

            target_date = (new_date or existing["booking_date"]).strip()
            target_time = (new_time or existing["start_time"]).strip()

            if target_status == "rescheduled":
                cursor.execute(
                    """
                    SELECT id FROM bookings
                    WHERE booking_date = ? AND start_time = ? AND UPPER(id) != ?
                      AND status IN ('confirmed', 'rescheduled')
                    """,
                    (target_date, target_time, clean_id),
                )
                if cursor.fetchone():
                    conflict_service_id = existing["service_id"]

            if not conflict_service_id:
                updated_notes = notes if notes is not None else existing["notes"]
                reset_rem = 0 if target_status == "rescheduled" else (existing["operator_reminder_sent"] or 0)
                cursor.execute(
                    """
                    UPDATE bookings
                    SET status = ?, booking_date = ?, start_time = ?, notes = ?, operator_reminder_sent = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE UPPER(id) = ?
                    """,
                    (target_status, target_date, target_time, updated_notes, reset_rem, clean_id),
                )
                cursor.execute("SELECT * FROM bookings WHERE UPPER(id) = ?", (clean_id,))
                updated = dict(cursor.fetchone())

        if conflict_service_id:
            slots = self.get_available_slots(target_date, conflict_service_id)
            return {
                "success": False,
                "error": f"Time slot {target_time} on {target_date} is already booked.",
                "available_slots": slots["available_slots"],
            }

        if target_status == "rescheduled":
            try:
                from backend.notifications import notification_engine
                notification_engine.notify_booking_rescheduled(updated)
            except Exception:
                pass

        return {
            "success": True,
            "booking": updated,
            "message": f"Booking {updated['id']} updated to {target_status} ({updated['booking_date']} at {updated['start_time']}).",
        }


booking_engine = BookingEngine()
