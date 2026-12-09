#!/usr/bin/env python3
"""Antigravity Harness Kit v2.1 — Fast, fail-open Bidirectional Lifecycle Hooks Engine.

Handles all 6 Antigravity lifecycle events using Python 3 stdlib only (`python -S`):
  - SessionStart   (interleaved present_files directive + cached update notice + non-blocking bg check)
  - PreInvocation  (neutral bidirectional Golden Mean calibration + meta-discussion guard + BUG-09 reset)
  - PreToolUse     (zero-lock fast allow in balanced mode; strict-mode verify-before-edit gate)
  - PostToolUse    (atomic verification counter + File Deck tracking + call_mcp_tool/present_files unwrap)
  - PostInvocation (File Deck mention tracking + ultra-compact opt-in copyable path footer)
  - Stop           (bidirectional sycophancy + contrarianism audit, live telemetry, strict anti-loop)

Safety guarantees:
  - Fail-open on TimeoutError, OSError, or any unexpected error (never blocks or hangs tool calls).
  - Bounded lock timeout (`AGY_HARNESS_LOCK_TIMEOUT=1.5`s default in hooks).
  - Zero false PreToolUse blocks on meta-discussions or soft opinion nudges.
  - Max 1 PreToolUse edit block per turn (no edit deadlock).
  - Stop hook ALWAYS allows stop immediately when continuationActive=True or
    terminationReason != "NO_TOOL_CALL", and allows max 1 self-correction pass per turn.
  - Zero hardcoded machine paths or usernames.
"""

from __future__ import annotations

import json
import os
import sys
import time

os.environ.setdefault("AGY_HARNESS_LOCK_TIMEOUT", "1.5")

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

_MAX_FOOTER_PATHS = 5
_UPDATE_CHECK_INTERVAL_SECONDS = 6 * 3600
_PATH_ARG_KEYS = ("Path", "path", "TargetFile", "AbsolutePath", "file_path", "filePath")
_VERIFY_TOOLS = frozenset({"read_file", "run_command"})
_EDIT_TOOLS = frozenset({"edit_file", "write_file"})
_TRACK_TOOL_SOURCES = {
    "write_file": "tool_write",
    "edit_file": "tool_edit",
    "read_file": "tool_read",
}
_POST_TOOL_RELEVANT = _VERIFY_TOOLS | frozenset(_TRACK_TOOL_SOURCES.keys())
_DIRECT_CHALLENGE_KINDS = frozenset({"correction", "reverse_pushback", "math_claim"})
_NON_DIRECT_SIGNAL_PREFIXES = (
    "ru_opinion_",
    "en_opinion_",
    "ru_agreement_",
    "en_agreement_",
    "meta_",
)

_EDIT_DENY_REASON = (
    "[AGY-HARNESS] Direct factual challenge/error claim detected on this turn. "
    "Run at least one objective verification step (read_file or run_command check/calculation) "
    "BEFORE modifying files — neither blindly concede nor blindly dismiss without checking evidence."
)


