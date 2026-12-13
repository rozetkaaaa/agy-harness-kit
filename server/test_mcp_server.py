"""Unit and live stdio JSON-RPC integration tests for Antigravity Harness Kit v2.1 MCP server."""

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
        card_html_override: Path | None = None,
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
        if card_html_override is not None:
            env["AGY_HARNESS_CARD_HTML"] = str(card_html_override)
        else:
            env.pop("AGY_HARNESS_CARD_HTML", None)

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

    def test_plugin_manifest_and_preset_v21(self) -> None:
        manifest_path = _PLUGIN_ROOT / "plugin.json"
        self.assertTrue(manifest_path.is_file(), "plugin.json must exist")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["name"], "agy-harness-kit")
        self.assertEqual(manifest["version"], "2.2.0")
        self.assertEqual(
            manifest["repository"], "https://github.com/rozetkaaaa/agy-harness-kit"
        )
        allowed_keys = {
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
        self.assertTrue(set(manifest.keys()).issubset(allowed_keys))

        preset_path = _PLUGIN_ROOT / "defaults" / "settings.preset.json"
        self.assertTrue(preset_path.is_file(), "defaults/settings.preset.json must exist")
        preset_raw = preset_path.read_text(encoding="utf-8")
        preset = json.loads(preset_raw)
        self.assertEqual(preset["schema_version"], 2)
        self.assertTrue(preset["auto_check_updates"])
        self.assertFalse(preset["auto_install_updates"])
        self.assertNotIn(str(Path.home()).lower(), preset_raw.lower())


class TestWindowsActionsUnit(unittest.TestCase):
    def test_open_file_default_blocks_all_executables_and_unc(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for ext in sorted(harness_core.EXECUTABLE_EXTS):
                f = root / f"sample{ext}"
                f.write_text("echo test\n", encoding="utf-8")
                with (
                    mock.patch.object(
                        windows_actions, "_launch_windows_executable", create=True
                    ) as mocked_launch,
                    mock.patch("os.startfile", create=True) as mocked_start,
                ):
                    res = windows_actions.open_file_default(
                        str(f), confirm_execute=False, data_dir=root
                    )
                self.assertFalse(res["ok"], f"Expected refusal for {ext}: {res}")
                self.assertTrue(
                    res.get("requires_confirm"),
                    f"Expected requires_confirm for {ext}: {res}",
                )
                mocked_launch.assert_not_called()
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
                    with (
                        mock.patch.object(
                            windows_actions, "_launch_windows_executable", create=True
                        ) as mocked_launch,
                        mock.patch("os.startfile", create=True) as mocked_start,
                    ):
                        res_unc = windows_actions.open_file_default(
                            unc, confirm_execute=confirm_flag, data_dir=root
                        )
                    self.assertFalse(res_unc["ok"], f"UNC open_default leaked: {unc}")
                    mocked_launch.assert_not_called()
                    mocked_start.assert_not_called()

                    with (
                        mock.patch.object(
                            windows_actions, "_launch_windows_executable", create=True
                        ) as mocked_launch,
                        mock.patch("subprocess.Popen") as mocked_popen,
                    ):
                        res_unc_run = windows_actions.run_script_confirmed(
                            unc, confirm_execute=confirm_flag, data_dir=root
                        )
                    self.assertFalse(res_unc_run["ok"], f"UNC run_script leaked: {unc}")
                    self.assertFalse(
                        res_unc_run.get("requires_confirm", False),
                        f"UNC run_script must set requires_confirm=False: {unc}",
                    )
                    mocked_launch.assert_not_called()
                    mocked_popen.assert_not_called()

                with (
                    mock.patch.object(
                        windows_actions, "_reveal_via_shell_api", create=True
                    ) as mocked_reveal_api,
                    mock.patch.object(
                        windows_actions, "_allow_set_foreground_window", create=True
                    ) as mocked_allow_fg,
                    mock.patch("subprocess.Popen") as mocked_popen,
                ):
                    res_unc_rev = windows_actions.reveal_in_explorer(unc)
                self.assertFalse(res_unc_rev["ok"], f"UNC reveal leaked: {unc}")
                mocked_reveal_api.assert_not_called()
                mocked_allow_fg.assert_not_called()
                mocked_popen.assert_not_called()

                with (
                    mock.patch.object(
                        windows_actions, "_open_folder_via_shell_api", create=True
                    ) as mocked_folder_api,
                    mock.patch.object(
                        windows_actions, "_allow_set_foreground_window", create=True
                    ) as mocked_allow_fg,
                    mock.patch("subprocess.Popen") as mocked_popen,
                ):
                    res_unc_fld = windows_actions.open_folder(unc)
                self.assertFalse(res_unc_fld["ok"], f"UNC open_folder leaked: {unc}")
                mocked_folder_api.assert_not_called()
                mocked_allow_fg.assert_not_called()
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

            expected_doc = os.path.normpath(str(doc.resolve()))
            expected_bat = os.path.normpath(str(bat.resolve()))
            expected_parent = os.path.normpath(str(root.resolve()))

            with (
                mock.patch.object(
                    windows_actions,
                    "_launch_windows_executable",
                    return_value=(True, ""),
                ) as mocked_launch,
                mock.patch("os.startfile", create=True) as mocked_start,
            ):
                r_doc = windows_actions.open_file_default(
                    str(doc), confirm_execute=False, data_dir=root
                )
                self.assertTrue(r_doc["ok"], r_doc)
                mocked_launch.assert_called_once_with(expected_doc, expected_parent)
                mocked_start.assert_not_called()

            # Fallback to os.startfile on non-access ShellExecute error for regular documents
            with (
                mock.patch.object(
                    windows_actions,
                    "_launch_windows_executable",
                    return_value=(False, "нет программы по умолчанию"),
                ),
                mock.patch("os.startfile", create=True) as mocked_start,
            ):
                r_doc_fb = windows_actions.open_file_default(
                    str(doc), confirm_execute=False, data_dir=root
                )
                self.assertTrue(r_doc_fb["ok"], r_doc_fb)
                mocked_start.assert_called_once_with(expected_doc)

            with (
                mock.patch.object(
                    windows_actions,
                    "_launch_windows_executable",
                    return_value=(True, ""),
                ) as mocked_launch,
                mock.patch("os.startfile", create=True) as mocked_start,
            ):
                r_bat = windows_actions.open_file_default(
                    str(bat), confirm_execute=True, data_dir=root
                )
                self.assertTrue(r_bat["ok"], r_bat)
                mocked_launch.assert_called_once_with(expected_bat, expected_parent)
                mocked_start.assert_not_called()

    def test_binary_exe_launch_and_edit_rejection(self) -> None:
        if os.name != "nt":
            self.skipTest("Windows-only test")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            data_dir = root / "data"
            app_dir = root / "TabLens Portable"
            app_dir.mkdir()
            exe_path = app_dir / "TabLens.exe"
            exe_path.write_bytes(b"MZ\x90\x00")
            msi_path = app_dir / "installer.msi"
            msi_path.write_bytes(b"\xd0\xcf\x11\xe0")

            win_exe = os.path.normpath(str(exe_path.resolve()))
            parent_dir = os.path.normpath(str(app_dir.resolve()))

            # 1. edit_in_editor MUST reject binary executables cleanly without spawning Notepad
            for bin_file in (exe_path, msi_path):
                with (
                    mock.patch.object(
                        windows_actions, "_allow_set_foreground_window", create=True
                    ) as mocked_allow_fg,
                    mock.patch.object(
                        windows_actions, "_nudge_process_foreground_async", create=True
                    ) as mocked_nudge,
                    mock.patch("subprocess.Popen") as mocked_popen,
                ):
                    r_edit = windows_actions.edit_in_editor(str(bin_file))
                self.assertFalse(r_edit["ok"], f"Binary edit should be rejected: {bin_file}")
                self.assertIn("Блокнот", r_edit["message"])
                mocked_allow_fg.assert_not_called()
                mocked_nudge.assert_not_called()
                mocked_popen.assert_not_called()

            # 2. run_script_confirmed on .exe requires confirmation when safe_script_confirm=True
            with mock.patch.object(
                windows_actions, "_launch_windows_executable", return_value=(True, "")
            ) as mocked_launch:
                r_block = windows_actions.run_script_confirmed(
                    str(exe_path), confirm_execute=False, data_dir=data_dir
                )
                self.assertFalse(r_block["ok"])
                self.assertTrue(r_block.get("requires_confirm"))
                mocked_launch.assert_not_called()

            # 3. Confirmed .exe launch uses _launch_windows_executable with parent_dir cwd
            with mock.patch.object(
                windows_actions, "_launch_windows_executable", return_value=(True, "")
            ) as mocked_launch:
                r_ok = windows_actions.run_script_confirmed(
                    str(exe_path), confirm_execute=True, data_dir=data_dir
                )
                self.assertTrue(r_ok["ok"], r_ok)
                mocked_launch.assert_called_once_with(win_exe, parent_dir)

            # 4. When safe_script_confirm=False in settings, explicit local UI run_script proceeds
            harness_core.save_settings({"safe_script_confirm": False}, data_dir=data_dir)
            with mock.patch.object(
                windows_actions, "_launch_windows_executable", return_value=(True, "")
            ) as mocked_launch:
                r_unconfirmed_ok = windows_actions.run_script_confirmed(
                    str(exe_path), confirm_execute=False, data_dir=data_dir
                )
                self.assertTrue(r_unconfirmed_ok["ok"], r_unconfirmed_ok)
                mocked_launch.assert_called_once_with(win_exe, parent_dir)

            # Even with safe_script_confirm=False, UNC .exe is ALWAYS blocked unconditionally
            with mock.patch.object(
                windows_actions, "_launch_windows_executable", return_value=(True, "")
            ) as mocked_launch:
                r_unc_exe = windows_actions.run_script_confirmed(
                    r"\\evilhost\share\TabLens.exe",
                    confirm_execute=True,
                    data_dir=data_dir,
                )
                self.assertFalse(r_unc_exe["ok"])
                self.assertFalse(r_unc_exe.get("requires_confirm", False))
                mocked_launch.assert_not_called()

            # 5. Direct unit test of _launch_windows_executable ShellExecuteW + fallback
            fake_shell32 = mock.MagicMock()
            fake_shell32.ShellExecuteW.return_value = 42
            with (
                mock.patch("ctypes.WinDLL", return_value=fake_shell32),
                mock.patch.object(
                    windows_actions, "_allow_set_foreground_window", create=True
                ),
                mock.patch.object(
                    windows_actions, "_nudge_process_foreground_async", create=True
                ),
            ):
                ok, err = windows_actions._launch_windows_executable(win_exe, parent_dir)
            self.assertTrue(ok, err)
            self.assertEqual(err, "")
            call_args = fake_shell32.ShellExecuteW.call_args.args
            self.assertEqual(call_args[1], "open")
            self.assertEqual(call_args[2], win_exe)
            self.assertEqual(call_args[4], parent_dir)
            self.assertEqual(call_args[5], 1)  # SW_SHOWNORMAL

            # Access denied (rc=5) must NOT trigger fallback Popen
            fake_shell32.ShellExecuteW.return_value = 5
            with (
                mock.patch("ctypes.WinDLL", return_value=fake_shell32),
                mock.patch.object(
                    windows_actions, "_allow_set_foreground_window", create=True
                ),
                mock.patch.object(
                    windows_actions, "_nudge_process_foreground_async", create=True
                ),
                mock.patch("subprocess.Popen") as mocked_popen,
            ):
                ok5, err5 = windows_actions._launch_windows_executable(win_exe, parent_dir)
            self.assertFalse(ok5)
            self.assertTrue(
                "доступе" in err5.lower() or "uac" in err5.lower(),
                f"Expected Russian UAC/access error, got: {err5}",
            )
            mocked_popen.assert_not_called()

            # Non-access error on .exe (rc=31) falls back to detached Popen with cwd=parent_dir
            fake_shell32.ShellExecuteW.return_value = 31
            with (
                mock.patch("ctypes.WinDLL", return_value=fake_shell32),
                mock.patch.object(
                    windows_actions, "_allow_set_foreground_window", create=True
                ),
                mock.patch.object(
                    windows_actions, "_nudge_process_foreground_async", create=True
                ),
                mock.patch("subprocess.Popen") as mocked_popen,
            ):
                mocked_popen.return_value.pid = 7777
                ok_fb, err_fb = windows_actions._launch_windows_executable(win_exe, parent_dir)
            self.assertTrue(ok_fb, err_fb)
            mocked_popen.assert_called_once()
            self.assertEqual(mocked_popen.call_args.args[0], [win_exe])
            self.assertEqual(mocked_popen.call_args.kwargs["cwd"], parent_dir)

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

            with (
                mock.patch.object(
                    windows_actions, "_allow_set_foreground_window", create=True
                ) as mocked_allow_fg,
                mock.patch.object(
                    windows_actions, "_nudge_process_foreground_async", create=True
                ) as mocked_nudge,
                mock.patch("subprocess.Popen") as mocked_popen,
            ):
                r_block = windows_actions.run_script_confirmed(
                    str(bat), confirm_execute=False, data_dir=root
                )
                self.assertFalse(r_block["ok"])
                self.assertTrue(r_block.get("requires_confirm"))
                mocked_allow_fg.assert_not_called()
                mocked_nudge.assert_not_called()
                mocked_popen.assert_not_called()

            with (
                mock.patch.object(
                    windows_actions, "_allow_set_foreground_window", create=True
                ),
                mock.patch.object(
                    windows_actions, "_nudge_process_foreground_async", create=True
                ),
                mock.patch("subprocess.Popen") as mocked_popen,
            ):
                mocked_popen.return_value.pid = 5101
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

            with (
                mock.patch.object(
                    windows_actions, "_allow_set_foreground_window", create=True
                ),
                mock.patch.object(
                    windows_actions, "_nudge_process_foreground_async", create=True
                ),
                mock.patch("subprocess.Popen") as mocked_popen,
            ):
                mocked_popen.return_value.pid = 5102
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

            with (
                mock.patch.object(
                    windows_actions, "_allow_set_foreground_window", create=True
                ),
                mock.patch.object(
                    windows_actions, "_nudge_process_foreground_async", create=True
                ),
                mock.patch("subprocess.Popen") as mocked_popen,
            ):
                mocked_popen.return_value.pid = 5103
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

            with (
                mock.patch.object(
                    windows_actions, "_reveal_via_shell_api", return_value=False, create=True
                ),
                mock.patch.object(
                    windows_actions, "_allow_set_foreground_window", create=True
                ),
                mock.patch.object(
                    windows_actions, "_snapshot_top_hwnds", return_value=set(), create=True
                ),
                mock.patch.object(
                    windows_actions, "_nudge_process_foreground_async", create=True
                ),
                mock.patch("subprocess.Popen") as mocked_popen,
            ):
                r_rev = windows_actions.reveal_in_explorer(str(script))
                self.assertTrue(r_rev["ok"], r_rev)
                argv = mocked_popen.call_args.args[0]
                self.assertIsInstance(argv, list)
                self.assertTrue(argv[0].lower().endswith("explorer.exe"))
                self.assertEqual(argv[1], "/select,")
                self.assertEqual(argv[2], os.path.normpath(str(script.resolve())))
                self.assertFalse(mocked_popen.call_args.kwargs.get("shell", False))

            with (
                mock.patch.object(
                    windows_actions,
                    "_open_folder_via_shell_api",
                    return_value=False,
                    create=True,
                ),
                mock.patch.object(
                    windows_actions, "_allow_set_foreground_window", create=True
                ),
                mock.patch.object(
                    windows_actions, "_snapshot_top_hwnds", return_value=set(), create=True
                ),
                mock.patch.object(
                    windows_actions, "_nudge_process_foreground_async", create=True
                ),
                mock.patch("subprocess.Popen") as mocked_popen,
            ):
                r_fld = windows_actions.open_folder(str(script))
                self.assertTrue(r_fld["ok"], r_fld)
                argv = mocked_popen.call_args.args[0]
                self.assertEqual(argv[1], os.path.normpath(str(spaced_dir.resolve())))

            with (
                mock.patch.object(
                    windows_actions, "_allow_set_foreground_window", create=True
                ),
                mock.patch.object(
                    windows_actions, "_nudge_process_foreground_async", create=True
                ),
                mock.patch("subprocess.Popen") as mocked_popen,
            ):
                mocked_popen.return_value.pid = 4321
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

    def test_win32_foreground_and_shell_api_primary_fallback_and_safety(self) -> None:
        if os.name != "nt":
            self.skipTest("Windows-only test")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            data_dir = root / "data"
            tricky_dir = root / "Папка, тест 1"
            tricky_dir.mkdir()
            tricky_file = tricky_dir / "отчёт #1 (финал).txt"
            tricky_file.write_text("ok\n", encoding="utf-8")
            bat_file = tricky_dir / "build.bat"
            bat_file.write_text("@echo off\necho hi\n", encoding="utf-8")
            exe_file = tricky_dir / "tool.exe"
            exe_file.write_bytes(b"MZ\x90\x00")

            expected_file = os.path.normpath(str(tricky_file.resolve()))
            expected_dir = os.path.normpath(str(tricky_dir.resolve()))

            # 1. reveal_in_explorer primary path: _reveal_via_shell_api returns True -> no explorer.exe Popen
            with (
                mock.patch.object(
                    windows_actions, "_reveal_via_shell_api", return_value=True
                ) as mocked_shell_api,
                mock.patch.object(
                    windows_actions, "_allow_set_foreground_window"
                ) as mocked_allow_fg,
                mock.patch.object(
                    windows_actions, "_snapshot_top_hwnds", return_value={101}
                ),
                mock.patch.object(
                    windows_actions, "_nudge_process_foreground_async"
                ) as mocked_nudge,
                mock.patch("subprocess.Popen") as mocked_popen,
            ):
                r_primary = windows_actions.reveal_in_explorer(str(tricky_file))
            self.assertTrue(r_primary["ok"], r_primary)
            self.assertEqual(r_primary["action"], "reveal")
            mocked_shell_api.assert_called_once_with(expected_file)
            mocked_allow_fg.assert_called()
            mocked_nudge.assert_called()
            mocked_popen.assert_not_called()

            # 2. reveal_in_explorer fallback path: _reveal_via_shell_api returns False -> explorer.exe /select,
            with (
                mock.patch.object(
                    windows_actions, "_reveal_via_shell_api", return_value=False
                ) as mocked_shell_api,
                mock.patch.object(
                    windows_actions, "_allow_set_foreground_window"
                ) as mocked_allow_fg,
                mock.patch.object(
                    windows_actions, "_snapshot_top_hwnds", return_value={101}
                ),
                mock.patch.object(
                    windows_actions, "_nudge_process_foreground_async"
                ) as mocked_nudge,
                mock.patch("subprocess.Popen") as mocked_popen,
            ):
                r_fallback = windows_actions.reveal_in_explorer(str(tricky_file))
            self.assertTrue(r_fallback["ok"], r_fallback)
            mocked_shell_api.assert_called_once_with(expected_file)
            mocked_allow_fg.assert_called()
            mocked_nudge.assert_called()
            mocked_popen.assert_called_once()
            argv = mocked_popen.call_args.args[0]
            self.assertTrue(argv[0].lower().endswith("explorer.exe"))
            self.assertEqual(argv[1], "/select,")
            self.assertEqual(argv[2], expected_file)
            self.assertFalse(mocked_popen.call_args.kwargs.get("shell", False))

            # 3. open_folder primary path via _open_folder_via_shell_api -> no explorer.exe Popen
            with (
                mock.patch.object(
                    windows_actions, "_open_folder_via_shell_api", return_value=True
                ) as mocked_open_api,
                mock.patch.object(
                    windows_actions, "_allow_set_foreground_window"
                ) as mocked_allow_fg,
                mock.patch.object(
                    windows_actions, "_snapshot_top_hwnds", return_value={202}
                ),
                mock.patch.object(
                    windows_actions, "_nudge_process_foreground_async"
                ) as mocked_nudge,
                mock.patch("subprocess.Popen") as mocked_popen,
            ):
                r_open_primary = windows_actions.open_folder(str(tricky_file))
            self.assertTrue(r_open_primary["ok"], r_open_primary)
            mocked_open_api.assert_called_once_with(expected_dir)
            mocked_allow_fg.assert_called()
            mocked_nudge.assert_called()
            mocked_popen.assert_not_called()

            # 4. edit_in_editor and run_script_confirmed invoke foreground helpers with child PID
            with (
                mock.patch.object(
                    windows_actions, "_allow_set_foreground_window"
                ) as mocked_allow_fg,
                mock.patch.object(
                    windows_actions, "_nudge_process_foreground_async"
                ) as mocked_nudge,
                mock.patch("subprocess.Popen") as mocked_popen,
            ):
                mocked_popen.return_value.pid = 8421
                r_edit = windows_actions.edit_in_editor(str(bat_file))
            self.assertTrue(r_edit["ok"], r_edit)
            mocked_allow_fg.assert_called()
            mocked_nudge.assert_called()
            nudge_args = mocked_nudge.call_args.args
            nudge_kwargs = mocked_nudge.call_args.kwargs
            self.assertTrue(
                (len(nudge_args) >= 1 and nudge_args[0] == 8421)
                or nudge_kwargs.get("pid") == 8421,
                f"Expected PID 8421 passed to _nudge_process_foreground_async, got {mocked_nudge.call_args}",
            )

            with (
                mock.patch.object(
                    windows_actions, "_allow_set_foreground_window"
                ) as mocked_allow_fg,
                mock.patch.object(
                    windows_actions, "_nudge_process_foreground_async"
                ) as mocked_nudge,
                mock.patch("subprocess.Popen") as mocked_popen,
            ):
                mocked_popen.return_value.pid = 9532
                r_run = windows_actions.run_script_confirmed(
                    str(bat_file), confirm_execute=True, data_dir=data_dir
                )
            self.assertTrue(r_run["ok"], r_run)
            mocked_allow_fg.assert_called()
            mocked_nudge.assert_called()
            nudge_args = mocked_nudge.call_args.args
            nudge_kwargs = mocked_nudge.call_args.kwargs
            self.assertTrue(
                (len(nudge_args) >= 1 and nudge_args[0] == 9532)
                or nudge_kwargs.get("pid") == 9532,
                f"Expected PID 9532 passed to _nudge_process_foreground_async, got {mocked_nudge.call_args}",
            )

            # 5. Hard safety invariants remain 100% enforced (UNC, binary .exe edit, confirm_execute)
            for unc in (
                r"\\fileserver\share\secret.txt",
                r"\\?\UNC\fileserver\share\tool.exe",
                "file://evilhost/share/run.bat",
            ):
                with (
                    mock.patch.object(
                        windows_actions, "_reveal_via_shell_api"
                    ) as mocked_shell_api,
                    mock.patch.object(
                        windows_actions, "_open_folder_via_shell_api"
                    ) as mocked_open_api,
                    mock.patch.object(
                        windows_actions, "_allow_set_foreground_window"
                    ) as mocked_allow_fg,
                    mock.patch.object(
                        windows_actions, "_nudge_process_foreground_async"
                    ) as mocked_nudge,
                    mock.patch("subprocess.Popen") as mocked_popen,
                ):
                    self.assertFalse(windows_actions.reveal_in_explorer(unc)["ok"])
                    self.assertFalse(windows_actions.open_folder(unc)["ok"])
                    self.assertFalse(windows_actions.edit_in_editor(unc)["ok"])
                    r_unc_run = windows_actions.run_script_confirmed(
                        unc, confirm_execute=True, data_dir=data_dir
                    )
                    self.assertFalse(r_unc_run["ok"])
                    self.assertFalse(r_unc_run.get("requires_confirm", False))
                    r_unc_open = windows_actions.open_file_default(
                        unc, confirm_execute=True, data_dir=data_dir
                    )
                    self.assertFalse(r_unc_open["ok"])
                    self.assertFalse(r_unc_open.get("requires_confirm", False))
                mocked_shell_api.assert_not_called()
                mocked_open_api.assert_not_called()
                mocked_allow_fg.assert_not_called()
                mocked_nudge.assert_not_called()
                mocked_popen.assert_not_called()

            with (
                mock.patch.object(
                    windows_actions, "_allow_set_foreground_window"
                ) as mocked_allow_fg,
                mock.patch("subprocess.Popen") as mocked_popen,
            ):
                r_exe_edit = windows_actions.edit_in_editor(str(exe_file))
            self.assertFalse(r_exe_edit["ok"])
            self.assertIn("Блокнот", r_exe_edit["message"])
            mocked_allow_fg.assert_not_called()
            mocked_popen.assert_not_called()

            with (
                mock.patch.object(
                    windows_actions, "_allow_set_foreground_window"
                ) as mocked_allow_fg,
                mock.patch.object(
                    windows_actions, "_launch_windows_executable"
                ) as mocked_launch,
                mock.patch("subprocess.Popen") as mocked_popen,
            ):
                r_unconf_run = windows_actions.run_script_confirmed(
                    str(bat_file), confirm_execute=False, data_dir=data_dir
                )
                r_unconf_open = windows_actions.open_file_default(
                    str(exe_file), confirm_execute=False, data_dir=data_dir
                )
            self.assertFalse(r_unconf_run["ok"])
            self.assertTrue(r_unconf_run.get("requires_confirm"))
            self.assertFalse(r_unconf_open["ok"])
            self.assertTrue(r_unconf_open.get("requires_confirm"))
            mocked_allow_fg.assert_not_called()
            mocked_launch.assert_not_called()
            mocked_popen.assert_not_called()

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
            self.assertTrue(saved["auto_check_updates"])
            self.assertFalse(saved["auto_install_updates"])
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

            data_dir = base / "plugin_data"
            health = windows_actions.inspect_agy_health(
                plugins_dir=plugins_dir,
                plugin_root=_PLUGIN_ROOT,
                data_dir=data_dir,
            )
            self.assertEqual(health["rules_budget_limit"], 20000)
            self.assertEqual(health["rules_estimated_tokens"], 600)
            self.assertEqual(health["hooks_count"], 3)
            self.assertEqual(health["mcp_servers_count"], 2)
            self.assertEqual(len(health["plugins"]), 1)
            self.assertTrue(health["plugins"][0]["hasHooks"])
            self.assertTrue(health["plugins"][0]["hasMcp"])
            self.assertTrue(health["plugins"][0]["hasRules"])
            self.assertGreaterEqual(len(health["recommendations"]), 1)

            # v2.1 runtime_env diagnostics (Main/Clone mode, realpaths, writability)
            self.assertIn("runtime_env", health)
            rt = health["runtime_env"]
            self.assertEqual(rt["version"], "2.2.0")
            self.assertIn(rt["mode"], ("main", "clone"))
            self.assertIsInstance(rt["running_as_clone"], bool)
            self.assertIsInstance(rt["plugin_root_is_junction"], bool)
            self.assertIsInstance(rt["plugin_data_is_junction"], bool)
            self.assertTrue(rt["plugin_data_writable"])
            self.assertTrue(rt["shared_state_ok"])
            self.assertTrue(str(rt["plugin_root_real"]).strip())
            self.assertTrue(str(rt["plugin_data_real"]).strip())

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
            sample_exe = root / "TabLens.exe"
            sample_exe.write_bytes(b"MZ\x90\x00")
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
                self.assertEqual(res_init["serverInfo"]["version"], "2.2.0")

                # 2. notifications/initialized (must produce NO response)
                client.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

                # 3. ping
                r_ping = client.request(2, "ping")
                self.assertEqual(r_ping["result"], {})

                # 4. resources/list & resources/read (Phase 0 split UI: app.html + card.html)
                r_rlist = client.request(3, "resources/list", {})
                resources = r_rlist["result"]["resources"]
                self.assertEqual(len(resources), 2)
                by_uri = {r["uri"]: r for r in resources}
                self.assertEqual(
                    set(by_uri.keys()),
                    {"ui://agy-harness/app.html", "ui://agy-harness/card.html"},
                )
                for uri in ("ui://agy-harness/app.html", "ui://agy-harness/card.html"):
                    res_meta = by_uri[uri]
                    self.assertEqual(res_meta["mimeType"], "text/html;profile=mcp-app")
                    self.assertEqual(res_meta["_meta"], {"ui": {"prefersBorder": False}})

                r_rread = client.request(4, "resources/read", {"uri": "ui://agy-harness/app.html"})
                c0 = r_rread["result"]["contents"][0]
                self.assertEqual(c0["uri"], "ui://agy-harness/app.html")
                self.assertEqual(c0["mimeType"], "text/html;profile=mcp-app")
                self.assertEqual(c0["_meta"], {"ui": {"prefersBorder": False}})
                self.assertIn("<html", c0["text"].lower())
                self.assertLess(len(c0["text"].encode("utf-8")), 10 * 1024 * 1024)

                r_cread = client.request(
                    40, "resources/read", {"uri": "ui://agy-harness/card.html"}
                )
                c_card = r_cread["result"]["contents"][0]
                self.assertEqual(c_card["uri"], "ui://agy-harness/card.html")
                self.assertEqual(c_card["mimeType"], "text/html;profile=mcp-app")
                self.assertEqual(c_card["_meta"], {"ui": {"prefersBorder": False}})
                self.assertIn("<html", c_card["text"].lower())
                card_bytes_len = len(c_card["text"].encode("utf-8"))
                self.assertLess(card_bytes_len, 10 * 1024 * 1024)
                if (_PLUGIN_ROOT / "ui" / "dist" / "harness_card.html").is_file():
                    self.assertLess(card_bytes_len, 60 * 1024)

                # Unknown resource -> -32002
                r_r404 = client.request(5, "resources/read", {"uri": "ui://agy-harness/missing.html"})
                self.assertEqual(r_r404["error"]["code"], -32002)

                # 5. tools/list -> all 10 v2.1 tools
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
                    "app_check_update",
                    "app_apply_update",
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
                self.assertEqual(present["_meta"]["ui"]["resourceUri"], "ui://agy-harness/card.html")
                self.assertNotIn("required", present["inputSchema"])
                self.assertIn("path", present["inputSchema"]["properties"])
                self.assertIn("role", present["inputSchema"]["properties"])
                self.assertIn("group", present["inputSchema"]["properties"])
                self.assertIn("items", present["inputSchema"]["properties"])
                self.assertIn("paths", present["inputSchema"]["properties"])
                self.assertIn("layout", present["inputSchema"]["properties"])
                self.assertIn("embed", present["inputSchema"]["properties"]["layout"]["enum"])
                self.assertIn("НЕ дублируйте", present["description"])

                for app_tool in (
                    "app_get_state",
                    "app_update_settings",
                    "app_reset_metrics",
                    "app_file_action",
                    "app_add_file",
                    "app_export_preset",
                    "app_check_update",
                    "app_apply_update",
                ):
                    self.assertEqual(tools[app_tool]["_meta"]["ui"]["visibility"], ["app"])

                # 6. open_harness_studio with {} -> surfaceMode="studio", version, update_status, runtime_env
                r_studio = client.request(
                    7, "tools/call", {"name": "open_harness_studio", "arguments": {}}
                )
                self.assertFalse(r_studio["result"]["isError"])
                sc_studio = r_studio["result"]["structuredContent"]
                self.assertEqual(sc_studio["version"], "2.2.0")
                self.assertEqual(sc_studio["activeTab"], "toggles")
                self.assertEqual(sc_studio["surfaceMode"], "studio")
                self.assertEqual(sc_studio["health"]["rules_budget_limit"], 20000)
                self.assertIn("runtime_env", sc_studio["health"])
                self.assertEqual(sc_studio["health"]["runtime_env"]["version"], "2.2.0")
                self.assertIsInstance(sc_studio["update_status"], dict)
                self.assertIn("update_available", sc_studio["update_status"])

                # 6b. Single-file present_files shorthand (`path`/`title`/`role`/`group`) -> auto layout="embed"
                r_embed = client.request(
                    70,
                    "tools/call",
                    {
                        "name": "present_files",
                        "arguments": {
                            "path": str(sample_exe),
                            "title": "TabLens",
                            "role": "Утилита быстрого переключения окон",
                            "group": "Сборка",
                        },
                    },
                )
                self.assertFalse(r_embed["result"]["isError"])
                sc_embed = r_embed["result"]["structuredContent"]
                self.assertEqual(sc_embed["layout"], "embed")
                self.assertEqual(sc_embed["surfaceMode"], "embed")
                self.assertNotIn("metrics", sc_embed)
                self.assertNotIn("files", sc_embed)
                self.assertEqual(
                    set(sc_embed["settings"].keys()),
                    {"safe_script_confirm", "compact_file_rows"},
                )
                self.assertEqual(len(sc_embed["focusedItems"]), 1)
                embed_item = sc_embed["focusedItems"][0]
                self.assertEqual(embed_item["title"], "TabLens")
                self.assertEqual(embed_item["role"], "Утилита быстрого переключения окон")
                self.assertEqual(embed_item["group"], "Сборка")
                self.assertTrue(embed_item["is_binary_executable"])
                self.assertTrue(embed_item["exists"])
                embed_text = r_embed["result"]["content"][0]["text"]
                self.assertIn("Показана встроенная карточка файла (1)", embed_text)
                self.assertIn("НЕ дублируйте", embed_text)
                self.assertNotIn("file:///", embed_text)
                self.assertNotIn(str(sample_exe), embed_text)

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
                self.assertNotIn("metrics", sc_ctx)
                self.assertNotIn("files", sc_ctx)
                self.assertEqual(
                    set(sc_ctx["settings"].keys()),
                    {"safe_script_confirm", "compact_file_rows"},
                )
                self.assertEqual(len(sc_ctx["focusedPaths"]), 3)
                self.assertEqual(len(sc_ctx["focusedItems"]), 3)
                self.assertTrue(all(it["exists"] is True for it in sc_ctx["focusedItems"]))
                fi0, fi1, fi2 = sc_ctx["focusedItems"]
                self.assertEqual(fi0["title"], "Итоговый отчёт")
                self.assertEqual(fi0["role"], "Сводка KPI за квартал")
                self.assertEqual(fi0["group"], "Отчёты")
                self.assertFalse(fi0["is_binary_executable"])
                # Redundant title==name cleared to ""
                self.assertEqual(fi1["title"], "")
                self.assertEqual(fi1["role"], "Скрипт сборки (открывать в редакторе)")
                self.assertEqual(fi1["group"], "Скрипты")
                self.assertFalse(fi1["is_binary_executable"])
                self.assertEqual(fi2["name"], "check.ps1")
                self.assertFalse(fi2["is_binary_executable"])
                # Zero-duplication content response (no file:/// links or backtick paths)
                content_text = r_ctx["result"]["content"][0]["text"]
                self.assertIn("Показана встроенная карточка файла (3)", content_text)
                self.assertIn("НЕ дублируйте", content_text)
                self.assertNotIn("file:///", content_text)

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
                self.assertNotIn("metrics", sc_compact)
                self.assertNotIn("files", sc_compact)
                self.assertEqual(
                    set(sc_compact["settings"].keys()),
                    {"safe_script_confirm", "compact_file_rows"},
                )
                self.assertEqual(len(sc_compact["focusedItems"]), 5)
                self.assertTrue(all(it["exists"] is True for it in sc_compact["focusedItems"]))

                # 9. present_files with layout="deck" -> surfaceMode="studio" (keeps full files)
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
                self.assertIn("files", sc_deck)
                self.assertGreaterEqual(len(sc_deck["files"]), 1)
                self.assertTrue(all(isinstance(it.get("exists"), bool) for it in sc_deck["files"]))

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

                # Binary .exe edit rejection over MCP stdio
                r_edit_exe = client.request(
                    140,
                    "tools/call",
                    {
                        "name": "app_file_action",
                        "arguments": {
                            "action": "edit",
                            "path": str(sample_exe),
                        },
                    },
                )
                sc_edit_exe = r_edit_exe["result"]["structuredContent"]
                self.assertFalse(sc_edit_exe["ok"])
                self.assertIn("Блокнот", sc_edit_exe["message"])

                # app_apply_update cancel over MCP stdio
                r_cancel_upd = client.request(
                    141,
                    "tools/call",
                    {
                        "name": "app_apply_update",
                        "arguments": {"confirm": False},
                    },
                )
                sc_cancel_upd = r_cancel_upd["result"]["structuredContent"]
                self.assertFalse(sc_cancel_upd["ok"])
                self.assertTrue(sc_cancel_upd["cancelled"])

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
                self.assertEqual(sc_state["version"], "2.2.0")
                self.assertEqual(sc_state["settings"]["anti_sycophancy_mode"], "balanced")
                self.assertEqual(sc_state["health"]["rules_budget_limit"], 20000)
                self.assertIn("runtime_env", sc_state["health"])
                self.assertIsInstance(sc_state["update_status"], dict)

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

    def test_html_mtime_cache_invalidation_env_override_and_fallback(self) -> None:
        self.assertEqual(mcp_server.APP_RESOURCE_URI, "ui://agy-harness/app.html")
        self.assertEqual(mcp_server.CARD_RESOURCE_URI, "ui://agy-harness/card.html")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tmp_plugin = root / "plugin"
            tmp_data = root / "data"
            dist_dir = tmp_plugin / "ui" / "dist"
            dist_dir.mkdir(parents=True)

            app_path = dist_dir / "harness_app.html"
            card_path = dist_dir / "harness_card.html"
            override_card = root / "override_card.html"

            app_path.write_text(
                "<!doctype html><html><body>APP_BUNDLE_V1</body></html>",
                encoding="utf-8",
            )
            card_path.write_text(
                "<!doctype html><html><body>CARD_BUNDLE_V1</body></html>",
                encoding="utf-8",
            )
            override_card.write_text(
                "<!doctype html><html><body>CARD_ENV_OVERRIDE_OK</body></html>",
                encoding="utf-8",
            )

            card_resolved = card_path.resolve()
            orig_io_open = io.open
            card_disk_reads = 0

            def _counting_open(file: object, *args: object, **kwargs: object) -> object:
                nonlocal card_disk_reads
                mode = str(kwargs.get("mode", args[0] if args else "r"))
                if isinstance(file, (str, os.PathLike)) and "r" in mode:
                    try:
                        if Path(file).resolve() == card_resolved:
                            card_disk_reads += 1
                    except OSError:
                        pass
                return orig_io_open(file, *args, **kwargs)  # type: ignore[arg-type]

            env_clean = os.environ.copy()
            env_clean.pop("AGY_HARNESS_APP_HTML", None)
            env_clean.pop("AGY_HARNESS_CARD_HTML", None)

            with mock.patch.dict(os.environ, env_clean, clear=True):
                srv = mcp_server.HarnessMcpServer(plugin_root=tmp_plugin, data_dir=tmp_data)

                def _read_uri(req_id: int, uri: str) -> str:
                    resp = srv.handle_message(
                        {
                            "jsonrpc": "2.0",
                            "id": req_id,
                            "method": "resources/read",
                            "params": {"uri": uri},
                        }
                    )
                    assert isinstance(resp, dict)
                    return str(resp["result"]["contents"][0]["text"])

                with (
                    mock.patch("io.open", _counting_open),
                    mock.patch("builtins.open", _counting_open),
                ):
                    # 1. Reading card.html twice hits cache on second call without disk re-read
                    first_txt = _read_uri(1, mcp_server.CARD_RESOURCE_URI)
                    second_txt = _read_uri(2, mcp_server.CARD_RESOURCE_URI)
                    self.assertIn("CARD_BUNDLE_V1", first_txt)
                    self.assertEqual(second_txt, first_txt)
                    self.assertEqual(card_disk_reads, 1)

                    # 2. Modifying card.html on disk (size + mtime) invalidates cache immediately
                    card_path.write_text(
                        "<!doctype html><html><body>CARD_BUNDLE_V2_UPDATED</body></html>",
                        encoding="utf-8",
                    )
                    st2 = card_path.stat()
                    os.utime(card_path, ns=(st2.st_atime_ns, st2.st_mtime_ns + 5_000_000_000))
                    third_txt = _read_uri(3, mcp_server.CARD_RESOURCE_URI)
                    self.assertIn("CARD_BUNDLE_V2_UPDATED", third_txt)
                    self.assertEqual(card_disk_reads, 2)

                    # 3. Same-size overwrite with bumped mtime also invalidates cache
                    card_path.write_text(
                        "<!doctype html><html><body>CARD_BUNDLE_V3_UPDATED</body></html>",
                        encoding="utf-8",
                    )
                    st3 = card_path.stat()
                    os.utime(card_path, ns=(st3.st_atime_ns, st3.st_mtime_ns + 10_000_000_000))
                    fourth_txt = _read_uri(4, mcp_server.CARD_RESOURCE_URI)
                    self.assertIn("CARD_BUNDLE_V3_UPDATED", fourth_txt)
                    self.assertEqual(card_disk_reads, 3)

                    # Repeated read after update hits cache again
                    fifth_txt = _read_uri(5, mcp_server.CARD_RESOURCE_URI)
                    self.assertEqual(fifth_txt, fourth_txt)
                    self.assertEqual(card_disk_reads, 3)

                # 4. AGY_HARNESS_CARD_HTML env override serves override path immediately
                with mock.patch.dict(
                    os.environ, {"AGY_HARNESS_CARD_HTML": str(override_card)}, clear=False
                ):
                    override_txt = _read_uri(6, mcp_server.CARD_RESOURCE_URI)
                    self.assertIn("CARD_ENV_OVERRIDE_OK", override_txt)

                # 5. Graceful fallback to harness_app.html when harness_card.html is absent
                card_path.unlink()
                fallback_app_txt = _read_uri(7, mcp_server.CARD_RESOURCE_URI)
                self.assertIn("APP_BUNDLE_V1", fallback_app_txt)

                # 6. Graceful fallback to built-in HTML when both bundles are absent
                app_path.unlink()
                fallback_builtin_txt = _read_uri(8, mcp_server.CARD_RESOURCE_URI)
                self.assertIn("<html", fallback_builtin_txt.lower())

            # 7. Live stdio verification of AGY_HARNESS_CARD_HTML override
            client = _StdioMcpClient(
                data_dir=tmp_data,
                card_html_override=override_card,
                framing="ndjson",
            )
            try:
                r_live_card = client.request(
                    1, "resources/read", {"uri": "ui://agy-harness/card.html"}
                )
                self.assertIn(
                    "CARD_ENV_OVERRIDE_OK",
                    r_live_card["result"]["contents"][0]["text"],
                )
            finally:
                rc, _stderr = client.close()
            self.assertEqual(rc, 0)

    def test_present_files_slimmed_payload_exists_and_deck_retention(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            data_dir = root / "data"

            # Seed historical recent files and metrics so slim vs full payloads are clearly distinguishable
            hist_files = []
            for idx in range(3):
                hf = root / f"historical_{idx}.txt"
                hf.write_text(f"history {idx}\n", encoding="utf-8")
                hist_files.append(hf)
            harness_core.record_recent_files(
                [str(p) for p in hist_files], source="manual", data_dir=data_dir
            )
            harness_core.increment_metric("turns_audited", 5, data_dir=data_dir)
            harness_core.save_settings(
                {
                    "anti_sycophancy_mode": "strict",
                    "safe_script_confirm": False,
                    "compact_file_rows": False,
                },
                data_dir=data_dir,
            )

            existing_f = root / "artifact.py"
            existing_f.write_text("print('ok')\n", encoding="utf-8")
            missing_f = root / "does_not_exist_yet.md"
            compact_files = []
            for idx in range(5):
                cf = root / f"batch_{idx}.log"
                if idx % 2 == 0:
                    cf.write_text("log\n", encoding="utf-8")
                compact_files.append(cf)

            srv = mcp_server.HarnessMcpServer(plugin_root=_PLUGIN_ROOT, data_dir=data_dir)

            def _call_present(req_id: int, arguments: dict[str, object]) -> dict[str, object]:
                resp = srv.handle_message(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "method": "tools/call",
                        "params": {"name": "present_files", "arguments": arguments},
                    }
                )
                assert isinstance(resp, dict)
                self.assertFalse(resp["result"]["isError"])
                return resp["result"]["structuredContent"]

            # 1. embed / inline / compact MUST omit `metrics` and full `files`, and NEVER call load_metrics()
            with mock.patch.object(
                harness_core,
                "load_metrics",
                side_effect=AssertionError("Slim present_files must not load metrics"),
            ):
                sc_embed_ok = _call_present(1, {"path": str(existing_f), "role": "Скрипт"})
                self.assertEqual(sc_embed_ok["layout"], "embed")
                self.assertEqual(sc_embed_ok["surfaceMode"], "embed")
                self.assertNotIn("metrics", sc_embed_ok)
                self.assertNotIn("files", sc_embed_ok)
                self.assertEqual(
                    sc_embed_ok["settings"],
                    {"safe_script_confirm": False, "compact_file_rows": False},
                )
                self.assertTrue(sc_embed_ok["focusedItems"][0]["exists"])

                sc_embed_missing = _call_present(2, {"path": str(missing_f)})
                self.assertEqual(sc_embed_missing["layout"], "embed")
                self.assertNotIn("metrics", sc_embed_missing)
                self.assertNotIn("files", sc_embed_missing)
                self.assertFalse(sc_embed_missing["focusedItems"][0]["exists"])

                sc_inline = _call_present(
                    3, {"paths": [str(existing_f), str(missing_f)]}
                )
                self.assertEqual(sc_inline["layout"], "inline")
                self.assertEqual(sc_inline["surfaceMode"], "inline")
                self.assertNotIn("metrics", sc_inline)
                self.assertNotIn("files", sc_inline)
                self.assertEqual(
                    sc_inline["settings"],
                    {"safe_script_confirm": False, "compact_file_rows": False},
                )
                inline_exists = {it["name"]: it["exists"] for it in sc_inline["focusedItems"]}
                self.assertTrue(inline_exists["artifact.py"])
                self.assertFalse(inline_exists["does_not_exist_yet.md"])

                sc_compact = _call_present(
                    4, {"paths": [str(p) for p in compact_files]}
                )
                self.assertEqual(sc_compact["layout"], "compact")
                self.assertEqual(sc_compact["surfaceMode"], "inline")
                self.assertNotIn("metrics", sc_compact)
                self.assertNotIn("files", sc_compact)
                self.assertEqual(
                    sc_compact["settings"],
                    {"safe_script_confirm": False, "compact_file_rows": False},
                )
                compact_exists = {it["name"]: it["exists"] for it in sc_compact["focusedItems"]}
                self.assertTrue(compact_exists["batch_0.log"])
                self.assertFalse(compact_exists["batch_1.log"])
                self.assertTrue(compact_exists["batch_2.log"])

                # Remote UNC path must report exists=False without touching os.path.exists on SMB
                unc_path = r"\\fileserver\share\blocked.pdf"
                orig_exists = os.path.exists
                orig_isdir = os.path.isdir

                def _guarded_exists(p: object) -> bool:
                    s = str(p)
                    if s.startswith("\\\\") or s.startswith("//"):
                        raise AssertionError(f"os.path.exists touched UNC path: {s}")
                    return orig_exists(p)  # type: ignore[arg-type]

                def _guarded_isdir(p: object) -> bool:
                    s = str(p)
                    if s.startswith("\\\\") or s.startswith("//"):
                        return False
                    return orig_isdir(p)  # type: ignore[arg-type]

                with (
                    mock.patch("os.path.exists", side_effect=_guarded_exists),
                    mock.patch("os.path.isdir", side_effect=_guarded_isdir),
                ):
                    sc_unc = _call_present(5, {"path": unc_path})
                self.assertFalse(sc_unc["focusedItems"][0]["exists"])

            # 2. layout="deck" STILL returns full historical `files` (each annotated with `exists`) & full settings
            sc_deck = _call_present(6, {"paths": [str(existing_f)], "layout": "deck"})
            self.assertEqual(sc_deck["layout"], "deck")
            self.assertEqual(sc_deck["surfaceMode"], "studio")
            self.assertIn("files", sc_deck)
            self.assertEqual(sc_deck["settings"]["anti_sycophancy_mode"], "strict")
            deck_names = {it["name"]: it for it in sc_deck["files"]}
            self.assertIn("historical_0.txt", deck_names)
            self.assertIn("artifact.py", deck_names)
            self.assertTrue(deck_names["historical_0.txt"]["exists"])
            self.assertTrue(deck_names["artifact.py"]["exists"])
            self.assertFalse(deck_names["does_not_exist_yet.md"]["exists"])


class TestMcpServerUpdaterAndV21Tools(unittest.TestCase):
    def test_app_check_update_and_zero_network_cached_state(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            data_dir = root / "data"
            plugins_dir = root / "plugins"
            plugins_dir.mkdir()
            srv = mcp_server.HarnessMcpServer(
                plugin_root=_PLUGIN_ROOT,
                data_dir=data_dir,
                plugins_dir=plugins_dir,
            )

            fake_updater = mock.MagicMock()
            fake_updater.load_update_state.return_value = {
                "current_version": "2.1.0",
                "latest_version": "2.2.0",
                "update_available": True,
                "last_checked_at": "2026-12-09T01:00:00Z",
                "release_url": "https://github.com/rozetkaaaa/agy-harness-kit/releases/tag/v2.2.0",
            }
            fake_updater.check_for_update.return_value = {
                "ok": True,
                "current_version": "2.1.0",
                "latest_version": "2.2.0",
                "update_available": True,
                "message": "Доступно обновление v2.2.0.",
            }

            with mock.patch.object(srv, "_import_updater", return_value=fake_updater):
                # 1. open_harness_studio & app_get_state read cached state ONLY (zero network)
                r_studio = srv.handle_message(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "tools/call",
                        "params": {"name": "open_harness_studio", "arguments": {}},
                    }
                )
                assert isinstance(r_studio, dict)
                sc_studio = r_studio["result"]["structuredContent"]
                self.assertEqual(sc_studio["version"], "2.2.0")
                self.assertTrue(sc_studio["update_status"]["update_available"])
                self.assertEqual(sc_studio["update_status"]["latest_version"], "2.2.0")
                fake_updater.check_for_update.assert_not_called()

                r_state = srv.handle_message(
                    {
                        "jsonrpc": "2.0",
                        "id": 2,
                        "method": "tools/call",
                        "params": {"name": "app_get_state", "arguments": {"include_health": True}},
                    }
                )
                assert isinstance(r_state, dict)
                sc_state = r_state["result"]["structuredContent"]
                self.assertEqual(sc_state["version"], "2.2.0")
                self.assertTrue(sc_state["update_status"]["update_available"])
                self.assertIn("runtime_env", sc_state["health"])
                fake_updater.check_for_update.assert_not_called()

                # 2. app_check_update(force=True) invokes updater.check_for_update
                r_chk = srv.handle_message(
                    {
                        "jsonrpc": "2.0",
                        "id": 3,
                        "method": "tools/call",
                        "params": {"name": "app_check_update", "arguments": {"force": True}},
                    }
                )
                assert isinstance(r_chk, dict)
                sc_chk = r_chk["result"]["structuredContent"]
                self.assertTrue(sc_chk["ok"])
                self.assertTrue(sc_chk["update_available"])
                self.assertEqual(sc_chk["latest_version"], "2.2.0")
                self.assertTrue(sc_chk["update_status"]["update_available"])
                fake_updater.check_for_update.assert_called_once_with(
                    plugin_root=_PLUGIN_ROOT,
                    data_dir=data_dir,
                    force=True,
                )

    def test_app_apply_update_success_cancel_and_unavailable_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            data_dir = root / "data"
            srv = mcp_server.HarnessMcpServer(plugin_root=_PLUGIN_ROOT, data_dir=data_dir)

            fake_updater = mock.MagicMock()
            fake_updater.load_update_state.return_value = {
                "current_version": "2.2.0",
                "latest_version": "2.2.0",
                "update_available": False,
            }
            fake_updater.apply_update.return_value = {
                "ok": True,
                "from_version": "2.1.0",
                "to_version": "2.2.0",
                "mcp_refreshed": True,
                "message": "Обновление до v2.2.0 установлено.",
            }

            with mock.patch.object(srv, "_import_updater", return_value=fake_updater):
                # confirm=False cancels cleanly
                r_cancel = srv.handle_message(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "tools/call",
                        "params": {"name": "app_apply_update", "arguments": {"confirm": False}},
                    }
                )
                assert isinstance(r_cancel, dict)
                self.assertFalse(r_cancel["result"]["structuredContent"]["ok"])
                self.assertTrue(r_cancel["result"]["structuredContent"]["cancelled"])
                fake_updater.apply_update.assert_not_called()

                # confirm=True forwards download_url and expected_sha256
                zip_url = "https://github.com/rozetkaaaa/agy-harness-kit/releases/download/v2.2.0/pkg.zip"
                sha = "a" * 64
                r_apply = srv.handle_message(
                    {
                        "jsonrpc": "2.0",
                        "id": 2,
                        "method": "tools/call",
                        "params": {
                            "name": "app_apply_update",
                            "arguments": {
                                "confirm": True,
                                "download_url": zip_url,
                                "expected_sha256": sha,
                            },
                        },
                    }
                )
                assert isinstance(r_apply, dict)
                sc_apply = r_apply["result"]["structuredContent"]
                self.assertTrue(sc_apply["ok"])
                self.assertTrue(sc_apply["mcp_refreshed"])
                fake_updater.apply_update.assert_called_once_with(
                    plugin_root=_PLUGIN_ROOT,
                    data_dir=data_dir,
                    download_url=zip_url,
                    expected_sha256=sha,
                )

            # Graceful fallback when scripts/updater.py is unavailable
            with mock.patch.object(srv, "_import_updater", return_value=None):
                r_no_chk = srv.handle_message(
                    {
                        "jsonrpc": "2.0",
                        "id": 3,
                        "method": "tools/call",
                        "params": {"name": "app_check_update", "arguments": {}},
                    }
                )
                assert isinstance(r_no_chk, dict)
                self.assertFalse(r_no_chk["result"]["structuredContent"]["ok"])
                self.assertFalse(r_no_chk["result"]["isError"])

                r_no_app = srv.handle_message(
                    {
                        "jsonrpc": "2.0",
                        "id": 4,
                        "method": "tools/call",
                        "params": {"name": "app_apply_update", "arguments": {"confirm": True}},
                    }
                )
                assert isinstance(r_no_app, dict)
                self.assertFalse(r_no_app["result"]["structuredContent"]["ok"])
                self.assertFalse(r_no_app["result"]["isError"])

    def test_present_files_defensive_is_binary_executable_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            data_dir = root / "data"
            exe_f = root / "tool.exe"
            exe_f.write_bytes(b"MZ")
            txt_f = root / "notes.txt"
            txt_f.write_text("hi\n", encoding="utf-8")

            srv = mcp_server.HarnessMcpServer(plugin_root=_PLUGIN_ROOT, data_dir=data_dir)
            orig_classify = harness_core.classify_file

            def _legacy_classify(p: str) -> dict[str, object]:
                res = dict(orig_classify(p))
                res.pop("is_binary_executable", None)
                return res

            # Case 1: Older classify_file without `is_binary_executable` (empty recent_files store)
            with (
                mock.patch.object(harness_core, "record_recent_files", return_value=0),
                mock.patch.object(harness_core, "load_recent_files", return_value=[]),
                mock.patch.object(harness_core, "classify_file", side_effect=_legacy_classify),
            ):
                r_exe = srv.handle_message(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "tools/call",
                        "params": {
                            "name": "present_files",
                            "arguments": {"path": str(exe_f), "role": "Утилита"},
                        },
                    }
                )
                assert isinstance(r_exe, dict)
                sc_exe = r_exe["result"]["structuredContent"]
                self.assertEqual(sc_exe["layout"], "embed")
                self.assertEqual(sc_exe["surfaceMode"], "embed")
                self.assertTrue(sc_exe["focusedItems"][0]["is_binary_executable"])

                r_txt = srv.handle_message(
                    {
                        "jsonrpc": "2.0",
                        "id": 2,
                        "method": "tools/call",
                        "params": {
                            "name": "present_files",
                            "arguments": {"path": str(txt_f), "role": "Заметки"},
                        },
                    }
                )
                assert isinstance(r_txt, dict)
                sc_txt = r_txt["result"]["structuredContent"]
                self.assertEqual(sc_txt["layout"], "embed")
                self.assertFalse(sc_txt["focusedItems"][0]["is_binary_executable"])

            # Case 2: Legacy v2.0 recent_files.json items missing `is_binary_executable`
            legacy_stored = [_legacy_classify(str(exe_f)), _legacy_classify(str(txt_f))]
            with mock.patch.object(harness_core, "load_recent_files", return_value=legacy_stored):
                r_state = srv.handle_message(
                    {
                        "jsonrpc": "2.0",
                        "id": 3,
                        "method": "tools/call",
                        "params": {
                            "name": "app_get_state",
                            "arguments": {"include_health": False},
                        },
                    }
                )
                assert isinstance(r_state, dict)
                files_out = r_state["result"]["structuredContent"]["files"]
                by_name = {it["name"]: it for it in files_out}
                self.assertTrue(by_name["tool.exe"]["is_binary_executable"])
                self.assertFalse(by_name["notes.txt"]["is_binary_executable"])


