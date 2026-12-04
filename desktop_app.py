#!/usr/bin/env python3
"""
Arch Agent — Standalone Native Linux Desktop GUI (GTK 4 + libadwaita + WebKit 6)

Runs Arch Agent inside its own dedicated desktop window instead of a web browser,
managing the local backend lifecycle, in-app workspace switching (Control Plane,
Live Sandbox, API Docs), and native desktop notifications.
"""

import argparse
import atexit
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from pathlib import Path

# On Ubuntu 24.04+, AppArmor restricts unprivileged bwrap user namespaces for
# python3, causing WebKitGTK's bwrap dbus-proxy to fail at startup. Because this
# desktop shell only loads the local 127.0.0.1 Arch Agent engine, disable bwrap
# unless the user explicitly overrides it.
os.environ.setdefault("WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS", "1")

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("WebKit", "6.0")
gi.require_version("Notify", "0.7")

from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Notify, WebKit

WORKSPACE_DIR = Path(__file__).resolve().parent
SERVER_SCRIPT = WORKSPACE_DIR / "server.py"
ICON_PATH = WORKSPACE_DIR / "static" / "icon.svg"
DATA_DIR = Path.home() / ".local" / "share" / "arch-agent" / "webview-data"
CACHE_DIR = Path.home() / ".cache" / "arch-agent" / "webview-cache"


def find_free_port(start_port: int = 8000, host: str = "127.0.0.1", span: int = 100) -> int:
    for candidate in range(start_port, start_port + span):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((host, candidate))
                return candidate
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return sock.getsockname()[1]


