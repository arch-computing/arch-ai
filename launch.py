#!/usr/bin/env python3
"""
Arch Agent — Universal 1-Click Cross-OS Launcher (Windows, macOS, Linux)

Launch priority:
  1. Native Tauri desktop binary (if built in src-tauri/target/{release,debug})
  2. Native GTK4/WebKit desktop window on Linux (desktop_app.py)
  3. Embedded FastAPI engine + Chromium/Edge/Chrome standalone App Window
     (falls back cleanly to the OS default web browser)

Supports single-instance detection so double-clicking again opens the live
Control Plane immediately without spawning duplicate background servers.
"""

import argparse
import json
import os
import platform
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

WORKSPACE_DIR = Path(__file__).resolve().parent
SERVER_SCRIPT = WORKSPACE_DIR / "server.py"
DESKTOP_GTK_SCRIPT = WORKSPACE_DIR / "desktop_app.py"
BUILD_FRONTEND_SCRIPT = WORKSPACE_DIR / "scripts" / "build_frontend.js"
RUNTIME_STATE_FILE = WORKSPACE_DIR / ".arch_agent_runtime.json"


def is_windows() -> bool:
    return sys.platform.startswith("win")


def is_macos() -> bool:
    return sys.platform == "darwin"


def is_linux() -> bool:
    return sys.platform.startswith("linux")


def precompile_frontend_if_needed() -> None:
    """Recompile App.jsx / StoreApp.jsx only when source files are newer."""
    node = shutil.which("node")
    if not node or not BUILD_FRONTEND_SCRIPT.exists():
        return
    pairs = [
        (
            WORKSPACE_DIR / "static" / "dashboard" / "App.jsx",
            WORKSPACE_DIR / "static" / "dashboard" / "App.compiled.js",
        ),
        (
            WORKSPACE_DIR / "static" / "demo" / "StoreApp.jsx",
            WORKSPACE_DIR / "static" / "demo" / "StoreApp.compiled.js",
        ),
    ]
    needs_build = any(
        src.exists() and (not out.exists() or src.stat().st_mtime > out.stat().st_mtime)
        for src, out in pairs
    )
    if needs_build:
        try:
            subprocess.run(
                [node, str(BUILD_FRONTEND_SCRIPT)],
                cwd=str(WORKSPACE_DIR),
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            pass


def find_tauri_binary() -> Path | None:
    exe_name = "arch-agent-desktop.exe" if is_windows() else "arch-agent-desktop"
    candidates = [
        WORKSPACE_DIR / "src-tauri" / "target" / "release" / exe_name,
        WORKSPACE_DIR / "src-tauri" / "target" / "debug" / exe_name,
    ]
    if is_macos():
        candidates.insert(
            0,
            WORKSPACE_DIR
            / "src-tauri"
            / "target"
            / "release"
            / "bundle"
            / "macos"
            / "Arch Agent.app"
            / "Contents"
            / "MacOS"
            / "arch-agent-desktop",
        )
    for path in candidates:
        if path.is_file() and (is_windows() or os.access(path, os.X_OK)):
            return path
    return None


def probe_url(url: str, timeout: float = 1.5) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return 200 <= resp.status < 400
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def find_running_instance() -> str | None:
    if not RUNTIME_STATE_FILE.exists():
        return None
    try:
        data = json.loads(RUNTIME_STATE_FILE.read_text(encoding="utf-8"))
        base_url = str(data.get("base_url", "")).rstrip("/")
        if base_url and probe_url(f"{base_url}/dashboard", timeout=1.0):
            return base_url
    except Exception:
        pass
    try:
        RUNTIME_STATE_FILE.unlink(missing_ok=True)
    except Exception:
        pass
    return None


def write_runtime_state(base_url: str, pid: int) -> None:
    try:
        RUNTIME_STATE_FILE.write_text(
            json.dumps({"base_url": base_url, "pid": pid, "os": platform.system()}),
            encoding="utf-8",
        )
    except Exception:
        pass


def clear_runtime_state(expected_pid: int | None = None) -> None:
    try:
        if expected_pid is not None and RUNTIME_STATE_FILE.exists():
            data = json.loads(RUNTIME_STATE_FILE.read_text(encoding="utf-8"))
            if data.get("pid") != expected_pid:
                return
        RUNTIME_STATE_FILE.unlink(missing_ok=True)
    except Exception:
        pass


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


def find_app_mode_browser() -> str | None:
    """Locate a Chromium-based browser that supports standalone --app=<url> windows."""
    if is_windows():
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        local = os.environ.get("LOCALAPPDATA", "")
        candidates = [
            Path(pf86) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(pf) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(pf) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(pf86) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(local) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(pf) / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe",
        ]
        for c in candidates:
            if c.is_file():
                return str(c)
        for cmd in ("msedge", "chrome", "brave"):
            found = shutil.which(cmd)
            if found:
                return found
        return None

    if is_macos():
        candidates = [
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
            Path("/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"),
            Path("/Applications/Chromium.app/Contents/MacOS/Chromium"),
            Path.home() / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        ]
        for c in candidates:
            if c.is_file():
                return str(c)
        return None

    # Linux
    for cmd in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "brave-browser"):
        found = shutil.which(cmd)
        if found:
            return found
    return None