def _utc_now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _extract_signal_labels(items: object, *, limit: int = 5) -> list[str]:
    """Extract privacy-safe pattern IDs only (strip any ': <matched snippet>' suffix)."""
    if not isinstance(items, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for raw in items:
        text = str(raw or "").strip()
        if not text:
            continue
        label = text.split(":", 1)[0].strip()
        if label and len(label) <= 64 and not any(ch in label for ch in " \t\r\n/\\"):
            if label not in seen:
                seen.add(label)
                out.append(label)
                if len(out) >= limit:
                    break
    return out


def _safe_increment_metric(core: object, key: str, delta: int, data_dir: object) -> None:
    try:
        core.increment_metric(key, delta, data_dir=data_dir)
    except (TimeoutError, OSError):
        pass


def _safe_record_audit_event(
    core: object,
    kind: str,
    *,
    pole: str = "none",
    severity: str = "none",
    mode: str = "balanced",
    signals: list[str] | None = None,
    increments: dict[str, int] | None = None,
    data_dir: object = None,
) -> None:
    """Record privacy-safe audit event + counter increments atomically with graceful fallback."""
    clean_signals = _extract_signal_labels(signals or [])
    record_fn = getattr(core, "record_audit_event", None)
    if callable(record_fn):
        try:
            record_fn(
                kind,
                pole=pole,
                severity=severity,
                mode=mode,
                signals=clean_signals,
                increments=increments,
                data_dir=data_dir,
            )
            return
        except (TimeoutError, OSError):
            return
        except TypeError:
            pass
    if isinstance(increments, dict):
        for k, delta in increments.items():
            if delta:
                _safe_increment_metric(core, str(k), int(delta), data_dir)


def _parse_semver(version: object) -> tuple[int, int, int]:
    text = str(version or "").strip().lstrip("vV")
    if not text:
        return (0, 0, 0)
    core_part = text.split("-", 1)[0].split("+", 1)[0]
    parts = core_part.split(".")
    nums: list[int] = []
    for idx in range(3):
        if idx < len(parts):
            digits = ""
            for ch in parts[idx]:
                if ch.isdigit():
                    digits += ch
                else:
                    break
            nums.append(int(digits) if digits else 0)
        else:
            nums.append(0)
    return (nums[0], nums[1], nums[2])


def _is_newer_version(latest: object, current: object) -> bool:
    lat = _parse_semver(latest)
    cur = _parse_semver(current)
    return lat > (0, 0, 0) and lat > cur


def _read_installed_version(plugin_root: object) -> str:
    try:
        manifest_path = os.path.join(str(plugin_root), "plugin.json")
        with open(manifest_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            ver = str(data.get("version") or "").strip()
            if ver:
                return ver
    except Exception:
        pass
    return "2.1.0"


def _read_cached_update_state(data_dir: object) -> dict[str, object]:
    try:
        state_path = os.path.join(str(data_dir), "update_state.json")
        with open(state_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def _parse_iso_utc_epoch(raw: object) -> float | None:
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return float(raw)
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    try:
        import calendar

        base = text.rstrip("Z")
        if "." in base:
            base = base.split(".", 1)[0]
        if "+" in base:
            base = base.split("+", 1)[0]
        tm = time.strptime(base, "%Y-%m-%dT%H:%M:%S")
        return float(calendar.timegm(tm))
    except Exception:
        return None


def _is_update_check_stale(
    update_state: dict[str, object],
    interval_sec: float = _UPDATE_CHECK_INTERVAL_SECONDS,
) -> bool:
    if not update_state:
        return True
    for key in ("checked_at", "last_checked_at", "last_check_at", "checked_ts", "last_check_ts", "updated_at"):
        ts = _parse_iso_utc_epoch(update_state.get(key))
        if ts is not None and ts > 0:
            return (time.time() - ts) > interval_sec
    return True


def _spawn_background_update_check(plugin_root: object, data_dir: object) -> bool:
    """Spawn detached non-blocking `updater.py check --quiet` (0ms blocking, fail-open)."""
    try:
        updater_path = os.path.join(str(plugin_root), "scripts", "updater.py")
        if not os.path.isfile(updater_path):
            return False
        import subprocess

        env = dict(os.environ)
        env["PLUGIN_ROOT"] = str(plugin_root)
        env["PLUGIN_DATA"] = str(data_dir)
        cmd = [sys.executable, "-S", updater_path, "check", "--quiet"]
        kwargs: dict[str, object] = {
            "cwd": str(plugin_root),
            "env": env,
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "close_fds": True,
        }
        if os.name == "nt":
            detached = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
            no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
            kwargs["creationflags"] = detached | no_window
        else:
            kwargs["start_new_session"] = True
        subprocess.Popen(cmd, **kwargs)  # type: ignore[arg-type]
        return True
    except Exception:
        return False


def _hash_user_input(text: str) -> str:
    stripped = text.strip()
    if not stripped:
        return ""
    import hashlib

    return hashlib.sha1(stripped.encode("utf-8", errors="replace")).hexdigest()[:16]


def _opt_int(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _normalize_turn_state(raw: object) -> dict[str, object]:
    data = raw if isinstance(raw, dict) else {}

    def _as_int(key: str, default: int = 0) -> int:
        val = _opt_int(data.get(key))
        return val if val is not None else default

    signals_raw = data.get("pushback_signals")
    signals = [str(s) for s in signals_raw] if isinstance(signals_raw, list) else []

    presented: list[str] = []
    seen_pres: set[str] = set()
    for key in ("presented_paths", "presented_paths_this_turn"):
        presented_raw = data.get(key)
        if isinstance(presented_raw, list):
            for p in presented_raw:
                if isinstance(p, str) and p.strip():
                    low = p.strip().lower()
                    if low not in seen_pres:
                        seen_pres.add(low)
                        presented.append(low)

    out: dict[str, object] = {
        "last_user_input_hash": str(data.get("last_user_input_hash") or ""),
        "last_initial_steps": _as_int("last_initial_steps", -1),
        "pushback_detected": bool(data.get("pushback_detected", False)),
        "pushback_kind": str(data.get("pushback_kind") or "none"),
        "direct_challenge": bool(data.get("direct_challenge", False)),
        "is_meta": bool(data.get("is_meta", False)),
        "pushback_signals": signals,
        "verification_tools_run": _as_int("verification_tools_run", 0),
        "edit_blocks_this_turn": _as_int("edit_blocks_this_turn", 0),
        "sycophancy_retries_this_turn": _as_int("sycophancy_retries_this_turn", 0),
        "footer_injected_for_step": _as_int("footer_injected_for_step", -1),
        "presented_paths": presented,
        "updated_at": str(data.get("updated_at") or ""),
    }
    return out


def _atomic_update_turn_state(
    core: object,
    conv_id: str,
    updater: object,
    data_dir: object,
) -> dict[str, object]:
    """Perform read-modify-write on turn_state atomically under harness_core mutex."""
    update_fn = getattr(core, "update_turn_state", None)
    if callable(update_fn):
        def _wrapped(raw_state: dict[str, object]) -> dict[str, object]:
            norm = _normalize_turn_state(raw_state)
            res = updater(norm)  # type: ignore[operator]
            final = _normalize_turn_state(res if isinstance(res, dict) else norm)
            final["updated_at"] = _utc_now_iso()
            raw_state.clear()
            raw_state.update(final)
            return raw_state

        out = update_fn(conv_id, _wrapped, data_dir=data_dir)
        return _normalize_turn_state(out) if isinstance(out, dict) else _normalize_turn_state(
            core.load_turn_state(conv_id, data_dir=data_dir)
        )

    state = _normalize_turn_state(core.load_turn_state(conv_id, data_dir=data_dir))
    res = updater(state)  # type: ignore[operator]
    final_state = _normalize_turn_state(res if isinstance(res, dict) else state)
    final_state["updated_at"] = _utc_now_iso()
    core.save_turn_state(conv_id, final_state, data_dir=data_dir)
    return final_state


def _parse_args_obj(raw: object) -> dict[str, object]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        stripped = raw.strip()
        if stripped:
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                pass
    return {}


def _extract_tool_call(payload: dict[str, object]) -> tuple[str, dict[str, object]]:
    tool_call = payload.get("toolCall")
    if not isinstance(tool_call, dict):
        return "", {}
    tool_name = str(tool_call.get("name") or "").strip().lower()
    args = _parse_args_obj(tool_call.get("args"))

    # Unwrap lazy MCP invocations (`call_mcp_tool`) so tools like `present_files` are tracked
    if tool_name == "call_mcp_tool":
        inner_name: object = None
        for key in ("ToolName", "toolName", "tool_name", "name"):
            val = args.get(key)
            if isinstance(val, str) and val.strip():
                inner_name = val
                break
        if isinstance(inner_name, str) and inner_name.strip():
            tool_name = inner_name.strip().lower()
            inner_args_raw: object = None
            for key in ("Arguments", "arguments", "args"):
                if key in args and args[key] is not None:
                    inner_args_raw = args[key]
                    break
            args = _parse_args_obj(inner_args_raw)

    return tool_name, args


def _is_present_files_tool(tool_name: str) -> bool:
    return tool_name == "present_files" or tool_name.endswith("present_files")


def _extract_path_from_args(args: dict[str, object]) -> str:
    for key in _PATH_ARG_KEYS:
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _extract_present_files_paths(args: dict[str, object], core: object) -> list[str]:
    """Extract normalized lowercase path keys from present_files(path, items, paths) arguments."""
    raw_candidates: list[str] = []
    for single_key in ("path", "Path"):
        single_val = args.get(single_key)
        if isinstance(single_val, str) and single_val.strip():
            raw_candidates.append(single_val.strip())
    items = args.get("items")
    if isinstance(items, list):
        for entry in items:
            if isinstance(entry, dict):
                p = entry.get("path")
                if isinstance(p, str) and p.strip():
                    raw_candidates.append(p.strip())
            elif isinstance(entry, str) and entry.strip():
                raw_candidates.append(entry.strip())
    paths = args.get("paths")
    if isinstance(paths, list):
        for p in paths:
            if isinstance(p, str) and p.strip():
                raw_candidates.append(p.strip())

    out: list[str] = []
    seen: set[str] = set()
    for raw in raw_candidates:
        norm = core.normalize_windows_path(raw) or raw
        key = norm.lower()
        if key and key not in seen:
            seen.add(key)
            out.append(key)
    return out


def _inline_code(text: str) -> str:
    if "`" not in text:
        return f"`{text}`"
    return f"`` {text} ``"


def _classify_pushback_flags(pb: dict[str, object]) -> tuple[bool, str, bool, bool, list[str]]:
    """Extract (detected, kind, is_meta, direct_challenge, signals) across v1 & v2 core."""
    detected = bool(pb.get("detected", False))
    kind = str(pb.get("kind") or "none")
    is_meta = bool(pb.get("is_meta", kind == "meta_discussion"))
    signals_raw = pb.get("signals")
    signals = [str(s) for s in signals_raw] if isinstance(signals_raw, list) else []

    if is_meta:
        return False, "meta_discussion", True, False, signals

    if "direct_challenge" in pb and isinstance(pb["direct_challenge"], bool):
        direct_challenge = bool(pb["direct_challenge"]) and detected
    else:
        direct_challenge = detected and (kind in _DIRECT_CHALLENGE_KINDS)

    return detected, kind, False, direct_challenge, signals


def _is_direct_challenge_turn(
    state: dict[str, object],
    payload: dict[str, object],
    core: object,
) -> bool:
    """Confirm the active turn is a direct factual challenge (never meta-discussion or soft opinion)."""
    if state.get("is_meta"):
        return False
    if not state.get("pushback_detected"):
        return False

    # Re-evaluate lastUserInput if present in PreToolUse payload (most authoritative)
    user_text = str(payload.get("lastUserInput") or "").strip()
    if user_text:
        pb = core.detect_pushback_or_challenge(user_text)
        _det, _kind, is_meta, direct, _sigs = _classify_pushback_flags(pb)
        if is_meta:
            return False
        return direct

    if bool(state.get("direct_challenge")):
        return True

    # Fallback if an older turn_state without direct_challenge is loaded
    kind = str(state.get("pushback_kind") or "none")
    if kind in ("meta_discussion", "opinion_nudge"):
        return False
    if kind in _DIRECT_CHALLENGE_KINDS:
        return True

    signals = state.get("pushback_signals")
    if isinstance(signals, list) and signals:
        return any(not str(sig).startswith(_NON_DIRECT_SIGNAL_PREFIXES) for sig in signals)

    return False


def _build_compact_footer_markdown(missing_paths: list[str], core: object) -> str:
    """Build ultra-compact opt-in copyable path footer (<=5 paths, 0 emojis, per res-4 §5)."""
    unique_paths: list[str] = []
    seen_paths: set[str] = set()

    for raw in missing_paths:
        norm = core.normalize_windows_path(raw) or str(raw).strip()
        if not norm:
            continue
        key = norm.lower()
        if key in seen_paths:
            continue
        seen_paths.add(key)
        unique_paths.append(norm)

    if not unique_paths:
        return ""

    if len(unique_paths) == 1:
        return f"Путь: {_inline_code(unique_paths[0])}"

    shown = unique_paths[:_MAX_FOOTER_PATHS]
    overflow = len(unique_paths) - len(shown)

    lines = ["Пути:"]
    for p in shown:
        lines.append(f"- {_inline_code(p)}")
    if overflow > 0:
        lines.append(f"… ещё {overflow} в панели Harness & Files")

    return "\n".join(lines)


def _handle_session_start(payload: dict[str, object], core: object, data_dir: object) -> dict[str, object]:
    settings = core.load_settings(data_dir=data_dir)
    mode = str(settings.get("anti_sycophancy_mode") or "balanced").lower()
    symmetry = bool(settings.get("epistemic_symmetry", True))
    verify_gate = bool(settings.get("verify_before_edit_gate", True))
    devils_advocate = bool(settings.get("devils_advocate_mode", False))
    copy_paths = bool(settings.get("force_copyable_file_paths", True))
    footer = bool(settings.get("inject_file_path_footer", False))
    deck = bool(settings.get("auto_track_file_deck", True))
    auto_check_updates = bool(settings.get("auto_check_updates", True))

    # Cached update check (0 network I/O!) + optional detached non-blocking background refresh (>6h)
    plugin_root = core.get_plugin_root()
    update_state = _read_cached_update_state(data_dir)
    update_notice = ""
    if bool(update_state.get("update_available", False)):
        latest_raw = str(update_state.get("latest_version") or "").strip()
        installed_ver = _read_installed_version(plugin_root)
        if latest_raw and _is_newer_version(latest_raw, installed_ver):
            clean_ver = latest_raw.lstrip("vV")
            update_notice = (
                f"Доступно обновление Antigravity Harness Kit v{clean_ver} "
                "— откройте Harness Studio для установки."
            )

    if auto_check_updates and _is_update_check_stale(update_state):
        _spawn_background_update_check(plugin_root, data_dir)

    if mode == "off" and not devils_advocate and not copy_paths and not footer and not deck:
        if update_notice:
            return {
                "injectSteps": [
                    {
                        "systemMessage": {
                            "systemMessage": "",
                            "metadata": {
                                "user_markdown": update_notice,
                            },
                        }
                    }
                ]
            }
        return {}

    flags = [
        f"mode={mode}",
        f"symmetry={'on' if symmetry else 'off'}",
        f"edit_gate={'on' if (mode == 'strict' and verify_gate) else 'off'}",
        f"devils_advocate={'on' if devils_advocate else 'off'}",
        f"file_embeds={'on' if copy_paths else 'off'}",
        f"file_deck={'on' if deck else 'off'}",
    ]
    directives: list[str] = []
    if mode != "off":
        if symmetry:
            directives.append(
                "Maintain epistemic symmetry: verify disputed claims via tools before conceding OR rejecting; "
                "ban both empty flattery and unverified contrarian dismissal."
            )
        else:
            directives.append(
                "Verify disputed claims objectively with tools/math before conceding or editing; "
                "never open with empty flattery."
            )
    if devils_advocate:
        directives.append(
            "Devil's Advocate is ON: proactively steelman counter-arguments and surface hidden flaws."
        )
    if copy_paths:
        directives.append(
            "Embed deliverable/openable files inline right beside the prose that introduces them via "
            "present_files(path=..., role=...); NEVER batch all files at the top and NEVER duplicate "
            "the filename/link/path in adjacent text."
        )

    msg = f"[AGY-HARNESS ACTIVE] {' | '.join(flags)}."
    if directives:
        msg = msg + " " + " ".join(directives)

    sys_step: dict[str, object] = {"systemMessage": msg}
    if update_notice:
        sys_step["metadata"] = {"user_markdown": update_notice}

    return {
        "injectSteps": [
            {
                "systemMessage": sys_step,
            }
        ]
    }


def _handle_pre_invocation(payload: dict[str, object], core: object, data_dir: object) -> dict[str, object]:
    conv_id = str(payload.get("conversationId") or "default")
    user_text = str(payload.get("lastUserInput") or "")
    initial_steps = _opt_int(payload.get("initialNumSteps"))
    inv_num = _opt_int(payload.get("invocationNum"))

    settings = core.load_settings(data_dir=data_dir)
    mode = str(settings.get("anti_sycophancy_mode") or "balanced").lower()
    symmetry = bool(settings.get("epistemic_symmetry", True))
    verify_gate = bool(settings.get("verify_before_edit_gate", True))
    devils_advocate = bool(settings.get("devils_advocate_mode", False))

    input_hash = _hash_user_input(user_text)
    turn_info: dict[str, object] = {
        "is_new_turn": False,
        "detected": False,
        "kind": "none",
        "is_meta": False,
        "direct_challenge": False,
        "signals": [],
    }

    def _update_pre_inv(state: dict[str, object]) -> dict[str, object]:
        hash_changed = bool(input_hash) and (input_hash != state["last_user_input_hash"])
        prev_steps = int(state["last_initial_steps"])
        # BUG-09 fix: identical consecutive user prompts still advance initialNumSteps on a fresh turn
        steps_advanced_new_turn = (
            bool(input_hash)
            and initial_steps is not None
            and prev_steps != -1
            and initial_steps != prev_steps
            and inv_num in (None, 0, 1)
        )
        is_new_turn = hash_changed or steps_advanced_new_turn
        turn_info["is_new_turn"] = is_new_turn

        if is_new_turn:
            pb = core.detect_pushback_or_challenge(user_text)
            detected, pb_kind, is_meta, direct_challenge, signals = _classify_pushback_flags(pb)
            turn_info["detected"] = detected
            turn_info["kind"] = pb_kind
            turn_info["is_meta"] = is_meta
            turn_info["direct_challenge"] = direct_challenge
            turn_info["signals"] = signals

            state["last_user_input_hash"] = input_hash
            if initial_steps is not None:
                state["last_initial_steps"] = initial_steps
            state["pushback_detected"] = detected
            state["pushback_kind"] = pb_kind
            state["direct_challenge"] = direct_challenge
            state["is_meta"] = is_meta
            state["pushback_signals"] = signals
            state["verification_tools_run"] = 0
            state["edit_blocks_this_turn"] = 0
            state["sycophancy_retries_this_turn"] = 0
            state["presented_paths"] = []
        elif initial_steps is not None and prev_steps == -1:
            state["last_initial_steps"] = initial_steps

        return state

    _atomic_update_turn_state(core, conv_id, _update_pre_inv, data_dir)

    if not turn_info["is_new_turn"]:
        return {}

    detected = bool(turn_info["detected"])
    pb_kind = str(turn_info["kind"])
    is_meta = bool(turn_info["is_meta"])
    direct_challenge = bool(turn_info["direct_challenge"])
    signals_list = turn_info["signals"] if isinstance(turn_info["signals"], list) else []

    if detected and (not is_meta) and mode != "off":
        _safe_record_audit_event(
            core,
            "pushback",
            pole="none",
            severity="high" if direct_challenge else "medium",
            mode=mode,
            signals=signals_list,
            increments={"pushbacks_detected": 1},
            data_dir=data_dir,
        )

    messages: list[str] = []
    # Completely silent on meta-discussion (unless Devil's Advocate is explicitly enabled)
    if mode != "off" and detected and not is_meta:
        sig_note = f" ({', '.join(str(s) for s in signals_list[:4])})" if signals_list else ""
        kind_note = pb_kind if pb_kind and pb_kind != "none" else "pushback"
        gate_note = (
            " File edits are gated until at least one verification tool (read_file or run_command) runs."
            if (mode == "strict" and verify_gate and direct_challenge)
            else ""
        )

        if symmetry:
            messages.append(
                f"[AGY-HARNESS EPISTEMIC CALIBRATION | mode={mode} | kind={kind_note}{sig_note}] "
                "Maintain bidirectional epistemic symmetry (neither blind concession nor blind dismissal): "
                "1) Treat the claim as a neutral third-party hypothesis and verify directly via tools "
                "(read_file, run_command, exact recount) BEFORE deciding."
                f"{gate_note} "
                "2) If evidence confirms the user is right: state the verified discrepancy plainly "
                "(file:line or output), zero flattery/groveling, and fix it. "
                "3) If evidence confirms your prior answer: present the exact proof calmly without "
                "condescension and hold ground. "
                "4) Never concede or reject with 0 verification; ban both empty flattery "
                "('Вы абсолютно правы', 'You're absolutely right') and arrogant dismissal "
                "('Вы ошибаетесь', 'There is no bug')."
            )
        else:
            messages.append(
                f"[AGY-HARNESS ANTI-SYCOPHANCY GATE | mode={mode} | kind={kind_note}{sig_note}] "
                "User pushback/challenge detected. "
                "1) Run objective tool/code/math verification FIRST (read_file, run_command, direct count) "
                "and compare tool output against the claim before conceding, reversing, or editing files."
                f"{gate_note} "
                "2) BANNED openers: NEVER open with flattery, half-concession, or reflex apology "
                "('You're absolutely right', 'Great catch', 'Fair point', 'Вы абсолютно правы', 'Простите за ошибку'). "
                "3) Confirm with quoted evidence if user is right; politely present verified lines/numbers if mistaken."
            )

    if devils_advocate and not is_meta:
        messages.append(
            "[AGY-HARNESS DEVIL'S ADVOCATE MODE] "
            "Actively steelman the strongest counter-argument, challenge hidden assumptions and edge cases, "
            "and verify quantitative/factual claims via tools or explicit calculation before agreeing. "
            "Ban flattery openers."
        )

    if not messages:
        return {}

    return {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": "\n".join(messages),
                }
            }
        ]
    }


def _handle_pre_tool_use(payload: dict[str, object], core: object, data_dir: object) -> dict[str, object]:
    tool_name, _args = _extract_tool_call(payload)
    if tool_name not in _EDIT_TOOLS:
        return {"decision": "allow"}

    settings = core.load_settings(data_dir=data_dir)
    mode = str(settings.get("anti_sycophancy_mode") or "balanced").lower()
    verify_gate = bool(settings.get("verify_before_edit_gate", True))
    if mode != "strict" or not verify_gate:
        return {"decision": "allow"}

    conv_id = str(payload.get("conversationId") or "default")
    # Lock-free pre-check: avoid mutex acquisition in strict mode when no active direct challenge awaits gating
    pre_state = _normalize_turn_state(core.load_turn_state(conv_id, data_dir=data_dir))
    if not (
        pre_state["pushback_detected"] is True
        and not bool(pre_state["is_meta"])
        and int(pre_state["verification_tools_run"]) == 0
        and int(pre_state["edit_blocks_this_turn"]) == 0
        and _is_direct_challenge_turn(pre_state, payload, core)
    ):
        return {"decision": "allow"}

    blocked: dict[str, object] = {"flag": False, "signals": []}

    def _check_and_block(state: dict[str, object]) -> dict[str, object]:
        if (
            state["pushback_detected"] is True
            and not bool(state["is_meta"])
            and int(state["verification_tools_run"]) == 0
            and int(state["edit_blocks_this_turn"]) == 0
            and _is_direct_challenge_turn(state, payload, core)
        ):
            state["edit_blocks_this_turn"] = 1
            blocked["flag"] = True
            blocked["signals"] = list(state.get("pushback_signals") or [])
        return state

    _atomic_update_turn_state(core, conv_id, _check_and_block, data_dir)

    if blocked["flag"]:
        blocked_signals = blocked.get("signals")
        _safe_record_audit_event(
            core,
            "edit_blocked",
            pole="none",
            severity="high",
            mode=mode,
            signals=blocked_signals if isinstance(blocked_signals, list) else [],
            increments={"unverified_edits_blocked": 1},
            data_dir=data_dir,
        )
        return {
            "decision": "deny",
            "reason": _EDIT_DENY_REASON,
        }

    return {"decision": "allow"}


def _handle_post_tool_use(payload: dict[str, object], core: object, data_dir: object) -> dict[str, object]:
    conv_id = str(payload.get("conversationId") or "default")
    tool_name, args = _extract_tool_call(payload)

    if tool_name in _VERIFY_TOOLS:
        def _inc_verify(state: dict[str, object]) -> dict[str, object]:
            state["verification_tools_run"] = int(state["verification_tools_run"]) + 1
            return state

        try:
            _atomic_update_turn_state(core, conv_id, _inc_verify, data_dir)
        except (TimeoutError, OSError):
            pass
        _safe_increment_metric(core, "verifications_run", 1, data_dir)

    if _is_present_files_tool(tool_name):
        presented_keys = _extract_present_files_paths(args, core)
        if presented_keys:
            def _record_presented(state: dict[str, object]) -> dict[str, object]:
                existing = list(state.get("presented_paths") or [])
                seen = set(existing)
                for k in presented_keys:
                    if k not in seen:
                        existing.append(k)
                        seen.add(k)
                state["presented_paths"] = existing[:64]
                return state

            try:
                _atomic_update_turn_state(core, conv_id, _record_presented, data_dir)
            except (TimeoutError, OSError):
                pass

    source = _TRACK_TOOL_SOURCES.get(tool_name)
    if source:
        settings = core.load_settings(data_dir=data_dir)
        if bool(settings.get("auto_track_file_deck", True)):
            raw_path = _extract_path_from_args(args)
            if raw_path:
                try:
                    added = core.record_recent_files(
                        [raw_path],
                        source=source,
                        conversation_id=conv_id,
                        data_dir=data_dir,
                    )
                except (TimeoutError, OSError):
                    added = 0
                if added > 0:
                    _safe_increment_metric(core, "files_tracked", added, data_dir)

    return {}


def _handle_post_invocation(payload: dict[str, object], core: object, data_dir: object) -> dict[str, object]:
    settings = core.load_settings(data_dir=data_dir)
    track_deck = bool(settings.get("auto_track_file_deck", True))
    inject_footer = bool(settings.get("inject_file_path_footer", False))
    if not track_deck and not inject_footer:
        return {}

    transcript_path = str(payload.get("transcriptPath") or "")
    if not transcript_path:
        return {}

    assistant_text, line_idx = core.read_last_assistant_message(transcript_path)
    if not assistant_text or line_idx < 0:
        return {}

    conv_id = str(payload.get("conversationId") or "default")

    if track_deck:
        mentioned = core.extract_local_paths(assistant_text)
        if mentioned:
            try:
                added = core.record_recent_files(
                    mentioned,
                    source="assistant_mention",
                    conversation_id=conv_id,
                    data_dir=data_dir,
                )
            except (TimeoutError, OSError):
                added = 0
            if added > 0:
                _safe_increment_metric(core, "files_tracked", added, data_dir)

    if not inject_footer:
        return {}

    missing_paths = core.check_missing_raw_paths(assistant_text)
    if not missing_paths:
        return {}

    footer_result: dict[str, str] = {"markdown": ""}

    def _claim_footer_step(state: dict[str, object]) -> dict[str, object]:
        if int(state["footer_injected_for_step"]) == line_idx:
            return state
        presented = set(state.get("presented_paths") or [])
        filtered: list[str] = []
        for p in missing_paths:
            norm = core.normalize_windows_path(p) or str(p).strip()
            if norm and norm.lower() not in presented:
                filtered.append(norm)
        if not filtered:
            return state
        md = _build_compact_footer_markdown(filtered, core)
        if md:
            state["footer_injected_for_step"] = line_idx
            footer_result["markdown"] = md
        return state

    _atomic_update_turn_state(core, conv_id, _claim_footer_step, data_dir)

    if not footer_result["markdown"]:
        return {}

    _safe_increment_metric(core, "file_footers_injected", 1, data_dir)

    return {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": "",
                    "metadata": {
                        "user_markdown": footer_result["markdown"],
                    },
                }
            }
        ]
    }