class TestPreviewFileUriEdgeCases(unittest.TestCase):
    """RFC 8089 file:/// URI encoding & round-trip checks for toggle-aux-pane preview."""

    def test_spaces_cyrillic_and_drive_normalization(self) -> None:
        spaced = r"C:\My Docs\release notes v2.md"
        uri_spaced = harness_core.path_to_file_uri(spaced)
        self.assertEqual(uri_spaced, "file:///C:/My%20Docs/release%20notes%20v2.md")
        self.assertEqual(harness_core.normalize_windows_path(uri_spaced), spaced)

        # Lowercase drive letter normalized to uppercase, colon & slashes kept unencoded
        lower_drive = r"d:\work\sub dir\notes.md"
        uri_drive = harness_core.path_to_file_uri(lower_drive)
        self.assertEqual(uri_drive, "file:///D:/work/sub%20dir/notes.md")
        self.assertNotIn("%3A", uri_drive.upper())
        self.assertNotIn("%2F", uri_drive.upper())
        self.assertNotIn("\\", uri_drive)

        # Cyrillic UTF-8 percent-encoding round-trips cleanly
        cyr = r"C:\Работа\Отчёт 2026\файл №1.md"
        uri_cyr = harness_core.path_to_file_uri(cyr)
        self.assertTrue(uri_cyr.startswith("file:///C:/"))
        self.assertTrue(uri_cyr.isascii(), f"Expected ASCII percent-encoded URI, got: {uri_cyr}")
        self.assertIn("%20", uri_cyr)
        self.assertEqual(harness_core.normalize_windows_path(uri_cyr), cyr)

    def test_reserved_uri_chars_hash_percent_question_and_brackets(self) -> None:
        # '#' must be encoded as %23 so host URI parser never truncates filename as fragment
        hash_path = r"C:\Work\report #1.md"
        uri_hash = harness_core.path_to_file_uri(hash_path)
        self.assertTrue(uri_hash.startswith("file:///C:/"))
        self.assertIn("%23", uri_hash)
        self.assertNotIn("#", uri_hash)
        self.assertEqual(harness_core.normalize_windows_path(uri_hash), hash_path)
        self.assertEqual(harness_core.normalize_windows_path(hash_path), hash_path)
        # Line anchors like #L10-L20 are still stripped cleanly from raw paths
        self.assertEqual(
            harness_core.normalize_windows_path(r"C:\Work\file.py#L10-L20"),
            r"C:\Work\file.py",
        )

        # '%' must be encoded as %25 and combined with '#' and spaces cleanly
        pct_path = r"C:\Work\report #1 (100%).md"
        uri_pct = harness_core.path_to_file_uri(pct_path)
        self.assertTrue(uri_pct.startswith("file:///C:/"))
        self.assertIn("%23", uri_pct)
        self.assertIn("100%25", uri_pct)
        self.assertIn("%20", uri_pct)
        self.assertNotIn("#", uri_pct)
        self.assertEqual(harness_core.normalize_windows_path(uri_pct), pct_path)

        # '?' must be encoded as %3F so host URI parser never splits query params
        q_path = r"C:\Work\what?why.md"
        uri_q = harness_core.path_to_file_uri(q_path)
        self.assertTrue(uri_q.startswith("file:///C:/"))
        self.assertIn("%3F", uri_q)
        self.assertNotIn("?", uri_q)

        # Brackets '[' ']' percent-encoded cleanly and round-tripped
        bracket_path = r"C:\Work\logs [2026]\app.log"
        uri_br = harness_core.path_to_file_uri(bracket_path)
        self.assertTrue(uri_br.startswith("file:///C:/"))
        self.assertIn("%5B", uri_br)
        self.assertIn("%5D", uri_br)
        self.assertNotIn("[", uri_br)
        self.assertNotIn("]", uri_br)
        self.assertEqual(harness_core.normalize_windows_path(uri_br), bracket_path)

        # classify_file embeds the exact hardened file_uri for preview
        info = harness_core.classify_file(pct_path)
        self.assertEqual(info["file_uri"], uri_pct)

    def test_already_encoded_file_uris_are_idempotent_without_double_encoding(self) -> None:
        encoded_uri = "file:///C:/My%20Docs/report%20%231%20100%25.md"
        out = harness_core.path_to_file_uri(encoded_uri)
        self.assertEqual(out, encoded_uri)
        self.assertNotIn("%2520", out)
        self.assertNotIn("%2523", out)
        self.assertNotIn("%2525", out)

        cyr_uri = harness_core.path_to_file_uri(r"C:\Работа\Отчёт 2026.md")
        self.assertEqual(harness_core.path_to_file_uri(cyr_uri), cyr_uri)

        localhost_uri = "file://localhost/C:/My%20Docs/notes.md"
        self.assertEqual(
            harness_core.path_to_file_uri(localhost_uri),
            "file:///C:/My%20Docs/notes.md",
        )


if __name__ == "__main__":
    unittest.main()
