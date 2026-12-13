#!/usr/bin/env python3
"""End-to-end validator for the agy-harness-kit Antigravity plugin (v2.1).

Stdlib-only (compatible with `python -S`). Validates:
  1. plugin.json (valid JSONC/JSON, allowed top-level fields only, semver, logo, prompts)
  2. defaults/settings.preset.json (v2.1 schema, sanitized toggles only, 0 personal data)
  3. defaults/update_channel.json & scripts/updater.py (HTTPS GitHub repo, python -S API, 0 leaks)
  4. rules/AGENTS.md (exists, < 4,000 bytes, plain markdown without YAML frontmatter)
  5. hooks.json (valid JSON, 6 events, existing scripts, no ${PLUGIN_ROOT} in command)
  6. mcp_config.json (valid JSON, harness server, ${PLUGIN_ROOT}/${PLUGIN_DATA}, 0 leaks)
  7. ui/dist/harness_app.html (< 10 MiB) & ui/dist/harness_card.html (< 60 KiB)
     (0 external script/link/@import, 0 UI emojis, inline <script> & inline <svg>)
  8. Full portability & privacy scan (excl. node_modules: 0 user paths/usernames, 0 runtime leaks)
  9. Structure & Core API (all 31 v2.1 Contract Section 2 exports under `python -S`)
 10. All 4 unittest suites (test_harness_core.py, test_hook_runner.py, test_updater.py, test_mcp_server.py)

Exit codes:
  0 - All checks passed
  1 - One or more checks failed
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ALLOWED_PLUGIN_FIELDS = frozenset(
    {
        "name",
        "description",
        "logo",
        "suggestedPrompts",
        "displayName",
        "version",
        "author",
        "homepage",
        "repository",
        "disabled",
    }
)

ALLOWED_LOGO_EXTS = frozenset({".png", ".svg", ".jpg", ".jpeg", ".webp"})

FLAT_HOOK_EVENTS = frozenset(
    {"SessionStart", "PreInvocation", "PostInvocation", "Stop"}
)
GROUPED_HOOK_EVENTS = frozenset({"PreToolUse", "PostToolUse"})
ALLOWED_HOOK_SPEC_KEYS = frozenset({"enabled"}) | FLAT_HOOK_EVENTS | GROUPED_HOOK_EVENTS

ALLOWED_PRESET_KEYS = frozenset(
    {
        "schema_version",
        "anti_sycophancy_mode",
        "epistemic_symmetry",
        "verify_before_edit_gate",
        "devils_advocate_mode",
        "force_copyable_file_paths",
        "inject_file_path_footer",
        "auto_track_file_deck",
        "compact_file_rows",
        "safe_script_confirm",
        "auto_check_updates",
        "auto_install_updates",
        "updated_at",
    }
)

REQUIRED_PRESET_BOOL_KEYS = (
    "epistemic_symmetry",
    "verify_before_edit_gate",
    "devils_advocate_mode",
    "force_copyable_file_paths",
    "inject_file_path_footer",
    "auto_track_file_deck",
    "compact_file_rows",
    "safe_script_confirm",
    "auto_check_updates",
    "auto_install_updates",
)

REQUIRED_CORE_EXPORTS = (
    # v1.0 core (25 exports)
    "DEFAULT_SETTINGS",
    "EXECUTABLE_EXTS",
    "PREVIEWABLE_EXTS",
    "get_plugin_root",
    "get_plugin_data_dir",
    "load_settings",
    "save_settings",
    "load_metrics",
    "increment_metric",
    "reset_metrics",
    "load_turn_state",
    "save_turn_state",
    "detect_pushback_or_challenge",
    "detect_sycophancy",
    "normalize_windows_path",
    "path_to_file_uri",
    "classify_file",
    "extract_local_paths",
    "check_missing_raw_paths",
    "load_recent_files",
    "record_recent_files",
    "toggle_pin_file",
    "remove_recent_file",
    "clear_unpinned_files",
    "read_last_assistant_message",
    # v2.0 additions (4 exports)
    "load_preset_defaults",
    "export_settings_preset",
    "detect_contrarianism",
    "detect_epistemic_failure",
    # v2.1 additions (2 exports -> 31 total)
    "BINARY_EXEC_EXTS",
    "record_audit_event",
)

REQUIRED_UPDATER_EXPORTS = (
    "parse_semver",
    "is_newer_version",
    "load_update_state",
    "should_background_check",
    "check_for_update",
    "apply_update",
    "rollback_update",
)

ALLOWED_UPDATE_HOSTS = frozenset(
    {
        "github.com",
        "api.github.com",
        "raw.githubusercontent.com",
        "objects.githubusercontent.com",
        "release-assets.githubusercontent.com",
        "codeload.github.com",
    }
)

RULES_MAX_BYTES = 4_000
HTML_MAX_BYTES = 10 * 1024 * 1024  # 10 MiB
CARD_HTML_MAX_BYTES = 60 * 1024  # 60 KiB hard cap for fast inline card

UI_SCAN_FILES = (
    "ui/dist/harness_app.html",
    "ui/dist/harness_card.html",
    "ui/src/template.html",
    "ui/src/app.js",
    "ui/src/card.html",
    "ui/src/card.js",
    "ui/src/mcp_card_client.js",
    "ui/src/card.css",
)

SKIP_DIRS = frozenset({"node_modules", "__pycache__", ".git", ".venv", "venv"})
FORBIDDEN_LEAKED_FILENAMES = frozenset(
    {
        "recent_files.json",
        "metrics.json",
        "settings.json",
        "update_state.json",
        "config.json",
        ".env",
    }
)
FORBIDDEN_LEAKED_DIRS = frozenset({"turn_state", "plugin-data", "plugin_data", "backups"})
ALLOWED_RELEASE_AUX_FILES = frozenset(
    {"update.ps1", "update.sh", "release_manifest.json", "SHA256SUMS.txt"}
)
GENERIC_USERNAMES = frozenset({"root", "user", "admin", "runner", "vscode", "codespace"})
PLACEHOLDER_SEGMENTS = frozenset(
    {
        "example",
        "user",
        "username",
        "yourname",
        "your-user",
        "alice",
        "bob",
        "you",
        "name",
        "test",
        "demo",
        "developer",
    }
)

SCRIPT_EXTS = frozenset({".py", ".sh", ".ps1", ".js", ".mjs", ".cjs", ".bat", ".cmd"})

# Matches cartoon/Unicode UI emojis while avoiding third-party zod's U+2716 ('✖').
UI_EMOJI_RE = re.compile(
    r"[\U0001F300-\U0001FAFF\u2600-\u26FF\uFE0F\u2705\u274C\u2728\u2757\u2753\u27A1\u25B6\u23F0-\u23FA]"
)


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def strip_jsonc(raw: str) -> str:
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

    # Remove trailing commas before } or ] outside string literals.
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


def parse_jsonc(raw: str) -> Any:
    return json.loads(strip_jsonc(raw))


def _runtime_user_patterns() -> tuple[list[str], list[str]]:
    """Return dynamic (home_variants, usernames) without hardcoding machine identity."""
    home_variants: set[str] = set()
    usernames: set[str] = set()

    try:
        home_path = Path.home().resolve()
        home_str = str(home_path)
        home_variants.add(home_str)
        home_variants.add(home_str.replace("\\", "/"))
        home_variants.add(home_str.replace("\\", "\\\\"))
        if home_path.name:
            usernames.add(home_path.name)
    except Exception:
        pass

    for env_key in ("USERPROFILE", "HOME"):
        val = os.environ.get(env_key, "").strip()
        if val:
            home_variants.add(val)
            home_variants.add(val.replace("\\", "/"))
            home_variants.add(val.replace("\\", "\\\\"))
            tail = Path(val).name
            if tail:
                usernames.add(tail)

    try:
        u = getpass.getuser()
        if u:
            usernames.add(u)
    except Exception:
        pass

    for env_key in ("USERNAME", "USER"):
        val = os.environ.get(env_key, "").strip()
        if val:
            usernames.add(val)

    filtered_users = sorted(
        {
            u
            for u in usernames
            if len(u) >= 3 and u.lower() not in GENERIC_USERNAMES
        },
        key=len,
        reverse=True,
    )
    filtered_homes = sorted(
        {h for h in home_variants if len(h) >= 4},
        key=len,
        reverse=True,
    )
    return filtered_homes, filtered_users


def _make_result(
    name: str, passed: bool, summary: str, details: dict[str, Any] | None = None
) -> dict[str, Any]:
    return {
        "name": name,
        "status": "PASS" if passed else "FAIL",
        "passed": passed,
        "summary": summary,
        "details": details or {},
    }


def check_plugin_manifest(plugin_root: Path) -> dict[str, Any]:
    manifest_path = plugin_root / "plugin.json"
    if not manifest_path.is_file():
        return _make_result(
            "plugin_manifest",
            False,
            "plugin.json is missing",
            {"path": "plugin.json"},
        )

    errors: list[str] = []
    warnings: list[str] = []
    try:
        raw = manifest_path.read_text(encoding="utf-8")
        data = parse_jsonc(raw)
    except Exception as exc:
        return _make_result(
            "plugin_manifest",
            False,
            f"plugin.json failed JSONC/JSON parsing: {exc}",
            {"path": "plugin.json"},
        )

    if not isinstance(data, dict):
        return _make_result(
            "plugin_manifest",
            False,
            "plugin.json root must be a JSON object",
        )

    unknown_keys = sorted(set(data.keys()) - ALLOWED_PLUGIN_FIELDS)
    if unknown_keys:
        errors.append(f"Disallowed top-level fields: {unknown_keys}")

    name = data.get("name")
    if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name):
        errors.append(f"'name' must be lowercase kebab-case string, got {name!r}")
    elif name != plugin_root.name:
        warnings.append(
            f"'name' ({name!r}) differs from plugin directory ({plugin_root.name!r})"
        )

    desc = data.get("description")
    if not isinstance(desc, str) or not desc.strip():
        errors.append("'description' must be a non-empty string")

    if "displayName" in data and (
        not isinstance(data["displayName"], str) or not data["displayName"].strip()
    ):
        errors.append("'displayName' must be a non-empty string when present")

    version = data.get("version")
    if "version" in data:
        if not isinstance(version, str) or not re.fullmatch(
            r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?", version
        ):
            errors.append(f"'version' must be a valid semver string, got {version!r}")

    if "disabled" in data and not isinstance(data["disabled"], bool):
        errors.append("'disabled' must be a boolean when present")

    if "logo" in data:
        logo = data["logo"]
        if not isinstance(logo, str) or not logo.strip():
            errors.append("'logo' must be a non-empty relative path string")
        else:
            if re.match(r"^(?:https?://|/|\\|[A-Za-z]:)", logo):
                errors.append(f"'logo' must be a relative path inside plugin, got {logo!r}")
            elif Path(logo).suffix.lower() not in ALLOWED_LOGO_EXTS:
                errors.append(
                    f"'logo' extension must be one of {sorted(ALLOWED_LOGO_EXTS)}, got {logo!r}"
                )
            else:
                logo_file = (plugin_root / logo).resolve()
                try:
                    logo_file.relative_to(plugin_root.resolve())
                except ValueError:
                    errors.append(f"'logo' escapes plugin root: {logo!r}")
                else:
                    if not logo_file.is_file():
                        errors.append(f"Referenced logo file does not exist: {logo}")

    if "suggestedPrompts" in data:
        prompts = data["suggestedPrompts"]
        if not isinstance(prompts, list) or not all(
            isinstance(p, str) and p.strip() for p in prompts
        ):
            errors.append("'suggestedPrompts' must be a list of non-empty strings")
        elif len(prompts) > 3:
            warnings.append(
                f"'suggestedPrompts' has {len(prompts)} items (Antigravity displays at most 3)"
            )

    passed = len(errors) == 0
    summary = (
        f"Valid JSONC manifest ({name!r} v{version or '?'}, {len(data)} allowed keys)"
        if passed
        else "; ".join(errors)
    )
    return _make_result(
        "plugin_manifest",
        passed,
        summary,
        {
            "version": version,
            "keys": sorted(data.keys()),
            "errors": errors,
            "warnings": warnings,
        },
    )


def check_preset_defaults(plugin_root: Path) -> dict[str, Any]:
    preset_path = plugin_root / "defaults" / "settings.preset.json"
    if not preset_path.is_file():
        return _make_result(
            "preset_defaults",
            False,
            "defaults/settings.preset.json is missing",
            {"path": "defaults/settings.preset.json"},
        )

    errors: list[str] = []
    try:
        raw = preset_path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except Exception as exc:
        return _make_result(
            "preset_defaults",
            False,
            f"defaults/settings.preset.json is not valid JSON: {exc}",
            {"path": "defaults/settings.preset.json"},
        )

    if not isinstance(data, dict):
        return _make_result(
            "preset_defaults",
            False,
            "defaults/settings.preset.json root must be a JSON object",
        )

    unknown_keys = sorted(set(data.keys()) - ALLOWED_PRESET_KEYS)
    if unknown_keys:
        errors.append(f"Disallowed/personal keys in preset: {unknown_keys}")

    sv = data.get("schema_version")
    if not isinstance(sv, int) or isinstance(sv, bool) or sv < 2:
        errors.append(f"'schema_version' must be integer >= 2, got {sv!r}")

    mode = data.get("anti_sycophancy_mode")
    if mode not in {"off", "balanced", "strict"}:
        errors.append(
            f"'anti_sycophancy_mode' must be off|balanced|strict, got {mode!r}"
        )

    for key in REQUIRED_PRESET_BOOL_KEYS:
        if key not in data or not isinstance(data[key], bool):
            errors.append(f"Preset key {key!r} must be a boolean")

    if re.search(r"(?i)(?:[a-z]:(?:\\{1,2}|/)|/users/|/home/)", raw):
        errors.append("defaults/settings.preset.json contains a filesystem path")

    passed = len(errors) == 0
    summary = (
        f"Valid v{sv} sanitized preset (mode={mode!r}, {len(data)} keys, 0 personal data)"
        if passed
        else "; ".join(errors)
    )
    return _make_result(
        "preset_defaults",
        passed,
        summary,
        {"schema_version": sv, "mode": mode, "keys": sorted(data.keys()), "errors": errors},
    )


def check_updater_channel(
    plugin_root: Path, home_variants: list[str], usernames: list[str]
) -> dict[str, Any]:
    channel_path = plugin_root / "defaults" / "update_channel.json"
    updater_path = plugin_root / "scripts" / "updater.py"
    errors: list[str] = []
    repo_val: str | None = None
    missing_exports: list[str] = []

    if not channel_path.is_file():
        errors.append("defaults/update_channel.json is missing")
    else:
        try:
            raw_ch = channel_path.read_text(encoding="utf-8")
            ch_data = json.loads(raw_ch)
        except Exception as exc:
            errors.append(f"defaults/update_channel.json is not valid JSON: {exc}")
            raw_ch = ""
            ch_data = None

        if isinstance(ch_data, dict):
            repo = ch_data.get("repo")
            if not isinstance(repo, str) or not re.fullmatch(
                r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo.strip()
            ):
                errors.append(
                    f"defaults/update_channel.json 'repo' must be 'owner/repo', got {repo!r}"
                )
            else:
                repo_val = repo.strip()

            branch = ch_data.get("branch")
            if not isinstance(branch, str) or not branch.strip():
                errors.append("defaults/update_channel.json 'branch' must be a non-empty string")

            interval = ch_data.get("check_interval_hours")
            if (
                not isinstance(interval, (int, float))
                or isinstance(interval, bool)
                or interval <= 0
            ):
                errors.append(
                    f"defaults/update_channel.json 'check_interval_hours' must be > 0, got {interval!r}"
                )

            for url_key in ("releases_api", "manifest_url", "fallback_zip_url"):
                u = ch_data.get(url_key)
                if not isinstance(u, str) or not u.strip():
                    errors.append(
                        f"defaults/update_channel.json missing non-empty URL field {url_key!r}"
                    )
                    continue
                parsed = urlparse(u.strip())
                host = (parsed.hostname or "").lower()
                if parsed.scheme.lower() != "https":
                    errors.append(
                        f"defaults/update_channel.json {url_key!r} must use HTTPS: {u!r}"
                    )
                elif host not in ALLOWED_UPDATE_HOSTS:
                    errors.append(
                        f"defaults/update_channel.json {url_key!r} host {host!r} is not an allowlisted GitHub host"
                    )
                elif repo_val and repo_val.lower() not in parsed.path.lower():
                    errors.append(
                        f"defaults/update_channel.json {url_key!r} does not reference repo {repo_val!r}"
                    )

            raw_lower = raw_ch.lower()
            for hv in home_variants:
                if hv.lower() in raw_lower:
                    errors.append("defaults/update_channel.json contains hardcoded home path")
                    break
            for uname in usernames:
                if len(uname) >= 4 and re.search(
                    rf"(?i)(?:^|[^a-z0-9]){re.escape(uname)}(?:$|[^a-z0-9])", raw_ch
                ):
                    errors.append("defaults/update_channel.json contains hardcoded OS username")
                    break
            if re.search(r"(?i)(?:(?<![a-z0-9+.-])[a-z]:(?:\\{1,2}|/)|/users/|/home/)", raw_ch):
                errors.append("defaults/update_channel.json contains a hardcoded filesystem path")
        elif ch_data is not None:
            errors.append("defaults/update_channel.json root must be a JSON object")

    if not updater_path.is_file():
        errors.append("scripts/updater.py is missing")
    else:
        try:
            raw_up = updater_path.read_text(encoding="utf-8")
        except Exception as exc:
            errors.append(f"scripts/updater.py could not be read as UTF-8: {exc}")
            raw_up = ""

        if raw_up:
            raw_up_lower = raw_up.lower()
            for hv in home_variants:
                if hv.lower() in raw_up_lower:
                    errors.append("scripts/updater.py contains hardcoded home path")
                    break
            for uname in usernames:
                if len(uname) >= 4 and re.search(
                    rf"(?i)(?:^|[^a-z0-9]){re.escape(uname)}(?:$|[^a-z0-9])", raw_up
                ):
                    errors.append("scripts/updater.py contains hardcoded OS username")
                    break

        probe_code = (
            "import json, sys; "
            f"sys.path.insert(0, {str(updater_path.parent)!r}); "
            "import updater as up; "
            f"req = {list(REQUIRED_UPDATER_EXPORTS)!r}; "
            "missing = [k for k in req if not hasattr(up, k)]; "
            "print(json.dumps(missing))"
        )
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        try:
            proc = subprocess.run(
                [sys.executable, "-S", "-c", probe_code],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                timeout=15,
            )
            if proc.returncode != 0:
                errors.append(
                    f"scripts/updater.py failed `python -S` stdlib-only import: {(proc.stderr or proc.stdout).strip()[:300]}"
                )
            else:
                try:
                    missing_exports = json.loads(proc.stdout.strip())
                    if missing_exports:
                        errors.append(
                            f"scripts/updater.py missing Contract §2.9 exports: {missing_exports}"
                        )
                except Exception as exc:
                    errors.append(f"Could not parse updater.py export check output: {exc}")
        except subprocess.TimeoutExpired:
            errors.append("scripts/updater.py `python -S` import probe timed out after 15s")

    passed = len(errors) == 0
    summary = (
        f"Valid HTTPS GitHub channel ({repo_val}) & scripts/updater.py exports "
        f"{len(REQUIRED_UPDATER_EXPORTS)}/{len(REQUIRED_UPDATER_EXPORTS)} symbols under `python -S`"
        if passed
        else "; ".join(errors[:4]) + (f" (+{len(errors) - 4} more)" if len(errors) > 4 else "")
    )
    return _make_result(
        "updater_and_channel",
        passed,
        summary,
        {
            "repo": repo_val,
            "missing_exports": missing_exports,
            "errors": errors,
        },
    )


def check_rules_agents_md(plugin_root: Path) -> dict[str, Any]:
    rules_path = plugin_root / "rules" / "AGENTS.md"
    if not rules_path.is_file():
        return _make_result(
            "rules_agents_md",
            False,
            "rules/AGENTS.md is missing",
            {"path": "rules/AGENTS.md"},
        )

    errors: list[str] = []
    raw_bytes = rules_path.read_bytes()
    size_bytes = len(raw_bytes)
    est_tokens = round(size_bytes / 4)

    if size_bytes == 0:
        errors.append("rules/AGENTS.md is empty")
    if size_bytes >= RULES_MAX_BYTES:
        errors.append(
            f"rules/AGENTS.md is {size_bytes} bytes (must be < {RULES_MAX_BYTES} bytes)"
        )

    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        errors.append(f"rules/AGENTS.md is not valid UTF-8: {exc}")
        text = ""

    if text.lstrip("\ufeff").startswith("---"):
        errors.append(
            "rules/AGENTS.md starts with YAML frontmatter '---' (plugin rules must be plain markdown)"
        )

    passed = len(errors) == 0
    summary = (
        f"rules/AGENTS.md exists ({size_bytes} bytes < {RULES_MAX_BYTES}, ~{est_tokens} tokens)"
        if passed
        else "; ".join(errors)
    )
    return _make_result(
        "rules_agents_md",
        passed,
        summary,
        {
            "bytes": size_bytes,
            "limit_bytes": RULES_MAX_BYTES,
            "est_tokens": est_tokens,
            "errors": errors,
        },
    )


def _extract_command_scripts(command: str, plugin_root: Path) -> tuple[list[Path], list[str]]:
    """Parse shell command (supporting || / && / ;) and resolve script references."""
    scripts: list[Path] = []
    issues: list[str] = []

    segments = re.split(r"\|\||&&|;", command)
    for seg in segments:
        seg = seg.strip()
        if not seg:
            continue
        try:
            tokens = shlex.split(seg, posix=True)
        except ValueError:
            tokens = seg.split()

        for tok in tokens:
            cleaned = tok.strip("\"'")
            if not cleaned or cleaned.startswith("-"):
                continue

            lower = cleaned.lower()
            has_script_ext = any(lower.endswith(ext) for ext in SCRIPT_EXTS)
            if not has_script_ext:
                continue

            if "${PLUGIN_ROOT}" in cleaned:
                rel = cleaned.replace("${PLUGIN_ROOT}", "").lstrip("/\\")
                candidate = (plugin_root / rel).resolve()
                scripts.append(candidate)
            elif "%PLUGIN_ROOT%" in cleaned:
                rel = cleaned.replace("%PLUGIN_ROOT%", "").lstrip("/\\")
                candidate = (plugin_root / rel).resolve()
                scripts.append(candidate)
            elif "$PLUGIN_ROOT" in cleaned:
                rel = cleaned.replace("$PLUGIN_ROOT", "").lstrip("/\\")
                candidate = (plugin_root / rel).resolve()
                scripts.append(candidate)
            else:
                p = Path(cleaned)
                candidate = p if p.is_absolute() else (plugin_root / p).resolve()
                scripts.append(candidate)

    unique_scripts: list[Path] = []
    seen: set[str] = set()
    for sp in scripts:
        key = str(sp).lower()
        if key not in seen:
            seen.add(key)
            unique_scripts.append(sp)

    if not unique_scripts:
        issues.append(f"No script file reference found in command: {command!r}")

    return unique_scripts, issues


def check_hooks_config(plugin_root: Path) -> dict[str, Any]:
    hooks_path = plugin_root / "hooks.json"
    if not hooks_path.is_file():
        return _make_result(
            "hooks_config",
            False,
            "hooks.json is missing",
            {"path": "hooks.json"},
        )

    errors: list[str] = []
    try:
        raw = hooks_path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except Exception as exc:
        return _make_result(
            "hooks_config",
            False,
            f"hooks.json is not valid JSON: {exc}",
            {"path": "hooks.json"},
        )

    if not isinstance(data, dict) or not data:
        return _make_result(
            "hooks_config",
            False,
            "hooks.json must be a non-empty JSON object mapping hook names to specs",
        )

    events_found: set[str] = set()
    handler_count = 0
    referenced_scripts: list[str] = []

    def _validate_handler(handler: Any, ctx: str) -> None:
        nonlocal handler_count
        if not isinstance(handler, dict):
            errors.append(f"{ctx}: handler must be an object")
            return
        htype = handler.get("type", "command")
        if htype != "command":
            errors.append(f"{ctx}: unsupported handler type {htype!r} (only 'command' supported)")
        cmd = handler.get("command")
        if not isinstance(cmd, str) or not cmd.strip():
            errors.append(f"{ctx}: handler missing non-empty 'command'")
            return
        if "timeout" in handler and (
            not isinstance(handler["timeout"], (int, float)) or handler["timeout"] <= 0
        ):
            errors.append(f"{ctx}: 'timeout' must be a positive number")
        if "${PLUGIN_ROOT}" in cmd or "${PLUGIN_DATA}" in cmd:
            errors.append(
                f"{ctx}: hooks.json command must use relative paths (Antigravity does not substitute ${{PLUGIN_ROOT}} in hooks command): {cmd!r}"
            )
        handler_count += 1
        scripts, cmd_issues = _extract_command_scripts(cmd, plugin_root)
        errors.extend(f"{ctx}: {msg}" for msg in cmd_issues)
        for sp in scripts:
            rel_str = str(sp)
            try:
                rel_str = sp.relative_to(plugin_root.resolve()).as_posix()
            except ValueError:
                errors.append(f"{ctx}: script escapes plugin root: {sp}")
            referenced_scripts.append(rel_str)
            if not sp.is_file():
                errors.append(f"{ctx}: referenced hook script does not exist: {rel_str}")

    for hook_name, spec in data.items():
        if not isinstance(spec, dict):
            errors.append(f"Hook {hook_name!r} spec must be a JSON object")
            continue
        unknown = sorted(set(spec.keys()) - ALLOWED_HOOK_SPEC_KEYS)
        if unknown:
            errors.append(f"Hook {hook_name!r} has unknown keys: {unknown}")
        if "enabled" in spec and not isinstance(spec["enabled"], bool):
            errors.append(f"Hook {hook_name!r} 'enabled' must be boolean")

        for ev in FLAT_HOOK_EVENTS:
            if ev not in spec:
                continue
            events_found.add(ev)
            entries = spec[ev]
            if not isinstance(entries, list) or not entries:
                errors.append(f"{hook_name}.{ev}: must be a non-empty list of handlers")
                continue
            for idx, h in enumerate(entries):
                _validate_handler(h, f"{hook_name}.{ev}[{idx}]")

        for ev in GROUPED_HOOK_EVENTS:
            if ev not in spec:
                continue
            events_found.add(ev)
            groups = spec[ev]
            if not isinstance(groups, list) or not groups:
                errors.append(f"{hook_name}.{ev}: must be a non-empty list of matcher groups")
                continue
            for g_idx, grp in enumerate(groups):
                if not isinstance(grp, dict):
                    errors.append(f"{hook_name}.{ev}[{g_idx}]: group must be an object")
                    continue
                if "matcher" in grp and not isinstance(grp["matcher"], str):
                    errors.append(f"{hook_name}.{ev}[{g_idx}]: 'matcher' must be a string")
                nested = grp.get("hooks")
                if not isinstance(nested, list) or not nested:
                    errors.append(f"{hook_name}.{ev}[{g_idx}]: 'hooks' must be a non-empty list")
                    continue
                for h_idx, h in enumerate(nested):
                    _validate_handler(h, f"{hook_name}.{ev}[{g_idx}].hooks[{h_idx}]")

    if handler_count == 0:
        errors.append("hooks.json defines zero hook handlers")

    passed = len(errors) == 0
    unique_refs = sorted(set(referenced_scripts))
    summary = (
        f"Valid hooks.json ({len(events_found)} events, {handler_count} handlers, scripts={unique_refs})"
        if passed
        else "; ".join(errors[:4]) + (f" (+{len(errors) - 4} more)" if len(errors) > 4 else "")
    )
    return _make_result(
        "hooks_config",
        passed,
        summary,
        {
            "events": sorted(events_found),
            "handler_count": handler_count,
            "scripts": unique_refs,
            "errors": errors,
        },
    )


def check_mcp_config(
    plugin_root: Path, home_variants: list[str], usernames: list[str]
) -> dict[str, Any]:
    mcp_path = plugin_root / "mcp_config.json"
    if not mcp_path.is_file():
        return _make_result(
            "mcp_config",
            False,
            "mcp_config.json is missing",
            {"path": "mcp_config.json"},
        )

    errors: list[str] = []
    try:
        raw = mcp_path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except Exception as exc:
        return _make_result(
            "mcp_config",
            False,
            f"mcp_config.json is not valid JSON: {exc}",
            {"path": "mcp_config.json"},
        )

    if not isinstance(data, dict):
        return _make_result("mcp_config", False, "mcp_config.json root must be a JSON object")

    servers = data.get("mcpServers")
    if not isinstance(servers, dict) or not servers:
        errors.append("mcp_config.json must define a non-empty 'mcpServers' object")
    else:
        if "harness" not in servers:
            errors.append("mcpServers missing required 'harness' server key (per contract Section 3)")
        for srv_name, srv in servers.items():
            if not isinstance(srv, dict):
                errors.append(f"mcpServers.{srv_name} must be an object")
                continue
            has_stdio = isinstance(srv.get("command"), str) and bool(srv["command"].strip())
            has_http = isinstance(srv.get("url") or srv.get("serverUrl"), str)
            if not has_stdio and not has_http:
                errors.append(f"mcpServers.{srv_name} must define 'command' (stdio) or 'url' (HTTP)")
            args = srv.get("args", [])
            if args is not None and not isinstance(args, list):
                errors.append(f"mcpServers.{srv_name}.args must be a list")
            elif isinstance(args, list):
                for arg in args:
                    if isinstance(arg, str) and "${PLUGIN_ROOT}" in arg:
                        rhs = arg.split("=", 1)[1] if arg.startswith("-") and "=" in arg else arg
                        rel = rhs.replace("${PLUGIN_ROOT}", "").lstrip("/\\")
                        target = (plugin_root / rel).resolve() if rel else plugin_root.resolve()
                        if target.suffix.lower() in SCRIPT_EXTS:
                            if not target.is_file():
                                errors.append(
                                    f"mcpServers.{srv_name} arg script does not exist: {arg}"
                                )
                        elif not target.exists():
                            errors.append(
                                f"mcpServers.{srv_name} arg path does not exist: {arg}"
                            )

    if "${PLUGIN_ROOT}" not in raw:
        errors.append("mcp_config.json must use ${PLUGIN_ROOT} for portable server path")
    if "${PLUGIN_DATA}" not in raw:
        errors.append("mcp_config.json must reference ${PLUGIN_DATA} for portable state dir")

    raw_lower = raw.lower()
    for hv in home_variants:
        if hv.lower() in raw_lower:
            errors.append("mcp_config.json contains hardcoded user home directory path")
            break
    for uname in usernames:
        if re.search(rf"(?i)(?:^|[^a-z0-9]){re.escape(uname)}(?:$|[^a-z0-9])", raw):
            errors.append("mcp_config.json contains hardcoded OS username")
            break
    if re.search(r"(?i)(?:[a-z]:(?:\\{1,2}|/)|/users/|/home/)", raw):
        errors.append("mcp_config.json contains hardcoded absolute filesystem path")

    passed = len(errors) == 0
    summary = (
        f"Valid mcp_config.json (servers={sorted(servers.keys()) if isinstance(servers, dict) else []}, uses ${{PLUGIN_ROOT}} & ${{PLUGIN_DATA}})"
        if passed
        else "; ".join(errors)
    )
    return _make_result(
        "mcp_config",
        passed,
        summary,
        {
            "servers": sorted(servers.keys()) if isinstance(servers, dict) else [],
            "has_plugin_root": "${PLUGIN_ROOT}" in raw,
            "has_plugin_data": "${PLUGIN_DATA}" in raw,
            "errors": errors,
        },
    )


def check_ui_bundle(plugin_root: Path) -> dict[str, Any]:
    bundle_specs = (
        ("harness_app.html", "ui/dist/harness_app.html", HTML_MAX_BYTES, "10 MiB"),
        ("harness_card.html", "ui/dist/harness_card.html", CARD_HTML_MAX_BYTES, "60 KiB"),
    )

    ext_script_re = re.compile(
        r"""<script\b[^>]*\bsrc\s*=\s*["']\s*(?:https?:)?//[^"']+["']""",
        flags=re.IGNORECASE,
    )
    ext_link_re = re.compile(
        r"""<link\b[^>]*\bhref\s*=\s*["']\s*(?:https?:)?//[^"']+["']""",
        flags=re.IGNORECASE,
    )
    ext_import_re = re.compile(
        r"""@import\s+(?:url\(\s*)?["']?\s*(?:https?:)?//[^"'\s)]+""",
        flags=re.IGNORECASE,
    )

    errors: list[str] = []
    bundles_info: dict[str, dict[str, Any]] = {}
    total_ext_scripts = 0
    total_ext_links = 0
    total_ext_imports = 0
    scanned_external_files: set[str] = set()

    for key, rel_path, limit_bytes, limit_label in bundle_specs:
        html_path = plugin_root / rel_path
        if not html_path.is_file():
            errors.append(f"{rel_path} is missing")
            bundles_info[key] = {
                "path": rel_path,
                "exists": False,
                "bytes": 0,
                "kib": 0.0,
                "limit_bytes": limit_bytes,
            }
            continue

        raw_bytes = html_path.read_bytes()
        size_bytes = len(raw_bytes)
        kib = size_bytes / 1024
        bundles_info[key] = {
            "path": rel_path,
            "exists": True,
            "bytes": size_bytes,
            "kib": round(kib, 2),
            "limit_bytes": limit_bytes,
        }

        if size_bytes == 0:
            errors.append(f"{rel_path} is empty")
        if size_bytes >= limit_bytes:
            errors.append(
                f"{rel_path} is {size_bytes} bytes ({kib:.1f} KiB; must be < {limit_bytes} bytes / {limit_label})"
            )

        try:
            html = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            errors.append(f"{rel_path} is not valid UTF-8: {exc}")
            continue

        scanned_external_files.add(rel_path)
        ext_scripts = ext_script_re.findall(html)
        ext_links = ext_link_re.findall(html)
        ext_imports = ext_import_re.findall(html)
        total_ext_scripts += len(ext_scripts)
        total_ext_links += len(ext_links)
        total_ext_imports += len(ext_imports)

        if ext_scripts:
            errors.append(
                f"{rel_path}: found {len(ext_scripts)} external <script src=http...> tag(s)"
            )
        if ext_links:
            errors.append(
                f"{rel_path}: found {len(ext_links)} external <link href=http...> tag(s)"
            )
        if ext_imports:
            errors.append(
                f"{rel_path}: found {len(ext_imports)} external CSS @import http... rule(s)"
            )

        if not re.search(r"<script\b", html, flags=re.IGNORECASE):
            errors.append(f"{rel_path} has no inline <script> tag")
        if not re.search(r"<svg\b", html, flags=re.IGNORECASE):
            errors.append(
                f"{rel_path} has no inline <svg> icons (inline SVG sprite required)"
            )

    # Zero-Emoji Production UI Law & zero external URLs across dist + source UI files
    emoji_hits: list[str] = []
    for rel_ui in UI_SCAN_FILES:
        fp = plugin_root / rel_ui
        if not fp.is_file():
            continue
        try:
            content = fp.read_text(encoding="utf-8")
        except OSError:
            continue

        if rel_ui not in scanned_external_files:
            src_scripts = ext_script_re.findall(content)
            src_links = ext_link_re.findall(content)
            src_imports = ext_import_re.findall(content)
            total_ext_scripts += len(src_scripts)
            total_ext_links += len(src_links)
            total_ext_imports += len(src_imports)
            if src_scripts:
                errors.append(
                    f"{rel_ui}: found {len(src_scripts)} external <script src=http...> tag(s)"
                )
            if src_links:
                errors.append(
                    f"{rel_ui}: found {len(src_links)} external <link href=http...> tag(s)"
                )
            if src_imports:
                errors.append(
                    f"{rel_ui}: found {len(src_imports)} external CSS @import http... rule(s)"
                )

        found_chars = sorted({f"U+{ord(c):04X}" for c in UI_EMOJI_RE.findall(content)})
        if found_chars:
            emoji_hits.append(f"{rel_ui}: {found_chars[:8]}")
    if emoji_hits:
        errors.append(
            f"Zero-Emoji UI violation (use inline SVG icons): {'; '.join(emoji_hits)}"
        )

    app_info = bundles_info["harness_app.html"]
    card_info = bundles_info["harness_card.html"]
    passed = len(errors) == 0
    summary = (
        f"Valid standalone HTML bundles "
        f"(app={app_info['kib']:.1f} KiB < 10 MiB, card={card_info['kib']:.1f} KiB < 60 KiB, "
        f"0 external URLs, 0 UI emojis, inline SVG present)"
        if passed
        else "; ".join(errors)
    )
    return _make_result(
        "ui_bundle",
        passed,
        summary,
        {
            "bytes": app_info["bytes"],
            "kib": app_info["kib"],
            "limit_bytes": HTML_MAX_BYTES,
            "app_bytes": app_info["bytes"],
            "app_kib": app_info["kib"],
            "app_limit_bytes": HTML_MAX_BYTES,
            "card_bytes": card_info["bytes"],
            "card_kib": card_info["kib"],
            "card_limit_bytes": CARD_HTML_MAX_BYTES,
            "bundles": bundles_info,
            "external_scripts": total_ext_scripts,
            "external_links": total_ext_links,
            "external_imports": total_ext_imports,
            "emoji_violations": emoji_hits,
            "errors": errors,
        },
    )


def check_portability_scan(
    plugin_root: Path, home_variants: list[str], usernames: list[str]
) -> dict[str, Any]:
    violations: list[dict[str, Any]] = []
    files_scanned = 0
    aux_release_files: list[str] = []

    user_regexes: list[tuple[str, re.Pattern[str]]] = []
    for uname in usernames:
        if len(uname) >= 4:
            user_regexes.append(
                (
                    "os_username",
                    re.compile(
                        rf"(?i)(?:^|[^a-z0-9]){re.escape(uname)}(?:$|[^a-z0-9])"
                    ),
                )
            )
        else:
            user_regexes.append(
                (
                    "os_username_path",
                    re.compile(
                        rf"(?i)(?:users|home)(?:\\{{1,2}}|/){re.escape(uname)}(?:\\{{1,2}}|/|$|[\"' \t])"
                    ),
                )
            )

    generic_win_profile_re = re.compile(
        r"(?i)[a-z]:(?:\\{1,2}|/)users(?:\\{1,2}|/)([a-z0-9._-]+)"
    )

    for root, dirs, files in os.walk(plugin_root):
        for d in list(dirs):
            if d in FORBIDDEN_LEAKED_DIRS:
                rel_d = (Path(root) / d).relative_to(plugin_root).as_posix()
                violations.append(
                    {
                        "file": rel_d,
                        "line": 0,
                        "kind": "personal_runtime_dir",
                        "detail": f"Personal runtime directory leaked into plugin bundle: {d}",
                    }
                )
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]

        for fname in sorted(files):
            fpath = Path(root) / fname
            rel = fpath.relative_to(plugin_root).as_posix()

            if fname.lower() in FORBIDDEN_LEAKED_FILENAMES:
                violations.append(
                    {
                        "file": rel,
                        "line": 0,
                        "kind": "personal_runtime_file",
                        "detail": f"Forbidden runtime/secret file inside plugin bundle: {fname}",
                    }
                )

            try:
                raw = fpath.read_bytes()
            except OSError as exc:
                violations.append(
                    {"file": rel, "line": 0, "kind": "read_error", "detail": str(exc)}
                )
                continue

            if b"\x00" in raw[:8192]:
                continue
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                continue

            files_scanned += 1
            if rel in ALLOWED_RELEASE_AUX_FILES:
                aux_release_files.append(rel)
            is_test_or_doc = (
                fname.startswith("test_")
                or fpath.suffix.lower() in {".md", ".txt"}
                or rel in {"ui/dist/harness_app.html", "ui/dist/harness_card.html"}
            )

            for lineno, line in enumerate(text.splitlines(), start=1):
                line_lower = line.lower()

                matched_home = False
                for hv in home_variants:
                    if hv.lower() in line_lower:
                        violations.append(
                            {
                                "file": rel,
                                "line": lineno,
                                "kind": "hardcoded_home_path",
                                "detail": "Matched current user home directory path",
                            }
                        )
                        matched_home = True
                        break
                if matched_home:
                    continue

                matched_user = False
                for kind, pat in user_regexes:
                    if pat.search(line):
                        violations.append(
                            {
                                "file": rel,
                                "line": lineno,
                                "kind": kind,
                                "detail": "Matched current OS username",
                            }
                        )
                        matched_user = True
                        break
                if matched_user:
                    continue

                if not is_test_or_doc:
                    for m in generic_win_profile_re.finditer(line):
                        seg = m.group(1).lower()
                        if seg not in PLACEHOLDER_SEGMENTS:
                            violations.append(
                                {
                                    "file": rel,
                                    "line": lineno,
                                    "kind": "hardcoded_win_user_profile",
                                    "detail": f"Suspicious Windows user profile segment in runtime file: {m.group(0)}",
                                }
                            )

    passed = len(violations) == 0
    summary = (
        f"Scanned {files_scanned} files (excluding node_modules): 0 hardcoded user paths/usernames & 0 personal leaks"
        if passed
        else f"Found {len(violations)} portability/privacy violation(s) across {files_scanned} files"
    )
    return _make_result(
        "portability_scan",
        passed,
        summary,
        {
            "files_scanned": files_scanned,
            "aux_release_files": sorted(aux_release_files),
            "violations": violations[:25],
        },
    )


