#!/usr/bin/env python3
"""Stdlib-only GitHub auto-updater for Antigravity Harness Kit (v2.1).

Compatible with `python -S` (Python 3.9+, zero third-party packages, zero
hardcoded usernames or personal machine paths).

Features:
  - Checks GitHub Releases API (`releases_api`, timeout <= 6s) for latest
    semver tag, release notes (<= 600 chars), portable `.zip` asset, and
    optional `SHA256SUMS.txt` / `.sha256` checksum asset.
  - Cleanly falls back to `manifest_url` (`release_manifest.json`) on
    404/403/rate-limit/no-release (and `fallback_zip_url` if needed).
  - Persists cached status atomically in `${PLUGIN_DATA}/update_state.json`.
  - Strict security invariants on `apply_update`:
      * HTTPS-only allowlisted GitHub hosts (including every redirect hop)
      * Hard 25 MiB streaming download cap
      * Mandatory SHA-256 verification whenever expected checksum is available
      * Safe ZIP extraction with strict zip-slip & symlink rejection
      * Pre-swap validation (`plugin.json` semver + extracted `verify_plugin.py --skip-tests`)
      * Timestamped backup in `${PLUGIN_DATA}/backups/v<old>_<stamp>/` (keeps latest 2)
      * Preserves adapted `mcp_config.json` Python executable (`py -3`/`python3`),
        `${PLUGIN_DATA}`, and developer `node_modules` directories
      * Post-swap verification with automatic rollback on any error
      * Best-effort fail-open local `RefreshMcpServers` call when CSRF token exists
"""

from __future__ import annotations

import argparse
import datetime
import errno
import hashlib
import hmac
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import ssl
import stat
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request
import zipfile

# ---------------------------------------------------------------------------
# Public Constants (Contract v2.1 Section 2.9)
# ---------------------------------------------------------------------------

UPDATER_USER_AGENT = "agy-harness-kit-updater/2.1"
MAX_DOWNLOAD_BYTES = 25 * 1024 * 1024  # 25 MiB hard cap
MAX_EXTRACT_BYTES = 64 * 1024 * 1024   # 64 MiB uncompressed zip-bomb cap
MAX_EXTRACT_FILES = 2_000
MAX_JSON_BYTES = 2 * 1024 * 1024       # 2 MiB cap for GitHub JSON/manifest
MAX_CHECKSUM_BYTES = 256 * 1024        # 256 KiB cap for SHA256SUMS.txt
MAX_CHANGELOG_CHARS = 600
MAX_BACKUPS = 2
DEFAULT_CHECK_INTERVAL_HOURS = 6.0
DEFAULT_MCP_SERVER_NAME = "agy-harness-kit_harness"

ALLOWED_DOWNLOAD_HOSTS: frozenset[str] = frozenset(
    {
        "github.com",
        "api.github.com",
        "objects.githubusercontent.com",
        "release-assets.githubusercontent.com",
        "raw.githubusercontent.com",
        "codeload.github.com",
    }
)

DEFAULT_UPDATE_CHANNEL: dict[str, Any] = {
    "repo": "rozetkaaaa/agy-harness-kit",
    "branch": "main",
    "check_interval_hours": 6,
    "releases_api": "https://api.github.com/repos/rozetkaaaa/agy-harness-kit/releases/latest",
    "manifest_url": "https://raw.githubusercontent.com/rozetkaaaa/agy-harness-kit/main/release_manifest.json",
    "fallback_zip_url": "https://github.com/rozetkaaaa/agy-harness-kit/archive/refs/heads/main.zip",
}

_EXCLUDED_TREE_DIRS: frozenset[str] = frozenset(
    {"node_modules", "__pycache__", ".git", ".venv", "venv"}
)
_EXCLUDED_BACKUP_EXTS: frozenset[str] = frozenset({".pyc", ".pyo", ".tmp", ".lock"})

_SEMVER_RE = re.compile(
    r"^[vV]?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$"
)
_SHA256_HEX_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_SHA256_STD_LINE_RE = re.compile(r"^([0-9a-fA-F]{64})\s+\*?(.+?)\s*$")
_SHA256_BSD_LINE_RE = re.compile(r"^SHA256\s*\((.+?)\)\s*=\s*([0-9a-fA-F]{64})\s*$", re.IGNORECASE)
_DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:")

_WIN_TRANSIENT_ERRORS: frozenset[int] = frozenset({5, 32, 33})
_POSIX_TRANSIENT_ERRNOS: frozenset[int] = frozenset(
    {
        e
        for e in (
            getattr(errno, "EACCES", -1),
            getattr(errno, "EBUSY", -1),
            getattr(errno, "EAGAIN", -1),
        )
        if e >= 0
    }
)
_REPLACE_MAX_RETRIES = 10


class UpdateSecurityError(ValueError):
    """Raised when an update URL, redirect, checksum, or archive violates security policy."""


# ---------------------------------------------------------------------------
# Stdio, Path Resolution & Atomic File Helpers
# ---------------------------------------------------------------------------


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _utc_now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _clean_env_path(key: str) -> str:
    val = os.environ.get(key, "").strip()
    if not val:
        return ""
    upper = val.upper()
    if "${" in val or "%PLUGIN_" in upper or "%ANTIGRAVITY_" in upper:
        return ""
    return val


def get_plugin_root() -> Path:
    """Resolve installed agy-harness-kit root dynamically."""
    env_root = _clean_env_path("PLUGIN_ROOT")
    if env_root:
        return Path(env_root).resolve()
    return Path(__file__).resolve().parent.parent


def get_plugin_data_dir() -> Path:
    """Resolve persistent PLUGIN_DATA directory matching harness_core.py."""
    env_data = _clean_env_path("PLUGIN_DATA")
    if env_data:
        return Path(env_data)
    app_data = _clean_env_path("ANTIGRAVITY_APP_DATA_DIR")
    if app_data:
        return Path(app_data) / "plugin_data" / "agy-harness-kit"
    try:
        home = Path.home()
        live_parent = home / ".gemini" / "antigravity" / "plugin_data"
        try:
            if live_parent.is_dir():
                return live_parent / "agy-harness-kit"
        except OSError:
            pass
        return home / ".gemini" / "config" / "plugin-data" / "agy-harness-kit"
    except RuntimeError:
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or str(get_plugin_root())
        return Path(base) / "agy-harness-kit-data"


def _resolve_root(plugin_root: Path | str | None) -> Path:
    if plugin_root is not None:
        return Path(plugin_root).resolve()
    return get_plugin_root()


def _resolve_data_dir(data_dir: Path | str | None) -> Path:
    if data_dir is not None:
        return Path(data_dir)
    return get_plugin_data_dir()


def _is_transient_fs_error(exc: OSError) -> bool:
    if isinstance(exc, PermissionError):
        return True
    winerr = getattr(exc, "winerror", None)
    if isinstance(winerr, int) and winerr in _WIN_TRANSIENT_ERRORS:
        return True
    return exc.errno in _POSIX_TRANSIENT_ERRNOS


