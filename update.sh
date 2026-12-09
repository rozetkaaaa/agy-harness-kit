#!/usr/bin/env bash
set -euo pipefail

# Antigravity Harness Kit 1-Command Updater (macOS / Linux)
# - If already installed with scripts/updater.py, invokes `python -S scripts/updater.py apply`
#   (atomic backup, SHA-256 verification, pre-swap verify_plugin.py gate, auto-rollback).
# - If not yet installed (or pre-v2.1), downloads the latest verified release from
#   https://github.com/rozetkaaaa/agy-harness-kit and runs install.sh without modifying
#   ~/.gemini/config/config.json.

REPO_SLUG="rozetkaaaa/agy-harness-kit"
TARGET_DIR=""
DATA_DIR=""
CHECK_ONLY=0
FORCE=0
ROLLBACK=0
JSON_OUT=0

usage() {
  cat <<'EOF'
Usage: ./update.sh [options]

Options:
  --target-dir <dir>   Plugin folder (default: ~/.gemini/config/plugins/agy-harness-kit)
  --data-dir <dir>     Optional PLUGIN_DATA folder override
  --check              Check for a newer version without installing
  --force              Force update check / reinstall
  --rollback           Revert to previous backup via scripts/updater.py rollback
  --json               Emit JSON output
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
    --check|--check-only)
      CHECK_ONLY=1
      shift
      ;;
    --force)
      FORCE=1
      shift
      ;;
    --rollback)
      ROLLBACK=1
      shift
      ;;
    --json)
      JSON_OUT=1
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

if [[ -z "$TARGET_DIR" ]]; then
  TARGET_DIR="$HOME/.gemini/config/plugins/agy-harness-kit"
fi

PY_BIN=""
if probe_python39 "python3"; then
  PY_BIN="python3"
elif probe_python39 "python"; then
  PY_BIN="python"
fi

# Path A: Delegate to installed scripts/updater.py when present
INSTALLED_UPDATER="$TARGET_DIR/scripts/updater.py"
if [[ -f "$INSTALLED_UPDATER" && -n "$PY_BIN" ]]; then
  ACTION="apply"
  if [[ "$ROLLBACK" -eq 1 ]]; then
    ACTION="rollback"
  elif [[ "$CHECK_ONLY" -eq 1 ]]; then
    ACTION="check"
  fi

  ARGS=("$ACTION")
  if [[ "$FORCE" -eq 1 && "$ACTION" != "rollback" ]]; then
    ARGS+=("--force")
  fi
  if [[ "$JSON_OUT" -eq 1 ]]; then
    ARGS+=("--json")
  fi

  if [[ "$JSON_OUT" -eq 0 ]]; then
    echo "=== Antigravity Harness Kit Updater (macOS / Linux) ==="
    echo "  Plugin : $TARGET_DIR"
    echo "  Action : $ACTION"
  fi

  if [[ -n "$DATA_DIR" ]]; then
    PLUGIN_ROOT="$TARGET_DIR" PLUGIN_DATA="$DATA_DIR" "$PY_BIN" -S "$INSTALLED_UPDATER" "${ARGS[@]}"
  else
    PLUGIN_ROOT="$TARGET_DIR" "$PY_BIN" -S "$INSTALLED_UPDATER" "${ARGS[@]}"
  fi
  exit $?
fi

if [[ "$ROLLBACK" -eq 1 ]]; then
  echo "Error: cannot rollback; installed updater not found at $INSTALLED_UPDATER" >&2
  exit 1
fi