def check_core_and_skill_structure(plugin_root: Path) -> dict[str, Any]:
    errors: list[str] = []

    required_files = [
        "defaults/settings.preset.json",
        "defaults/update_channel.json",
        "scripts/harness_core.py",
        "scripts/hook_runner.py",
        "scripts/updater.py",
        "scripts/package_release.py",
        "server/mcp_server.py",
        "server/windows_actions.py",
        "skills/harness-control/SKILL.md",
    ]
    for rel in required_files:
        if not (plugin_root / rel).is_file():
            errors.append(f"Missing required plugin file: {rel}")

    skill_path = plugin_root / "skills" / "harness-control" / "SKILL.md"
    if skill_path.is_file():
        skill_text = skill_path.read_text(encoding="utf-8", errors="replace").lstrip("\ufeff")
        if not skill_text.startswith("---"):
            errors.append("skills/harness-control/SKILL.md missing YAML frontmatter")
        else:
            fm_end = skill_text.find("\n---", 3)
            fm = skill_text[3:fm_end] if fm_end != -1 else ""
            if "name:" not in fm or "description:" not in fm:
                errors.append(
                    "skills/harness-control/SKILL.md frontmatter must contain 'name:' and 'description:'"
                )

    core_path = plugin_root / "scripts" / "harness_core.py"
    missing_exports: list[str] = []
    if core_path.is_file():
        probe_code = (
            "import json, sys; "
            f"sys.path.insert(0, {str(core_path.parent)!r}); "
            "import harness_core as hc; "
            f"req = {list(REQUIRED_CORE_EXPORTS)!r}; "
            "missing = [k for k in req if not hasattr(hc, k)]; "
            "print(json.dumps(missing))"
        )
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        proc = subprocess.run(
            [sys.executable, "-S", "-c", probe_code],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=15,
        )
        if proc.returncode != 0:
            errors.append(
                f"scripts/harness_core.py failed `python -S` stdlib-only import: {(proc.stderr or proc.stdout).strip()[:300]}"
            )
        else:
            try:
                missing_exports = json.loads(proc.stdout.strip())
                if missing_exports:
                    errors.append(
                        f"scripts/harness_core.py missing v2.1 Contract Section 2 exports: {missing_exports}"
                    )
            except Exception as exc:
                errors.append(f"Could not parse harness_core export check output: {exc}")

    passed = len(errors) == 0
    summary = (
        f"All core files present; harness_core exports {len(REQUIRED_CORE_EXPORTS)}/{len(REQUIRED_CORE_EXPORTS)} v2.1 symbols under `python -S`"
        if passed
        else "; ".join(errors)
    )
    return _make_result(
        "structure_and_core_api",
        passed,
        summary,
        {"missing_exports": missing_exports, "errors": errors},
    )