def open_ui_window(url: str, force_browser: bool = False) -> subprocess.Popen | None:
    """Open Arch Agent in a clean standalone app window, or OS default browser."""
    if not force_browser:
        browser = find_app_mode_browser()
        if browser:
            profile_dir = Path.home() / ".arch-agent" / "app-profile"
            profile_dir.mkdir(parents=True, exist_ok=True)
            args = [
                browser,
                f"--app={url}",
                "--window-size=1440,900",
                f"--user-data-dir={profile_dir}",
                "--no-first-run",
                "--no-default-browser-check",
            ]
            kwargs: dict = {
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
            }
            if is_windows():
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
            try:
                return subprocess.Popen(args, **kwargs)
            except Exception:
                pass
    webbrowser.open(url, new=1)
    return None


def can_launch_linux_gtk() -> bool:
    if not is_linux() or not DESKTOP_GTK_SCRIPT.exists():
        return False
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return False
    try:
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        gi.require_version("WebKit", "6.0")
        return True
    except Exception:
        return False


def start_backend_server(preferred_port: int = 8000) -> tuple[subprocess.Popen, str]:
    port = find_free_port(preferred_port, "127.0.0.1")
    env = os.environ.copy()
    env["HOST"] = "127.0.0.1"
    env["PORT"] = str(port)
    env["PYTHONUNBUFFERED"] = "1"

    kwargs: dict = {
        "cwd": str(WORKSPACE_DIR),
        "env": env,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "text": True,
    }
    if is_windows():
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

    proc = subprocess.Popen([sys.executable, str(SERVER_SCRIPT), str(port)], **kwargs)
    base_url = f"http://127.0.0.1:{port}"

    deadline = time.monotonic() + 60.0
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            out = ""
            if proc.stdout:
                try:
                    out = proc.stdout.read()
                except Exception:
                    pass
            raise RuntimeError(f"Arch Agent engine exited unexpectedly (code {proc.returncode}).\n{out[-1200:]}")
        if probe_url(f"{base_url}/dashboard", timeout=1.5):
            write_runtime_state(base_url, proc.pid)
            return proc, base_url
        time.sleep(0.3)

    proc.terminate()
    raise RuntimeError(f"Timed out waiting for Arch Agent engine on {base_url}.")


