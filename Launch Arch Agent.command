#!/usr/bin/env bash
# Arch Agent — 1-Click macOS Finder Launcher
set -e

DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" >/dev/null 2>&1 && pwd )"
cd "$DIR"

# Prefer compiled Tauri binary/bundle if present
if [ -x "$DIR/src-tauri/target/release/bundle/macos/Arch Agent.app/Contents/MacOS/arch-agent-desktop" ]; then
  export ARCH_AGENT_DIR="$DIR"
  exec "$DIR/src-tauri/target/release/bundle/macos/Arch Agent.app/Contents/MacOS/arch-agent-desktop" "$@"
elif [ -x "$DIR/src-tauri/target/release/arch-agent-desktop" ]; then
  export ARCH_AGENT_DIR="$DIR"
  exec "$DIR/src-tauri/target/release/arch-agent-desktop" "$@"
fi

PYTHON_BIN="$(command -v python3 || command -v /opt/homebrew/bin/python3 || command -v /usr/local/bin/python3 || true)"
if [ -z "$PYTHON_BIN" ]; then
  osascript -e 'display dialog "Python 3 is required to run Arch Agent. Install it from python.org or via Homebrew (brew install python3)." buttons {"OK"} default button "OK" with icon stop with title "Arch Agent"'
  exit 1
fi

exec "$PYTHON_BIN" "$DIR/launch.py" "$@"