class BackendManager:
    """Starts and stops the embedded local Arch Agent engine."""

    def __init__(self, preferred_port: int = 8000, attach_url: str | None = None):
        self.preferred_port = preferred_port
        self.attach_url = attach_url.rstrip("/") if attach_url else None
        self.host = "127.0.0.1"
        self.port = preferred_port
        self.process: subprocess.Popen | None = None
        self.logs: deque[str] = deque(maxlen=200)
        self._lock = threading.Lock()
        self._stopping = False

    @property
    def base_url(self) -> str:
        if self.attach_url:
            return self.attach_url
        return f"http://{self.host}:{self.port}"

    def start(self) -> None:
        if self.attach_url:
            return
        with self._lock:
            if self.process and self.process.poll() is None:
                return
            self._stopping = False
            self.port = find_free_port(self.preferred_port, self.host)
            env = os.environ.copy()
            env["HOST"] = self.host
            env["PORT"] = str(self.port)
            env["PYTHONUNBUFFERED"] = "1"
            self.process = subprocess.Popen(
                [sys.executable, str(SERVER_SCRIPT), str(self.port)],
                cwd=str(WORKSPACE_DIR),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
            threading.Thread(target=self._drain_logs, args=(self.process,), daemon=True).start()

    def _drain_logs(self, proc: subprocess.Popen) -> None:
        if not proc.stdout:
            return
        try:
            for line in proc.stdout:
                cleaned = line.rstrip()
                self.logs.append(cleaned)
                # Detect if server.py had to fall back to another free port
                m = re.search(r"http://(?:localhost|127\.0\.0\.1):(\d+)", cleaned)
                if m and not self.attach_url:
                    try:
                        actual_port = int(m.group(1))
                        if actual_port != self.port:
                            self.port = actual_port
                    except ValueError:
                        pass
        except Exception:
            pass

    def is_alive(self) -> bool:
        if self.attach_url:
            return True
        with self._lock:
            return bool(self.process and self.process.poll() is None)

    def get_logs_text(self) -> str:
        return "\n".join(self.logs) if self.logs else "(No engine logs captured yet.)"

    def wait_until_ready(self, timeout: float = 90.0) -> tuple[bool, str]:
        deadline = time.monotonic() + timeout
        probe_url = f"{self.base_url}/dashboard"
        while time.monotonic() < deadline:
            if self._stopping:
                return False, "Startup cancelled."
            if self.process is not None and self.process.poll() is not None:
                tail = "\n".join(list(self.logs)[-15:]) or f"Exit code {self.process.returncode}"
                return False, f"Engine exited unexpectedly:\n{tail}"
            try:
                with urllib.request.urlopen(probe_url, timeout=2.0) as resp:
                    if 200 <= resp.status < 400:
                        return True, ""
            except (urllib.error.URLError, TimeoutError, OSError):
                pass
            time.sleep(0.35)
        tail = "\n".join(list(self.logs)[-12:])
        return False, f"Timed out waiting for local Arch Agent engine on {self.base_url}.\n{tail}"

    def stop(self) -> None:
        if self.attach_url:
            return
        with self._lock:
            self._stopping = True
            proc = self.process
            self.process = None
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=4.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def restart(self) -> None:
        self.stop()
        self.start()


class ArchAgentWindow(Adw.ApplicationWindow):
    """Main native desktop window hosting Arch Agent workspaces."""

    WORKSPACES = [
        ("dashboard", "Control Plane", "/dashboard", "view-grid-symbolic"),
        ("demo", "Live Sandbox", "/demo", "media-playback-start-symbolic"),
        ("docs", "API Docs", "/docs", "document-properties-symbolic"),
    ]

    def __init__(self, app: Adw.Application, backend: BackendManager):
        super().__init__(application=app, title="Arch Agent")
        self.backend = backend
        self.webviews: dict[str, WebKit.WebView] = {}
        self._loaded_views: set[str] = set()
        self._inspector_open: dict[str, bool] = {}
        self._zoom_level = 1.0
        self._ready = False
        self._health_timer_id: int | None = None
        self._logs_dialog: Gtk.Window | None = None

        self.set_default_size(1440, 900)
        self.set_size_request(800, 560)

        DATA_DIR.mkdir(parents=True, exist_ok=True)
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        self.network_session = WebKit.NetworkSession.new(str(DATA_DIR), str(CACHE_DIR))

        self._install_css()
        self._build_ui()
        self._register_actions()
        self.connect("close-request", self._on_close_request)

        # Start backend and poll readiness asynchronously
        threading.Thread(target=self._boot_engine, daemon=True).start()
        self._health_timer_id = GLib.timeout_add_seconds(5, self._check_backend_health)

    def _install_css(self) -> None:
        css = b"""
        .arch-status-pill {
            padding: 4px 10px;
            border-radius: 9999px;
            font-size: 12px;
            font-weight: 600;
            background-color: alpha(@accent_color, 0.14);
        }
        .arch-status-online {
            background-color: alpha(@success_color, 0.18);
            color: @success_color;
        }
        .arch-status-starting {
            background-color: alpha(@warning_color, 0.18);
            color: @warning_color;
        }
        .arch-status-error {
            background-color: alpha(@error_color, 0.18);
            color: @error_color;
        }
        .arch-load-progress {
            min-height: 2px;
        }
        .arch-load-progress trough {
            min-height: 2px;
            background: transparent;
        }
        .arch-load-progress progress {
            min-height: 2px;
            background-color: @accent_bg_color;
        }
        .arch-error-log {
            font-family: monospace;
            font-size: 11px;
            padding: 8px;
        }
        """
        provider = Gtk.CssProvider()
        provider.load_from_data(css)
        display = Gdk.Display.get_default()
        if display:
            Gtk.StyleContext.add_provider_for_display(
                display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

    def _build_ui(self) -> None:
        self.toast_overlay = Adw.ToastOverlay()
        toolbar_view = Adw.ToolbarView()

        # --- Native HeaderBar ---
        header = Adw.HeaderBar()

        # Left navigation buttons
        nav_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        nav_box.add_css_class("linked")

        self.back_btn = Gtk.Button(icon_name="go-previous-symbolic", tooltip_text="Back (Alt+Left)")
        self.back_btn.set_sensitive(False)
        self.back_btn.connect("clicked", lambda *_: self._current_webview() and self._current_webview().go_back())

        self.fwd_btn = Gtk.Button(icon_name="go-next-symbolic", tooltip_text="Forward (Alt+Right)")
        self.fwd_btn.set_sensitive(False)
        self.fwd_btn.connect("clicked", lambda *_: self._current_webview() and self._current_webview().go_forward())

        self.reload_btn = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Reload View (Ctrl+R)")
        self.reload_btn.connect("clicked", lambda *_: self._reload_current())

        nav_box.append(self.back_btn)
        nav_box.append(self.fwd_btn)
        nav_box.append(self.reload_btn)
        header.pack_start(nav_box)

        # Center Workspace Switcher
        self.workspace_stack = Adw.ViewStack()
        self.workspace_stack.connect("notify::visible-child-name", self._on_workspace_changed)

        self.view_switcher = Adw.ViewSwitcher()
        self.view_switcher.set_stack(self.workspace_stack)
        self.view_switcher.set_policy(Adw.ViewSwitcherPolicy.WIDE)
        self.view_switcher.set_sensitive(False)
        header.set_title_widget(self.view_switcher)

        # Right status pill + app menu
        self.status_pill = Gtk.Label(label="● Starting…")
        self.status_pill.add_css_class("arch-status-pill")
        self.status_pill.add_css_class("arch-status-starting")
        header.pack_end(self._build_menu_button())
        header.pack_end(self.status_pill)

        toolbar_view.add_top_bar(header)

        # Thin page load progress bar directly under header
        self.load_progress = Gtk.ProgressBar()
        self.load_progress.add_css_class("arch-load-progress")
        self.load_progress.set_visible(False)
        toolbar_view.add_top_bar(self.load_progress)

        # --- Main Root Stack: Loading / Error / Workspaces ---
        self.root_stack = Gtk.Stack()
        self.root_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.root_stack.set_transition_duration(180)

        # 1. Loading Screen
        self.loading_spinner = Gtk.Spinner()
        self.loading_spinner.set_size_request(40, 40)
        self.loading_spinner.set_halign(Gtk.Align.CENTER)
        self.loading_spinner.start()

        self.loading_status = Adw.StatusPage()
        self.loading_status.set_title("Starting Arch Agent")
        self.loading_status.set_description(
            "Initializing local AI support engine, knowledge index, and proactive harness…"
        )
        self.loading_status.set_icon_name("preferences-system-symbolic")
        self.loading_status.set_child(self.loading_spinner)
        self.root_stack.add_named(self.loading_status, "loading")

        # 2. Error Screen (with scrollable log panel)
        self.error_status = Adw.StatusPage()
        self.error_status.set_title("Unable to Start Arch Agent")
        self.error_status.set_description("The local Arch Agent engine failed to start. Review logs below or retry.")
        self.error_status.set_icon_name("dialog-error-symbolic")

        err_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        err_box.set_halign(Gtk.Align.CENTER)
        err_box.set_size_request(560, -1)

        self.error_log_view = Gtk.TextView()
        self.error_log_view.set_editable(False)
        self.error_log_view.set_cursor_visible(False)
        self.error_log_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.error_log_view.add_css_class("arch-error-log")

        err_scroll = Gtk.ScrolledWindow()
        err_scroll.set_min_content_height(140)
        err_scroll.set_max_content_height(240)
        err_scroll.set_has_frame(True)
        err_scroll.set_child(self.error_log_view)
        err_box.append(err_scroll)

        retry_btn = Gtk.Button(label="Retry Startup")
        retry_btn.add_css_class("suggested-action")
        retry_btn.add_css_class("pill")
        retry_btn.set_halign(Gtk.Align.CENTER)
        retry_btn.connect("clicked", lambda *_: self._retry_boot())
        err_box.append(retry_btn)

        self.error_status.set_child(err_box)
        self.root_stack.add_named(self.error_status, "error")

        # 3. Persistent Workspaces (Control Plane, Live Sandbox, API Docs)
        for name, title, _path, icon_name in self.WORKSPACES:
            wv = self._create_webview(name)
            self.webviews[name] = wv
            page = self.workspace_stack.add_titled_with_icon(wv, name, title, icon_name)
            page.set_needs_attention(False)

        self.root_stack.add_named(self.workspace_stack, "ready")
        self.root_stack.set_visible_child_name("loading")

        toolbar_view.set_content(self.root_stack)
        self.toast_overlay.set_child(toolbar_view)
        self.set_content(self.toast_overlay)

    def _build_menu_button(self) -> Gtk.MenuButton:
        menu = Gio.Menu()

        view_section = Gio.Menu()
        view_section.append("Reload All Views", "win.reload-all")
        view_section.append("Zoom In", "win.zoom-in")
        view_section.append("Zoom Out", "win.zoom-out")
        view_section.append("Reset Zoom (100%)", "win.zoom-reset")
        menu.append_section("View", view_section)

        engine_section = Gio.Menu()
        engine_section.append("Toggle Developer Inspector", "win.toggle-inspector")
        if not self.backend.attach_url:
            engine_section.append("View Engine Logs", "win.view-logs")
            engine_section.append("Restart Local Engine", "win.restart-engine")
        menu.append_section("Engine", engine_section)

        app_section = Gio.Menu()
        app_section.append("Quit Arch Agent", "app.quit")
        menu.append_section(None, app_section)

        btn = Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, tooltip_text="Application Menu")
        return btn

    def _register_actions(self) -> None:
        actions = [
            ("go-back", lambda *_: self._go_back()),
            ("go-forward", lambda *_: self._go_forward()),
            ("reload-current", lambda *_: self._reload_current()),
            ("reload-all", lambda *_: self._reload_all()),
            ("zoom-in", lambda *_: self._adjust_zoom(0.1)),
            ("zoom-out", lambda *_: self._adjust_zoom(-0.1)),
            ("zoom-reset", lambda *_: self._set_zoom(1.0)),
            ("toggle-inspector", lambda *_: self._toggle_inspector()),
            ("view-logs", lambda *_: self._show_logs_dialog()),
            ("restart-engine", lambda *_: self._restart_engine()),
            ("switch-dashboard", lambda *_: self._switch_workspace("dashboard")),
            ("switch-demo", lambda *_: self._switch_workspace("demo")),
            ("switch-docs", lambda *_: self._switch_workspace("docs")),
        ]
        for name, cb in actions:
            act = Gio.SimpleAction.new(name, None)
            act.connect("activate", cb)
            self.add_action(act)

        app = self.get_application()
        if app:
            app.set_accels_for_action("win.go-back", ["<Alt>Left"])
            app.set_accels_for_action("win.go-forward", ["<Alt>Right"])
            app.set_accels_for_action("win.reload-current", ["<Ctrl>r", "F5"])
            app.set_accels_for_action("win.reload-all", ["<Ctrl><Shift>r"])
            app.set_accels_for_action("win.zoom-in", ["<Ctrl>plus", "<Ctrl>equal"])
            app.set_accels_for_action("win.zoom-out", ["<Ctrl>minus"])
            app.set_accels_for_action("win.zoom-reset", ["<Ctrl>0"])
            app.set_accels_for_action("win.toggle-inspector", ["F12", "<Ctrl><Shift>i"])
            app.set_accels_for_action("win.switch-dashboard", ["<Ctrl>1"])
            app.set_accels_for_action("win.switch-demo", ["<Ctrl>2"])
            app.set_accels_for_action("win.switch-docs", ["<Ctrl>3"])

    def _create_webview(self, workspace_name: str) -> WebKit.WebView:
        settings = WebKit.Settings()
        settings.set_enable_developer_extras(True)
        settings.set_enable_webaudio(True)
        settings.set_media_playback_requires_user_gesture(False)
        settings.set_javascript_can_access_clipboard(True)
        settings.set_javascript_can_open_windows_automatically(True)

        webview = WebKit.WebView(network_session=self.network_session, settings=settings)
        webview.set_hexpand(True)
        webview.set_vexpand(True)

        webview.connect("decide-policy", self._on_decide_policy, workspace_name)
        webview.connect("create", self._on_create_window)
        webview.connect("permission-request", self._on_permission_request)
        webview.connect("show-notification", self._on_show_notification)
        webview.connect("load-changed", self._on_load_changed, workspace_name)
        webview.connect("load-failed", self._on_load_failed, workspace_name)
        webview.connect("web-process-terminated", self._on_web_process_terminated, workspace_name)
        webview.connect("notify::estimated-load-progress", self._on_load_progress, workspace_name)

        inspector = webview.get_inspector()
        if inspector:
            self._inspector_open[workspace_name] = False
            inspector.connect("attach", lambda *_: self._inspector_open.__setitem__(workspace_name, True) or False)
            inspector.connect("open-window", lambda *_: self._inspector_open.__setitem__(workspace_name, True) or False)
            inspector.connect("closed", lambda *_: self._inspector_open.__setitem__(workspace_name, False))
        return webview

    def _boot_engine(self) -> None:
        try:
            self.backend.start()
            ok, err = self.backend.wait_until_ready(timeout=90.0)
        except Exception as exc:
            ok, err = False, str(exc)
        GLib.idle_add(self._on_engine_boot_complete, ok, err)

    def _on_engine_boot_complete(self, ok: bool, err: str) -> bool:
        self.loading_spinner.stop()
        if not ok:
            self._set_status("● Offline", "arch-status-error", err)
            self.error_log_view.get_buffer().set_text(err)
            self.root_stack.set_visible_child_name("error")
            return False

        self._ready = True
        self.view_switcher.set_sensitive(True)
        parsed_base = urllib.parse.urlparse(self.backend.base_url)
        port_label = parsed_base.port or (443 if parsed_base.scheme == "https" else 80)
        self._set_status(
            f"● Online :{port_label}",
            "arch-status-online",
            f"Local Arch Agent Engine active at {self.backend.base_url}",
        )
        self.root_stack.set_visible_child_name("ready")
        current = self.workspace_stack.get_visible_child_name() or "dashboard"
        self._switch_workspace(current, ensure_loaded=True, reload_if_loaded=True)
        return False

    def _retry_boot(self) -> None:
        self.loading_spinner.start()
        self.root_stack.set_visible_child_name("loading")
        self._set_status("● Starting…", "arch-status-starting", "Starting local Arch Agent engine…")
        threading.Thread(target=self._boot_engine, daemon=True).start()

    def _restart_engine(self) -> None:
        self._ready = False
        self._loaded_views.clear()
        self.view_switcher.set_sensitive(False)
        self.loading_spinner.start()
        self.root_stack.set_visible_child_name("loading")
        self._set_status("● Restarting…", "arch-status-starting", "Restarting local Arch Agent engine…")
        self._show_toast("Restarting Arch Agent engine…")

        def worker():
            self.backend.restart()
            ok, err = self.backend.wait_until_ready(timeout=90.0)
            GLib.idle_add(self._on_engine_boot_complete, ok, err)

        threading.Thread(target=worker, daemon=True).start()

    def _check_backend_health(self) -> bool:
        if self._ready and not self.backend.attach_url and not self.backend.is_alive():
            self._ready = False
            self._set_status(
                "● Engine Stopped",
                "arch-status-error",
                "Local Arch Agent engine stopped unexpectedly. Use Menu → Restart Local Engine.",
            )
            toast = Adw.Toast.new("Local Arch Agent engine stopped unexpectedly.")
            toast.set_button_label("Restart")
            toast.set_action_name("win.restart-engine")
            toast.set_timeout(8)
            self.toast_overlay.add_toast(toast)
        return True

    def _show_logs_dialog(self) -> None:
        if self._logs_dialog is not None:
            self._logs_dialog.present()
            return
        win = Adw.Window(transient_for=self, title="Arch Agent Engine Logs")
        win.set_default_size(760, 480)
        tv = Adw.ToolbarView()
        hb = Adw.HeaderBar()

        refresh_btn = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Refresh Logs")
        hb.pack_start(refresh_btn)

        copy_btn = Gtk.Button(icon_name="edit-copy-symbolic", tooltip_text="Copy Logs")
        hb.pack_end(copy_btn)

        tv.add_top_bar(hb)

        text_view = Gtk.TextView()
        text_view.set_editable(False)
        text_view.set_monospace(True)
        text_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        text_view.set_top_margin(12)
        text_view.set_bottom_margin(12)
        text_view.set_left_margin(12)
        text_view.set_right_margin(12)

        def _populate(*_):
            text_view.get_buffer().set_text(self.backend.get_logs_text())

        def _copy(*_):
            clipboard = self.get_clipboard()
            if clipboard:
                clipboard.set(self.backend.get_logs_text())
                self._show_toast("Engine logs copied to clipboard")

        refresh_btn.connect("clicked", _populate)
        copy_btn.connect("clicked", _copy)
        _populate()

        scroll = Gtk.ScrolledWindow()
        scroll.set_child(text_view)
        tv.set_content(scroll)
        win.set_content(tv)
        win.connect("close-request", lambda *_: setattr(self, "_logs_dialog", None) or False)
        self._logs_dialog = win
        win.present()

    def _set_status(self, text: str, css_class: str, tooltip: str) -> None:
        self.status_pill.set_text(text)
        self.status_pill.set_tooltip_text(tooltip)
        for cls in ("arch-status-online", "arch-status-starting", "arch-status-error"):
            self.status_pill.remove_css_class(cls)
        self.status_pill.add_css_class(css_class)

    def _show_toast(self, message: str) -> None:
        toast = Adw.Toast.new(message)
        toast.set_timeout(3)
        self.toast_overlay.add_toast(toast)

    def _workspace_url(self, name: str) -> str:
        for ws_name, _title, path, _icon in self.WORKSPACES:
            if ws_name == name:
                return f"{self.backend.base_url}{path}"
        return f"{self.backend.base_url}/dashboard"

    def _switch_workspace(
        self,
        name: str,
        ensure_loaded: bool = True,
        reload_if_loaded: bool = False,
        target_uri: str | None = None,
    ) -> None:
        if not self._ready or name not in self.webviews:
            return
        self.workspace_stack.set_visible_child_name(name)
        wv = self.webviews[name]
        if target_uri:
            self._loaded_views.add(name)
            wv.load_uri(target_uri)
        elif ensure_loaded and name not in self._loaded_views:
            self._loaded_views.add(name)
            wv.load_uri(self._workspace_url(name))
        elif reload_if_loaded:
            wv.load_uri(self._workspace_url(name))
        else:
            self._notify_workspace_activated(wv)
        self._update_nav_buttons()
        self._sync_progress_bar(wv)

    def _notify_workspace_activated(self, webview: WebKit.WebView) -> None:
        try:
            webview.evaluate_javascript(
                "window.dispatchEvent(new CustomEvent('arch-workspace-activated'));"
                "if (window.ArchAgent && typeof window.ArchAgent.refreshConfig === 'function') { window.ArchAgent.refreshConfig(); }",
                -1,
                None,
                None,
                None,
                None,
            )
        except Exception:
            pass

    def _on_workspace_changed(self, stack: Adw.ViewStack, _param) -> None:
        name = stack.get_visible_child_name()
        if not name or not self._ready:
            return
        wv = self.webviews[name]
        if name not in self._loaded_views:
            self._loaded_views.add(name)
            wv.load_uri(self._workspace_url(name))
        else:
            self._notify_workspace_activated(wv)
        self._update_nav_buttons()
        self._sync_progress_bar(wv)

    def _go_back(self) -> None:
        wv = self._current_webview()
        if wv and wv.can_go_back():
            wv.go_back()

    def _go_forward(self) -> None:
        wv = self._current_webview()
        if wv and wv.can_go_forward():
            wv.go_forward()

    def _current_webview(self) -> WebKit.WebView | None:
        name = self.workspace_stack.get_visible_child_name()
        return self.webviews.get(name) if name else None

    def _update_nav_buttons(self) -> None:
        wv = self._current_webview()
        self.back_btn.set_sensitive(bool(wv and wv.can_go_back()))
        self.fwd_btn.set_sensitive(bool(wv and wv.can_go_forward()))

    def _reload_current(self) -> None:
        wv = self._current_webview()
        if wv:
            wv.reload()

    def _reload_all(self) -> None:
        if not self._ready:
            return
        for name, wv in self.webviews.items():
            if name in self._loaded_views:
                wv.reload()
        self._show_toast("Reloaded all open workspaces")

    def _adjust_zoom(self, delta: float) -> None:
        self._set_zoom(max(0.6, min(2.0, round(self._zoom_level + delta, 2))))

    def _set_zoom(self, level: float) -> None:
        self._zoom_level = level
        for wv in self.webviews.values():
            wv.set_zoom_level(level)
        self._show_toast(f"Zoom: {int(round(level * 100))}%")

    def _toggle_inspector(self) -> None:
        name = self.workspace_stack.get_visible_child_name()
        wv = self._current_webview()
        if not wv or not name:
            return
        inspector = wv.get_inspector()
        if not inspector:
            return
        if self._inspector_open.get(name, False) or inspector.get_web_view() is not None:
            inspector.close()
            self._inspector_open[name] = False
        else:
            inspector.show()
            self._inspector_open[name] = True

    def _local_netlocs(self) -> set[str]:
        base = urllib.parse.urlparse(self.backend.base_url)
        locs = {"", base.netloc}
        if base.port:
            locs.add(f"localhost:{base.port}")
            locs.add(f"127.0.0.1:{base.port}")
        else:
            locs.update({"localhost", "127.0.0.1"})
        return locs

    def _route_local_uri(self, uri: str) -> str | None:
        """Map internal Arch Agent URLs to native workspace tabs."""
        if not uri:
            return None
        parsed = urllib.parse.urlparse(uri)
        if parsed.netloc and parsed.netloc not in self._local_netlocs():
            return None
        path = parsed.path.rstrip("/") or "/"
        if path in {"/", "/dashboard"}:
            return "dashboard"
        if path == "/demo":
            return "demo"
        if path in {"/docs", "/redoc"}:
            return "docs"
        return None

    def _is_local_uri(self, uri: str) -> bool:
        if not uri or uri.startswith(("about:", "data:", "blob:")):
            return True
        parsed = urllib.parse.urlparse(uri)
        return parsed.netloc in self._local_netlocs()

    def _open_external_uri(self, uri: str) -> None:
        parsed = urllib.parse.urlparse(uri)
        if parsed.scheme not in {"http", "https", "mailto"}:
            self._show_toast(f"Blocked unsupported external link: {uri}")
            return
        try:
            launcher = Gtk.UriLauncher.new(uri)
            launcher.launch(self, None, None, None)
            self._show_toast(f"Opened in browser: {parsed.netloc or uri}")
        except Exception:
            try:
                Gio.AppInfo.launch_default_for_uri(uri, None)
                self._show_toast(f"Opened in browser: {parsed.netloc or uri}")
            except Exception:
                self._show_toast(f"Could not open external link: {uri}")

    def _on_decide_policy(
        self,
        webview: WebKit.WebView,
        decision: WebKit.PolicyDecision,
        decision_type: WebKit.PolicyDecisionType,
        workspace_name: str,
    ) -> bool:
        if decision_type not in (
            WebKit.PolicyDecisionType.NAVIGATION_ACTION,
            WebKit.PolicyDecisionType.NEW_WINDOW_ACTION,
        ):
            return False

        nav_action = decision.get_navigation_action()
        request = nav_action.get_request() if nav_action else None
        uri = request.get_uri() if request else ""

        if not self._is_local_uri(uri):
            decision.ignore()
            if nav_action and nav_action.is_user_gesture():
                self._open_external_uri(uri)
            else:
                self._show_toast(f"Blocked external redirect: {uri}")
            return True

        target_ws = self._route_local_uri(uri)
        parsed_uri = urllib.parse.urlparse(uri)
        has_extra = bool(parsed_uri.query or parsed_uri.fragment)

        if decision_type == WebKit.PolicyDecisionType.NEW_WINDOW_ACTION:
            decision.ignore()
            if target_ws:
                self._switch_workspace(
                    target_ws,
                    ensure_loaded=True,
                    target_uri=uri if has_extra else None,
                )
            elif uri:
                webview.load_uri(uri)
            return True

        # Keep cross-workspace links (e.g. /demo -> /dashboard) switching native tabs cleanly
        if target_ws and target_ws != workspace_name:
            decision.ignore()
            self._switch_workspace(
                target_ws,
                ensure_loaded=True,
                target_uri=uri if has_extra else None,
            )
            return True

        return False

    def _on_create_window(self, webview: WebKit.WebView, navigation_action: WebKit.NavigationAction):
        request = navigation_action.get_request()
        uri = request.get_uri() if request else ""
        if not self._is_local_uri(uri):
            if navigation_action.is_user_gesture():
                self._open_external_uri(uri)
            else:
                self._show_toast(f"Blocked external popup: {uri}")
            return None
        target_ws = self._route_local_uri(uri)
        parsed_uri = urllib.parse.urlparse(uri)
        has_extra = bool(parsed_uri.query or parsed_uri.fragment)
        if target_ws:
            self._switch_workspace(
                target_ws,
                ensure_loaded=True,
                target_uri=uri if has_extra else None,
            )
        elif uri:
            webview.load_uri(uri)
        return None

    def _on_permission_request(self, _webview: WebKit.WebView, request: WebKit.PermissionRequest) -> bool:
        if isinstance(request, WebKit.NotificationPermissionRequest):
            request.allow()
            return True
        return False

    def _on_show_notification(self, _webview: WebKit.WebView, notification: WebKit.Notification) -> bool:
        title = notification.get_title() or "Arch Agent"
        body = notification.get_body() or ""
        try:
            ntf = Notify.Notification.new(title, body, str(ICON_PATH) if ICON_PATH.exists() else "dialog-information")
            ntf.show()
        except Exception:
            self._show_toast(f"{title}: {body}" if body else title)
        return True

    def _sync_progress_bar(self, webview: WebKit.WebView | None) -> None:
        if not webview:
            self.load_progress.set_visible(False)
            return
        prog = webview.get_estimated_load_progress()
        is_loading = webview.is_loading()
        if is_loading and 0.0 < prog < 1.0:
            self.load_progress.set_fraction(prog)
            self.load_progress.set_visible(True)
        else:
            self.load_progress.set_visible(False)

    def _on_load_progress(self, webview: WebKit.WebView, _param, ws_name: str) -> None:
        if ws_name == self.workspace_stack.get_visible_child_name():
            self._sync_progress_bar(webview)

    def _on_load_changed(self, webview: WebKit.WebView, load_event: WebKit.LoadEvent, ws_name: str) -> None:
        self._update_nav_buttons()
        if ws_name == self.workspace_stack.get_visible_child_name():
            if load_event == WebKit.LoadEvent.FINISHED:
                self.load_progress.set_visible(False)
            else:
                self._sync_progress_bar(webview)

    def _on_load_failed(
        self,
        webview: WebKit.WebView,
        _load_event: WebKit.LoadEvent,
        failing_uri: str,
        error: GLib.Error,
        ws_name: str,
    ) -> bool:
        # Ignore intentional policy cancellation (e.g. cross-workspace tab switch)
        if error and error.code in (102, 204):
            return False
        self.load_progress.set_visible(False)
        msg = error.message if error else "Connection interrupted"
        self._show_toast(f"Failed to load {ws_name}: {msg}")
        return False

    def _on_web_process_terminated(
        self,
        webview: WebKit.WebView,
        reason: WebKit.WebProcessTerminationReason,
        ws_name: str,
    ) -> None:
        self._show_toast(f"View '{ws_name}' restarted after web process interruption.")
        if self._ready:
            GLib.timeout_add(400, lambda: (webview.load_uri(self._workspace_url(ws_name)), False)[1])

    def _on_close_request(self, _window) -> bool:
        if self._health_timer_id:
            GLib.source_remove(self._health_timer_id)
            self._health_timer_id = None
        self.backend.stop()
        return False


class ArchAgentDesktopApp(Adw.Application):
    def __init__(self, preferred_port: int = 8000, attach_url: str | None = None):
        super().__init__(
            application_id="ai.archagent.Desktop",
            flags=Gio.ApplicationFlags.NON_UNIQUE,
        )
        self.backend = BackendManager(preferred_port=preferred_port, attach_url=attach_url)
        self.window: ArchAgentWindow | None = None
        atexit.register(self.backend.stop)

        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda *_: self.quit())
        self.add_action(quit_action)
        self.set_accels_for_action("app.quit", ["<Ctrl>q"])

    def do_activate(self) -> None:
        if not self.window:
            self.window = ArchAgentWindow(self, self.backend)
        self.window.present()

    def do_shutdown(self) -> None:
        self.backend.stop()
        Adw.Application.do_shutdown(self)


def main() -> int:
    parser = argparse.ArgumentParser(description="Arch Agent Native Desktop GUI")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")), help="Preferred local engine port")
    parser.add_argument("--attach", type=str, default=None, help="Attach to an already running Arch Agent URL")
    args = parser.parse_args()

    Notify.init("Arch Agent")
    GLib.set_application_name("Arch Agent")
    GLib.set_prgname("arch-agent")

    app = ArchAgentDesktopApp(preferred_port=args.port, attach_url=args.attach)

    def _handle_signal(_signum, _frame):
        app.backend.stop()
        GLib.idle_add(app.quit)

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    return app.run(None)


if __name__ == "__main__":
    sys.exit(main())
