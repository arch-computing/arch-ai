# backend/routers/industries.py
"""Universal multi-industry blueprint management and cross-sector domain record routes."""

from typing import Optional

from fastapi import APIRouter, HTTPException

from backend.industry_blueprints import industry_engine
from backend.schemas import (
    DomainRecordCreateRequest,
    DomainRecordStatusRequest,
    IndustryApplyRequest,
)

router = APIRouter(tags=["Industries & Records"])


@router.get("/api/industries")
def list_industries():
    return {
        "active": industry_engine.get_active_profile(),
        "blueprints": industry_engine.list_blueprints(),
    }


@router.post("/api/industries/apply")
def apply_industry_blueprint(payload: IndustryApplyRequest):
    res = industry_engine.apply_blueprint(
        industry_id=payload.industry_id,
        organization_name=payload.organization_name,
        load_starter_pack=True if payload.load_starter_pack is None else payload.load_starter_pack,
    )
    if not res.get("success"):
        raise HTTPException(status_code=400, detail=res.get("error", "Unable to apply industry blueprint"))
    return res


@router.get("/api/records")
def list_domain_records(industry_id: Optional[str] = None, status: Optional[str] = None):
    return {"records": industry_engine.list_records(industry_id=industry_id, status=status)}


@router.post("/api/records")
def create_domain_record_endpoint(payload: DomainRecordCreateRequest):
    return industry_engine.create_record(
        title=payload.title,
        customer_name=payload.customer_name,
        record_type=payload.record_type or "service_request",
        industry_id=payload.industry_id,
        customer_email=payload.customer_email or "",
        status=payload.status or "Open",
        priority=payload.priority or "medium",
        assigned_team=payload.assigned_team or "Operations",
        reference_code=payload.reference_code or "",
        due_or_eta=payload.due_or_eta or "Within 24 hours",
        notes=payload.notes or "",
    )


@router.post("/api/records/{record_id}/status")
def update_domain_record_status(record_id: str, payload: DomainRecordStatusRequest):
    res = industry_engine.update_record_status(record_id, payload.status, notes=payload.notes)
    if not res.get("success"):
        raise HTTPException(status_code=404, detail=res.get("error", "Record not found"))
    return res
