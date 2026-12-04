# backend/routers/__init__.py
"""Router registry for Arch Agent FastAPI application."""

from fastapi import FastAPI

from backend.routers.bookings import router as bookings_router
from backend.routers.conversations import router as conversations_router
from backend.routers.core import router as core_router
from backend.routers.followups import router as followups_router
from backend.routers.harness import router as harness_router
from backend.routers.industries import router as industries_router
from backend.routers.knowledge import router as knowledge_router
from backend.routers.notifications import router as notifications_router
from backend.routers.omnichannel import router as omnichannel_router
from backend.routers.security import router as security_router
from backend.routers.static_routes import router as static_routes_router

ALL_ROUTERS = [
    core_router,
    conversations_router,
    knowledge_router,
    bookings_router,
    followups_router,
    harness_router,
    omnichannel_router,
    security_router,
    notifications_router,
    industries_router,
    static_routes_router,
]


def register_routers(app: FastAPI) -> None:
    """Attach all domain routers to the FastAPI application in deterministic order."""
    for router in ALL_ROUTERS:
        app.include_router(router)