# Path B: Plugin not installed yet (or pre-v2.1) -> download latest release from GitHub
TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/agy-harness-update.XXXXXX")"
cleanup() {
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT

if [[ -n "$PY_BIN" ]]; then
  STAGED_ROOT="$("$PY_BIN" -S - "$REPO_SLUG" "$TARGET_DIR" "$TMP_DIR" "$CHECK_ONLY" "$JSON_OUT" <<'PYEOF'
import hashlib, json, os, re, sys, urllib.request, zipfile
from pathlib import Path
from urllib.parse import urlparse

repo = sys.argv[1]
target_dir = Path(sys.argv[2])
tmp_dir = Path(sys.argv[3])
check_only = sys.argv[4] == "1"
json_out = sys.argv[5] == "1"

ALLOWED_HOSTS = {
    "github.com",
    "api.github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
    "raw.githubusercontent.com",
    "codeload.github.com",
}
MAX_BYTES = 25 * 1024 * 1024
UA = "agy-harness-kit-updater/2.1"

def assert_allowed(url: str) -> None:
    p = urlparse(url)
    if p.scheme.lower() != "https" or (p.hostname or "").lower() not in ALLOWED_HOSTS:
        raise RuntimeError(f"Refusing untrusted URL: {url}")

class SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        assert_allowed(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)

opener = urllib.request.build_opener(SafeRedirectHandler())

def fetch_bytes(url: str, timeout: int = 20, max_bytes: int = MAX_BYTES) -> bytes:
    assert_allowed(url)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    with opener.open(req, timeout=timeout) as resp:
        assert_allowed(resp.geturl())
        chunks = []
        total = 0
        while True:
            buf = resp.read(65536)
            if not buf:
                break
            total += len(buf)
            if total > max_bytes:
                raise RuntimeError(f"Download exceeded {max_bytes} byte safety cap")
            chunks.append(buf)
    return b"".join(chunks)

def parse_checksum(text: str, filename: str) -> str:
    fallback = ""
    for line in text.splitlines():
        m = re.match(r"^\s*([0-9a-fA-F]{64})(?:\s+\*?(.+))?\s*$", line)
        if not m:
            continue
        digest = m.group(1).lower()
        name = (m.group(2) or "").strip()
        if not filename or name.lower() == filename.lower():
            return digest
        if not fallback:
            fallback = digest
    return fallback

latest_version = ""
download_url = ""
expected_sha256 = ""
zip_filename = ""
source = "branch_archive"

try:
    rel = json.loads(fetch_bytes(f"https://api.github.com/repos/{repo}/releases/latest", timeout=15, max_bytes=2*1024*1024).decode("utf-8"))
    if isinstance(rel, dict):
        latest_version = str(rel.get("tag_name") or "").lstrip("vV")
        zip_asset = None
        sha_asset = None
        for a in rel.get("assets") or []:
            if not isinstance(a, dict):
                continue
            name = str(a.get("name") or "")
            if name.endswith(".zip") and zip_asset is None:
                zip_asset = a
            elif name.upper() == "SHA256SUMS.TXT" or name.endswith(".sha256"):
                sha_asset = a
        if zip_asset and zip_asset.get("browser_download_url"):
            download_url = str(zip_asset["browser_download_url"])
            zip_filename = str(zip_asset.get("name") or "")
            source = "github_release"
            if sha_asset and sha_asset.get("browser_download_url"):
                try:
                    sha_text = fetch_bytes(str(sha_asset["browser_download_url"]), timeout=15, max_bytes=256*1024).decode("utf-8", errors="replace")
                    expected_sha256 = parse_checksum(sha_text, zip_filename)
                except Exception:
                    pass
except Exception:
    pass

if not download_url:
    try:
        manifest = json.loads(fetch_bytes(f"https://raw.githubusercontent.com/{repo}/main/release_manifest.json", timeout=15, max_bytes=256*1024).decode("utf-8"))
        if isinstance(manifest, dict) and manifest.get("zip_url"):
            latest_version = str(manifest.get("version") or "").lstrip("vV")
            download_url = str(manifest["zip_url"])
            zip_filename = str(manifest.get("zip_filename") or "")
            expected_sha256 = str(manifest.get("sha256") or "").strip().lower()
            source = "release_manifest"
    except Exception:
        pass

fallback_url = f"https://github.com/{repo}/archive/refs/heads/main.zip"
if not download_url:
    download_url = fallback_url
    zip_filename = "agy-harness-kit-main.zip"
    source = "branch_archive"

if check_only:
    installed_ver = ""
    pj = target_dir / "plugin.json"
    if pj.is_file():
        try:
            installed_ver = str(json.loads(pj.read_text(encoding="utf-8")).get("version") or "")
        except Exception:
            pass
    info = {
        "ok": True,
        "installed_version": installed_ver,
        "latest_version": latest_version,
        "download_url": download_url,
        "source": source,
        "has_sha256": bool(expected_sha256),
    }
    if json_out:
        print(json.dumps(info, ensure_ascii=False, indent=2))
    else:
        print(f"Installed : {('v' + installed_ver) if installed_ver else '(not installed)'}", file=sys.stderr)
        print(f"Latest    : {('v' + latest_version) if latest_version else 'main'} ({source})", file=sys.stderr)
        print(f"Package   : {download_url}", file=sys.stderr)
    sys.exit(0)

print(f"  [GET] Downloading {download_url} ...", file=sys.stderr)
try:
    blob = fetch_bytes(download_url, timeout=45, max_bytes=MAX_BYTES)
except Exception:
    if download_url != fallback_url:
        print(f"  [WARN] Release download failed; falling back to {fallback_url}", file=sys.stderr)
        expected_sha256 = ""
        blob = fetch_bytes(fallback_url, timeout=45, max_bytes=MAX_BYTES)
    else:
        raise

if expected_sha256:
    actual = hashlib.sha256(blob).hexdigest().lower()
    if actual != expected_sha256:
        raise RuntimeError(f"SHA-256 verification FAILED: expected {expected_sha256}, got {actual}")
    print(f"  [OK] SHA-256 verified ({actual}).", file=sys.stderr)

zip_path = tmp_dir / "release.zip"
zip_path.write_bytes(blob)
extract_dir = (tmp_dir / "extracted").resolve()
extract_dir.mkdir(parents=True, exist_ok=True)

with zipfile.ZipFile(zip_path, "r") as zf:
    for info in zf.infolist():
        dest = (extract_dir / info.filename).resolve()
        try:
            dest.relative_to(extract_dir)
        except ValueError:
            raise RuntimeError(f"Zip-slip traversal detected: {info.filename}")
        if info.is_dir():
            dest.mkdir(parents=True, exist_ok=True)
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(info))