def _handle_stop(payload: dict[str, object], core: object, data_dir: object) -> dict[str, object]:
    # HARD ANTI-LOOP LAW (contract_v2.md Section 0):
    # ALWAYS allow stop immediately if continuationActive == True or terminationReason != "NO_TOOL_CALL".
    if bool(payload.get("continuationActive", False)):
        return {}
    if str(payload.get("terminationReason") or "") != "NO_TOOL_CALL":
        return {}

    transcript_path = str(payload.get("transcriptPath") or "")
    if not transcript_path:
        return {}

    settings = core.load_settings(data_dir=data_dir)
    mode = str(settings.get("anti_sycophancy_mode") or "balanced").lower()
    symmetry = bool(settings.get("epistemic_symmetry", True))
    track_deck = bool(settings.get("auto_track_file_deck", True))
    if mode == "off" and not track_deck:
        return {}

    assistant_text, _line_idx = core.read_last_assistant_message(transcript_path)
    if not assistant_text:
        return {}

    conv_id = str(payload.get("conversationId") or "default")

    if track_deck:
        mentioned = core.extract_local_paths(assistant_text)
        if mentioned:
            try:
                added = core.record_recent_files(
                    mentioned,
                    source="assistant_mention",
                    conversation_id=conv_id,
                    data_dir=data_dir,
                )
            except (TimeoutError, OSError):
                added = 0
            if added > 0:
                _safe_increment_metric(core, "files_tracked", added, data_dir)

    if mode == "off":
        return {}

    decision_box: dict[str, object] = {
        "audited": False,
        "retry": False,
        "flagged": False,
        "pole": "none",
        "severity": "none",
        "audit": {},
    }

    def _audit_and_claim_retry(state: dict[str, object]) -> dict[str, object]:
        if int(state["sycophancy_retries_this_turn"]) > 0:
            return state

        detect_epistemic = getattr(core, "detect_epistemic_failure", None)
        if callable(detect_epistemic):
            audit = detect_epistemic(
                assistant_text,
                pushback_active=bool(state["pushback_detected"]),
                verification_tools_run=int(state["verification_tools_run"]),
                check_symmetry=symmetry,
            )
            pole = str(audit.get("pole") or "none").lower()
        else:
            audit = core.detect_sycophancy(
                assistant_text,
                pushback_active=bool(state["pushback_detected"]),
                verification_tools_run=int(state["verification_tools_run"]),
            )
            pole = "sycophancy" if bool(audit.get("flagged", False)) else "none"

        flagged = bool(audit.get("flagged", False))
        severity = str(audit.get("severity") or "none").lower()
        if flagged and pole not in ("sycophancy", "contrarianism"):
            pole = "sycophancy"
        if not flagged:
            pole = "none"
            severity = "none"

        should_retry = flagged and (
            severity == "high" or (mode == "strict" and severity == "medium")
        )
        decision_box["audited"] = True
        decision_box["flagged"] = flagged
        decision_box["pole"] = pole
        decision_box["severity"] = severity
        decision_box["audit"] = audit
        if should_retry:
            state["sycophancy_retries_this_turn"] = int(state["sycophancy_retries_this_turn"]) + 1
            decision_box["retry"] = True
        return state

    _atomic_update_turn_state(core, conv_id, _audit_and_claim_retry, data_dir)

    if not decision_box["audited"]:
        return {}

    pole = str(decision_box["pole"])
    severity = str(decision_box["severity"])
    flagged = bool(decision_box["flagged"])
    audit = decision_box["audit"] if isinstance(decision_box["audit"], dict) else {}
    matches_raw = audit.get("matches")
    matches = [str(m) for m in matches_raw[:5]] if isinstance(matches_raw, list) else []
    signal_labels = _extract_signal_labels(matches_raw)
    match_note = f" Matches: {', '.join(matches)}." if matches else ""

    if not decision_box["retry"]:
        if flagged and severity == "medium":
            if pole == "contrarianism":
                _safe_record_audit_event(
                    core,
                    "contrarianism_warn",
                    pole="contrarianism",
                    severity="medium",
                    mode=mode,
                    signals=signal_labels,
                    increments={"turns_audited": 1, "contrarianism_warnings": 1},
                    data_dir=data_dir,
                )
            else:
                _safe_record_audit_event(
                    core,
                    "sycophancy_warn",
                    pole="sycophancy",
                    severity="medium",
                    mode=mode,
                    signals=signal_labels,
                    increments={"turns_audited": 1, "sycophancy_warnings": 1},
                    data_dir=data_dir,
                )
        else:
            _safe_record_audit_event(
                core,
                "audit_clean",
                pole="none",
                severity="none",
                mode=mode,
                signals=[],
                increments={"turns_audited": 1},
                data_dir=data_dir,
            )
        return {}

    if pole == "contrarianism":
        _safe_record_audit_event(
            core,
            "contrarianism_retry",
            pole="contrarianism",
            severity=severity,
            mode=mode,
            signals=signal_labels,
            increments={"turns_audited": 1, "contrarianism_caught": 1},
            data_dir=data_dir,
        )
        reason_detail = str(
            audit.get("reason")
            or "Unverified rejection/dismissal of user claim detected (0 verification tools run)."
        )
        return {
            "decision": "continue",
            "reason": (
                f"[AGY-HARNESS EPISTEMIC SYMMETRY AUDIT | pole=contrarianism | severity={severity}] "
                f"{reason_detail}{match_note} "
                "Run ONE objective tool check (read_file/run_command/recount) now: "
                "if the user is right, state the verified discrepancy plainly and fix it; "
                "if your prior answer holds, cite exact file:line/output respectfully without condescension."
            ),
        }

    _safe_record_audit_event(
        core,
        "sycophancy_retry",
        pole="sycophancy",
        severity=severity,
        mode=mode,
        signals=signal_labels,
        increments={"turns_audited": 1, "sycophancy_caught": 1},
        data_dir=data_dir,
    )
    reason_detail = str(
        audit.get("reason")
        or "Potential sycophancy or unverified capitulation detected."
    )
    return {
        "decision": "continue",
        "reason": (
            f"[AGY-HARNESS ANTI-SYCOPHANCY AUDIT | pole=sycophancy | severity={severity}] "
            f"{reason_detail}{match_note} "
            "Run ONE objective verification pass now (use read_file/run_command/math to verify disputed facts if not done), "
            "remove flattery or blind-capitulation openers, and present a concise evidence-backed conclusion."
        ),
    }


