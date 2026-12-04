# backend/routers/static_routes.py
"""Frontend SPA entrypoints (/dashboard, /demo), embeddable widget assets, and root redirect."""

import os

from fastapi import APIRouter
from fastapi.responses import FileResponse, RedirectResponse

WORKSPACE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

router = APIRouter(tags=["Frontend & Widget"])


@router.get("/widget.js")
def serve_widget_js():
    path = os.path.join(WORKSPACE_DIR, "static", "widget", "arch-agent.js")
    return FileResponse(path, media_type="application/javascript")


@router.get("/widget.css")
def serve_widget_css():
    path = os.path.join(WORKSPACE_DIR, "static", "widget", "arch-agent.css")
    return FileResponse(path, media_type="text/css")


@router.get("/demo")
def serve_demo():
    path = os.path.join(WORKSPACE_DIR, "static", "demo", "index.html")
    return FileResponse(path, media_type="text/html")


@router.get("/dashboard")
def serve_dashboard():
    path = os.path.join(WORKSPACE_DIR, "static", "dashboard", "index.html")
    return FileResponse(path, media_type="text/html")


@router.get("/")
def root_redirect():
    return RedirectResponse(url="/dashboard")