def install_desktop_shortcut() -> int:
    """Install a 1-click desktop/application menu shortcut for the current OS."""
    if is_linux():
        desktop_src = WORKSPACE_DIR / "Arch Agent.desktop"
        apps_dir = Path.home() / ".local" / "share" / "applications"
        apps_dir.mkdir(parents=True, exist_ok=True)
        for target_dir in (apps_dir, Path.home() / "Desktop"):
            if target_dir.exists():
                dst = target_dir / "Arch Agent.desktop"
                shutil.copy2(desktop_src, dst)
                os.chmod(dst, 0o755)
                # Mark trusted on GNOME if gio is available
                gio = shutil.which("gio")
                if gio:
                    subprocess.run(
                        [gio, "set", str(dst), "metadata::trusted", "true"],
                        check=False,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
        print("Installed Linux 1-click launcher in Applications menu and Desktop.")
        return 0

    if is_macos():
        app_bundle = WORKSPACE_DIR / "Arch Agent.app"
        target = Path.home() / "Applications" / "Arch Agent.app"
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() or target.is_symlink():
            if target.is_symlink():
                target.unlink()
            else:
                shutil.rmtree(target)
        target.symlink_to(app_bundle)
        print(f"Installed macOS 1-click App link at {target}")
        return 0

    if is_windows():
        vbs = WORKSPACE_DIR / "Launch Arch Agent.vbs"
        desktop = Path.home() / "Desktop"
        lnk = desktop / "Arch Agent.lnk"
        ps = (
            f'$s=(New-Object -COM WScript.Shell).CreateShortcut("{lnk}");'
            f'$s.TargetPath="wscript.exe";'
            f'$s.Arguments=\'"{vbs}"\';'
            f'$s.WorkingDirectory="{WORKSPACE_DIR}";'
            f'$s.Description="Launch Arch Agent Platform";'
            f'$s.Save()'
        )
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=False)
        print(f"Installed Windows Desktop shortcut at {lnk}")
        return 0

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Arch Agent Universal 1-Click Launcher")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")), help="Preferred local port")
    parser.add_argument("--path", default="/dashboard", help="Initial workspace path (/dashboard, /demo, /docs)")
    parser.add_argument("--headless", "--server-only", action="store_true", help="Run API server only (no UI window)")
    parser.add_argument("--browser", action="store_true", help="Open in web browser / app-mode window")
    parser.add_argument("--gtk", action="store_true", help="Force Linux GTK4/WebKit desktop window")
    parser.add_argument("--install-shortcut", action="store_true", help="Install OS Desktop / App Menu 1-click shortcut")
    args = parser.parse_args()

    if args.install_shortcut:
        return install_desktop_shortcut()

    precompile_frontend_if_needed()

    # 1. Headless server mode
    if args.headless:
        os.chdir(WORKSPACE_DIR)
        os.execv(sys.executable, [sys.executable, str(SERVER_SCRIPT), str(args.port)])

    # 2. If an instance is already running, open it immediately!
    existing = find_running_instance()
    if existing and not args.gtk:
        target = f"{existing}{args.path if args.path.startswith('/') else '/' + args.path}"
        print(f"Arch Agent is already running at {existing} — opening {target}")
        open_ui_window(target, force_browser=args.browser)
        return 0

    # 3. Prefer compiled native Tauri desktop binary on every OS (unless --browser or --gtk)
    if not args.browser and not args.gtk:
        tauri_bin = find_tauri_binary()
        if tauri_bin:
            env = os.environ.copy()
            env["ARCH_AGENT_DIR"] = str(WORKSPACE_DIR)
            print(f"Launching Arch Agent Native Tauri App ({tauri_bin.name})...")
            return subprocess.call([str(tauri_bin)], cwd=str(WORKSPACE_DIR), env=env)

    # 4. On Linux with GTK4 + WebKit 6 available, use native desktop_app.py (unless --browser)
    if not args.browser and (args.gtk or can_launch_linux_gtk()):
        print("Launching Arch Agent Native Linux Desktop Window...")
        return subprocess.call(
            [sys.executable, str(DESKTOP_GTK_SCRIPT), "--port", str(args.port)],
            cwd=str(WORKSPACE_DIR),
        )

    # 5. Universal cross-OS standalone app-window / browser mode (Windows, macOS, Linux)
    print("Starting Arch Agent local engine...")
    proc, base_url = start_backend_server(args.port)
    target = f"{base_url}{args.path if args.path.startswith('/') else '/' + args.path}"
    print(f"Arch Agent ready at {target}")

    def _cleanup(*_):
        clear_runtime_state(proc.pid)
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=4)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    signal.signal(signal.SIGINT, lambda *_: (_cleanup(), sys.exit(0)))
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, lambda *_: (_cleanup(), sys.exit(0)))

    try:
        ui_proc = open_ui_window(target, force_browser=args.browser)
        if ui_proc is not None:
            # Keep backend alive while standalone app window stays open
            while ui_proc.poll() is None and proc.poll() is None:
                time.sleep(0.5)
        else:
            # Opened in default system browser: stay alive until interrupted
            print("Press Ctrl+C to stop Arch Agent.")
            proc.wait()
    except KeyboardInterrupt:
        pass
    finally:
        _cleanup()
    return 0


if __name__ == "__main__":
    sys.exit(main())
