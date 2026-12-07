"""Unit and live stdio JSON-RPC integration tests for Antigravity Harness Kit v2.0 MCP server."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

_SERVER_DIR = Path(__file__).resolve().parent
_PLUGIN_ROOT = _SERVER_DIR.parent
_SCRIPTS_DIR = _PLUGIN_ROOT / "scripts"
for _p in (str(_SCRIPTS_DIR), str(_SERVER_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import harness_core  # noqa: E402
import mcp_server  # noqa: E402
import windows_actions  # noqa: E402


def _read_win32_clipboard() -> str | None:
    if os.name != "nt":
        return None
    u32 = ctypes.WinDLL("user32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    u32.OpenClipboard.argtypes = [wintypes.HWND]
    u32.OpenClipboard.restype = wintypes.BOOL
    u32.GetClipboardData.argtypes = [wintypes.UINT]
    u32.GetClipboardData.restype = wintypes.HANDLE
    u32.CloseClipboard.argtypes = []
    u32.CloseClipboard.restype = wintypes.BOOL
    k32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    k32.GlobalLock.restype = ctypes.c_void_p
    k32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    k32.GlobalUnlock.restype = wintypes.BOOL

    if not u32.OpenClipboard(None):
        return None
    try:
        handle = u32.GetClipboardData(13)  # CF_UNICODETEXT
        if not handle:
            return None
        ptr = k32.GlobalLock(handle)
        if not ptr:
            return None
        try:
            return ctypes.wstring_at(ptr)
        finally:
            k32.GlobalUnlock(handle)
    finally:
        u32.CloseClipboard()


class _StdioMcpClient:
    """Helper spawning the real mcp_server.py over stdin/stdout pipes."""

    def __init__(
        self,
        *,
        data_dir: Path,
        plugins_dir: Path | None = None,
        app_html_override: Path | None = None,
        framing: str = "ndjson",
    ) -> None:
        self.framing = framing
        env = os.environ.copy()
        env["PLUGIN_ROOT"] = str(_PLUGIN_ROOT)
        env["PLUGIN_DATA"] = str(data_dir)
        env["PYTHONUTF8"] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        if plugins_dir is not None:
            env["AGY_PLUGINS_DIR"] = str(plugins_dir)
        else:
            env.pop("AGY_PLUGINS_DIR", None)
        if app_html_override is not None:
            env["AGY_HARNESS_APP_HTML"] = str(app_html_override)
        else:
            env.pop("AGY_HARNESS_APP_HTML", None)

        self.proc = subprocess.Popen(
            [sys.executable, str(_SERVER_DIR / "mcp_server.py")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        )

    def send_raw(self, raw_bytes: bytes) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(raw_bytes)
        self.proc.stdin.flush()

    def send(self, msg: dict[str, object]) -> None:
        body = json.dumps(msg, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if self.framing == "content-length":
            frame = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body
            self.send_raw(frame)
        else:
            self.send_raw(body + b"\n")

    def recv(self) -> dict[str, object]:
        assert self.proc.stdout is not None
        if self.framing == "content-length":
            headers: dict[bytes, bytes] = {}
            while True:
                line = self.proc.stdout.readline()
                if not line:
                    err = (
                        self.proc.stderr.read().decode("utf-8", errors="replace")
                        if self.proc.stderr
                        else ""
                    )
                    raise AssertionError(
                        f"Unexpected EOF waiting for Content-Length header; stderr={err}"
                    )
                if line in (b"\r\n", b"\n"):
                    break
                k, v = line.split(b":", 1)
                headers[k.strip().lower()] = v.strip()
            length = int(headers[b"content-length"])
            body = self.proc.stdout.read(length)
            return json.loads(body.decode("utf-8"))

        line = self.proc.stdout.readline()
        if not line:
            err = (
                self.proc.stderr.read().decode("utf-8", errors="replace")
                if self.proc.stderr
                else ""
            )
            raise AssertionError(f"Unexpected EOF waiting for JSON line; stderr={err}")
        return json.loads(line.decode("utf-8"))

    def request(
        self, req_id: int, method: str, params: dict[str, object] | None = None
    ) -> dict[str, object]:
        payload: dict[str, object] = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            payload["params"] = params
        self.send(payload)
        resp = self.recv()
        if resp.get("id") != req_id:
            raise AssertionError(f"Response id mismatch: expected {req_id}, got {resp}")
        return resp

    def close(self) -> tuple[int, str]:
        if self.proc.stdin and not self.proc.stdin.closed:
            self.proc.stdin.close()
        rc = self.proc.wait(timeout=10)
        stderr_txt = ""
        if self.proc.stderr:
            stderr_txt = self.proc.stderr.read().decode("utf-8", errors="replace")
            self.proc.stderr.close()
        if self.proc.stdout:
            self.proc.stdout.close()
        return rc, stderr_txt


class TestMcpConfigPortability(unittest.TestCase):
    def test_mcp_config_schema_and_portability(self) -> None:
        cfg_path = _PLUGIN_ROOT / "mcp_config.json"
        self.assertTrue(cfg_path.is_file(), "mcp_config.json must exist")
        raw = cfg_path.read_text(encoding="utf-8")
        data = json.loads(raw)

        self.assertIn("mcpServers", data)
        self.assertIn("harness", data["mcpServers"])
        harness = data["mcpServers"]["harness"]
        self.assertEqual(harness["command"], "python")
        self.assertEqual(harness["args"], ["${PLUGIN_ROOT}/server/mcp_server.py"])
        self.assertEqual(harness["env"]["PLUGIN_ROOT"], "${PLUGIN_ROOT}")
        self.assertEqual(harness["env"]["PLUGIN_DATA"], "${PLUGIN_DATA}")
        self.assertEqual(harness["env"]["PYTHONUTF8"], "1")
        self.assertEqual(harness["env"]["PYTHONUNBUFFERED"], "1")

        # Zero hardcoded machine home path
        home_str = str(Path.home()).lower()
        self.assertNotIn(home_str, raw.lower())
        self.assertNotIn(home_str.replace("\\", "/"), raw.lower())


class TestWindowsActionsUnit(unittest.TestCase):
    def test_open_file_default_blocks_all_executables_and_unc(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for ext in sorted(harness_core.EXECUTABLE_EXTS):
                f = root / f"sample{ext}"
                f.write_text("echo test\n", encoding="utf-8")
                with mock.patch("os.startfile", create=True) as mocked_start:
                    res = windows_actions.open_file_default(
                        str(f), confirm_execute=False, data_dir=root
                    )
                self.assertFalse(res["ok"], f"Expected refusal for {ext}: {res}")
                self.assertTrue(
                    res.get("requires_confirm"),
                    f"Expected requires_confirm for {ext}: {res}",
                )
                mocked_start.assert_not_called()

            # Remote UNC / device / file://host/ paths must be hard-rejected (NTLM/SMB leak prevention)
            unc_samples = (
                r"\\fileserver\share\report.pdf",
                r"\\?\UNC\fileserver\share\deploy.bat",
                r"\\.\pipe\malicious",
                "file://evilhost/share/deploy.bat",
            )
            for unc in unc_samples:
                for confirm_flag in (False, True):
                    with mock.patch("os.startfile", create=True) as mocked_start:
                        res_unc = windows_actions.open_file_default(
                            unc, confirm_execute=confirm_flag, data_dir=root
                        )
                    self.assertFalse(res_unc["ok"], f"UNC open_default leaked: {unc}")
                    mocked_start.assert_not_called()

                    with mock.patch("subprocess.Popen") as mocked_popen:
                        res_unc_run = windows_actions.run_script_confirmed(
                            unc, confirm_execute=confirm_flag, data_dir=root
                        )
                    self.assertFalse(res_unc_run["ok"], f"UNC run_script leaked: {unc}")
                    mocked_popen.assert_not_called()

                with mock.patch("subprocess.Popen") as mocked_popen:
                    res_unc_rev = windows_actions.reveal_in_explorer(unc)
                self.assertFalse(res_unc_rev["ok"], f"UNC reveal leaked: {unc}")
                mocked_popen.assert_not_called()

    def test_open_file_default_allows_document_and_confirmed_script(self) -> None:
        if os.name != "nt":
            self.skipTest("Windows-only test")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            doc = root / "report.pdf"
            doc.write_bytes(b"%PDF-1.4\n")
            bat = root / "build.bat"
            bat.write_text("@echo off\necho hi\n", encoding="utf-8")

            with mock.patch("os.startfile", create=True) as mocked_start:
                r_doc = windows_actions.open_file_default(
                    str(doc), confirm_execute=False, data_dir=root
                )
                self.assertTrue(r_doc["ok"], r_doc)
                mocked_start.assert_called_once_with(os.path.normpath(str(doc.resolve())))

            with mock.patch("os.startfile", create=True) as mocked_start:
                r_bat = windows_actions.open_file_default(
                    str(bat), confirm_execute=True, data_dir=root
                )
                self.assertTrue(r_bat["ok"], r_bat)
                mocked_start.assert_called_once_with(os.path.normpath(str(bat.resolve())))

    def test_run_script_confirmed_quoting_spaces_and_special_chars(self) -> None:
        if os.name != "nt":
            self.skipTest("Windows-only test")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "My Scripts (1) & Test"
            root.mkdir()
            bat = root / "run task (1).bat"
            bat.write_text("@echo off\r\necho BAT_OK_QUOTED\r\n", encoding="utf-8")
            py_script = root / "run task (1).py"
            py_script.write_text('print("PY_OK_QUOTED")\n', encoding="utf-8")
            ps1 = root / "task.ps1"
            ps1.write_text("Write-Host 'ok'\n", encoding="utf-8")

            with mock.patch("subprocess.Popen") as mocked_popen:
                r_block = windows_actions.run_script_confirmed(
                    str(bat), confirm_execute=False, data_dir=root
                )
                self.assertFalse(r_block["ok"])
                self.assertTrue(r_block.get("requires_confirm"))
                mocked_popen.assert_not_called()

            with mock.patch("subprocess.Popen") as mocked_popen:
                r_bat = windows_actions.run_script_confirmed(
                    str(bat), confirm_execute=True, data_dir=root
                )
                self.assertTrue(r_bat["ok"], r_bat)
                cmd_str = mocked_popen.call_args.args[0]
                kwargs = mocked_popen.call_args.kwargs
                self.assertIsInstance(cmd_str, str)
                self.assertIn("/s /k", cmd_str)
                self.assertEqual(kwargs["cwd"], os.path.normpath(str(root.resolve())))
                self.assertTrue(kwargs["creationflags"] & subprocess.CREATE_NEW_CONSOLE)
            # Live-verify cmd.exe /s /c with identical quoting executes cleanly (BUG-05)
            live_cmd = cmd_str.replace("/s /k", "/s /c", 1)
            live_res = subprocess.run(live_cmd, capture_output=True, text=True, timeout=10)
            self.assertEqual(live_res.returncode, 0, live_res.stderr)
            self.assertIn("BAT_OK_QUOTED", live_res.stdout)

            with mock.patch("subprocess.Popen") as mocked_popen:
                r_py = windows_actions.run_script_confirmed(
                    str(py_script), confirm_execute=True, data_dir=root
                )
                self.assertTrue(r_py["ok"], r_py)
                cmd_str = mocked_popen.call_args.args[0]
                self.assertIsInstance(cmd_str, str)
                self.assertIn("/s /k", cmd_str)
            live_cmd = cmd_str.replace("/s /k", "/s /c", 1)
            live_res = subprocess.run(live_cmd, capture_output=True, text=True, timeout=10)
            self.assertEqual(live_res.returncode, 0, live_res.stderr)
            self.assertIn("PY_OK_QUOTED", live_res.stdout)

            with mock.patch("subprocess.Popen") as mocked_popen:
                r_ps1 = windows_actions.run_script_confirmed(
                    str(ps1), confirm_execute=True, data_dir=root
                )
                self.assertTrue(r_ps1["ok"], r_ps1)
                argv = mocked_popen.call_args.args[0]
                self.assertIn("-NoExit", argv)
                self.assertIn("-File", argv)
                # Must never bypass PowerShell ExecutionPolicy
                self.assertNotIn("Bypass", argv)

    def test_reveal_open_folder_edit_and_oserror_safety(self) -> None:
        if os.name != "nt":
            self.skipTest("Windows-only test")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            spaced_dir = root / "Папка с пробелами"
            spaced_dir.mkdir()
            script = spaced_dir / "hello world.bat"
            script.write_text("echo hello\n", encoding="utf-8")

            r_missing = windows_actions.reveal_in_explorer(str(root / "missing.txt"))
            self.assertFalse(r_missing["ok"])

            with mock.patch("subprocess.Popen") as mocked_popen:
                r_rev = windows_actions.reveal_in_explorer(str(script))
                self.assertTrue(r_rev["ok"], r_rev)
                argv = mocked_popen.call_args.args[0]
                self.assertIsInstance(argv, list)
                self.assertTrue(argv[0].lower().endswith("explorer.exe"))
                self.assertEqual(argv[1], "/select,")
                self.assertEqual(argv[2], os.path.normpath(str(script.resolve())))
                self.assertFalse(mocked_popen.call_args.kwargs.get("shell", False))

            with mock.patch("subprocess.Popen") as mocked_popen:
                r_fld = windows_actions.open_folder(str(script))
                self.assertTrue(r_fld["ok"], r_fld)
                argv = mocked_popen.call_args.args[0]
                self.assertEqual(argv[1], os.path.normpath(str(spaced_dir.resolve())))

            with mock.patch("subprocess.Popen") as mocked_popen:
                r_ed = windows_actions.edit_in_editor(str(script))
                self.assertTrue(r_ed["ok"], r_ed)
                argv = mocked_popen.call_args.args[0]
                self.assertTrue(argv[0].lower().endswith("notepad.exe"))
                self.assertEqual(argv[1], os.path.normpath(str(script.resolve())))

            r_ed_dir = windows_actions.edit_in_editor(str(root))
            self.assertFalse(r_ed_dir["ok"])

            # Disconnected drive / OSError on stat must fail gracefully without unhandled exception
            with mock.patch.object(Path, "exists", side_effect=OSError("Device not ready")):
                r_err = windows_actions.reveal_in_explorer(r"Z:\offline\file.txt")
                self.assertFalse(r_err["ok"])

    def test_copy_to_clipboard_cyrillic_roundtrip(self) -> None:
        if os.name != "nt":
            self.skipTest("Windows-only test")
        original = _read_win32_clipboard()
        sample = r"C:\Тестовая папка\Отчёт 2026 — Проверка\файл_№1.pdf"
        try:
            res = windows_actions.copy_to_clipboard(sample)
            self.assertTrue(res["ok"], res)
            self.assertEqual(_read_win32_clipboard(), sample)
        finally:
            if original is not None:
                windows_actions.copy_to_clipboard(original)

    def test_export_settings_preset_sanitized_and_readonly_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            plugin_root = root / "plugin"
            data_dir = root / "data"
            harness_core.save_settings(
                {"anti_sycophancy_mode": "balanced", "devils_advocate_mode": True},
                data_dir=data_dir,
            )
            res = windows_actions.export_settings_preset_action(
                plugin_root=plugin_root,
                data_dir=data_dir,
                write_to_plugin_defaults=True,
                copy_json_to_clipboard=False,
            )
            self.assertTrue(res["ok"], res)
            preset_file = plugin_root / "defaults" / "settings.preset.json"
            self.assertTrue(preset_file.is_file())
            saved = json.loads(preset_file.read_text(encoding="utf-8"))
            self.assertEqual(saved["schema_version"], 2)
            self.assertEqual(saved["anti_sycophancy_mode"], "balanced")
            self.assertTrue(saved["devils_advocate_mode"])
            # Strictly allowlisted keys only (0 personal paths or history)
            self.assertNotIn("recent_files", saved)
            self.assertNotIn("conversation_id", saved)

            # Read-only / OSError fallback still returns sanitized preset dict cleanly
            with mock.patch.object(
                windows_actions, "_atomic_write_json_ntfs", side_effect=PermissionError("Read-only")
            ):
                with mock.patch.object(windows_actions, "_harness_core", None):
                    res_ro = windows_actions.export_settings_preset_action(
                        plugin_root=plugin_root,
                        data_dir=data_dir,
                        write_to_plugin_defaults=True,
                    )
            self.assertFalse(res_ro["ok"])
            self.assertEqual(res_ro["preset"]["schema_version"], 2)

    def test_inspect_agy_health_budget_jsonc_filters_and_zero_secret_leak(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            # Fake sensitive sibling config.json that MUST NEVER be read
            (base / "config.json").write_text(
                json.dumps({"apiKey": "SUPER_SECRET_CONFIG_TOKEN_99999"}),
                encoding="utf-8",
            )
            plugins_dir = base / "plugins"
            p1 = plugins_dir / "alpha-kit"
            (p1 / "rules").mkdir(parents=True)
            # JSONC plugin.json with comments & trailing comma
            (p1 / "plugin.json").write_text(
                '{\n  // JSONC comment\n  "name": "alpha-kit",\n  "displayName": "Alpha Kit",\n}\n',
                encoding="utf-8",
            )
            (p1 / "rules" / "AGENTS.md").write_text("A" * 2400, encoding="utf-8")
            # Cursor .mdc duplicate & model_decision rule MUST NOT inflate always-on token total
            (p1 / "rules" / "cursor_dup.mdc").write_text("M" * 4000, encoding="utf-8")
            (p1 / "rules" / "lazy.md").write_text(
                "---\ntrigger: model_decision\ndescription: lazy\n---\n" + ("L" * 4000),
                encoding="utf-8",
            )
            (p1 / "hooks.json").write_text(
                json.dumps(
                    {
                        "alpha-guard": {
                            "PreInvocation": [{"type": "command", "command": "python -S a.py"}],
                            "PreToolUse": [
                                {
                                    "matcher": "edit_file",
                                    "hooks": [
                                        {"type": "command", "command": "python -S a.py"},
                                        {"type": "command", "command": "python -S b.py"},
                                    ],
                                }
                            ],
                        }
                    }
                ),
                encoding="utf-8",
            )
            (p1 / "mcp_config.json").write_text(
                json.dumps(
                    {
                        "mcpServers": {
                            "srv1": {
                                "command": "python",
                                "args": ["s.py"],
                                "env": {"API_SECRET": "DO_NOT_LEAK_MCP_SECRET_88888"},
                            },
                            "srv2": {"serverUrl": "https://example.invalid/mcp"},
                        }
                    }
                ),
                encoding="utf-8",
            )

            # Disabled plugin MUST be skipped
            p_disabled = plugins_dir / "disabled-kit"
            (p_disabled / "rules").mkdir(parents=True)
            (p_disabled / "plugin.json").write_text(
                json.dumps({"name": "disabled-kit", "disabled": True}),
                encoding="utf-8",
            )
            (p_disabled / "rules" / "AGENTS.md").write_text("D" * 8000, encoding="utf-8")

            health = windows_actions.inspect_agy_health(plugins_dir=plugins_dir)
            self.assertEqual(health["rules_budget_limit"], 20000)
            self.assertEqual(health["rules_estimated_tokens"], 600)
            self.assertEqual(health["hooks_count"], 3)
            self.assertEqual(health["mcp_servers_count"], 2)
            self.assertEqual(len(health["plugins"]), 1)
            self.assertTrue(health["plugins"][0]["hasHooks"])
            self.assertTrue(health["plugins"][0]["hasMcp"])
            self.assertTrue(health["plugins"][0]["hasRules"])
            self.assertGreaterEqual(len(health["recommendations"]), 1)

            serialized = json.dumps(health, ensure_ascii=False)
            self.assertNotIn("SUPER_SECRET_CONFIG_TOKEN_99999", serialized)
            self.assertNotIn("DO_NOT_LEAK_MCP_SECRET_88888", serialized)

            # Multi-clone ANTIGRAVITY_GEMINI_DIR default resolution
            with mock.patch.dict(
                os.environ,
                {"ANTIGRAVITY_GEMINI_DIR": str(base), "ANTIGRAVITY_CONFIG_REL_DIR": "."},
                clear=False,
            ):
                os.environ.pop("AGY_PLUGINS_DIR", None)
                resolved_dir = windows_actions._resolve_default_plugins_dir()
                self.assertEqual(resolved_dir.resolve(), plugins_dir.resolve())

            # Budget overflow triggers high-priority Russian recommendation
            (p1 / "rules" / "HUGE.md").write_text("X" * 84000, encoding="utf-8")
            health_over = windows_actions.inspect_agy_health(plugins_dir=plugins_dir)
            self.assertGreater(health_over["rules_estimated_tokens"], 20000)
            self.assertTrue(any(r["priority"] == "high" for r in health_over["recommendations"]))


class TestMcpServerLiveStdio(unittest.TestCase):
    def test_full_ndjson_v2_protocol_and_tools_e2e(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            data_dir = root / "data"
            plugins_dir = root / "plugins"
            sample_plugin = plugins_dir / "sample-plugin"
            (sample_plugin / "rules").mkdir(parents=True)
            (sample_plugin / "plugin.json").write_text(
                json.dumps({"name": "sample-plugin", "displayName": "Sample Plugin"}),
                encoding="utf-8",
            )
            (sample_plugin / "rules" / "AGENTS.md").write_text(
                "# Rule\nKeep it concise.\n", encoding="utf-8"
            )

            sample_doc = root / "Отчёт 2026.pdf"
            sample_doc.write_bytes(b"%PDF-1.4\n")
            sample_bat = root / "deploy.bat"
            sample_bat.write_text("@echo off\necho deploy\n", encoding="utf-8")
            sample_ps1 = root / "check.ps1"
            sample_ps1.write_text("Write-Host 'check'\n", encoding="utf-8")
            extra_files = []
            for idx in range(5):
                ef = root / f"item_{idx}.md"
                ef.write_text(f"# Item {idx}\n", encoding="utf-8")
                extra_files.append(ef)

            client = _StdioMcpClient(data_dir=data_dir, plugins_dir=plugins_dir, framing="ndjson")
            try:
                # 1. initialize (with UTF-8 BOM prefix to verify BOM resilience!)
                init_body = json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "initialize",
                        "params": {
                            "protocolVersion": "2025-03-26",
                            "capabilities": {},
                            "clientInfo": {"name": "test-suite", "version": "2.0.0"},
                        },
                    }
                ).encode("utf-8")
                client.send_raw(b"\xef\xbb\xbf" + init_body + b"\n")
                r_init = client.recv()
                res_init = r_init["result"]
                self.assertEqual(res_init["protocolVersion"], "2025-03-26")
                self.assertEqual(res_init["capabilities"], {"tools": {}, "resources": {}})
                self.assertEqual(res_init["serverInfo"]["name"], "agy-harness-kit-harness")
                self.assertEqual(res_init["serverInfo"]["version"], "2.0.0")

                # 2. notifications/initialized (must produce NO response)
                client.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

                # 3. ping
                r_ping = client.request(2, "ping")
                self.assertEqual(r_ping["result"], {})

                # 4. resources/list & resources/read
                r_rlist = client.request(3, "resources/list", {})
                resources = r_rlist["result"]["resources"]
                self.assertEqual(len(resources), 1)
                self.assertEqual(resources[0]["uri"], "ui://agy-harness/app.html")
                self.assertEqual(resources[0]["mimeType"], "text/html;profile=mcp-app")
                self.assertEqual(resources[0]["_meta"], {"ui": {"prefersBorder": False}})

                r_rread = client.request(4, "resources/read", {"uri": "ui://agy-harness/app.html"})
                c0 = r_rread["result"]["contents"][0]
                self.assertEqual(c0["mimeType"], "text/html;profile=mcp-app")
                self.assertEqual(c0["_meta"], {"ui": {"prefersBorder": False}})
                self.assertIn("<html", c0["text"].lower())
                self.assertLess(len(c0["text"].encode("utf-8")), 10 * 1024 * 1024)

                # Unknown resource -> -32002
                r_r404 = client.request(5, "resources/read", {"uri": "ui://agy-harness/missing.html"})
                self.assertEqual(r_r404["error"]["code"], -32002)

                # 5. tools/list -> all 8 v2.0 tools
                r_tlist = client.request(6, "tools/list", {})
                tools = {t["name"]: t for t in r_tlist["result"]["tools"]}
                expected_names = {
                    "open_harness_studio",
                    "present_files",
                    "app_get_state",
                    "app_update_settings",
                    "app_reset_metrics",
                    "app_file_action",
                    "app_add_file",
                    "app_export_preset",
                }
                self.assertEqual(set(tools.keys()), expected_names)

                studio = tools["open_harness_studio"]
                self.assertEqual(studio["_meta"]["ui"]["resourceUri"], "ui://agy-harness/app.html")
                self.assertEqual(
                    studio["_meta"]["com.google.antigravity/ui"]["entrypoints"],
                    [
                        {"type": "aux_pane", "title": "Harness & Files"},
                        {"type": "global", "title": "Harness Kit"},
                    ],
                )
                self.assertNotIn("required", studio["inputSchema"])

                present = tools["present_files"]
                self.assertEqual(present["_meta"]["ui"]["resourceUri"], "ui://agy-harness/app.html")
                self.assertNotIn("required", present["inputSchema"])
                self.assertIn("items", present["inputSchema"]["properties"])
                self.assertIn("paths", present["inputSchema"]["properties"])
                self.assertIn("layout", present["inputSchema"]["properties"])

                for app_tool in (
                    "app_get_state",
                    "app_update_settings",
                    "app_reset_metrics",
                    "app_file_action",
                    "app_add_file",
                    "app_export_preset",
                ):
                    self.assertEqual(tools[app_tool]["_meta"]["ui"]["visibility"], ["app"])

                # 6. open_harness_studio with {} -> surfaceMode="studio"
                r_studio = client.request(
                    7, "tools/call", {"name": "open_harness_studio", "arguments": {}}
                )
                self.assertFalse(r_studio["result"]["isError"])
                sc_studio = r_studio["result"]["structuredContent"]
                self.assertEqual(sc_studio["activeTab"], "toggles")
                self.assertEqual(sc_studio["surfaceMode"], "studio")
                self.assertEqual(sc_studio["health"]["rules_budget_limit"], 20000)

                # 7. Contextual present_files with rich `items` + legacy `paths` merge/dedup
                r_ctx = client.request(
                    8,
                    "tools/call",
                    {
                        "name": "present_files",
                        "arguments": {
                            "title": "Материалы релиза",
                            "items": [
                                {
                                    "path": str(sample_doc),
                                    "title": "Итоговый отчёт",
                                    "role": "Сводка KPI за квартал",
                                    "group": "Отчёты",
                                },
                                {
                                    "path": str(sample_bat),
                                    "title": "deploy.bat",  # equals name -> must clear to ""
                                    "role": "Скрипт сборки (открывать в редакторе)",
                                    "group": "Скрипты",
                                },
                            ],
                            "paths": [str(sample_doc), str(sample_ps1)],
                        },
                    },
                )
                self.assertFalse(r_ctx["result"]["isError"])
                sc_ctx = r_ctx["result"]["structuredContent"]
                self.assertEqual(sc_ctx["activeTab"], "files")
                self.assertEqual(sc_ctx["surfaceMode"], "inline")
                self.assertEqual(sc_ctx["layout"], "inline")
                self.assertEqual(sc_ctx["title"], "Материалы релиза")
                self.assertEqual(len(sc_ctx["focusedPaths"]), 3)
                self.assertEqual(len(sc_ctx["focusedItems"]), 3)
                fi0, fi1, fi2 = sc_ctx["focusedItems"]
                self.assertEqual(fi0["title"], "Итоговый отчёт")
                self.assertEqual(fi0["role"], "Сводка KPI за квартал")
                self.assertEqual(fi0["group"], "Отчёты")
                # Redundant title==name cleared to ""
                self.assertEqual(fi1["title"], "")
                self.assertEqual(fi1["role"], "Скрипт сборки (открывать в редакторе)")
                self.assertEqual(fi1["group"], "Скрипты")
                self.assertEqual(fi2["name"], "check.ps1")
                # Grouped plain-text content fallback (>= 2 distinct groups)
                content_text = r_ctx["result"]["content"][0]["text"]
                self.assertIn("**Отчёты**", content_text)
                self.assertIn("**Скрипты**", content_text)
                self.assertIn("file:///", content_text)

                # 8. present_files with 5 items -> auto layout="compact", surfaceMode="inline"
                r_compact = client.request(
                    9,
                    "tools/call",
                    {
                        "name": "present_files",
                        "arguments": {"paths": [str(f) for f in extra_files]},
                    },
                )
                sc_compact = r_compact["result"]["structuredContent"]
                self.assertEqual(sc_compact["layout"], "compact")
                self.assertEqual(sc_compact["surfaceMode"], "inline")
                self.assertEqual(len(sc_compact["focusedItems"]), 5)

                # 9. present_files with layout="deck" -> surfaceMode="studio"
                r_deck = client.request(
                    10,
                    "tools/call",
                    {
                        "name": "present_files",
                        "arguments": {"paths": [str(sample_doc)], "layout": "deck"},
                    },
                )
                sc_deck = r_deck["result"]["structuredContent"]
                self.assertEqual(sc_deck["layout"], "deck")
                self.assertEqual(sc_deck["surfaceMode"], "studio")

                # 10. app_update_settings + app_export_preset (dry-run without modifying repo preset)
                r_upd = client.request(
                    11,
                    "tools/call",
                    {
                        "name": "app_update_settings",
                        "arguments": {
                            "patch": {
                                "anti_sycophancy_mode": "balanced",
                                "devils_advocate_mode": True,
                            }
                        },
                    },
                )
                self.assertTrue(r_upd["result"]["structuredContent"]["ok"])

                r_exp = client.request(
                    12,
                    "tools/call",
                    {
                        "name": "app_export_preset",
                        "arguments": {
                            "write_to_plugin_defaults": False,
                            "copy_to_clipboard": False,
                        },
                    },
                )
                sc_exp = r_exp["result"]["structuredContent"]
                self.assertTrue(sc_exp["ok"])
                self.assertEqual(sc_exp["preset"]["schema_version"], 2)
                self.assertEqual(sc_exp["preset"]["anti_sycophancy_mode"], "balanced")
                self.assertTrue(sc_exp["preset"]["devils_advocate_mode"])

                # 11. app_file_action safety blocks (.bat, .ps1, UNC)
                r_block_open = client.request(
                    13,
                    "tools/call",
                    {
                        "name": "app_file_action",
                        "arguments": {
                            "action": "open_default",
                            "path": str(sample_bat),
                            "confirm_execute": False,
                        },
                    },
                )
                sc_block = r_block_open["result"]["structuredContent"]
                self.assertFalse(sc_block["ok"])
                self.assertTrue(sc_block["requires_confirm"])

                r_block_unc = client.request(
                    14,
                    "tools/call",
                    {
                        "name": "app_file_action",
                        "arguments": {
                            "action": "run_script",
                            "path": r"\\evilhost\share\run.bat",
                            "confirm_execute": True,
                        },
                    },
                )
                self.assertFalse(r_block_unc["result"]["structuredContent"]["ok"])

                # 12. app_add_file + pin + clear_unpinned + app_get_state + app_reset_metrics
                r_add = client.request(
                    15,
                    "tools/call",
                    {
                        "name": "app_add_file",
                        "arguments": {
                            "path": str(sample_ps1),
                            "title": "Проверка окружения",
                            "role": "Диагностика PowerShell",
                        },
                    },
                )
                self.assertTrue(r_add["result"]["structuredContent"]["ok"])
                ps1_item = next(
                    it
                    for it in r_add["result"]["structuredContent"]["files"]
                    if it["name"] == "check.ps1"
                )
                r_pin = client.request(
                    16,
                    "tools/call",
                    {"name": "app_file_action", "arguments": {"action": "pin", "file_id": ps1_item["id"]}},
                )
                self.assertTrue(r_pin["result"]["structuredContent"]["ok"])

                r_clear = client.request(
                    17,
                    "tools/call",
                    {"name": "app_file_action", "arguments": {"action": "clear_unpinned"}},
                )
                remaining = r_clear["result"]["structuredContent"]["files"]
                self.assertEqual(len(remaining), 1)
                self.assertEqual(remaining[0]["id"], ps1_item["id"])

                r_state = client.request(
                    18, "tools/call", {"name": "app_get_state", "arguments": {"include_health": True}}
                )
                sc_state = r_state["result"]["structuredContent"]
                self.assertEqual(sc_state["settings"]["anti_sycophancy_mode"], "balanced")
                self.assertEqual(sc_state["health"]["rules_budget_limit"], 20000)

                r_reset = client.request(
                    19, "tools/call", {"name": "app_reset_metrics", "arguments": {}}
                )
                self.assertTrue(r_reset["result"]["structuredContent"]["ok"])
                self.assertEqual(r_reset["result"]["structuredContent"]["metrics"]["files_tracked"], 0)

                # 13. Protocol error resilience
                client.send_raw(b"{not-valid-json\n")
                r_parse = client.recv()
                self.assertEqual(r_parse["error"]["code"], -32700)

                r_nomethod = client.request(20, "nonexistent/method", {})
                self.assertEqual(r_nomethod["error"]["code"], -32601)

                r_notool = client.request(21, "tools/call", {"name": "no_such_tool", "arguments": {}})
                self.assertEqual(r_notool["error"]["code"], -32602)
            finally:
                rc, _stderr = client.close()
            self.assertEqual(rc, 0)

    def test_app_export_preset_writes_isolated_plugin_root(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tmp_plugin = root / "isolated_plugin"
            tmp_data = root / "isolated_data"
            srv = mcp_server.HarnessMcpServer(plugin_root=tmp_plugin, data_dir=tmp_data)
            srv.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {
                        "name": "app_update_settings",
                        "arguments": {"patch": {"anti_sycophancy_mode": "strict"}},
                    },
                }
            )
            resp = srv.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "app_export_preset",
                        "arguments": {"write_to_plugin_defaults": True},
                    },
                }
            )
            assert isinstance(resp, dict)
            sc = resp["result"]["structuredContent"]
            self.assertTrue(sc["ok"])
            preset_path = tmp_plugin / "defaults" / "settings.preset.json"
            self.assertTrue(preset_path.is_file())
            written = json.loads(preset_path.read_text(encoding="utf-8"))
            self.assertEqual(written["anti_sycophancy_mode"], "strict")
            self.assertEqual(written["schema_version"], 2)

    def test_content_length_framing_huge_header_and_broken_pipe(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            data_dir = root / "data"
            custom_html = root / "custom_app.html"
            custom_html.write_text(
                "\ufeff<!doctype html><html><body>CUSTOM_OVERRIDE_V2_OK</body></html>",
                encoding="utf-8",
            )

            client = _StdioMcpClient(
                data_dir=data_dir,
                app_html_override=custom_html,
                framing="content-length",
            )
            try:
                r_init = client.request(
                    1,
                    "initialize",
                    {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {},
                        "clientInfo": {"name": "cl", "version": "2"},
                    },
                )
                self.assertEqual(r_init["result"]["protocolVersion"], "2024-11-05")
                client.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

                r_read = client.request(2, "resources/read", {"uri": "ui://agy-harness/app.html"})
                self.assertIn("CUSTOM_OVERRIDE_V2_OK", r_read["result"]["contents"][0]["text"])

                # Huge Content-Length rejected cleanly without OOM
                client.send_raw(b"Content-Length: 999999999\r\n\r\n")
                r_huge = client.recv()
                self.assertEqual(r_huge["error"]["code"], -32700)
            finally:
                rc, _stderr = client.close()
            self.assertEqual(rc, 0)

            # BrokenPipeError on stdout exits serve_stdio cleanly with rc=0
            class _BrokenStdout(io.BytesIO):
                def write(self, b: bytes) -> int:
                    raise BrokenPipeError("Pipe closed by host")

            in_buf = io.BytesIO(b'{"jsonrpc":"2.0","id":1,"method":"ping"}\n')
            srv = mcp_server.HarnessMcpServer(plugin_root=_PLUGIN_ROOT, data_dir=data_dir)
            rc_pipe = mcp_server.serve_stdio(srv, stdin_buf=in_buf, stdout_buf=_BrokenStdout())
            self.assertEqual(rc_pipe, 0)


if __name__ == "__main__":
    unittest.main()
