#!/usr/bin/env python3
"""Antigravity Harness Kit v2.0 — Fast, fail-open Bidirectional Lifecycle Hooks Engine.

Handles all 6 Antigravity lifecycle events using Python 3 stdlib only (`python -S`):
  - SessionStart   (compact live status summary; silent when all toggles off)
  - PreInvocation  (neutral bidirectional Golden Mean calibration + meta-discussion guard + BUG-09 reset)
  - PreToolUse     (smart verify-before-edit gate: direct factual challenges in strict mode only)
  - PostToolUse    (atomic verification counter + File Deck tracking + present_files suppression)
  - PostInvocation (File Deck mention tracking + ultra-compact opt-in copyable path footer)
  - Stop           (bidirectional sycophancy + contrarianism audit, strict anti-loop)

Safety guarantees:
  - Fail-open on any unexpected error (never blocks or crashes Antigravity sessions).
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

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

_MAX_FOOTER_PATHS = 5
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

    presented_raw = data.get("presented_paths_this_turn")
    presented = [str(p).lower() for p in presented_raw if isinstance(p, str) and p] if isinstance(presented_raw, list) else []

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
        "presented_paths_this_turn": presented,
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


def _extract_tool_call(payload: dict[str, object]) -> tuple[str, dict[str, object]]:
    tool_call = payload.get("toolCall")
    if not isinstance(tool_call, dict):
        return "", {}
    tool_name = str(tool_call.get("name") or "").strip().lower()
    args = tool_call.get("args")
    if isinstance(args, str):
        try:
            parsed = json.loads(args)
            args = parsed if isinstance(parsed, dict) else {}
        except Exception:
            args = {}
    elif not isinstance(args, dict):
        args = {}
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
    """Extract normalized lowercase path keys from present_files(items, paths) arguments."""
    raw_candidates: list[str] = []
    items = args.get("items")
    if isinstance(items, list):
        for entry in items:
            if isinstance(entry, dict):
                p = entry.get("path")
                if isinstance(p, str) and p.strip():
                    raw_candidates.append(p.strip())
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

    if mode == "off" and not devils_advocate and not copy_paths and not footer and not deck:
        return {}

    flags = [
        f"mode={mode}",
        f"symmetry={'on' if symmetry else 'off'}",
        f"edit_gate={'on' if (mode == 'strict' and verify_gate) else 'off'}",
        f"devils_advocate={'on' if devils_advocate else 'off'}",
        f"copyable_paths={'on' if copy_paths else 'off'}",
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
            "Weave local files naturally in context with their purpose and copyable Windows paths in backticks."
        )

    msg = f"[AGY-HARNESS ACTIVE] {' | '.join(flags)}."
    if directives:
        msg = msg + " " + " ".join(directives)

    return {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": msg,
                }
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
            state["presented_paths_this_turn"] = []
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
        core.increment_metric("pushbacks_detected", 1, data_dir=data_dir)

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
    blocked = {"flag": False}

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
        return state

    _atomic_update_turn_state(core, conv_id, _check_and_block, data_dir)

    if blocked["flag"]:
        core.increment_metric("unverified_edits_blocked", 1, data_dir=data_dir)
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

        _atomic_update_turn_state(core, conv_id, _inc_verify, data_dir)

    if _is_present_files_tool(tool_name):
        presented_keys = _extract_present_files_paths(args, core)
        if presented_keys:
            def _record_presented(state: dict[str, object]) -> dict[str, object]:
                existing = list(state.get("presented_paths_this_turn") or [])
                seen = set(existing)
                for k in presented_keys:
                    if k not in seen:
                        existing.append(k)
                        seen.add(k)
                state["presented_paths_this_turn"] = existing[:64]
                return state

            _atomic_update_turn_state(core, conv_id, _record_presented, data_dir)

    source = _TRACK_TOOL_SOURCES.get(tool_name)
    if source:
        settings = core.load_settings(data_dir=data_dir)
        if bool(settings.get("auto_track_file_deck", True)):
            raw_path = _extract_path_from_args(args)
            if raw_path:
                added = core.record_recent_files(
                    [raw_path],
                    source=source,
                    conversation_id=conv_id,
                    data_dir=data_dir,
                )
                if added > 0:
                    core.increment_metric("files_tracked", added, data_dir=data_dir)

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
            added = core.record_recent_files(
                mentioned,
                source="assistant_mention",
                conversation_id=conv_id,
                data_dir=data_dir,
            )
            if added > 0:
                core.increment_metric("files_tracked", added, data_dir=data_dir)

    if not inject_footer:
        return {}

    missing_paths = core.check_missing_raw_paths(assistant_text)
    if not missing_paths:
        return {}

    footer_result: dict[str, str] = {"markdown": ""}

    def _claim_footer_step(state: dict[str, object]) -> dict[str, object]:
        if int(state["footer_injected_for_step"]) == line_idx:
            return state
        presented = set(state.get("presented_paths_this_turn") or [])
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

    core.increment_metric("file_footers_injected", 1, data_dir=data_dir)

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
            added = core.record_recent_files(
                mentioned,
                source="assistant_mention",
                conversation_id=conv_id,
                data_dir=data_dir,
            )
            if added > 0:
                core.increment_metric("files_tracked", added, data_dir=data_dir)

    if mode == "off":
        return {}

    decision_box: dict[str, object] = {"retry": False, "pole": "none", "severity": "none", "audit": {}}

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
        should_retry = flagged and (
            severity == "high" or (mode == "strict" and severity == "medium")
        )
        if should_retry:
            state["sycophancy_retries_this_turn"] = int(state["sycophancy_retries_this_turn"]) + 1
            decision_box["retry"] = True
            decision_box["pole"] = pole
            decision_box["severity"] = severity
            decision_box["audit"] = audit
        return state

    _atomic_update_turn_state(core, conv_id, _audit_and_claim_retry, data_dir)

    if not decision_box["retry"]:
        return {}

    pole = str(decision_box["pole"])
    severity = str(decision_box["severity"])
    audit = decision_box["audit"] if isinstance(decision_box["audit"], dict) else {}
    matches_raw = audit.get("matches")
    matches = [str(m) for m in matches_raw[:5]] if isinstance(matches_raw, list) else []
    match_note = f" Matches: {', '.join(matches)}." if matches else ""

    if pole == "contrarianism":
        core.increment_metric("contrarianism_caught", 1, data_dir=data_dir)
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

    core.increment_metric("sycophancy_caught", 1, data_dir=data_dir)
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
