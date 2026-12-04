# backend/middleware.py
"""FastAPI lifespan autonomous heartbeat and HTTP security/caching middleware."""

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from backend.agent_harness import agent_harness
from backend.followup_engine import followup_engine
from backend.notifications import notification_engine
from backend.security import security_engine


MAX_REQUEST_PAYLOAD_BYTES = 1_048_576
RATE_LIMITED_PREFIXES = (
    "/api/chat",
    "/api/webhooks/",
    "/api/tools/execute",
    "/api/harness/",
)
NO_CACHE_EXACT_PATHS = ("/dashboard", "/demo", "/widget.js", "/widget.css")


@asynccontextmanager
async def lifespan(app: FastAPI):
    async def _autonomous_harness_loop():
        tick = 0
        while True:
            try:
                followup_engine.dispatch_due_followups()
                notification_engine.dispatch_due_booking_reminders()
                if tick % 4 == 0:
                    agent_harness.run_proactive_scan(max_actions=2)
            except Exception:
                pass
            tick += 1
            await asyncio.sleep(15)

    task = asyncio.create_task(_autonomous_harness_loop())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


async def security_and_cache_middleware(request: Request, call_next):
    path = request.url.path

    # 1. Request Payload Size Guard (1 MB max to prevent memory exhaustion)
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_REQUEST_PAYLOAD_BYTES:
                security_engine.log_event(
                    event_type="rate_limit",
                    severity="high",
                    category="api",
                    action_taken="blocked",
                    summary=f"Rejected oversized payload ({content_length} bytes) on {path}",
                    source=request.client.host if request.client else "unknown",
                )
                return JSONResponse(status_code=413, content={"detail": "Payload too large (1 MB maximum)"})
        except ValueError:
            pass

    # 2. Sliding-Window API Rate Limiter on high-cost/public write endpoints
    if request.method == "POST" and path.startswith(RATE_LIMITED_PREFIXES):
        client_ip = request.client.host if request.client else "local"
        rl = security_engine.check_rate_limit(f"{client_ip}:{path.split('/')[2]}")
        if not rl["allowed"]:
            security_engine.log_event(
                event_type="rate_limit",
                severity="high",
                category="api",
                action_taken="blocked",
                summary=f"Rate limit exceeded ({rl['limit']}/min) by {client_ip} on {path}",
                source=client_ip,
            )
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Please retry shortly.", "retry_after_seconds": rl["retry_after_seconds"]},
                headers={"Retry-After": str(rl["retry_after_seconds"])},
            )

    response = await call_next(request)

    # 3. Defense-in-Depth HTTP Security Headers
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    if not path.startswith("/widget") and not path.startswith("/demo"):
        response.headers["X-Frame-Options"] = "SAMEORIGIN"

    # 4. Prevent stale browser caching of active frontend bundles
    if path in NO_CACHE_EXACT_PATHS or path.endswith(".jsx") or path.endswith(".compiled.js"):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response
