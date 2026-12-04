# backend/routers/bookings.py
"""Built-in appointment booking, services, and slot availability routes."""

from typing import Optional

from fastapi import APIRouter, HTTPException

from backend.booking_engine import booking_engine
from backend.schemas import BookingCreateRequest, BookingStatusUpdateRequest

router = APIRouter(prefix="/api/bookings", tags=["Bookings"])


@router.get("")
def list_bookings(status: Optional[str] = None):
    return booking_engine.list_bookings(status=status)


@router.get("/services")
def list_booking_services():
    return {"services": booking_engine.list_services()}


@router.get("/slots")
def get_booking_slots(date: Optional[str] = None, service_id: Optional[str] = None):
    return booking_engine.get_available_slots(booking_date=date, service_id=service_id)


@router.post("")
def create_booking_endpoint(payload: BookingCreateRequest):
    res = booking_engine.create_booking(
        service_id=payload.service_id,
        customer_name=payload.customer_name,
        booking_date=payload.booking_date,
        start_time=payload.start_time,
        customer_email=payload.customer_email,
        customer_phone=payload.customer_phone,
        notes=payload.notes,
        conversation_id=payload.conversation_id,
        timezone=payload.timezone,
    )
    if not res.get("success"):
        raise HTTPException(status_code=400, detail=res.get("error", "Unable to create booking"))
    return res


@router.post("/{booking_id}/status")
def update_booking_status_endpoint(booking_id: str, payload: BookingStatusUpdateRequest):
    res = booking_engine.update_booking_status(
        booking_id=booking_id,
        status=payload.status,
        new_date=payload.new_date,
        new_time=payload.new_time,
        notes=payload.notes,
    )
    if not res.get("success"):
        raise HTTPException(status_code=400, detail=res.get("error", "Unable to update booking"))
    return res