def _atomic_replace(src: Path, dst: Path) -> None:
    last_err: OSError | None = None
    for attempt in range(_REPLACE_MAX_RETRIES):
        try:
            os.replace(src, dst)
            return
        except OSError as exc:
            last_err = exc
            if not _is_transient_fs_error(exc) or attempt == _REPLACE_MAX_RETRIES - 1:
                raise
            time.sleep(0.02 * (attempt + 1))
    if last_err is not None:
        raise last_err


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_name = f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    tmp_path = path.parent / tmp_name
    try:
        with open(tmp_path, "wb") as fh:
            fh.write(data)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        _atomic_replace(tmp_path, path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    raw = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    _atomic_write_bytes(path, raw)


def _strip_jsonc(raw: str) -> str:
    """Strip // comments, /* */ comments, and trailing commas outside string literals."""
    out: list[str] = []
    n = len(raw)
    i = 0
    in_str = False
    escaped = False

    while i < n:
        ch = raw[i]
        if in_str:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_str = False
            i += 1
            continue

        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
            continue

        if ch == "/" and i + 1 < n and raw[i + 1] == "/":
            i += 2
            while i < n and raw[i] not in ("\r", "\n"):
                i += 1
            continue

        if ch == "/" and i + 1 < n and raw[i + 1] == "*":
            i += 2
            while i + 1 < n and not (raw[i] == "*" and raw[i + 1] == "/"):
                if raw[i] == "\n":
                    out.append("\n")
                i += 1
            if i + 1 >= n:
                raise ValueError("Unterminated /* block comment in JSONC")
            i += 2
            continue

        out.append(ch)
        i += 1

    no_comments = "".join(out)
    cleaned: list[str] = []
    m = len(no_comments)
    i = 0
    in_str = False
    escaped = False

    while i < m:
        ch = no_comments[i]
        if in_str:
            cleaned.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_str = False
            i += 1
            continue

        if ch == '"':
            in_str = True
            cleaned.append(ch)
            i += 1
            continue

        if ch == ",":
            j = i + 1
            while j < m and no_comments[j] in " \t\r\n":
                j += 1
            if j < m and no_comments[j] in "}]":
                i += 1
                continue

        cleaned.append(ch)
        i += 1

    return "".join(cleaned)


def _read_plugin_manifest(plugin_root: Path) -> dict[str, Any]:
    manifest_path = plugin_root / "plugin.json"
    if not manifest_path.is_file():
        return {}
    raw = manifest_path.read_text(encoding="utf-8")
    data = json.loads(_strip_jsonc(raw))
    return data if isinstance(data, dict) else {}


def _read_installed_version(plugin_root: Path) -> str:
    try:
        manifest = _read_plugin_manifest(plugin_root)
        version = manifest.get("version")
        if isinstance(version, str) and version.strip():
            # Validate semver format while preserving clean string
            parse_semver(version)
            return version.strip().lstrip("vV")
    except Exception:
        pass
    return "0.0.0"


def _load_update_channel(plugin_root: Path) -> dict[str, Any]:
    channel = dict(DEFAULT_UPDATE_CHANNEL)
    channel_path = plugin_root / "defaults" / "update_channel.json"
    if channel_path.is_file():
        try:
            loaded = json.loads(channel_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                for key in ("repo", "branch", "releases_api", "manifest_url", "fallback_zip_url"):
                    val = loaded.get(key)
                    if isinstance(val, str) and val.strip():
                        channel[key] = val.strip()
                interval = loaded.get("check_interval_hours")
                if isinstance(interval, (int, float)) and not isinstance(interval, bool) and interval > 0:
                    channel["check_interval_hours"] = float(interval)
        except Exception:
            pass
    return channel


def _truncate_changelog(text: Any, limit: int = MAX_CHANGELOG_CHARS) -> str:
    if not isinstance(text, str):
        return ""
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: max(0, limit - 3)].rstrip() + "..."


# ---------------------------------------------------------------------------
# Semver Parsing & Comparison
# ---------------------------------------------------------------------------


def _parse_semver_full(v: str) -> tuple[tuple[int, int, int], str]:
    if not isinstance(v, str):
        raise ValueError(f"Invalid semver value: {v!r}")
    text = v.strip()
    if not text:
        raise ValueError("Empty semver string")
    match = _SEMVER_RE.fullmatch(text)
    if not match:
        raise ValueError(f"Invalid semver string: {v!r}")
    major = int(match.group(1))
    minor = int(match.group(2)) if match.group(2) is not None else 0
    patch = int(match.group(3)) if match.group(3) is not None else 0
    prerelease = match.group(4) or ""
    return (major, minor, patch), prerelease


def parse_semver(v: str) -> tuple[int, int, int]:
    """Parse a semantic version string (e.g. 'v2.1.0' or '2.1.0-rc.1') into (major, minor, patch)."""
    triple, _ = _parse_semver_full(v)
    return triple


def _compare_prerelease(left: str, right: str) -> int:
    """Compare SemVer 2.0 prerelease tags. Empty (stable) > non-empty (prerelease)."""
    if left == right:
        return 0
    if not left:
        return 1
    if not right:
        return -1

    l_parts = left.split(".")
    r_parts = right.split(".")
    for lp, rp in zip(l_parts, r_parts):
        if lp == rp:
            continue
        l_num = lp.isdigit()
        r_num = rp.isdigit()
        if l_num and r_num:
            li, ri = int(lp), int(rp)
            if li != ri:
                return 1 if li > ri else -1
        elif l_num != r_num:
            # SemVer 2.0 §11.4.3: numeric identifiers always have lower precedence
            return -1 if l_num else 1
        else:
            return 1 if lp > rp else -1

    if len(l_parts) != len(r_parts):
        return 1 if len(l_parts) > len(r_parts) else -1
    return 0


def is_newer_version(latest: str, current: str) -> bool:
    """Return True iff `latest` is strictly newer than `current` per SemVer."""
    try:
        latest_core, latest_pre = _parse_semver_full(latest)
        current_core, current_pre = _parse_semver_full(current)
    except ValueError:
        return False

    if latest_core != current_core:
        return latest_core > current_core
    return _compare_prerelease(latest_pre, current_pre) > 0


# ---------------------------------------------------------------------------
# Security: HTTPS Host Allowlist, Redirect Guard & SHA-256 Parsing
# ---------------------------------------------------------------------------


def _validate_download_url(url: str) -> str:
    """Enforce HTTPS-only allowlisted GitHub hosts; raise UpdateSecurityError otherwise."""
    if not isinstance(url, str) or not url.strip():
        raise UpdateSecurityError("Пустой URL обновления отклонён.")
    cleaned = url.strip()
    if any(ch in cleaned for ch in ("\r", "\n", "\x00")):
        raise UpdateSecurityError("URL обновления содержит недопустимые управляющие символы.")

    parsed = urllib.parse.urlsplit(cleaned)
    scheme = parsed.scheme.lower()
    if scheme != "https":
        raise UpdateSecurityError(
            f"Разрешены только HTTPS-ссылки GitHub (получена схема '{scheme or 'empty'}')."
        )
    if parsed.username is not None or parsed.password is not None:
        raise UpdateSecurityError("URL обновления не должен содержать встроенные учётные данные.")

    try:
        port = parsed.port
    except ValueError as exc:
        raise UpdateSecurityError(f"Некорректный порт в URL обновления: {exc}") from exc
    if port is not None and port != 443:
        raise UpdateSecurityError(f"Разрешён только стандартный порт HTTPS (443), получен {port}.")

    host = (parsed.hostname or "").lower().rstrip(".")
    if host not in ALLOWED_DOWNLOAD_HOSTS:
        raise UpdateSecurityError(
            f"Хост '{host or '?'}' не входит в белый список GitHub для обновлений."
        )
    return cleaned


class _SafeGitHubRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Redirect handler that strictly validates every redirect target against ALLOWED_DOWNLOAD_HOSTS."""

    max_redirections = 5

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        resolved = urllib.parse.urljoin(req.full_url, newurl)
        validated = _validate_download_url(resolved)
        next_req = super().redirect_request(req, fp, code, msg, headers, validated)
        if next_req is not None:
            orig_host = (urllib.parse.urlsplit(req.full_url).hostname or "").lower()
            new_host = (urllib.parse.urlsplit(validated).hostname or "").lower()
            if orig_host != new_host:
                for sensitive in ("Authorization", "Cookie"):
                    next_req.remove_header(sensitive)
        return next_req


def _build_https_opener() -> urllib.request.OpenerDirector:
    """Build an HTTPS-only urllib opener (no file://, ftp://, or plaintext http:// handlers)."""
    ssl_ctx = ssl.create_default_context()
    opener = urllib.request.OpenerDirector()
    opener.add_handler(urllib.request.ProxyHandler())
    opener.add_handler(urllib.request.HTTPSHandler(context=ssl_ctx))
    opener.add_handler(_SafeGitHubRedirectHandler())
    opener.add_handler(urllib.request.HTTPErrorProcessor())
    return opener


def _http_get_bytes(
    url: str,
    *,
    timeout_sec: float,
    max_bytes: int,
    accept: str = "application/json",
) -> tuple[bytes, dict[str, str]]:
    validated = _validate_download_url(url)
    req = urllib.request.Request(
        validated,
        headers={
            "User-Agent": UPDATER_USER_AGENT,
            "Accept": accept,
        },
        method="GET",
    )
    opener = _build_https_opener()
    with opener.open(req, timeout=timeout_sec) as resp:
        final_url = resp.geturl() if hasattr(resp, "geturl") else validated
        if isinstance(final_url, str) and final_url:
            _validate_download_url(final_url)

        resp_headers: dict[str, str] = {}
        raw_headers = getattr(resp, "headers", None)
        if raw_headers is not None:
            try:
                for k, v in raw_headers.items():
                    resp_headers[str(k).lower()] = str(v)
            except Exception:
                pass

        cl_raw = resp_headers.get("content-length", "").strip()
        if cl_raw.isdigit() and int(cl_raw) > max_bytes:
            raise UpdateSecurityError(
                f"Ответ сервера превышает лимит размера ({int(cl_raw)} > {max_bytes} байт)."
            )

        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = resp.read(65_536)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise UpdateSecurityError(
                    f"Ответ сервера превысил лимит размера ({max_bytes} байт)."
                )
            chunks.append(chunk)
        return b"".join(chunks), resp_headers


def _download_to_file(
    url: str,
    dest_path: Path,
    *,
    timeout_sec: float,
    max_bytes: int = MAX_DOWNLOAD_BYTES,
) -> tuple[int, str]:
    validated = _validate_download_url(url)
    req = urllib.request.Request(
        validated,
        headers={
            "User-Agent": UPDATER_USER_AGENT,
            "Accept": "application/octet-stream, application/zip, */*",
        },
        method="GET",
    )
    opener = _build_https_opener()
    hasher = hashlib.sha256()
    total = 0

    try:
        with opener.open(req, timeout=timeout_sec) as resp:
            final_url = resp.geturl() if hasattr(resp, "geturl") else validated
            if isinstance(final_url, str) and final_url:
                _validate_download_url(final_url)

            raw_headers = getattr(resp, "headers", None)
            if raw_headers is not None:
                cl_val = raw_headers.get("Content-Length") or raw_headers.get("content-length")
                if isinstance(cl_val, str) and cl_val.strip().isdigit():
                    if int(cl_val.strip()) > max_bytes:
                        raise UpdateSecurityError(
                            f"Размер архива ({int(cl_val.strip())} байт) превышает лимит 25 МиБ."
                        )

            dest_path.parent.mkdir(parents=True, exist_ok=True)
            with open(dest_path, "wb") as out_fh:
                while True:
                    chunk = resp.read(65_536)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise UpdateSecurityError(
                            "Размер скачиваемого архива превысил жёсткий лимит 25 МиБ."
                        )
                    hasher.update(chunk)
                    out_fh.write(chunk)
    except Exception:
        if dest_path.exists():
            try:
                dest_path.unlink()
            except OSError:
                pass
        raise

    return total, hasher.hexdigest().lower()


def _normalize_sha256(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = value.strip().lower()
    if cleaned.startswith("sha256:"):
        cleaned = cleaned[7:].strip()
    if not cleaned:
        return ""
    if not _SHA256_HEX_RE.fullmatch(cleaned):
        raise UpdateSecurityError(f"Некорректный формат SHA-256 контрольной суммы: {value!r}")
    return cleaned


def _parse_sha256_text(text: str, asset_name: str = "") -> str:
    """Extract lowercase 64-hex SHA-256 matching `asset_name` from SHA256SUMS.txt or .sha256."""
    target_base = Path(asset_name.replace("\\", "/")).name.lower() if asset_name else ""
    parsed_entries: list[tuple[str, str]] = []
    bare_hashes: list[str] = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        m_std = _SHA256_STD_LINE_RE.fullmatch(line)
        if m_std:
            digest = m_std.group(1).lower()
            fname = m_std.group(2).strip().strip('"').strip("'")
            parsed_entries.append((digest, Path(fname.replace("\\", "/")).name.lower()))
            continue
        m_bsd = _SHA256_BSD_LINE_RE.fullmatch(line)
        if m_bsd:
            fname = m_bsd.group(1).strip()
            digest = m_bsd.group(2).lower()
            parsed_entries.append((digest, Path(fname.replace("\\", "/")).name.lower()))
            continue
        if _SHA256_HEX_RE.fullmatch(line):
            bare_hashes.append(line.lower())

    if target_base:
        for digest, fname in parsed_entries:
            if fname == target_base:
                return digest
        if len(bare_hashes) == 1 and not parsed_entries:
            return bare_hashes[0]
        return ""

    if len(parsed_entries) == 1:
        return parsed_entries[0][0]
    if len(bare_hashes) == 1 and not parsed_entries:
        return bare_hashes[0]
    return ""


# ---------------------------------------------------------------------------
# Backup Inspection & Update State Persistence
# ---------------------------------------------------------------------------


def _list_valid_backups(data_dir: Path) -> list[Path]:
    backups_dir = data_dir / "backups"
    if not backups_dir.is_dir():
        return []
    found: list[tuple[int, str, Path]] = []
    try:
        for entry in backups_dir.iterdir():
            if not entry.is_dir():
                continue
            if not (entry / "plugin.json").is_file():
                continue
            try:
                mtime_ns = entry.stat().st_mtime_ns
            except OSError:
                mtime_ns = 0
            found.append((mtime_ns, entry.name, entry))
    except OSError:
        return []
    found.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [item[2] for item in found]


def _default_update_state(plugin_root: Path, data_dir: Path) -> dict[str, Any]:
    channel = _load_update_channel(plugin_root)
    current_version = _read_installed_version(plugin_root)
    backups = _list_valid_backups(data_dir)
    return {
        "schema_version": 1,
        "repo": channel["repo"],
        "branch": channel["branch"],
        "current_version": current_version,
        "latest_version": "",
        "update_available": False,
        "checked_at": "",
        "checked_ts": 0.0,
        "source": "",
        "release_url": f"https://github.com/{channel['repo']}",
        "download_url": "",
        "expected_sha256": "",
        "sha256_url": "",
        "asset_name": "",
        "changelog": "",
        "published_at": "",
        "offline": False,
        "last_error": "",
        "last_applied_version": "",
        "last_applied_at": "",
        "backup_available": bool(backups),
        "latest_backup": str(backups[0]) if backups else "",
        "message": "",
    }


def _parse_iso_timestamp(value: Any) -> float:
    if not isinstance(value, str) or not value.strip():
        return 0.0
    text = value.strip()
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.timestamp()
    except Exception:
        return 0.0


def load_update_state(
    data_dir: Path | None = None,
    *,
    plugin_root: Path | None = None,
) -> dict[str, Any]:
    """Load cached `${PLUGIN_DATA}/update_state.json` with zero network I/O."""
    root = _resolve_root(plugin_root)
    ddir = _resolve_data_dir(data_dir)
    state = _default_update_state(root, ddir)
    state_path = ddir / "update_state.json"

    if state_path.is_file():
        try:
            loaded = json.loads(state_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                for key in state:
                    if key in loaded and loaded[key] is not None:
                        state[key] = loaded[key]
        except Exception:
            pass

    # Always reflect live installed version & live backup availability locally
    current_version = _read_installed_version(root)
    state["current_version"] = current_version
    latest_version = str(state.get("latest_version") or "").strip().lstrip("vV")
    state["latest_version"] = latest_version
    state["update_available"] = bool(
        latest_version and is_newer_version(latest_version, current_version)
    )

    backups = _list_valid_backups(ddir)
    state["backup_available"] = bool(backups)
    state["latest_backup"] = str(backups[0]) if backups else ""

    if not isinstance(state.get("checked_ts"), (int, float)) or isinstance(
        state.get("checked_ts"), bool
    ):
        state["checked_ts"] = _parse_iso_timestamp(state.get("checked_at"))
    elif float(state["checked_ts"]) <= 0 and state.get("checked_at"):
        state["checked_ts"] = _parse_iso_timestamp(state.get("checked_at"))

    return state


def _save_update_state(state: dict[str, Any], data_dir: Path) -> None:
    _atomic_write_json(data_dir / "update_state.json", state)


def should_background_check(
    data_dir: Path | None = None,
    interval_hours: float = DEFAULT_CHECK_INTERVAL_HOURS,
) -> bool:
    """Return True if cached update state is missing or older than `interval_hours`."""
    try:
        hours = float(interval_hours)
    except (TypeError, ValueError):
        hours = DEFAULT_CHECK_INTERVAL_HOURS
    if hours <= 0:
        return True

    ddir = _resolve_data_dir(data_dir)
    state_path = ddir / "update_state.json"
    if not state_path.is_file():
        return True

    try:
        loaded = json.loads(state_path.read_text(encoding="utf-8"))
    except Exception:
        return True
    if not isinstance(loaded, dict):
        return True

    checked_ts = loaded.get("checked_ts")
    if isinstance(checked_ts, bool) or not isinstance(checked_ts, (int, float)):
        checked_ts = _parse_iso_timestamp(loaded.get("checked_at"))
    else:
        checked_ts = float(checked_ts)
        if checked_ts <= 0:
            checked_ts = _parse_iso_timestamp(loaded.get("checked_at"))

    if checked_ts <= 0:
        return True

    now = time.time()
    # Guard against future clock skew (> 5 min ahead)
    if checked_ts > now + 300.0:
        return True
    return (now - checked_ts) >= (hours * 3600.0)


# ---------------------------------------------------------------------------
# Remote Version Check (GitHub Releases API -> Raw Manifest Fallback)
# ---------------------------------------------------------------------------


def _select_release_assets(
    assets: Any,
    fallback_zip_url: str,
    zipball_url: str,
) -> tuple[str, str, str]:
    """Select (zip_url, asset_name, sha256_url) from a GitHub Release payload."""
    zip_candidates: list[tuple[int, str, str]] = []
    checksum_candidates: list[tuple[int, str, str]] = []

    if isinstance(assets, list):
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            name = asset.get("name")
            dl_url = asset.get("browser_download_url")
            if not isinstance(name, str) or not isinstance(dl_url, str):
                continue
            name_clean = name.strip()
            dl_clean = dl_url.strip()
            if not name_clean or not dl_clean:
                continue
            lower = name_clean.lower()

            if lower.endswith(".zip"):
                if "portable" in lower and "agy-harness-kit" in lower:
                    prio = 0
                elif "portable" in lower:
                    prio = 1
                elif "agy-harness-kit" in lower:
                    prio = 2
                else:
                    prio = 3
                zip_candidates.append((prio, name_clean, dl_clean))
            elif (
                lower == "sha256sums.txt"
                or lower == "sha256sums"
                or lower.endswith(".sha256")
                or ("sha256" in lower and lower.endswith(".txt"))
            ):
                checksum_candidates.append((0, name_clean, dl_clean))

    zip_url = ""
    asset_name = ""
    if zip_candidates:
        zip_candidates.sort(key=lambda item: (item[0], item[1].lower()))
        _, asset_name, zip_url = zip_candidates[0]
    elif isinstance(zipball_url, str) and zipball_url.strip():
        zip_url = zipball_url.strip()
        asset_name = Path(urllib.parse.urlsplit(zip_url).path).name or "release.zip"
    else:
        zip_url = fallback_zip_url
        asset_name = Path(urllib.parse.urlsplit(zip_url).path).name or "main.zip"

    sha256_url = ""
    if checksum_candidates:
        target_sha_name = f"{asset_name.lower()}.sha256" if asset_name else ""
        ranked_sha: list[tuple[int, str, str]] = []
        for _, cname, curl in checksum_candidates:
            clower = cname.lower()
            if target_sha_name and clower == target_sha_name:
                sprio = 0
            elif clower in ("sha256sums.txt", "sha256sums"):
                sprio = 1
            elif clower.endswith(".sha256"):
                sprio = 2
            else:
                sprio = 3
            ranked_sha.append((sprio, cname, curl))
        ranked_sha.sort(key=lambda item: (item[0], item[1].lower()))
        sha256_url = ranked_sha[0][2]

    return zip_url, asset_name, sha256_url


def _check_via_releases_api(
    channel: dict[str, Any],
    *,
    timeout_sec: float,
) -> dict[str, Any]:
    raw_bytes, _ = _http_get_bytes(
        channel["releases_api"],
        timeout_sec=timeout_sec,
        max_bytes=MAX_JSON_BYTES,
        accept="application/vnd.github+json",
    )
    data = json.loads(raw_bytes.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Ответ GitHub Releases API не является JSON-объектом.")

    tag_raw = data.get("tag_name") or data.get("name") or ""
    if not isinstance(tag_raw, str) or not tag_raw.strip():
        raise ValueError("В релизе GitHub отсутствует tag_name.")
    parse_semver(tag_raw)
    latest_version = tag_raw.strip().lstrip("vV")

    zip_url, asset_name, sha256_url = _select_release_assets(
        data.get("assets"),
        channel["fallback_zip_url"],
        str(data.get("zipball_url") or ""),
    )
    zip_url = _validate_download_url(zip_url)

    expected_sha256 = ""
    if sha256_url:
        sha256_url = _validate_download_url(sha256_url)
        try:
            sha_bytes, _ = _http_get_bytes(
                sha256_url,
                timeout_sec=min(timeout_sec, 4.0),
                max_bytes=MAX_CHECKSUM_BYTES,
                accept="text/plain, */*",
            )
            sha_text = sha_bytes.decode("utf-8", errors="replace")
            expected_sha256 = _parse_sha256_text(sha_text, asset_name)
        except UpdateSecurityError:
            raise
        except Exception:
            expected_sha256 = ""

    html_url = data.get("html_url")
    release_url = (
        html_url.strip()
        if isinstance(html_url, str) and html_url.strip().startswith("https://")
        else f"https://github.com/{channel['repo']}/releases"
    )
    published_at = data.get("published_at")
    return {
        "source": "github_releases",
        "latest_version": latest_version,
        "release_url": release_url,
        "download_url": zip_url,
        "asset_name": asset_name,
        "expected_sha256": expected_sha256,
        "sha256_url": sha256_url,
        "changelog": _truncate_changelog(data.get("body", "")),
        "published_at": published_at.strip() if isinstance(published_at, str) else "",
    }


def _check_via_manifest(
    channel: dict[str, Any],
    *,
    timeout_sec: float,
) -> dict[str, Any]:
    raw_bytes, _ = _http_get_bytes(
        channel["manifest_url"],
        timeout_sec=timeout_sec,
        max_bytes=MAX_JSON_BYTES,
        accept="application/json, text/plain, */*",
    )
    data = json.loads(raw_bytes.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Файл release_manifest.json не является JSON-объектом.")

    ver_raw = data.get("version") or ""
    if not isinstance(ver_raw, str) or not ver_raw.strip():
        raise ValueError("В release_manifest.json отсутствует поле version.")
    parse_semver(ver_raw)
    latest_version = ver_raw.strip().lstrip("vV")

    zip_url_raw = data.get("zip_url") or channel["fallback_zip_url"]
    if not isinstance(zip_url_raw, str) or not zip_url_raw.strip():
        zip_url_raw = channel["fallback_zip_url"]
    zip_url = _validate_download_url(zip_url_raw)

    sha_raw = data.get("sha256") or ""
    expected_sha256 = _normalize_sha256(sha_raw) if isinstance(sha_raw, str) and sha_raw.strip() else ""

    asset_name_raw = data.get("zip_filename") or data.get("asset_name") or ""
    if isinstance(asset_name_raw, str) and asset_name_raw.strip():
        asset_name = asset_name_raw.strip()
    else:
        asset_name = Path(urllib.parse.urlsplit(zip_url).path).name or "update.zip"

    rel_url_raw = data.get("release_url") or data.get("html_url") or ""
    release_url = (
        rel_url_raw.strip()
        if isinstance(rel_url_raw, str) and rel_url_raw.strip().startswith("https://")
        else f"https://github.com/{channel['repo']}"
    )
    published_at = data.get("released_at") or data.get("published_at") or ""

    return {
        "source": "raw_manifest",
        "latest_version": latest_version,
        "release_url": release_url,
        "download_url": zip_url,
        "asset_name": asset_name,
        "expected_sha256": expected_sha256,
        "sha256_url": "",
        "changelog": _truncate_changelog(data.get("changelog", "")),
        "published_at": published_at.strip() if isinstance(published_at, str) else "",
    }


def _describe_network_error(exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        return f"HTTP {exc.code} ({exc.reason})"
    if isinstance(exc, urllib.error.URLError):
        reason = getattr(exc, "reason", exc)
        return str(reason)
    return str(exc) or exc.__class__.__name__


def check_for_update(
    *,
    plugin_root: Path | str | None = None,
    data_dir: Path | str | None = None,
    force: bool = False,
    timeout_sec: float = 6.0,
) -> dict[str, Any]:
    """Check GitHub Releases API (with manifest fallback) and persist `update_state.json`."""
    root = _resolve_root(plugin_root)
    ddir = _resolve_data_dir(data_dir)
    channel = _load_update_channel(root)
    current_version = _read_installed_version(root)
    cached = load_update_state(ddir, plugin_root=root)

    interval_hours = float(channel.get("check_interval_hours", DEFAULT_CHECK_INTERVAL_HOURS))
    if (
        not force
        and not should_background_check(ddir, interval_hours=interval_hours)
        and float(cached.get("checked_ts", 0.0)) > 0
        and not cached.get("offline", False)
        and not cached.get("last_error")
    ):
        latest = str(cached.get("latest_version") or "")
        avail = bool(latest and is_newer_version(latest, current_version))
        msg = (
            f"Доступно обновление v{latest} (установлена v{current_version})."
            if avail
            else f"Установлена актуальная версия v{current_version}."
        )
        result = dict(cached)
        result.update(
            {
                "ok": True,
                "offline": False,
                "cached": True,
                "current_version": current_version,
                "update_available": avail,
                "message": msg,
            }
        )
        return result

    effective_timeout = max(0.5, min(float(timeout_sec), 6.0))
    started = time.monotonic()
    remote_info: dict[str, Any] | None = None
    errors: list[str] = []

    # Step 1: GitHub Releases API
    try:
        remote_info = _check_via_releases_api(channel, timeout_sec=effective_timeout)
    except UpdateSecurityError as sec_exc:
        return {
            **cached,
            "ok": False,
            "offline": False,
            "cached": False,
            "error_code": "security_error",
            "last_error": str(sec_exc),
            "message": f"Проверка обновлений отклонена политикой безопасности: {sec_exc}",
        }
    except Exception as rel_exc:
        errors.append(f"Releases API: {_describe_network_error(rel_exc)}")
        if hasattr(rel_exc, "close"):
            try:
                rel_exc.close()
            except Exception:
                pass

    # Step 2: Raw manifest fallback (on 404/403/rate-limit/no-release/error)
    if remote_info is None:
        elapsed = time.monotonic() - started
        remaining = effective_timeout - elapsed
        if remaining >= 0.25:
            try:
                remote_info = _check_via_manifest(channel, timeout_sec=remaining)
            except UpdateSecurityError as sec_exc:
                return {
                    **cached,
                    "ok": False,
                    "offline": False,
                    "cached": False,
                    "error_code": "security_error",
                    "last_error": str(sec_exc),
                    "message": f"Манифест обновлений отклонён политикой безопасности: {sec_exc}",
                }
            except Exception as man_exc:
                errors.append(f"Manifest: {_describe_network_error(man_exc)}")
                if hasattr(man_exc, "close"):
                    try:
                        man_exc.close()
                    except Exception:
                        pass
        else:
            errors.append("Manifest: пропущено из-за истечения таймаута")

    now_ts = time.time()
    now_iso = _utc_now_iso()

    if remote_info is None:
        err_summary = "; ".join(errors) if errors else "неизвестная сетевая ошибка"
        offline_state = dict(cached)
        offline_state.update(
            {
                "repo": channel["repo"],
                "branch": channel["branch"],
                "current_version": current_version,
                "checked_at": now_iso,
                "checked_ts": now_ts,
                "offline": True,
                "last_error": err_summary,
                "message": f"Не удалось проверить обновления (офлайн или недоступен GitHub): {err_summary}",
            }
        )
        try:
            _save_update_state(offline_state, ddir)
        except OSError:
            pass
        return {
            **offline_state,
            "ok": False,
            "cached": False,
        }

    latest_version = remote_info["latest_version"]
    update_available = is_newer_version(latest_version, current_version)
    if update_available:
        message = f"Доступно обновление v{latest_version} (установлена v{current_version})."
    else:
        message = f"Установлена актуальная версия v{current_version} (последняя: v{latest_version})."

    new_state = dict(cached)
    new_state.update(
        {
            "repo": channel["repo"],
            "branch": channel["branch"],
            "current_version": current_version,
            "latest_version": latest_version,
            "update_available": update_available,
            "checked_at": now_iso,
            "checked_ts": now_ts,
            "source": remote_info["source"],
            "release_url": remote_info["release_url"],
            "download_url": remote_info["download_url"],
            "expected_sha256": remote_info["expected_sha256"],
            "sha256_url": remote_info["sha256_url"],
            "asset_name": remote_info["asset_name"],
            "changelog": remote_info["changelog"],
            "published_at": remote_info["published_at"],
            "offline": False,
            "last_error": "",
            "message": message,
        }
    )
    try:
        _save_update_state(new_state, ddir)
    except OSError:
        pass

    return {
        **new_state,
        "ok": True,
        "cached": False,
    }


# ---------------------------------------------------------------------------
# Safe ZIP Extraction, Staging Gate, Backup, Preservation, Swap & MCP Refresh
# ---------------------------------------------------------------------------


def _safe_extract_zip(zip_path: Path, extract_dir: Path) -> None:
    """Safely extract ZIP archive with strict zip-slip, symlink, and size-bomb protection."""
    extract_root = extract_dir.resolve()
    extract_root.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(zip_path, mode="r") as zf:
        infos = zf.infolist()
        if not infos:
            raise UpdateSecurityError("Архив обновления пуст.")
        if len(infos) > MAX_EXTRACT_FILES:
            raise UpdateSecurityError(
                f"Архив содержит слишком много записей ({len(infos)} > {MAX_EXTRACT_FILES})."
            )

        # Pass 1: validate every member before writing any file
        total_declared = 0
        validated_members: list[tuple[zipfile.ZipInfo, Path, bool]] = []
        for info in infos:
            raw_name = info.filename
            if not raw_name or "\x00" in raw_name:
                raise UpdateSecurityError(f"Недопустимое имя файла в архиве: {raw_name!r}")

            norm_name = raw_name.replace("\\", "/")
            if norm_name.startswith("/") or _DRIVE_PREFIX_RE.match(norm_name):
                raise UpdateSecurityError(
                    f"Обнаружен абсолютный путь в архиве (zip-slip): {raw_name!r}"
                )

            parts = [p for p in norm_name.split("/") if p not in ("", ".")]
            if any(p == ".." for p in parts):
                raise UpdateSecurityError(
                    f"Обнаружен выход за пределы каталога в архиве (zip-slip): {raw_name!r}"
                )

            mode_bits = (info.external_attr >> 16) & 0o170000
            if mode_bits == stat.S_IFLNK:
                raise UpdateSecurityError(
                    f"Символические ссылки внутри архива обновления запрещены: {raw_name!r}"
                )

            if not parts:
                continue

            target_path = (extract_root.joinpath(*parts)).resolve()
            try:
                target_path.relative_to(extract_root)
            except ValueError as exc:
                raise UpdateSecurityError(
                    f"Путь в архиве выходит за пределы каталога распаковки: {raw_name!r}"
                ) from exc

            is_dir = info.is_dir() or norm_name.endswith("/")
            if not is_dir:
                total_declared += max(0, int(info.file_size))
                if total_declared > MAX_EXTRACT_BYTES:
                    raise UpdateSecurityError(
                        "Распакованный размер архива превышает лимит безопасности."
                    )
            validated_members.append((info, target_path, is_dir))

        # Pass 2: stream extraction enforcing actual decompressed bytes
        total_written = 0
        for info, target_path, is_dir in validated_members:
            if is_dir:
                target_path.mkdir(parents=True, exist_ok=True)
                continue
            target_path.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src_fh, open(target_path, "wb") as dst_fh:
                while True:
                    chunk = src_fh.read(65_536)
                    if not chunk:
                        break
                    total_written += len(chunk)
                    if total_written > MAX_EXTRACT_BYTES:
                        raise UpdateSecurityError(
                            "Фактический объём распаковки превысил лимит безопасности."
                        )
                    dst_fh.write(chunk)

            # Preserve safe POSIX executable bits if recorded in ZIP
            if os.name != "nt":
                unix_perm = (info.external_attr >> 16) & 0o777
                if unix_perm & 0o111:
                    try:
                        os.chmod(target_path, 0o755)
                    except OSError:
                        pass


def _detect_staging_root(extract_dir: Path) -> Path:
    """Auto-detect plugin root inside extracted archive (root, agy-harness-kit/, agy-harness-kit-main/)."""
    if (extract_dir / "plugin.json").is_file():
        return extract_dir

    candidates: list[Path] = []
    for entry in sorted(extract_dir.iterdir(), key=lambda p: p.name.lower()):
        if entry.name in ("__MACOSX", ".DS_Store"):
            continue
        if entry.is_dir() and (entry / "plugin.json").is_file():
            candidates.append(entry)

    if len(candidates) == 1:
        return candidates[0]
    if len(candidates) > 1:
        for cand in candidates:
            if cand.name.lower() in ("agy-harness-kit", "agy-harness-kit-main"):
                return cand
        return candidates[0]

    raise ValueError("В архиве обновления не найден plugin.json.")


def _validate_staged_manifest(staging_root: Path) -> str:
    manifest_path = staging_root / "plugin.json"
    if not manifest_path.is_file():
        raise ValueError("В распакованном обновлении отсутствует plugin.json.")
    try:
        data = _read_plugin_manifest(staging_root)
    except Exception as exc:
        raise ValueError(f"Повреждён plugin.json в обновлении: {exc}") from exc

    name = data.get("name")
    if name != "agy-harness-kit":
        raise ValueError(
            f"Архив принадлежит другому плагину (name={name!r}, ожидалось 'agy-harness-kit')."
        )
    version = data.get("version")
    if not isinstance(version, str) or not version.strip():
        raise ValueError("В plugin.json обновления отсутствует корректное поле version.")
    parse_semver(version)
    return version.strip().lstrip("vV")


def _run_verify_plugin(
    target_root: Path,
    *,
    timeout_sec: float = 30.0,
) -> tuple[bool, str, dict[str, Any] | None]:
    verify_script = target_root / "scripts" / "verify_plugin.py"
    if not verify_script.is_file():
        return False, "В пакете отсутствует scripts/verify_plugin.py.", None

    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        proc = subprocess.run(
            [
                sys.executable,
                "-S",
                str(verify_script),
                "--skip-tests",
                "--plugin-root",
                str(target_root),
                "--json",
            ],
            cwd=str(target_root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=timeout_sec,
        )
    except subprocess.TimeoutExpired:
        return False, "Проверка scripts/verify_plugin.py превысила таймаут.", None
    except Exception as exc:
        return False, f"Не удалось запустить scripts/verify_plugin.py: {exc}", None

    report: dict[str, Any] | None = None
    stdout_text = (proc.stdout or "").strip()
    if stdout_text:
        try:
            parsed = json.loads(stdout_text)
            if isinstance(parsed, dict):
                report = parsed
        except Exception:
            report = None

    if proc.returncode == 0 and (report is None or report.get("passed", True)):
        return True, "verify_plugin.py (--skip-tests) PASS", report

    failed_parts: list[str] = []
    if isinstance(report, dict) and isinstance(report.get("checks"), list):
        for chk in report["checks"]:
            if isinstance(chk, dict) and not chk.get("passed", True):
                failed_parts.append(f"{chk.get('name', '?')}: {chk.get('summary', 'FAIL')}")
    detail = "; ".join(failed_parts[:4]) if failed_parts else ((proc.stderr or stdout_text)[:300])
    return False, f"verify_plugin.py завершился с ошибкой (code={proc.returncode}): {detail}", report


def _capture_mcp_python_override(mcp_path: Path) -> tuple[str, list[str]] | None:
    """Capture adapted Python command & interpreter prefix args from existing mcp_config.json."""
    if not mcp_path.is_file():
        return None
    try:
        data = json.loads(mcp_path.read_text(encoding="utf-8"))
        harness = data.get("mcpServers", {}).get("harness")
        if not isinstance(harness, dict):
            return None
        cmd = harness.get("command")
        if not isinstance(cmd, str) or not cmd.strip():
            return None
        args = harness.get("args")
        prefix_args: list[str] = []
        if isinstance(args, list):
            for arg in args:
                if not isinstance(arg, str):
                    break
                if "${PLUGIN_ROOT}" in arg or arg.lower().endswith(".py"):
                    break
                prefix_args.append(arg)
        return cmd.strip(), prefix_args
    except Exception:
        return None


def _apply_mcp_python_override(
    mcp_path: Path,
    override: tuple[str, list[str]] | None,
) -> bool:
    """Apply previously adapted Python executable (`py -3`, `python3`, etc.) to staged mcp_config.json."""
    if override is None or not mcp_path.is_file():
        return False
    old_cmd, old_prefix = override
    try:
        data = json.loads(mcp_path.read_text(encoding="utf-8"))
        harness = data.get("mcpServers", {}).get("harness")
        if not isinstance(harness, dict):
            return False
        new_cmd = str(harness.get("command") or "").strip()
        new_args_raw = harness.get("args")
        new_args = [a for a in new_args_raw if isinstance(a, str)] if isinstance(new_args_raw, list) else []

        # Separate new prefix args vs script+trailing args
        script_idx = len(new_args)
        for idx, arg in enumerate(new_args):
            if "${PLUGIN_ROOT}" in arg or arg.lower().endswith(".py"):
                script_idx = idx
                break
        new_prefix = new_args[:script_idx]
        script_tail = new_args[script_idx:]

        if old_cmd == new_cmd and old_prefix == new_prefix:
            return False

        harness["command"] = old_cmd
        harness["args"] = list(old_prefix) + script_tail
        _atomic_write_json(mcp_path, data)
        return True
    except Exception:
        return False


def _path_has_excluded_dir(rel_parts: tuple[str, ...]) -> bool:
    return any(part in _EXCLUDED_TREE_DIRS for part in rel_parts)


def _create_backup(plugin_root: Path, data_dir: Path, old_version: str) -> Path:
    """Create timestamped backup of current plugin tree (excluding node_modules/__pycache__)."""
    backups_dir = data_dir / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    safe_ver = re.sub(r"[^0-9A-Za-z._-]+", "_", old_version.strip() or "unknown")
    stamp = time.strftime("%Y%m%d_%H%M%S", time.gmtime())
    backup_dir = backups_dir / f"v{safe_ver}_{stamp}"
    counter = 1
    while backup_dir.exists():
        backup_dir = backups_dir / f"v{safe_ver}_{stamp}_{counter}"
        counter += 1
    backup_dir.mkdir(parents=True, exist_ok=False)

    root_resolved = plugin_root.resolve()
    for cur_root, dirs, files in os.walk(root_resolved):
        dirs[:] = sorted(d for d in dirs if d not in _EXCLUDED_TREE_DIRS)
        cur_path = Path(cur_root)
        rel_dir = cur_path.relative_to(root_resolved)
        if _path_has_excluded_dir(rel_dir.parts):
            continue
        for fname in sorted(files):
            if Path(fname).suffix.lower() in _EXCLUDED_BACKUP_EXTS:
                continue
            src_file = cur_path / fname
            rel_file = src_file.relative_to(root_resolved)
            dst_file = backup_dir / rel_file
            dst_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, dst_file)

    return backup_dir


def _prune_backups(data_dir: Path, keep: int = MAX_BACKUPS) -> list[str]:
    removed: list[str] = []
    backups = _list_valid_backups(data_dir)
    for stale in backups[max(0, keep) :]:
        try:
            shutil.rmtree(stale)
            removed.append(stale.name)
        except OSError:
            pass
    return removed


def _swap_plugin_tree(src_root: Path, dst_root: Path) -> int:
    """Atomically copy clean files from `src_root` into `dst_root`, preserving excluded dirs."""
    src_resolved = src_root.resolve()
    dst_resolved = dst_root.resolve()
    if src_resolved == dst_resolved:
        raise ValueError("Source and destination plugin directories must differ.")

    dst_resolved.mkdir(parents=True, exist_ok=True)

    staged_files: dict[str, Path] = {}
    for cur_root, dirs, files in os.walk(src_resolved):
        dirs[:] = sorted(d for d in dirs if d not in _EXCLUDED_TREE_DIRS)
        cur_path = Path(cur_root)
        rel_dir = cur_path.relative_to(src_resolved)
        if _path_has_excluded_dir(rel_dir.parts):
            continue
        for fname in sorted(files):
            if Path(fname).suffix.lower() in _EXCLUDED_BACKUP_EXTS:
                continue
            src_file = cur_path / fname
            rel_posix = src_file.relative_to(src_resolved).as_posix()
            staged_files[rel_posix] = src_file

    # Write/replace all new & updated files atomically
    written = 0
    for rel_posix, src_file in sorted(staged_files.items()):
        dst_file = dst_resolved / Path(rel_posix)
        dst_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = dst_file.parent / f".{dst_file.name}.{os.getpid()}.{threading.get_ident()}.upd"
        try:
            shutil.copy2(src_file, tmp_path)
            _atomic_replace(tmp_path, dst_file)
            written += 1
        finally:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass

    # Remove stale files that no longer exist in the new release, NEVER touching excluded dirs
    for cur_root, dirs, files in os.walk(dst_resolved, topdown=True):
        dirs[:] = [d for d in dirs if d not in _EXCLUDED_TREE_DIRS]
        cur_path = Path(cur_root)
        rel_dir = cur_path.relative_to(dst_resolved)
        if _path_has_excluded_dir(rel_dir.parts):
            continue
        for fname in files:
            dst_file = cur_path / fname
            rel_posix = dst_file.relative_to(dst_resolved).as_posix()
            if rel_posix not in staged_files:
                try:
                    dst_file.unlink()
                except OSError:
                    pass

    # Prune empty stale directories bottom-up, NEVER touching excluded dirs
    for cur_root, dirs, files in os.walk(dst_resolved, topdown=False):
        cur_path = Path(cur_root)
        if cur_path == dst_resolved:
            continue
        rel_parts = cur_path.relative_to(dst_resolved).parts
        if _path_has_excluded_dir(rel_parts):
            continue
        try:
            if not any(cur_path.iterdir()):
                cur_path.rmdir()
        except OSError:
            pass

    return written


def _parse_loopback_address(raw_addr: str) -> tuple[str, int] | None:
    addr = raw_addr.strip()
    if not addr:
        return None
    if "://" in addr:
        parsed = urllib.parse.urlsplit(addr)
        host = (parsed.hostname or "").lower()
        port = parsed.port
    else:
        parsed = urllib.parse.urlsplit(f"http://{addr}")
        host = (parsed.hostname or "").lower()
        port = parsed.port

    if host not in ("localhost", "127.0.0.1", "::1"):
        return None
    if port is None or not (1 <= port <= 65535):
        return None
    return host, port


def _try_refresh_mcp_server(
    server_name: str = DEFAULT_MCP_SERVER_NAME,
    *,
    timeout_sec: float = 2.0,
) -> tuple[bool, str]:
    """Best-effort fail-open RefreshMcpServers call to the local Antigravity language server."""
    csrf_token = os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "").strip()
    if not csrf_token:
        return False, "ANTIGRAVITY_CSRF_TOKEN не задан"

    ls_addr = os.environ.get("ANTIGRAVITY_LS_ADDRESS", "").strip() or "127.0.0.1:5387"
    target = _parse_loopback_address(ls_addr)
    if target is None:
        return False, f"Адрес ANTIGRAVITY_LS_ADDRESS ({ls_addr}) не является локальным"

    host, port = target
    body = json.dumps({"serverName": server_name}).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Connect-Protocol-Version": "1",
        "x-codeium-csrf-token": csrf_token,
        "x-antigravity-csrf-token": csrf_token,
    }
    conn: http.client.HTTPConnection | None = None
    try:
        conn = http.client.HTTPConnection(host, port, timeout=timeout_sec)
        conn.request(
            "POST",
            "/exa.language_server_pb.LanguageServerService/RefreshMcpServers",
            body=body,
            headers=headers,
        )
        resp = conn.getresponse()
        resp.read(4096)
        if 200 <= resp.status < 300:
            return True, "MCP-сервер перезапущен автоматически."
        return False, f"RefreshMcpServers вернул HTTP {resp.status}"
    except Exception as exc:
        return False, f"RefreshMcpServers недоступен: {exc}"
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Public Apply & Rollback Operations
# ---------------------------------------------------------------------------


def apply_update(
    *,
    plugin_root: Path | str | None = None,
    data_dir: Path | str | None = None,
    download_url: str | None = None,
    expected_sha256: str | None = None,
    force: bool = False,
    timeout_sec: float = 30.0,
) -> dict[str, Any]:
    """Download, verify, backup, and atomically apply a plugin update with automatic rollback.

    Refuses downgrades and same-version overwrites unless `force=True` is passed.
    """
    root = _resolve_root(plugin_root)
    ddir = _resolve_data_dir(data_dir)
    old_version = _read_installed_version(root)
    state = load_update_state(ddir, plugin_root=root)

    target_url = (download_url or "").strip()
    target_sha_raw = expected_sha256 if expected_sha256 is not None else ""
    sha256_url = ""
    asset_name = ""

    if not target_url:
        # Refresh metadata if cached download_url is absent or stale
        if not state.get("download_url") or should_background_check(ddir):
            checked = check_for_update(
                plugin_root=root,
                data_dir=ddir,
                force=True,
                timeout_sec=min(6.0, float(timeout_sec)),
            )
            if not checked.get("ok") and not checked.get("download_url"):
                return {
                    "ok": False,
                    "updated": False,
                    "offline": bool(checked.get("offline", True)),
                    "old_version": old_version,
                    "current_version": old_version,
                    "mcp_refreshed": False,
                    "message": checked.get(
                        "message",
                        "Не удалось получить ссылку на обновление с GitHub.",
                    ),
                }
            state = checked

        target_url = str(state.get("download_url") or "").strip()
        if not target_sha_raw:
            target_sha_raw = str(state.get("expected_sha256") or "").strip()
        sha256_url = str(state.get("sha256_url") or "").strip()
        asset_name = str(state.get("asset_name") or "").strip()

        latest_known = str(state.get("latest_version") or "").strip()
        if (not force) and latest_known and old_version and (not is_newer_version(latest_known, old_version)):
            return {
                "ok": True,
                "updated": False,
                "up_to_date": True,
                "downgrade_blocked": is_newer_version(old_version, latest_known),
                "old_version": old_version,
                "new_version": latest_known,
                "current_version": old_version,
                "latest_version": latest_known,
                "mcp_refreshed": False,
                "message": (
                    f"Уже установлена актуальная версия v{old_version} "
                    f"(на GitHub: v{latest_known}). Обновление не требуется."
                ),
            }
    elif not target_sha_raw and target_url == str(state.get("download_url") or "").strip():
        target_sha_raw = str(state.get("expected_sha256") or "").strip()
        sha256_url = str(state.get("sha256_url") or "").strip()
        asset_name = str(state.get("asset_name") or "").strip()

    if not target_url:
        return {
            "ok": False,
            "updated": False,
            "offline": True,
            "old_version": old_version,
            "current_version": old_version,
            "mcp_refreshed": False,
            "message": "Ссылка для скачивания обновления не найдена.",
        }

    # 1. Strict HTTPS + GitHub host allowlist validation
    try:
        target_url = _validate_download_url(target_url)
        expected_norm = _normalize_sha256(target_sha_raw) if target_sha_raw else ""
    except UpdateSecurityError as sec_exc:
        return {
            "ok": False,
            "updated": False,
            "error_code": "security_error",
            "old_version": old_version,
            "current_version": old_version,
            "mcp_refreshed": False,
            "message": str(sec_exc),
        }

    # Fetch release SHA256SUMS.txt if published and not yet resolved
    if not expected_norm and sha256_url:
        try:
            validated_sha_url = _validate_download_url(sha256_url)
            sha_bytes, _ = _http_get_bytes(
                validated_sha_url,
                timeout_sec=min(6.0, float(timeout_sec)),
                max_bytes=MAX_CHECKSUM_BYTES,
                accept="text/plain, */*",
            )
            parsed_sha = _parse_sha256_text(
                sha_bytes.decode("utf-8", errors="replace"),
                asset_name or Path(urllib.parse.urlsplit(target_url).path).name,
            )
            if parsed_sha:
                expected_norm = _normalize_sha256(parsed_sha)
        except UpdateSecurityError as sec_exc:
            return {
                "ok": False,
                "updated": False,
                "error_code": "security_error",
                "old_version": old_version,
                "current_version": old_version,
                "mcp_refreshed": False,
                "message": str(sec_exc),
            }
        except Exception:
            pass

    # Guard against accidental overlap between plugin_root and data_dir
    try:
        root_real = Path(os.path.realpath(root))
        data_real = Path(os.path.realpath(ddir))
        if root_real == data_real:
            return {
                "ok": False,
                "updated": False,
                "old_version": old_version,
                "current_version": old_version,
                "mcp_refreshed": False,
                "message": "PLUGIN_ROOT и PLUGIN_DATA не могут указывать на один каталог.",
            }
    except OSError:
        pass

    with tempfile.TemporaryDirectory(prefix="agy-harness-update-") as tmp_str:
        tmp_dir = Path(tmp_str)
        zip_path = tmp_dir / "package.zip"
        extract_dir = tmp_dir / "extracted"

        # 2. Stream download with hard 25 MiB cap + SHA-256 hash
        try:
            dl_bytes, actual_sha256 = _download_to_file(
                target_url,
                zip_path,
                timeout_sec=max(1.0, float(timeout_sec)),
                max_bytes=MAX_DOWNLOAD_BYTES,
            )
        except UpdateSecurityError as sec_exc:
            return {
                "ok": False,
                "updated": False,
                "error_code": "security_error",
                "old_version": old_version,
                "current_version": old_version,
                "mcp_refreshed": False,
                "message": str(sec_exc),
            }
        except Exception as dl_exc:
            return {
                "ok": False,
                "updated": False,
                "offline": True,
                "error_code": "download_failed",
                "old_version": old_version,
                "current_version": old_version,
                "mcp_refreshed": False,
                "message": f"Не удалось скачать архив обновления: {_describe_network_error(dl_exc)}",
            }

        if expected_norm and not hmac.compare_digest(actual_sha256, expected_norm):
            return {
                "ok": False,
                "updated": False,
                "error_code": "sha256_mismatch",
                "expected_sha256": expected_norm,
                "actual_sha256": actual_sha256,
                "old_version": old_version,
                "current_version": old_version,
                "mcp_refreshed": False,
                "message": (
                    f"Контрольная сумма SHA-256 не совпала "
                    f"(ожидалось {expected_norm[:12]}..., получено {actual_sha256[:12]}...). "
                    "Обновление прервано."
                ),
            }

        # 3. Safe ZIP extraction (zip-slip & symlink protection) + auto-detect root
        try:
            _safe_extract_zip(zip_path, extract_dir)
            staging_root = _detect_staging_root(extract_dir)
        except UpdateSecurityError as sec_exc:
            return {
                "ok": False,
                "updated": False,
                "error_code": "zip_security_error",
                "old_version": old_version,
                "current_version": old_version,
                "mcp_refreshed": False,
                "message": f"Архив отклонён проверкой безопасности: {sec_exc}",
            }
        except zipfile.BadZipFile:
            return {
                "ok": False,
                "updated": False,
                "error_code": "bad_zip",
                "old_version": old_version,
                "current_version": old_version,
                "mcp_refreshed": False,
                "message": "Скачанный файл не является корректным ZIP-архивом.",
            }
        except Exception as ex_exc:
            return {
                "ok": False,
                "updated": False,
                "error_code": "extract_failed",
                "old_version": old_version,
                "current_version": old_version,
                "mcp_refreshed": False,
                "message": f"Не удалось распаковать архив обновления: {ex_exc}",
            }

        # 4. Pre-swap gate: validate plugin.json semver + anti-downgrade guard + staging verify
        try:
            new_version = _validate_staged_manifest(staging_root)
        except Exception as man_exc:
            return {
                "ok": False,
                "updated": False,
                "error_code": "invalid_manifest",
                "old_version": old_version,
                "current_version": old_version,
                "mcp_refreshed": False,
                "message": str(man_exc),
            }

        if (not force) and old_version and (not is_newer_version(new_version, old_version)):
            is_downgrade = is_newer_version(old_version, new_version)
            return {
                "ok": True,
                "updated": False,
                "up_to_date": True,
                "downgrade_blocked": is_downgrade,
                "old_version": old_version,
                "new_version": new_version,
                "current_version": old_version,
                "latest_version": new_version,
                "mcp_refreshed": False,
                "message": (
                    f"Обновление пропущено: установлена более новая версия v{old_version}, "
                    f"а на GitHub сейчас v{new_version} (откат без --force заблокирован)."
                    if is_downgrade
                    else f"Уже установлена актуальная версия v{old_version}. Обновление не требуется."
                ),
            }

        pre_ok, pre_summary, _ = _run_verify_plugin(staging_root)
        if not pre_ok:
            return {
                "ok": False,
                "updated": False,
                "error_code": "pre_verify_failed",
                "old_version": old_version,
                "current_version": old_version,
                "mcp_refreshed": False,
                "message": f"Пакет обновления не прошёл проверку перед установкой: {pre_summary}",
            }

        # Preserve customized Python executable in staged mcp_config.json before swap
        mcp_override = _capture_mcp_python_override(root / "mcp_config.json")
        mcp_preserved = _apply_mcp_python_override(
            staging_root / "mcp_config.json", mcp_override
        )

        # 5. Create timestamped backup inside ${PLUGIN_DATA}/backups/v<old>_<stamp>/
        try:
            backup_dir = _create_backup(root, ddir, old_version)
        except Exception as bak_exc:
            return {
                "ok": False,
                "updated": False,
                "error_code": "backup_failed",
                "old_version": old_version,
                "current_version": old_version,
                "mcp_refreshed": False,
                "message": f"Не удалось создать резервную копию перед обновлением: {bak_exc}",
            }

        # 6. Atomic swap + post-swap verification with automatic rollback on ANY error
        try:
            files_installed = _swap_plugin_tree(staging_root, root)
            post_ok, post_summary, _ = _run_verify_plugin(root)
            if not post_ok:
                raise RuntimeError(f"Пост-проверка установленного плагина не пройдена: {post_summary}")
        except Exception as swap_exc:
            rollback_err = ""
            try:
                _swap_plugin_tree(backup_dir, root)
            except Exception as rb_exc:
                rollback_err = f" (ошибка отката: {rb_exc})"
            restored_ver = _read_installed_version(root)
            return {
                "ok": False,
                "updated": False,
                "rolled_back": not bool(rollback_err),
                "error_code": "swap_failed_rolled_back",
                "old_version": old_version,
                "current_version": restored_ver,
                "backup_path": str(backup_dir),
                "mcp_refreshed": False,
                "message": (
                    f"Ошибка установки обновления ({swap_exc}). "
                    f"Автоматически восстановлена версия v{restored_ver}{rollback_err}."
                ),
            }

    # 7. Prune old backups (keep latest 2), persist state & best-effort RefreshMcpServers
    _prune_backups(ddir, keep=MAX_BACKUPS)
    mcp_refreshed, mcp_detail = _try_refresh_mcp_server()

    now_iso = _utc_now_iso()
    updated_state = load_update_state(ddir, plugin_root=root)
    latest_known = updated_state.get("latest_version") or new_version
    if not latest_known or is_newer_version(new_version, latest_known):
        latest_known = new_version

    suffix_msg = (
        "MCP-сервер перезапущен автоматически."
        if mcp_refreshed
        else "Перезапустите MCP-сервер в настройках или переоткройте Antigravity для применения."
    )
    final_message = f"Плагин обновлён: v{old_version} -> v{new_version}. {suffix_msg}"

    updated_state.update(
        {
            "current_version": new_version,
            "latest_version": latest_known,
            "update_available": is_newer_version(latest_known, new_version),
            "last_applied_version": new_version,
            "last_applied_at": now_iso,
            "offline": False,
            "last_error": "",
            "backup_available": True,
            "latest_backup": str(backup_dir),
            "message": final_message,
        }
    )
    try:
        _save_update_state(updated_state, ddir)
    except OSError:
        pass

    return {
        "ok": True,
        "updated": True,
        "old_version": old_version,
        "new_version": new_version,
        "current_version": new_version,
        "files_installed": files_installed,
        "download_bytes": dl_bytes,
        "sha256": actual_sha256,
        "sha256_verified": bool(expected_norm),
        "mcp_config_preserved": mcp_preserved,
        "backup_path": str(backup_dir),
        "mcp_refreshed": mcp_refreshed,
        "mcp_refresh_detail": mcp_detail,
        "message": final_message,
    }


def rollback_update(
    *,
    plugin_root: Path | str | None = None,
    data_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Restore the most recent timestamped backup from `${PLUGIN_DATA}/backups/`."""
    root = _resolve_root(plugin_root)
    ddir = _resolve_data_dir(data_dir)
    before_version = _read_installed_version(root)

    backups = _list_valid_backups(ddir)
    if not backups:
        return {
            "ok": False,
            "restored": False,
            "previous_version": before_version,
            "current_version": before_version,
            "mcp_refreshed": False,
            "message": "Резервные копии для отката не найдены.",
        }

    backup_dir = backups[0]
    try:
        target_version = _validate_staged_manifest(backup_dir)
    except Exception as exc:
        return {
            "ok": False,
            "restored": False,
            "previous_version": before_version,
            "current_version": before_version,
            "backup_path": str(backup_dir),
            "mcp_refreshed": False,
            "message": f"Последняя резервная копия повреждена: {exc}",
        }

    try:
        files_restored = _swap_plugin_tree(backup_dir, root)
    except Exception as exc:
        return {
            "ok": False,
            "restored": False,
            "previous_version": before_version,
            "current_version": _read_installed_version(root),
            "backup_path": str(backup_dir),
            "mcp_refreshed": False,
            "message": f"Не удалось восстановить резервную копию: {exc}",
        }

    verify_ok = True
    verify_summary = ""
    if (root / "scripts" / "verify_plugin.py").is_file():
        verify_ok, verify_summary, _ = _run_verify_plugin(root)

    restored_version = _read_installed_version(root) or target_version
    mcp_refreshed, mcp_detail = _try_refresh_mcp_server()

    state = load_update_state(ddir, plugin_root=root)
    msg = f"Выполнен откат: v{before_version} -> v{restored_version} (из {backup_dir.name})."
    if not verify_ok:
        msg += f" Предупреждение проверки: {verify_summary}"
    state.update(
        {
            "current_version": restored_version,
            "update_available": bool(
                state.get("latest_version")
                and is_newer_version(str(state["latest_version"]), restored_version)
            ),
            "message": msg,
        }
    )
    try:
        _save_update_state(state, ddir)
    except OSError:
        pass

    return {
        "ok": True,
        "restored": True,
        "previous_version": before_version,
        "restored_version": restored_version,
        "current_version": restored_version,
        "files_restored": files_restored,
        "backup_path": str(backup_dir),
        "verify_passed": verify_ok,
        "mcp_refreshed": mcp_refreshed,
        "mcp_refresh_detail": mcp_detail,
        "message": msg,
    }


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------


def _build_arg_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--quiet", action="store_true", default=argparse.SUPPRESS)
    common.add_argument("--force", action="store_true", default=argparse.SUPPRESS)
    common.add_argument("--json", action="store_true", dest="as_json", default=argparse.SUPPRESS)
    common.add_argument("--plugin-root", type=Path, default=argparse.SUPPRESS)
    common.add_argument("--data-dir", type=Path, default=argparse.SUPPRESS)
    common.add_argument("--timeout", type=float, default=argparse.SUPPRESS)

    parser = argparse.ArgumentParser(
        prog="updater.py",
        description="Antigravity Harness Kit auto-updater (stdlib-only).",
    )
    parser.add_argument("--quiet", action="store_true", default=False)
    parser.add_argument("--force", action="store_true", default=False)
    parser.add_argument("--json", action="store_true", dest="as_json", default=False)
    parser.add_argument("--plugin-root", type=Path, default=None)
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--timeout", type=float, default=None)

    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check", parents=[common], help="Check GitHub for a newer release.")
    apply_p = sub.add_parser("apply", parents=[common], help="Download and apply an update.")
    apply_p.add_argument("--download-url", type=str, default=None)
    apply_p.add_argument("--sha256", type=str, default=None)
    sub.add_parser("status", parents=[common], help="Show cached update status (0 network).")
    sub.add_parser("rollback", parents=[common], help="Rollback to the most recent backup.")
    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    cmd = args.command
    plugin_root = getattr(args, "plugin_root", None)
    data_dir = getattr(args, "data_dir", None)
    timeout = getattr(args, "timeout", None)

    if cmd == "status":
        result = load_update_state(data_dir=data_dir, plugin_root=plugin_root)
        result["ok"] = True
        if not result.get("message"):
            cur = result.get("current_version", "0.0.0")
            latest = result.get("latest_version", "")
            if result.get("update_available") and latest:
                result["message"] = f"Доступно обновление v{latest} (установлена v{cur})."
            elif latest:
                result["message"] = f"Установлена актуальная версия v{cur} (последняя: v{latest})."
            else:
                result["message"] = f"Установлена версия v{cur}; проверка обновлений ещё не выполнялась."
    elif cmd == "check":
        result = check_for_update(
            plugin_root=plugin_root,
            data_dir=data_dir,
            force=bool(getattr(args, "force", False)),
            timeout_sec=float(timeout) if timeout is not None else 6.0,
        )
    elif cmd == "apply":
        result = apply_update(
            plugin_root=plugin_root,
            data_dir=data_dir,
            download_url=getattr(args, "download_url", None),
            expected_sha256=getattr(args, "sha256", None),
            force=bool(getattr(args, "force", False)),
            timeout_sec=float(timeout) if timeout is not None else 30.0,
        )
    elif cmd == "rollback":
        result = rollback_update(plugin_root=plugin_root, data_dir=data_dir)
    else:
        parser.error(f"Unknown command: {cmd}")
        return 2

    if getattr(args, "as_json", False):
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif not getattr(args, "quiet", False):
        print(result.get("message") or json.dumps(result, ensure_ascii=False))

    return 0 if result.get("ok") else 1


__all__ = [
    "ALLOWED_DOWNLOAD_HOSTS",
    "DEFAULT_CHECK_INTERVAL_HOURS",
    "DEFAULT_UPDATE_CHANNEL",
    "MAX_BACKUPS",
    "MAX_CHANGELOG_CHARS",
    "MAX_DOWNLOAD_BYTES",
    "UPDATER_USER_AGENT",
    "UpdateSecurityError",
    "apply_update",
    "check_for_update",
    "get_plugin_data_dir",
    "get_plugin_root",
    "is_newer_version",
    "load_update_state",
    "parse_semver",
    "rollback_update",
    "should_background_check",
]


if __name__ == "__main__":
    raise SystemExit(main())
