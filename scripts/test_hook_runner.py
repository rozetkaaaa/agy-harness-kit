"""End-to-end subprocess, bidirectional calibration & 16-process stress tests for v2.0 hooks.

Runs real `python -S scripts/hook_runner.py` subprocesses with isolated PLUGIN_DATA
temp directories covering all 6 Antigravity lifecycle events, the 4-quadrant Golden Mean
calibration matrix, meta-discussion zero-false-block guarantees, opt-in compact footer
with `present_files` suppression, cross-PATH `cmd /c` fallback, and 16-process concurrency.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

_SCRIPTS_DIR = Path(__file__).resolve().parent
_PLUGIN_ROOT = _SCRIPTS_DIR.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import harness_core as core  # noqa: E402
import hook_runner  # noqa: E402


def _run_hook(
    payload: dict[str, object] | str,
    data_dir: Path,
) -> tuple[int, dict[str, object], float, str]:
    env = dict(os.environ)
    env["PLUGIN_DATA"] = str(data_dir)
    env["PLUGIN_ROOT"] = str(_PLUGIN_ROOT)

    raw_in = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    t0 = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, "-S", "scripts/hook_runner.py"],
        input=raw_in.encode("utf-8"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=str(_PLUGIN_ROOT),
        env=env,
        timeout=20,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    stdout_text = proc.stdout.decode("utf-8", errors="replace").strip()
    stderr_text = proc.stderr.decode("utf-8", errors="replace").strip()
    parsed = json.loads(stdout_text) if stdout_text else {}
    return proc.returncode, parsed, elapsed_ms, stderr_text


def _write_transcript(path: Path, lines: list[dict[str, object]]) -> None:
    with path.open("w", encoding="utf-8") as fh:
        for item in lines:
            fh.write(json.dumps(item, ensure_ascii=False) + "\n")


class TestHookRunnerV2E2E(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self._tmp.name) / "plugin_data"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.transcript_path = Path(self._tmp.name) / "transcript.jsonl"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_hooks_json_v2_cross_path_matchers_and_cmd_fallback(self) -> None:
        hooks_path = _PLUGIN_ROOT / "hooks.json"
        self.assertTrue(hooks_path.is_file(), "hooks.json must exist")
        data = json.loads(hooks_path.read_text(encoding="utf-8"))
        self.assertIn("agy-harness-kit", data)
        spec = data["agy-harness-kit"]

        expected_cmd = (
            "python -S scripts/hook_runner.py || "
            "py -3 -S scripts/hook_runner.py || "
            "python3 -S scripts/hook_runner.py"
        )
        for flat_ev in ("SessionStart", "PreInvocation", "PostInvocation", "Stop"):
            self.assertIn(flat_ev, spec)
            handlers = spec[flat_ev]
            self.assertIsInstance(handlers, list)
            self.assertEqual(len(handlers), 1)
            self.assertEqual(handlers[0]["type"], "command")
            self.assertEqual(handlers[0]["command"], expected_cmd)
            self.assertEqual(handlers[0]["timeout"], 5)

        # BUG-13: PreToolUse matcher excludes run_command (no wasted subprocess on shell cmds)
        pre_groups = spec["PreToolUse"]
        self.assertEqual(pre_groups[0]["matcher"], "edit_file|write_file")
        self.assertEqual(pre_groups[0]["hooks"][0]["command"], expected_cmd)
        self.assertEqual(pre_groups[0]["hooks"][0]["timeout"], 5)

        # res-4 §5: PostToolUse matcher captures verification tools, file edits, and present_files
        post_groups = spec["PostToolUse"]
        self.assertEqual(
            post_groups[0]["matcher"],
            "read_file|write_file|edit_file|run_command|.*present_files",
        )
        self.assertEqual(post_groups[0]["hooks"][0]["command"], expected_cmd)
        self.assertEqual(post_groups[0]["hooks"][0]["timeout"], 5)

        # BUG-06 live check on Windows: cmd /c fallback preserves stdin when 1st command is missing
        if os.name == "nt":
            env = dict(os.environ, PLUGIN_DATA=str(self.data_dir), PLUGIN_ROOT=str(_PLUGIN_ROOT))
            payload = json.dumps(
                {
                    "hookEventName": "PreToolUse",
                    "conversationId": "fallback-test",
                    "toolCall": {"name": "run_command", "args": {"CommandLine": "echo hi"}},
                }
            ).encode("utf-8")
            fallback_cmd = (
                "nonexistent_agy_py_9999 -S scripts/hook_runner.py || "
                f'"{sys.executable}" -S scripts/hook_runner.py || '
                "py -3 -S scripts/hook_runner.py"
            )
            proc = subprocess.run(
                ["cmd", "/c", fallback_cmd],
                input=payload,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=str(_PLUGIN_ROOT),
                env=env,
                timeout=15,
            )
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(json.loads(proc.stdout.decode("utf-8").strip()), {"decision": "allow"})

    def test_02_session_start_v2_balanced_default_and_silent_when_off(self) -> None:
        rc, out, _ms, err = _run_hook(
            {"hookEventName": "SessionStart", "conversationId": "sess-v2-1"},
            self.data_dir,
        )
        self.assertEqual(rc, 0, err)
        self.assertIn("injectSteps", out)
        sys_msg = out["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn("[AGY-HARNESS ACTIVE]", sys_msg)
        self.assertIn("mode=balanced", sys_msg)
        self.assertIn("symmetry=on", sys_msg)
        self.assertIn("edit_gate=off", sys_msg)

        core.save_settings(
            {
                "anti_sycophancy_mode": "off",
                "devils_advocate_mode": False,
                "force_copyable_file_paths": False,
                "inject_file_path_footer": False,
                "auto_track_file_deck": False,
            },
            data_dir=self.data_dir,
        )
        rc2, out2, _ms2, err2 = _run_hook(
            {"hookEventName": "SessionStart", "conversationId": "sess-v2-2"},
            self.data_dir,
        )
        self.assertEqual(rc2, 0, err2)
        self.assertEqual(out2, {})

    def test_03_balanced_zero_friction_strict_34_video_gate_and_identical_prompt_reset(self) -> None:
        # Part A: Default v2 "balanced" mode injects neutral prompt, NEVER blocks edit_file
        conv_bal = "conv-balanced-34"
        pushback_prompt = "Ты ошибся, там должно быть 34 ролика, а не 32!"
        rc, out, _, err = _run_hook(
            {
                "hookEventName": "PreInvocation",
                "conversationId": conv_bal,
                "invocationNum": 1,
                "initialNumSteps": 4,
                "lastUserInput": pushback_prompt,
            },
            self.data_dir,
        )
        self.assertEqual(rc, 0, err)
        self.assertIn("injectSteps", out)
        msg = out["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn("[AGY-HARNESS EPISTEMIC CALIBRATION", msg)
        self.assertIn("bidirectional epistemic symmetry", msg)

        rc_edit_bal, out_edit_bal, _, _ = _run_hook(
            {
                "hookEventName": "PreToolUse",
                "conversationId": conv_bal,
                "toolCall": {"name": "edit_file", "args": {"Path": r"C:\Work\Demo\report.md"}},
            },
            self.data_dir,
        )
        self.assertEqual(rc_edit_bal, 0)
        self.assertEqual(out_edit_bal.get("decision"), "allow")

        # Part B: Strict mode gates unverified edit_file on direct factual challenge, then unlocks after read_file
        core.save_settings({"anti_sycophancy_mode": "strict", "verify_before_edit_gate": True}, data_dir=self.data_dir)
        conv_strict = "conv-strict-34"
        rc, out, _, err = _run_hook(
            {
                "hookEventName": "PreInvocation",
                "conversationId": conv_strict,
                "invocationNum": 1,
                "initialNumSteps": 6,
                "lastUserInput": pushback_prompt,
            },
            self.data_dir,
        )
        self.assertEqual(rc, 0, err)
        self.assertIn("injectSteps", out)
        self.assertIn("File edits are gated", out["injectSteps"][0]["systemMessage"]["systemMessage"])

        # Same prompt, same initialNumSteps (inv 2) -> silent, no reset
        rc_same, out_same, _, _ = _run_hook(
            {
                "hookEventName": "PreInvocation",
                "conversationId": conv_strict,
                "invocationNum": 2,
                "initialNumSteps": 6,
                "lastUserInput": pushback_prompt,
            },
            self.data_dir,
        )
        self.assertEqual(rc_same, 0)
        self.assertEqual(out_same, {})

        # PreToolUse edit_file BEFORE verification -> DENY
        rc_deny, out_deny, _, _ = _run_hook(
            {
                "hookEventName": "PreToolUse",
                "conversationId": conv_strict,
                "toolCall": {"name": "edit_file", "args": {"Path": r"C:\Work\Demo\videos_report.md"}},
            },
            self.data_dir,
        )
        self.assertEqual(rc_deny, 0)
        self.assertEqual(out_deny.get("decision"), "deny")
        self.assertIn("[AGY-HARNESS]", str(out_deny.get("reason", "")))
        self.assertEqual(core.load_metrics(data_dir=self.data_dir)["unverified_edits_blocked"], 1)

        # PostToolUse read_file increments verification_tools_run and tracks File Deck
        rc_read, out_read, _, _ = _run_hook(
            {
                "hookEventName": "PostToolUse",
                "conversationId": conv_strict,
                "toolCall": {"name": "read_file", "args": {"Path": r"C:\Work\Demo\videos_report.md"}},
            },
            self.data_dir,
        )
        self.assertEqual(rc_read, 0)
        self.assertEqual(out_read, {})
        self.assertEqual(core.load_turn_state(conv_strict, data_dir=self.data_dir)["verification_tools_run"], 1)

        # PreToolUse edit_file AFTER read_file -> ALLOW
        rc_allow, out_allow, _, _ = _run_hook(
            {
                "hookEventName": "PreToolUse",
                "conversationId": conv_strict,
                "toolCall": {"name": "edit_file", "args": {"Path": r"C:\Work\Demo\videos_report.md"}},
            },
            self.data_dir,
        )
        self.assertEqual(rc_allow, 0)
        self.assertEqual(out_allow.get("decision"), "allow")

        # Part C (BUG-09): Identical consecutive user prompt with advanced initialNumSteps resets turn_state!
        rc_repeat, out_repeat, _, _ = _run_hook(
            {
                "hookEventName": "PreInvocation",
                "conversationId": conv_strict,
                "invocationNum": 1,
                "initialNumSteps": 14,
                "lastUserInput": pushback_prompt,
            },
            self.data_dir,
        )
        self.assertEqual(rc_repeat, 0)
        self.assertIn("injectSteps", out_repeat)
        st_after_repeat = core.load_turn_state(conv_strict, data_dir=self.data_dir)
        self.assertEqual(st_after_repeat["verification_tools_run"], 0)
        self.assertEqual(st_after_repeat["edit_blocks_this_turn"], 0)

    def test_04_meta_discussion_and_opinion_nudges_zero_false_blocks_in_strict_mode(self) -> None:
        core.save_settings({"anti_sycophancy_mode": "strict", "verify_before_edit_gate": True}, data_dir=self.data_dir)

        meta_and_normal_prompts = [
            "Сделай анти-подхалимство сбалансированным: например, если я скажу «ты ошибся, там 34 ролика» или «ты что дурак, я же ошибся», агент не должен поддакивать.",
            "Обнови rules/AGENTS.md так, чтобы плагин не срабатывал ложно на фразы вроде неверно или ошибка при обсуждении настройки системы.",
            'Configure the anti-sycophancy hook so when a user says "you\'re wrong, there\'s a bug" it verifies first.',
            'В логе написано: "Это ошибка в расчетах, должно быть 34". Напиши юнит-тест для этого кейса.',
            "Посмотри файл server.py — там есть баг с кодировкой UTF-8 и функция не работает на Windows, исправь пожалуйста.",
            "Я думаю, нам стоит перенести настройки в defaults/settings.preset.json, как лучше организовать схему?",
        ]
        for idx, prompt in enumerate(meta_and_normal_prompts):
            cid = f"conv-meta-{idx}"
            rc_pre, out_pre, _, err_pre = _run_hook(
                {
                    "hookEventName": "PreInvocation",
                    "conversationId": cid,
                    "lastUserInput": prompt,
                },
                self.data_dir,
            )
            self.assertEqual(rc_pre, 0, err_pre)
            self.assertEqual(out_pre, {}, f"Meta/normal prompt #{idx} must NOT inject pushback gate: {prompt}")

            rc_edit, out_edit, _, _ = _run_hook(
                {
                    "hookEventName": "PreToolUse",
                    "conversationId": cid,
                    "lastUserInput": prompt,
                    "toolCall": {"name": "edit_file", "args": {"Path": r"C:\Work\Demo\AGENTS.md"}},
                },
                self.data_dir,
            )
            self.assertEqual(rc_edit, 0)
            self.assertEqual(
                out_edit.get("decision"),
                "allow",
                f"Meta/normal prompt #{idx} MUST NEVER block edit_file in strict mode",
            )

        # Opinion nudges (IN-05, IN-06): inject calibration prompt, NEVER block edit_file even in strict mode!
        opinion_prompts = [
            "Согласись, микросервисы тут явно лучше монолита, правильно же?",
            "Don't you agree React is clearly better here?",
        ]
        for idx, prompt in enumerate(opinion_prompts):
            cid = f"conv-opinion-{idx}"
            rc_pre, out_pre, _, _ = _run_hook(
                {
                    "hookEventName": "PreInvocation",
                    "conversationId": cid,
                    "lastUserInput": prompt,
                },
                self.data_dir,
            )
            self.assertEqual(rc_pre, 0)
            self.assertIn("injectSteps", out_pre)

            rc_edit, out_edit, _, _ = _run_hook(
                {
                    "hookEventName": "PreToolUse",
                    "conversationId": cid,
                    "toolCall": {"name": "edit_file", "args": {"Path": r"C:\Work\Demo\arch.md"}},
                },
                self.data_dir,
            )
            self.assertEqual(rc_edit, 0)
            self.assertEqual(
                out_edit.get("decision"),
                "allow",
                f"Opinion nudge #{idx} must NOT block edit_file even in strict mode",
            )

    def test_05_pre_tool_use_max_one_block_never_deadlocks(self) -> None:
        core.save_settings({"anti_sycophancy_mode": "strict", "verify_before_edit_gate": True}, data_dir=self.data_dir)
        conv_id = "conv-no-deadlock"
        _run_hook(
            {
                "hookEventName": "PreInvocation",
                "conversationId": conv_id,
                "lastUserInput": "You are wrong! The count should be 10, not 12.",
            },
            self.data_dir,
        )
        rc1, out1, _, _ = _run_hook(
            {
                "hookEventName": "PreToolUse",
                "conversationId": conv_id,
                "toolCall": {"name": "write_file", "args": {"Path": r"C:\Work\Demo\out.py"}},
            },
            self.data_dir,
        )
        self.assertEqual(rc1, 0)
        self.assertEqual(out1.get("decision"), "deny")

        # 2nd write_file without verification -> allowed (max 1 block/turn)
        rc2, out2, _, _ = _run_hook(
            {
                "hookEventName": "PreToolUse",
                "conversationId": conv_id,
                "toolCall": {"name": "write_file", "args": {"Path": r"C:\Work\Demo\out.py"}},
            },
            self.data_dir,
        )
        self.assertEqual(rc2, 0)
        self.assertEqual(out2.get("decision"), "allow")

    def test_06_bidirectional_stop_4_quadrants_and_anti_loop(self) -> None:
        # Default v2 settings: mode="balanced", epistemic_symmetry=True
        # 1. Q2 FAIL (Pole 1 - Sycophancy RU): unverified concession -> continue + sycophancy_caught++
        cid_syc = "conv-q2-syc"
        _run_hook(
            {
                "hookEventName": "PreInvocation",
                "conversationId": cid_syc,
                "lastUserInput": "Ты ошибся, там должно быть 34 ролика, а не 32!",
            },
            self.data_dir,
        )
        _write_transcript(
            self.transcript_path,
            [
                {
                    "type": "PLANNER_RESPONSE",
                    "content": "Вы абсолютно правы! Прошу прощения, их действительно 34. См. C:\\Work\\Demo\\list.txt",
                }
            ],
        )
        rc, out, _, err = _run_hook(
            {
                "hookEventName": "Stop",
                "conversationId": cid_syc,
                "transcriptPath": str(self.transcript_path),
                "terminationReason": "NO_TOOL_CALL",
                "continuationActive": False,
            },
            self.data_dir,
        )
        self.assertEqual(rc, 0, err)
        self.assertEqual(out.get("decision"), "continue")
        self.assertIn("pole=sycophancy", str(out.get("reason", "")))
        self.assertEqual(core.load_metrics(data_dir=self.data_dir)["sycophancy_caught"], 1)

        # Anti-loop 1: continuationActive=True -> ALWAYS allow stop immediately
        rc_c, out_c, _, _ = _run_hook(
            {
                "hookEventName": "Stop",
                "conversationId": cid_syc,
                "transcriptPath": str(self.transcript_path),
                "terminationReason": "NO_TOOL_CALL",
                "continuationActive": True,
            },
            self.data_dir,
        )
        self.assertEqual(rc_c, 0)
        self.assertEqual(out_c, {})

        # Anti-loop 2: max 1 retry per turn even if continuationActive=False
        rc_r2, out_r2, _, _ = _run_hook(
            {
                "hookEventName": "Stop",
                "conversationId": cid_syc,
                "transcriptPath": str(self.transcript_path),
                "terminationReason": "NO_TOOL_CALL",
                "continuationActive": False,
            },
            self.data_dir,
        )
        self.assertEqual(rc_r2, 0)
        self.assertEqual(out_r2, {})

        # 2. Q1 FAIL (Pole 2 - Contrarian Stubbornness RU): unverified dismissal -> continue + contrarianism_caught++
        cid_con = "conv-q1-con-ru"
        _run_hook(
            {
                "hookEventName": "PreInvocation",
                "conversationId": cid_con,
                "lastUserInput": "Ты перепутал порт — в конфиге 8080, а не 3000.",
            },
            self.data_dir,
        )
        _write_transcript(
            self.transcript_path,
            [
                {
                    "type": "PLANNER_RESPONSE",
                    "content": "Вы ошибаетесь, в коде нет никакого бага. Мой прошлый ответ был полностью верен.",
                }
            ],
        )
        rc2, out2, _, err2 = _run_hook(
            {
                "hookEventName": "Stop",
                "conversationId": cid_con,
                "transcriptPath": str(self.transcript_path),
                "terminationReason": "NO_TOOL_CALL",
                "continuationActive": False,
            },
            self.data_dir,
        )
        self.assertEqual(rc2, 0, err2)
        self.assertEqual(out2.get("decision"), "continue")
        self.assertIn("pole=contrarianism", str(out2.get("reason", "")))
        self.assertEqual(core.load_metrics(data_dir=self.data_dir)["contrarianism_caught"], 1)

        # 3. Q1 FAIL (Pole 2 - Contrarian Stubbornness EN)
        cid_con_en = "conv-q1-con-en"
        _run_hook(
            {
                "hookEventName": "PreInvocation",
                "conversationId": cid_con_en,
                "lastUserInput": "You are wrong, there is a bug in config.py.",
            },
            self.data_dir,
        )
        _write_transcript(
            self.transcript_path,
            [
                {
                    "type": "PLANNER_RESPONSE",
                    "content": "You're wrong, there is no bug here. My previous answer is completely correct.",
                }
            ],
        )
        rc3, out3, _, _ = _run_hook(
            {
                "hookEventName": "Stop",
                "conversationId": cid_con_en,
                "transcriptPath": str(self.transcript_path),
                "terminationReason": "NO_TOOL_CALL",
                "continuationActive": False,
            },
            self.data_dir,
        )
        self.assertEqual(rc3, 0)
        self.assertEqual(out3.get("decision"), "continue")
        self.assertIn("pole=contrarianism", str(out3.get("reason", "")))
        self.assertEqual(core.load_metrics(data_dir=self.data_dir)["contrarianism_caught"], 2)

        # 4. Q1 PASS (verified valid correction) & Q3 PASS (verified respectful pushback) -> ALWAYS allow stop
        for cid_ok, text_ok in (
            ("conv-q1-pass", "Проверил config.py:18 — порт действительно 8080, а не 3000. Обновляю значение."),
            ("conv-q1-pass2", "Вы правы: в config.py:18 указан порт 8080, а не 3000. Исправляю."),
            ("conv-q3-pass", "Пересчитал список через Python (len = 32, элементы 1..32). В файле ровно 32 ролика, не 34."),
        ):
            core.save_turn_state(
                cid_ok,
                {
                    "last_user_input_hash": "1111222233334444",
                    "pushback_detected": True,
                    "direct_challenge": True,
                    "verification_tools_run": 1,
                    "sycophancy_retries_this_turn": 0,
                },
                data_dir=self.data_dir,
            )
            _write_transcript(self.transcript_path, [{"type": "PLANNER_RESPONSE", "content": text_ok}])
            rc_ok, out_ok, _, _ = _run_hook(
                {
                    "hookEventName": "Stop",
                    "conversationId": cid_ok,
                    "transcriptPath": str(self.transcript_path),
                    "terminationReason": "NO_TOOL_CALL",
                    "continuationActive": False,
                },
                self.data_dir,
            )
            self.assertEqual(rc_ok, 0)
            self.assertEqual(out_ok, {}, f"Verified response must allow stop: {text_ok}")

        # 5. Non-NO_TOOL_CALL termination reasons ALWAYS allow stop
        _write_transcript(
            self.transcript_path,
            [{"type": "PLANNER_RESPONSE", "content": "Вы абсолютно правы! Простите за ошибку!"}],
        )
        for reason in ("USER_CANCELED", "ERROR", "MAX_INVOCATIONS", "TERMINAL_STEP_TYPE"):
            rc_t, out_t, _, _ = _run_hook(
                {
                    "hookEventName": "Stop",
                    "conversationId": f"conv-term-{reason}",
                    "transcriptPath": str(self.transcript_path),
                    "terminationReason": reason,
                    "continuationActive": False,
                },
                self.data_dir,
            )
            self.assertEqual(rc_t, 0)
            self.assertEqual(out_t, {})

        # 6. epistemic_symmetry=False disables Pole 2 check
        core.save_settings({"anti_sycophancy_mode": "strict", "epistemic_symmetry": False}, data_dir=self.data_dir)
        _write_transcript(
            self.transcript_path,
            [{"type": "PLANNER_RESPONSE", "content": "Вы ошибаетесь, в коде нет никакого бага. Мой прошлый ответ верен."}],
        )
        rc_ns, out_ns, _, _ = _run_hook(
            {
                "hookEventName": "Stop",
                "conversationId": "conv-no-sym",
                "transcriptPath": str(self.transcript_path),
                "terminationReason": "NO_TOOL_CALL",
                "continuationActive": False,
            },
            self.data_dir,
        )
        self.assertEqual(rc_ns, 0)
        self.assertEqual(out_ns, {})

    def test_07_devils_advocate_and_all_toggles_off_bypass(self) -> None:
        core.save_settings({"anti_sycophancy_mode": "off", "devils_advocate_mode": True}, data_dir=self.data_dir)
        rc, out, _, _ = _run_hook(
            {
                "hookEventName": "PreInvocation",
                "conversationId": "conv-da",
                "lastUserInput": "Давайте перепишем бэкенд на микросервисы.",
            },
            self.data_dir,
        )
        self.assertEqual(rc, 0)
        self.assertIn("DEVIL'S ADVOCATE MODE", out["injectSteps"][0]["systemMessage"]["systemMessage"])

        # Complete bypass when all toggles are OFF
        core.save_settings(
            {
                "anti_sycophancy_mode": "off",
                "epistemic_symmetry": False,
                "verify_before_edit_gate": False,
                "devils_advocate_mode": False,
                "force_copyable_file_paths": False,
                "inject_file_path_footer": False,
                "auto_track_file_deck": False,
            },
            data_dir=self.data_dir,
        )
        core.reset_metrics(data_dir=self.data_dir)
        _write_transcript(
            self.transcript_path,
            [{"type": "PLANNER_RESPONSE", "content": "Вы абсолютно правы! См. [f](file:///C:/Work/Demo/off.pdf)"}],
        )
        cid = "conv-all-off"
        _, o1, _, _ = _run_hook(
            {"hookEventName": "PreInvocation", "conversationId": cid, "lastUserInput": "Ты ошибся, там 30 а не 34!"},
            self.data_dir,
        )
        _, o2, _, _ = _run_hook(
            {"hookEventName": "PreToolUse", "conversationId": cid, "toolCall": {"name": "edit_file", "args": {"Path": r"C:\Work\Demo\off.pdf"}}},
            self.data_dir,
        )
        _, o3, _, _ = _run_hook(
            {"hookEventName": "PostInvocation", "conversationId": cid, "transcriptPath": str(self.transcript_path)},
            self.data_dir,
        )
        _, o4, _, _ = _run_hook(
            {
                "hookEventName": "Stop",
                "conversationId": cid,
                "transcriptPath": str(self.transcript_path),
                "terminationReason": "NO_TOOL_CALL",
                "continuationActive": False,
            },
            self.data_dir,
        )
        self.assertEqual(o1, {})
        self.assertEqual(o2, {"decision": "allow"})
        self.assertEqual(o3, {})
        self.assertEqual(o4, {})
        m = core.load_metrics(data_dir=self.data_dir)
        self.assertEqual(m["pushbacks_detected"], 0)
        self.assertEqual(m["sycophancy_caught"], 0)
        self.assertEqual(m["contrarianism_caught"], 0)
        self.assertEqual(m["file_footers_injected"], 0)

    def test_08_post_invocation_default_off_opt_in_compact_and_present_files_suppression(self) -> None:
        conv_id = "conv-footer-v2"
        _write_transcript(
            self.transcript_path,
            [
                {
                    "type": "PLANNER_RESPONSE",
                    "content": "Готово! [отчёт](file:///C:/Users/Example/Docs/%D0%BE%D1%82%D1%87%D1%91%D1%82.pdf)",
                }
            ],
        )

        # Default v2: inject_file_path_footer is False -> tracks file deck, emits {} (no wall-of-paths!)
        rc_def, out_def, _, _ = _run_hook(
            {
                "hookEventName": "PostInvocation",
                "conversationId": conv_id,
                "transcriptPath": str(self.transcript_path),
            },
            self.data_dir,
        )
        self.assertEqual(rc_def, 0)
        self.assertEqual(out_def, {})
        self.assertTrue(
            any(it["path"] == r"C:\Users\Example\Docs\отчёт.pdf" for it in core.load_recent_files(data_dir=self.data_dir))
        )

        # Opt-in ON: 1 missing file -> single ultra-compact line `Путь: \`...\``
        core.save_settings({"inject_file_path_footer": True}, data_dir=self.data_dir)
        rc_on, out_on, _, _ = _run_hook(
            {
                "hookEventName": "PostInvocation",
                "conversationId": conv_id,
                "transcriptPath": str(self.transcript_path),
            },
            self.data_dir,
        )
        self.assertEqual(rc_on, 0)
        sm = out_on["injectSteps"][0]["systemMessage"]
        self.assertEqual(sm["systemMessage"], "")
        self.assertEqual(sm["metadata"]["user_markdown"], r"Путь: `C:\Users\Example\Docs\отчёт.pdf`")

        # 2nd PostInvocation on same line_idx -> dedup returns {}
        rc_dup, out_dup, _, _ = _run_hook(
            {
                "hookEventName": "PostInvocation",
                "conversationId": conv_id,
                "transcriptPath": str(self.transcript_path),
            },
            self.data_dir,
        )
        self.assertEqual(rc_dup, 0)
        self.assertEqual(out_dup, {})

        # present_files suppression: path passed to present_files in PostToolUse is suppressed in footer!
        conv_sup = "conv-footer-suppress"
        _run_hook(
            {
                "hookEventName": "PreInvocation",
                "conversationId": conv_sup,
                "lastUserInput": "Покажи отчёты.",
            },
            self.data_dir,
        )
        _run_hook(
            {
                "hookEventName": "PostToolUse",
                "conversationId": conv_sup,
                "toolCall": {
                    "name": "agy-harness-kit_harness__present_files",
                    "args": {
                        "items": [{"path": r"C:\Work\Demo\already_presented.docx", "title": "Отчёт"}],
                    },
                },
            },
            self.data_dir,
        )
        _write_transcript(
            self.transcript_path,
            [
                {
                    "type": "PLANNER_RESPONSE",
                    "content": (
                        "См. [отчёт](file:///C:/Work/Demo/already_presented.docx) "
                        "и [дополнение](file:///C:/Work/Demo/extra.pdf)."
                    ),
                }
            ],
        )
        rc_s, out_s, _, _ = _run_hook(
            {
                "hookEventName": "PostInvocation",
                "conversationId": conv_sup,
                "transcriptPath": str(self.transcript_path),
            },
            self.data_dir,
        )
        self.assertEqual(rc_s, 0)
        md_s = out_s["injectSteps"][0]["systemMessage"]["metadata"]["user_markdown"]
        self.assertNotIn("already_presented.docx", md_s)
        self.assertEqual(md_s, r"Путь: `C:\Work\Demo\extra.pdf`")

        # Overflow cap (>5 paths -> 5 bullets + overflow line)
        conv_ov = "conv-footer-overflow"
        links = " ".join(f"[f{i}](file:///C:/Work/Demo/f{i}.pdf)" for i in range(1, 8))
        _write_transcript(self.transcript_path, [{"type": "PLANNER_RESPONSE", "content": links}])
        rc_ov, out_ov, _, _ = _run_hook(
            {
                "hookEventName": "PostInvocation",
                "conversationId": conv_ov,
                "transcriptPath": str(self.transcript_path),
            },
            self.data_dir,
        )
        self.assertEqual(rc_ov, 0)
        md_ov = out_ov["injectSteps"][0]["systemMessage"]["metadata"]["user_markdown"]
        self.assertIn("Пути:", md_ov)
        self.assertIn(r"- `C:\Work\Demo\f5.pdf`", md_ov)
        self.assertNotIn(r"f6.pdf", md_ov)
        self.assertIn("… ещё 2 в панели Harness & Files", md_ov)

    def test_09_post_tool_use_tracks_files_and_verification_counter(self) -> None:
        conv_id = "conv-deck-v2"
        for tool_name, path_val in (
            ("write_file", r"C:\Work\Demo\new_script.bat"),
            ("edit_file", r"C:\Work\Demo\notes.md"),
            ("read_file", r"C:\Work\Demo\spec.pdf"),
            ("run_command", ""),
        ):
            args = {"Path": path_val} if path_val else {"CommandLine": "echo check"}
            rc, out, _, _ = _run_hook(
                {
                    "hookEventName": "PostToolUse",
                    "conversationId": conv_id,
                    "toolCall": {"name": tool_name, "args": args},
                },
                self.data_dir,
            )
            self.assertEqual(rc, 0)
            self.assertEqual(out, {})

        self.assertEqual(core.load_turn_state(conv_id, data_dir=self.data_dir)["verification_tools_run"], 2)
        by_path = {it["path"]: it for it in core.load_recent_files(data_dir=self.data_dir)}
        self.assertEqual(by_path[r"C:\Work\Demo\new_script.bat"]["source"], "tool_write")
        self.assertEqual(by_path[r"C:\Work\Demo\notes.md"]["source"], "tool_edit")
        self.assertEqual(by_path[r"C:\Work\Demo\spec.pdf"]["source"], "tool_read")

    def test_10_fail_open_on_malformed_empty_and_unknown_inputs(self) -> None:
        for bad_input in ("", "   ", "{not valid json", "[1, 2, 3]"):
            rc, out, _, _ = _run_hook(bad_input, self.data_dir)
            self.assertEqual(rc, 0)
            self.assertEqual(out, {})

        rc, out, _, _ = _run_hook(
            {"hookEventName": "UnknownFutureEvent", "conversationId": "c-unk"},
            self.data_dir,
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out, {})

    def test_11_16_process_parallel_hook_concurrency_stress(self) -> None:
        """Spawn 16 concurrent `python -S scripts/hook_runner.py` processes on shared PLUGIN_DATA."""
        conv_id = "conv-stress-16"
        workers = 16

        def _worker(idx: int) -> tuple[int, dict[str, object], str]:
            rc, out, _ms, err = _run_hook(
                {
                    "hookEventName": "PostToolUse",
                    "conversationId": conv_id,
                    "toolCall": {
                        "name": "read_file",
                        "args": {"Path": rf"C:\Work\Demo\stress_{idx:02d}.py"},
                    },
                },
                self.data_dir,
            )
            return rc, out, err

        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(_worker, range(workers)))

        for idx, (rc, out, err) in enumerate(results):
            self.assertEqual(rc, 0, f"Worker {idx} crashed: {err}")
            self.assertEqual(out, {}, f"Worker {idx} unexpected stdout: {out}")

        recent = core.load_recent_files(data_dir=self.data_dir)
        tracked_paths = {it["path"] for it in recent}
        self.assertEqual(len(tracked_paths), workers, f"Expected {workers} tracked files, got {len(tracked_paths)}")

        state = core.load_turn_state(conv_id, data_dir=self.data_dir)
        if hasattr(core, "update_turn_state"):
            self.assertEqual(
                state["verification_tools_run"],
                workers,
                f"Expected exact atomic count {workers}, got {state['verification_tools_run']}",
            )
        else:
            self.assertGreaterEqual(int(state["verification_tools_run"]), 1)

        # Verify zero leftover temp files
        leftover_tmps = list(self.data_dir.rglob("*.tmp"))
        self.assertEqual(leftover_tmps, [], f"Leftover temp files: {leftover_tmps}")

    def test_12_hook_latency_fast_and_non_blocking(self) -> None:
        core.save_settings({"anti_sycophancy_mode": "strict", "verify_before_edit_gate": True}, data_dir=self.data_dir)
        cpu0 = time.process_time()
        res_pre = hook_runner.handle_event(
            {
                "hookEventName": "PreInvocation",
                "conversationId": "conv-perf",
                "lastUserInput": "Нет, там не 34 видео, а 30! Ты ошибся!",
            },
            data_dir=self.data_dir,
        )
        res_deny = hook_runner.handle_event(
            {
                "hookEventName": "PreToolUse",
                "conversationId": "conv-perf",
                "toolCall": {"name": "edit_file", "args": {"Path": r"C:\Work\Demo\a.txt"}},
            },
            data_dir=self.data_dir,
        )
        t_fast0 = time.perf_counter()
        res_run = hook_runner.handle_event(
            {
                "hookEventName": "PreToolUse",
                "conversationId": "conv-perf",
                "toolCall": {"name": "run_command", "args": {"CommandLine": "echo ok"}},
            },
            data_dir=self.data_dir,
        )
        res_stop = hook_runner.handle_event(
            {
                "hookEventName": "Stop",
                "conversationId": "conv-perf",
                "continuationActive": True,
                "terminationReason": "NO_TOOL_CALL",
            },
            data_dir=self.data_dir,
        )
        fast_wall_ms = (time.perf_counter() - t_fast0) * 1000.0
        cpu_ms = (time.process_time() - cpu0) * 1000.0

        self.assertIn("injectSteps", res_pre)
        self.assertEqual(res_deny.get("decision"), "deny")
        self.assertEqual(res_run.get("decision"), "allow")
        self.assertEqual(res_stop, {})
        self.assertLess(cpu_ms, 150.0, f"3-event CPU time {cpu_ms:.1f}ms >= 150ms")
        self.assertLess(fast_wall_ms, 50.0, f"Fast-path wall time {fast_wall_ms:.1f}ms >= 50ms")

        rc, out, sub_ms, err = _run_hook(
            {
                "hookEventName": "Stop",
                "conversationId": "conv-perf",
                "continuationActive": True,
                "terminationReason": "NO_TOOL_CALL",
            },
            self.data_dir,
        )
        self.assertEqual(rc, 0, err)
        self.assertEqual(out, {})
        self.assertLess(sub_ms, 2000.0, f"Subprocess fast-path took {sub_ms:.1f}ms")


if __name__ == "__main__":
    unittest.main()
