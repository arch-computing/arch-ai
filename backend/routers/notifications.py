# backend/routers/notifications.py
"""Operator notifications, escalation alerts, and appointment reminder routes."""

from typing import Optional

from fastapi import APIRouter, HTTPException

from backend.notifications import notification_engine
from backend.schemas import NotificationSettingsUpdate, NotificationTestRequest

router = APIRouter(prefix="/api/notifications", tags=["Operator Notifications"])


@router.get("")
def list_operator_notifications(unread_only: bool = False, alert_type: Optional[str] = None, limit: int = 50):
    return notification_engine.list_notifications(unread_only=unread_only, alert_type=alert_type, limit=limit)


@router.post("/{notification_id}/read")
def mark_notification_read(notification_id: str):
    res = notification_engine.mark_read(notification_id)
    if not res.get("success"):
        raise HTTPException(status_code=404, detail="Notification not found")
    return res


@router.post("/read-all")
def mark_all_notifications_read():
    return notification_engine.mark_all_read()


@router.post("/settings")
def update_notification_settings(payload: NotificationSettingsUpdate):
    updates = {k: v for k, v in payload.model_dump().items() if v is not None}
    updated = notification_engine.update_settings(updates)
    return {"success": True, "settings": updated}


@router.post("/check-reminders")
def check_booking_reminders_now(window_minutes: Optional[int] = None):
    return notification_engine.dispatch_due_booking_reminders(window_minutes=window_minutes)


@router.post("/test")
def send_test_notification_endpoint(payload: Optional[NotificationTestRequest] = None):
    alert_type = (payload.alert_type if payload else None) or "escalation"
    ntf = notification_engine.send_test_notification(alert_type=alert_type)
    return {"success": True, "notification": ntf}