def run_test_suite(plugin_root: Path, rel_dir: str, filename: str) -> dict[str, Any]:
    test_dir = plugin_root / rel_dir
    test_file = test_dir / filename
    check_name = f"tests_{Path(filename).stem}"

    if not test_file.is_file():
        return _make_result(
            check_name,
            False,
            f"Test file is missing: {rel_dir}/{filename}",
            {"path": f"{rel_dir}/{filename}"},
        )

    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"

    started = time.perf_counter()
    try:
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "unittest",
                "discover",
                "-s",
                str(test_dir),
                "-p",
                filename,
                "-v",
            ],
            cwd=str(plugin_root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        return _make_result(
            check_name,
            False,
            f"{rel_dir}/{filename} timed out after 120s",
            {"path": f"{rel_dir}/{filename}"},
        )

    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
    combined = (proc.stderr or "") + "\n" + (proc.stdout or "")
    ran_match = re.search(r"Ran\s+(\d+)\s+tests?\s+in\s+([\d.]+)s", combined)
    tests_run = int(ran_match.group(1)) if ran_match else 0

    passed = proc.returncode == 0 and tests_run > 0
    if proc.returncode == 0 and tests_run == 0:
        summary = f"{rel_dir}/{filename} ran 0 tests (unittest discovered none)"
    elif passed:
        summary = f"{rel_dir}/{filename}: {tests_run} test(s) PASSED in {elapsed_ms} ms"
    else:
        summary = f"{rel_dir}/{filename}: FAILED (exit={proc.returncode}, tests_run={tests_run})"

    tail_lines = [ln for ln in combined.strip().splitlines() if ln.strip()][-15:]
    details: dict[str, Any] = {
        "path": f"{rel_dir}/{filename}",
        "returncode": proc.returncode,
        "tests_run": tests_run,
        "duration_ms": elapsed_ms,
    }
    if not passed:
        details["output_tail"] = tail_lines

    return _make_result(check_name, passed, summary, details)


def run_all_checks(plugin_root: Path, *, skip_tests: bool = False) -> dict[str, Any]:
    home_variants, usernames = _runtime_user_patterns()

    checks: list[dict[str, Any]] = [
        check_plugin_manifest(plugin_root),
        check_preset_defaults(plugin_root),
        check_updater_channel(plugin_root, home_variants, usernames),
        check_rules_agents_md(plugin_root),
        check_hooks_config(plugin_root),
        check_mcp_config(plugin_root, home_variants, usernames),
        check_ui_bundle(plugin_root),
        check_portability_scan(plugin_root, home_variants, usernames),
        check_core_and_skill_structure(plugin_root),
    ]

    if not skip_tests:
        checks.extend(
            [
                run_test_suite(plugin_root, "scripts", "test_harness_core.py"),
                run_test_suite(plugin_root, "scripts", "test_hook_runner.py"),
                run_test_suite(plugin_root, "scripts", "test_updater.py"),
                run_test_suite(plugin_root, "server", "test_mcp_server.py"),
            ]
        )

    passed_count = sum(1 for c in checks if c["passed"])
    failed_count = len(checks) - passed_count
    overall_passed = failed_count == 0

    return {
        "plugin": plugin_root.name,
        "overall": "PASS" if overall_passed else "FAIL",
        "passed": overall_passed,
        "passed_count": passed_count,
        "failed_count": failed_count,
        "total_checks": len(checks),
        "checks": checks,
    }


def print_text_report(report: dict[str, Any]) -> None:
    print(f"=== Antigravity Plugin Verification (v2.1): {report['plugin']} ===")
    for item in report["checks"]:
        badge = "PASS" if item["passed"] else "FAIL"
        print(f"  [{badge}] {item['name']}: {item['summary']}")
        if not item["passed"]:
            details = item.get("details", {})
            if "output_tail" in details:
                for line in details["output_tail"][-8:]:
                    print(f"         | {line}")
            elif "violations" in details:
                for v in details["violations"][:10]:
                    print(
                        f"         | {v['file']}:{v['line']} [{v['kind']}] {v['detail']}"
                    )
    print(
        f"=== OVERALL: {report['overall']} "
        f"({report['passed_count']}/{report['total_checks']} passed, {report['failed_count']} failed) ==="
    )


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = argparse.ArgumentParser(
        description="Validate agy-harness-kit v2.1 plugin structure, preset, updater channel, CSP, zero-emoji UI, portability, and test suites."
    )
    parser.add_argument(
        "--plugin-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Path to agy-harness-kit directory (default: parent of scripts/).",
    )
    parser.add_argument(
        "--skip-tests",
        action="store_true",
        help="Skip unittest execution and run static checks only.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit pure JSON summary only (no text header).",
    )
    args = parser.parse_args(argv)

    plugin_root = args.plugin_root.resolve()
    report = run_all_checks(plugin_root, skip_tests=args.skip_tests)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print_text_report(report)
        print("\n--- JSON SUMMARY ---")
        print(json.dumps(report, ensure_ascii=False, indent=2))

    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
