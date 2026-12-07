#!/usr/bin/env bash
set -euo pipefail

# Antigravity Harness Kit Installer (macOS / Linux)
# Copies clean plugin files into ~/.gemini/config/plugins/agy-harness-kit,
# seeds calibrated toggles from defaults/settings.preset.json into PLUGIN_DATA,
# adapts mcp_config.json to python3 when `python` is absent, and runs verify_plugin.py.
# Never modifies ~/.gemini/config/config.json.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET_DIR=""
DATA_DIR=""
FORCE_PRESET=0
SKIP_VERIFY=0

usage() {
  cat <<'EOF'
Usage: ./install.sh [options]

Options:
  --target-dir <dir>   Destination plugin folder (default: ~/.gemini/config/plugins/agy-harness-kit)
  --data-dir <dir>     Destination PLUGIN_DATA folder for settings.json
  --force-preset       Overwrite existing settings.json from defaults/settings.preset.json
  --skip-verify        Skip running scripts/verify_plugin.py after installation
  -h, --help           Show this help message
EOF
}

probe_python39() {
  local bin="$1"
  command -v "$bin" >/dev/null 2>&1 || return 1
  "$bin" -S -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 2)" >/dev/null 2>&1
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --target-dir)
      TARGET_DIR="$2"
      shift 2
      ;;
    --data-dir)
      DATA_DIR="$2"
      shift 2
      ;;
    --force-preset|--reset-settings)
      FORCE_PRESET=1
      shift
      ;;
    --skip-verify)
      SKIP_VERIFY=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

if [[ ! -f "$SCRIPT_DIR/plugin.json" ]]; then
  echo "Error: plugin.json not found in $SCRIPT_DIR" >&2
  exit 1
fi

IS_CUSTOM_TARGET=0
if [[ -z "$TARGET_DIR" ]]; then
  TARGET_DIR="$HOME/.gemini/config/plugins/agy-harness-kit"
else
  IS_CUSTOM_TARGET=1
fi

mkdir -p "$TARGET_DIR"
TARGET_FULL="$(cd "$TARGET_DIR" && pwd)"

if [[ "$TARGET_FULL" == "$SCRIPT_DIR" ]]; then
  echo "Error: --target-dir cannot equal installer source ($SCRIPT_DIR)" >&2
  exit 1
fi

if [[ -z "$DATA_DIR" ]]; then
  if [[ "$IS_CUSTOM_TARGET" -eq 0 ]]; then
    if [[ -n "${PLUGIN_DATA:-}" && "${PLUGIN_DATA}" != *'${'* ]]; then
      DATA_DIR="$PLUGIN_DATA"
    elif [[ -n "${ANTIGRAVITY_APP_DATA_DIR:-}" && "${ANTIGRAVITY_APP_DATA_DIR}" != *'${'* ]]; then
      DATA_DIR="$ANTIGRAVITY_APP_DATA_DIR/plugin_data/agy-harness-kit"
    elif [[ -d "$HOME/.gemini/antigravity" ]]; then
      DATA_DIR="$HOME/.gemini/antigravity/plugin_data/agy-harness-kit"
    else
      DATA_DIR="$HOME/.gemini/config/plugin-data/agy-harness-kit"
    fi
  else
    PARENT_DIR="$(dirname "$TARGET_FULL")"
    if [[ "$(basename "$PARENT_DIR")" == "plugins" ]]; then
      DATA_DIR="$(dirname "$PARENT_DIR")/plugin-data/agy-harness-kit"
    else
      DATA_DIR="$PARENT_DIR/plugin-data/agy-harness-kit"
    fi
  fi
fi

echo "=== Antigravity Harness Kit Installer (macOS / Linux) ==="
echo "  Source : $SCRIPT_DIR"
echo "  Target : $TARGET_FULL"
echo "  Data   : $DATA_DIR"

PY_BIN=""
if probe_python39 "python3"; then
  PY_BIN="python3"
elif probe_python39 "python"; then
  PY_BIN="python"
fi

if [[ -n "$PY_BIN" ]]; then
  "$PY_BIN" -S - "$SCRIPT_DIR" "$TARGET_FULL" <<'PYEOF'
import os, shutil, sys
from pathlib import Path