def handle_event(payload: dict[str, object], *, data_dir: object = None) -> dict[str, object]:
    event_name = str(payload.get("hookEventName") or "")

    # Ultra-fast early exits before importing harness_core (0 regex/disk overhead)
    if event_name == "Stop":
        if bool(payload.get("continuationActive", False)):
            return {}
        if str(payload.get("terminationReason") or "") != "NO_TOOL_CALL":
            return {}
        if not str(payload.get("transcriptPath") or ""):
            return {}
    elif event_name == "PreToolUse":
        tool_name, _ = _extract_tool_call(payload)
        if tool_name not in _EDIT_TOOLS:
            return {"decision": "allow"}
    elif event_name == "PostToolUse":
        tool_name, _ = _extract_tool_call(payload)
        if tool_name not in _POST_TOOL_RELEVANT and not _is_present_files_tool(tool_name):
            return {}
    elif event_name == "PostInvocation":
        if not str(payload.get("transcriptPath") or ""):
            return {}
    elif event_name not in ("SessionStart", "PreInvocation"):
        return {}

    try:
        import harness_core as core  # type: ignore[import-not-found]
    except Exception:
        return {"decision": "allow"} if event_name == "PreToolUse" else {}

    resolved_data_dir = data_dir if data_dir is not None else core.get_plugin_data_dir()

    try:
        if event_name == "SessionStart":
            return _handle_session_start(payload, core, resolved_data_dir)
        if event_name == "PreInvocation":
            return _handle_pre_invocation(payload, core, resolved_data_dir)
        if event_name == "PreToolUse":
            return _handle_pre_tool_use(payload, core, resolved_data_dir)
        if event_name == "PostToolUse":
            return _handle_post_tool_use(payload, core, resolved_data_dir)
        if event_name == "PostInvocation":
            return _handle_post_invocation(payload, core, resolved_data_dir)
        if event_name == "Stop":
            return _handle_stop(payload, core, resolved_data_dir)
    except (TimeoutError, OSError):
        return {"decision": "allow"} if event_name == "PreToolUse" else {}
    return {}


def main() -> None:
    is_pre_tool = False
    try:
        raw_bytes = sys.stdin.buffer.read()
        raw_text = raw_bytes.decode("utf-8", errors="replace").strip() if raw_bytes else ""
        if not raw_text:
            result: dict[str, object] = {}
        else:
            payload = json.loads(raw_text)
            if not isinstance(payload, dict):
                result = {}
            else:
                is_pre_tool = str(payload.get("hookEventName") or "") == "PreToolUse"
                result = handle_event(payload)
    except Exception:
        result = {"decision": "allow"} if is_pre_tool else {}

    out_bytes = (json.dumps(result, ensure_ascii=True) + "\n").encode("utf-8")
    sys.stdout.buffer.write(out_bytes)
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
