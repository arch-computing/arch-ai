# backend/routers/omnichannel.py
"""Omnichannel Gateway, Customer 360, connector configuration, and provider webhook routes."""

import json
from typing import Optional
from urllib.parse import parse_qs

from fastapi import APIRouter, HTTPException, Request, Response

from backend.omnichannel import omnichannel_engine
from backend.schemas import ConnectorUpdateRequest, OmnichannelIngestRequest
from backend.security import security_engine

router = APIRouter(tags=["Omnichannel & Webhooks"])


@router.get("/api/omnichannel/overview")
def get_omnichannel_overview():
    return omnichannel_engine.get_overview()


@router.get("/api/omnichannel/connectors")
def list_omnichannel_connectors():
    return {"connectors": omnichannel_engine.list_connectors()}


@router.post("/api/omnichannel/connectors/{channel}")
def update_omnichannel_connector(channel: str, payload: ConnectorUpdateRequest):
    updates = {k: v for k, v in payload.model_dump().items() if v is not None}
    res = omnichannel_engine.update_connector(channel, updates)
    if not res.get("success"):
        raise HTTPException(status_code=404, detail=res.get("error", "Connector not found"))
    return res


@router.post("/api/omnichannel/ingest")
def omnichannel_ingest_endpoint(payload: OmnichannelIngestRequest):
    res = omnichannel_engine.ingest_inbound_message(
        channel=payload.channel,
        external_handle=payload.external_handle,
        message=payload.message,
        customer_name=payload.customer_name,
        customer_email=payload.customer_email,
        customer_phone=payload.customer_phone,
        subject=payload.subject,
        conversation_id=payload.conversation_id,
        external_message_id=payload.external_message_id,
    )
    if not res.get("success"):
        raise HTTPException(status_code=400, detail=res.get("error", "Inbound omnichannel ingest failed"))
    return res


@router.get("/api/omnichannel/customers")
def list_omnichannel_customers():
    return {"customers": omnichannel_engine.list_customers()}


@router.get("/api/omnichannel/customers/{customer_id}")
def get_omnichannel_customer_360(customer_id: str):
    res = omnichannel_engine.get_customer_360(customer_id)
    if not res.get("success"):
        raise HTTPException(status_code=404, detail=res.get("error", "Customer not found"))
    return res


@router.get("/api/omnichannel/deliveries")
def list_omnichannel_deliveries(channel: Optional[str] = None):
    return {"deliveries": omnichannel_engine.list_deliveries(channel=channel)}


@router.get("/api/webhooks/whatsapp")
def verify_whatsapp_webhook(request: Request):
    mode = request.query_params.get("hub.mode")
    token = request.query_params.get("hub.verify_token")
    challenge = request.query_params.get("hub.challenge", "")
    conn = omnichannel_engine.get_connector("whatsapp")
    expected = conn.get("verify_token") if conn else "arch-wa-verify-2026"
    if mode == "subscribe" and token == expected:
        return Response(content=challenge, media_type="text/plain")
    raise HTTPException(status_code=403, detail="Webhook verification failed")


async def _read_and_verify_webhook(request: Request, channel: str, allow_form: bool = False) -> dict:
    raw_body = await request.body()
    sig_check = security_engine.verify_webhook_signature(
        channel=channel,
        raw_body=raw_body,
        headers=dict(request.headers),
    )
    if not sig_check.get("verified"):
        raise HTTPException(status_code=401, detail=sig_check.get("error", "Webhook signature verification failed"))

    content_type = request.headers.get("content-type", "")
    if allow_form and "application/x-www-form-urlencoded" in content_type:
        parsed_qs = parse_qs(raw_body.decode("utf-8", errors="ignore"))
        return {k: v[0] if len(v) == 1 else v for k, v in parsed_qs.items()}

    try:
        data = json.loads(raw_body.decode("utf-8") if raw_body else "{}")
        return data if isinstance(data, dict) else {}
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON webhook payload")


@router.post("/api/webhooks/whatsapp")
async def webhook_whatsapp(request: Request):
    body = await _read_and_verify_webhook(request, "whatsapp")
    parsed = omnichannel_engine.parse_whatsapp_webhook(body)
    if not parsed.get("message"):
        return {"success": True, "ignored": True}
    return omnichannel_engine.ingest_inbound_message(channel="whatsapp", **parsed)


@router.post("/api/webhooks/email")
async def webhook_email(request: Request):
    body = await _read_and_verify_webhook(request, "email")
    parsed = omnichannel_engine.parse_email_webhook(body)
    if not parsed.get("message"):
        return {"success": True, "ignored": True}
    return omnichannel_engine.ingest_inbound_message(channel="email", **parsed)


@router.post("/api/webhooks/sms")
async def webhook_sms(request: Request):
    body = await _read_and_verify_webhook(request, "sms", allow_form=True)
    parsed = omnichannel_engine.parse_sms_webhook(body)
    if not parsed.get("message"):
        return {"success": True, "ignored": True}
    return omnichannel_engine.ingest_inbound_message(channel="sms", **parsed)


@router.post("/api/webhooks/instagram")
async def webhook_instagram(request: Request):
    body = await _read_and_verify_webhook(request, "instagram")
    parsed = omnichannel_engine.parse_instagram_webhook(body)
    if not parsed.get("message"):
        return {"success": True, "ignored": True}
    return omnichannel_engine.ingest_inbound_message(channel="instagram", **parsed)


@router.post("/api/webhooks/slack")
async def webhook_slack(request: Request):
    body = await _read_and_verify_webhook(request, "slack")
    if body.get("type") == "url_verification":
        return {"challenge": body.get("challenge", "")}
    parsed = omnichannel_engine.parse_slack_webhook(body)
    if not parsed.get("message"):
        return {"success": True, "ignored": True}
    return omnichannel_engine.ingest_inbound_message(channel="slack", **parsed)