candidates = list(extract_dir.rglob("plugin.json"))
if not candidates:
    raise RuntimeError("Downloaded archive does not contain plugin.json")
print(str(candidates[0].parent))
PYEOF
)"

  if [[ "$CHECK_ONLY" -eq 1 ]]; then
    if [[ "$JSON_OUT" -eq 1 && -n "$STAGED_ROOT" ]]; then
      printf '%s\n' "$STAGED_ROOT"
    fi
    exit 0
  fi
else
  if [[ "$CHECK_ONLY" -eq 1 ]]; then
    echo "Latest fallback archive: https://github.com/$REPO_SLUG/archive/refs/heads/main.zip"
    exit 0
  fi
  if ! command -v curl >/dev/null 2>&1 || ! command -v unzip >/dev/null 2>&1; then
    echo "Error: python3 (or curl + unzip) is required to download updates." >&2
    exit 1
  fi
  curl -fsSL -A "agy-harness-kit-updater/2.1" \
    "https://github.com/$REPO_SLUG/archive/refs/heads/main.zip" \
    -o "$TMP_DIR/release.zip"
  unzip -q "$TMP_DIR/release.zip" -d "$TMP_DIR/extracted"
  STAGED_ROOT="$(dirname "$(find "$TMP_DIR/extracted" -name plugin.json -type f | head -n 1)")"
fi

if [[ ! -f "$STAGED_ROOT/install.sh" ]]; then
  echo "Error: downloaded archive does not contain install.sh" >&2
  exit 1
fi

chmod +x "$STAGED_ROOT/install.sh"
INSTALL_ARGS=(--target-dir "$TARGET_DIR")
if [[ -n "$DATA_DIR" ]]; then
  INSTALL_ARGS+=(--data-dir "$DATA_DIR")
fi
"$STAGED_ROOT/install.sh" "${INSTALL_ARGS[@]}"