src = Path(sys.argv[1]).resolve()
dst = Path(sys.argv[2]).resolve()
excl_dirs = {
    ".git", "node_modules", "__pycache__", ".venv", "venv",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", ".vscode", ".idea",
    "turn_state", "plugin-data", "plugin_data", "screenshots",
}
excl_files = {
    "recent_files.json", "metrics.json", "settings.json", "config.json",
    ".env", ".coverage", ".DS_Store", "Thumbs.db", "package-lock.json",
}
excl_exts = {".pyc", ".pyo", ".pyd", ".log", ".tmp", ".lock", ".bak", ".pem", ".key", ".zip"}

copied = 0
for root, dirs, files in os.walk(src):
    dirs[:] = sorted(d for d in dirs if d not in excl_dirs)
    for fname in sorted(files):
        low = fname.lower()
        if fname in excl_files or low in excl_files or low.startswith(".env."):
            continue
        if Path(fname).suffix.lower() in excl_exts:
            continue
        ap = Path(root) / fname
        rel = ap.relative_to(src)
        out = dst / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ap, out)
        copied += 1
print(f"  [OK] Copied {copied} clean plugin file(s).")
PYEOF
else
  echo "Warning: Python 3.9+ not found; falling back to tar copy." >&2
  (cd "$SCRIPT_DIR" && tar --exclude='.git' --exclude='node_modules' --exclude='__pycache__' \
    --exclude='*.pyc' --exclude='*.zip' --exclude='recent_files.json' --exclude='metrics.json' \
    --exclude='settings.json' --exclude='turn_state' --exclude='plugin-data' \
    --exclude='plugin_data' --exclude='.env' -cf - .) | (cd "$TARGET_FULL" && tar -xf -)
fi

chmod +x "$TARGET_FULL/install.sh" 2>/dev/null || true
chmod +x "$TARGET_FULL/scripts/"*.py 2>/dev/null || true
chmod +x "$TARGET_FULL/server/mcp_server.py" 2>/dev/null || true

mkdir -p "$DATA_DIR"
PRESET_FILE="$TARGET_FULL/defaults/settings.preset.json"
SETTINGS_FILE="$DATA_DIR/settings.json"
if [[ -f "$PRESET_FILE" ]]; then
  if [[ "$FORCE_PRESET" -eq 1 || ! -f "$SETTINGS_FILE" ]]; then
    cp "$PRESET_FILE" "$SETTINGS_FILE"
    echo "  [OK] Seeded settings.json from defaults/settings.preset.json -> $SETTINGS_FILE"
  else
    echo "  [INFO] Preserved existing $SETTINGS_FILE (pass --force-preset to overwrite toggles)."
  fi
fi

if [[ -z "$PY_BIN" ]]; then
  echo "Warning: Python 3.9+ is required on PATH for hooks and the MCP server." >&2
else
  # On macOS/Linux where `python` is absent or Python 2, adapt installed mcp_config.json to python3
  if [[ "$PY_BIN" == "python3" && -f "$TARGET_FULL/mcp_config.json" ]]; then
    if ! probe_python39 "python"; then
      "$PY_BIN" -S -c "import json, pathlib, sys; p = pathlib.Path(sys.argv[1]); d = json.loads(p.read_text(encoding='utf-8')); d['mcpServers']['harness']['command'] = 'python3'; p.write_text(json.dumps(d, indent=2) + '\n', encoding='utf-8')" "$TARGET_FULL/mcp_config.json"
      echo "  [OK] Adapted installed mcp_config.json command -> python3"
    fi
  fi

  if [[ "$SKIP_VERIFY" -eq 0 && -f "$TARGET_FULL/scripts/verify_plugin.py" ]]; then
    echo "  [RUN] Verifying installed plugin..."
    "$PY_BIN" -S "$TARGET_FULL/scripts/verify_plugin.py" --plugin-root "$TARGET_FULL" --skip-tests
  fi
fi

echo ""
echo "Installation complete!"
echo "Next steps in Antigravity 2.0:"
echo "  1. Open Customizations -> Antigravity Harness Kit (customization://agy-harness-kit)."
echo "  2. Open Side Pane -> 'Harness & Files' or Global Sidebar -> 'Harness Kit'."
echo "  3. No restart needed (config.json was not modified)."
