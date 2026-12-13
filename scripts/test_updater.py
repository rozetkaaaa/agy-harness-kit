#!/usr/bin/env python3
"""Comprehensive stdlib-only unittest suite for scripts/updater.py.

Runs cleanly under `python -S -m unittest scripts/test_updater.py -v`.
Hermetic (zero live network access, zero hardcoded usernames/paths).
"""

from __future__ import annotations

import hashlib
import http.server
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
import urllib.error
import urllib.request
import zipfile

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import updater  # noqa: E402


class _FakeHTTPResponse:
    """Minimal context-manager HTTP response stub for mocking urllib openers."""

    def __init__(
        self,
        body: bytes,
        *,
        url: str,
        status: int = 200,
        headers: dict[str, str] | None = None,
    ) -> None:
        self._stream = io.BytesIO(body)
        self._url = url
        self.status = status
        self.headers = dict(headers or {})

    def read(self, amt: int = -1) -> bytes:
        return self._stream.read(amt)

    def geturl(self) -> str:
        return self._url

    def close(self) -> None:
        self._stream.close()

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> bool:
        self.close()
        return False


def _stub_verify_script(*, should_pass: bool = True, fail_if_marker: str = "") -> str:
    """Return a fast hermetic verify_plugin.py script for staging/live tests."""
    return f"""#!/usr/bin/env python3
import argparse, json, sys
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--plugin-root", type=Path, required=True)
parser.add_argument("--skip-tests", action="store_true")
parser.add_argument("--json", action="store_true")
args = parser.parse_args()

root = args.plugin_root.resolve()
manifest_path = root / "plugin.json"
passed = {should_pass!r}
errors = []
if not manifest_path.is_file():
    passed = False
    errors.append("plugin.json missing")
else:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    if data.get("name") != "agy-harness-kit":
        passed = False
        errors.append("wrong plugin name")
marker = {fail_if_marker!r}
if marker and (root / marker).exists():
    passed = False
    errors.append(f"marker {{marker}} triggered failure")
if not (root / "mcp_config.json").is_file():
    passed = False
    errors.append("mcp_config.json missing")

report = {{
    "plugin": root.name,
    "overall": "PASS" if passed else "FAIL",
    "passed": passed,
    "passed_count": 1 if passed else 0,
    "failed_count": 0 if passed else 1,
    "total_checks": 1,
    "checks": [
        {{
            "name": "stub_verify",
            "status": "PASS" if passed else "FAIL",
            "passed": passed,
            "summary": "OK" if passed else "; ".join(errors or ["forced failure"]),
        }}
    ],
}}
print(json.dumps(report))
raise SystemExit(0 if passed else 1)
"""


def _create_fake_plugin_tree(
    root: Path,
    *,
    version: str = "2.0.0",
    mcp_command: str = "python",
    mcp_prefix_args: list[str] | None = None,
    extra_files: dict[str, str] | None = None,
    verify_should_pass: bool = True,
    verify_fail_if_marker: str = "",
) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "defaults").mkdir(parents=True, exist_ok=True)
    (root / "scripts").mkdir(parents=True, exist_ok=True)
    (root / "server").mkdir(parents=True, exist_ok=True)
    (root / "ui" / "dist").mkdir(parents=True, exist_ok=True)

    manifest = {
        "name": "agy-harness-kit",
        "displayName": "Antigravity Harness Kit",
        "version": version,
        "description": "Test plugin tree",
    }
    (root / "plugin.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    (root / "defaults" / "update_channel.json").write_text(
        json.dumps(updater.DEFAULT_UPDATE_CHANNEL, indent=2) + "\n",
        encoding="utf-8",
    )

    mcp_args = list(mcp_prefix_args or []) + ["${PLUGIN_ROOT}/server/mcp_server.py"]
    mcp_cfg = {
        "mcpServers": {
            "harness": {
                "command": mcp_command,
                "args": mcp_args,
                "env": {
                    "PLUGIN_ROOT": "${PLUGIN_ROOT}",
                    "PLUGIN_DATA": "${PLUGIN_DATA}",
                    "NEW_FEATURE_FLAG": f"v{version}",
                },
            }
        }
    }
    (root / "mcp_config.json").write_text(json.dumps(mcp_cfg, indent=2) + "\n", encoding="utf-8")
    (root / "server" / "mcp_server.py").write_text(
        f"# version {version}\n", encoding="utf-8"
    )
    (root / "ui" / "dist" / "harness_app.html").write_text(
        f"<!doctype html><html><body>v{version}<script></script><svg></svg></body></html>\n",
        encoding="utf-8",
    )
    (root / "ui" / "dist" / "harness_card.html").write_text(
        f"<!doctype html><html><body>card v{version}<script></script><svg></svg></body></html>\n",
        encoding="utf-8",
    )
    (root / "scripts" / "verify_plugin.py").write_text(
        _stub_verify_script(
            should_pass=verify_should_pass,
            fail_if_marker=verify_fail_if_marker,
        ),
        encoding="utf-8",
    )

    for rel, content in (extra_files or {}).items():
        fpath = root / Path(rel)
        fpath.parent.mkdir(parents=True, exist_ok=True)
        fpath.write_text(content, encoding="utf-8")


def _build_zip_bytes(
    src_root: Path,
    *,
    top_dir: str = "agy-harness-kit",
) -> tuple[bytes, str]:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for cur_root, dirs, files in os.walk(src_root):
            dirs.sort()
            for fname in sorted(files):
                abs_p = Path(cur_root) / fname
                rel_p = abs_p.relative_to(src_root).as_posix()
                arcname = f"{top_dir}/{rel_p}" if top_dir else rel_p
                zf.writestr(arcname, abs_p.read_bytes())
    raw = buf.getvalue()
    return raw, hashlib.sha256(raw).hexdigest().lower()


class TestSemver(unittest.TestCase):
    def test_parse_semver_valid_variants(self) -> None:
        self.assertEqual(updater.parse_semver("2.1.0"), (2, 1, 0))
        self.assertEqual(updater.parse_semver("v2.1.0"), (2, 1, 0))
        self.assertEqual(updater.parse_semver("V10.20.30"), (10, 20, 30))
        self.assertEqual(updater.parse_semver("  2.1.0-beta.2+build.9  "), (2, 1, 0))
        self.assertEqual(updater.parse_semver("2.1"), (2, 1, 0))
        self.assertEqual(updater.parse_semver("3"), (3, 0, 0))

    def test_parse_semver_invalid(self) -> None:
        for bad in ("", "   ", "abc", "v", "2.1.x", "2.1.0.1", "v-1.0.0"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    updater.parse_semver(bad)
        with self.assertRaises(ValueError):
            updater.parse_semver(None)  # type: ignore[arg-type]

    def test_is_newer_version(self) -> None:
        self.assertTrue(updater.is_newer_version("2.1.0", "2.0.0"))
        self.assertTrue(updater.is_newer_version("v2.1.1", "2.1.0"))
        self.assertTrue(updater.is_newer_version("3.0.0", "2.9.9"))
        self.assertTrue(updater.is_newer_version("2.1.0", "2.1.0-rc.1"))
        self.assertTrue(updater.is_newer_version("2.1.0-rc.2", "2.1.0-rc.1"))
        self.assertTrue(updater.is_newer_version("2.1.0-beta.1", "2.1.0-alpha.9"))

        self.assertFalse(updater.is_newer_version("2.1.0", "2.1.0"))
        self.assertFalse(updater.is_newer_version("v2.1.0", "2.1.0"))
        self.assertFalse(updater.is_newer_version("2.0.9", "2.1.0"))
        self.assertFalse(updater.is_newer_version("2.1.0-rc.1", "2.1.0"))
        self.assertFalse(updater.is_newer_version("not-a-version", "2.1.0"))
        self.assertFalse(updater.is_newer_version("2.1.0", "not-a-version"))


class TestHostAllowlistAndRedirects(unittest.TestCase):
    def test_allowed_github_https_hosts(self) -> None:
        for host in sorted(updater.ALLOWED_DOWNLOAD_HOSTS):
            url = f"https://{host}/rozetkaaaa/agy-harness-kit/releases/latest"
            self.assertEqual(updater._validate_download_url(url), url)

    def test_rejects_http_and_evil_hosts(self) -> None:
        bad_urls = [
            "",
            "http://github.com/rozetkaaaa/agy-harness-kit/archive/main.zip",
            "http://api.github.com/repos/rozetkaaaa/agy-harness-kit/releases/latest",
            "file:///etc/passwd",
            "ftp://github.com/file.zip",
            "https://evil.example.com/agy-harness-kit.zip",
            "https://github.com.evil.example/agy-harness-kit.zip",
            "https://notgithub.com/agy-harness-kit.zip",
            "https://user:pass@github.com/rozetkaaaa/agy-harness-kit.zip",
            "https://github.com:8443/rozetkaaaa/agy-harness-kit.zip",
            "https://github.com/a\r\nX-Injected: 1",
        ]
        for url in bad_urls:
            with self.subTest(url=url):
                with self.assertRaises(updater.UpdateSecurityError):
                    updater._validate_download_url(url)

    def test_redirect_handler_validates_target(self) -> None:
        handler = updater._SafeGitHubRedirectHandler()
        orig_req = urllib.request.Request(
            "https://github.com/rozetkaaaa/agy-harness-kit/releases/download/v2.2.0/pkg.zip",
            headers={"Authorization": "Bearer secret"},
        )

        # Allowed GitHub CDN redirect succeeds and strips Authorization across hosts
        good_target = "https://objects.githubusercontent.com/github-production-release-asset/pkg.zip"
        redirected = handler.redirect_request(orig_req, None, 302, "Found", {}, good_target)
        self.assertIsNotNone(redirected)
        assert redirected is not None
        self.assertEqual(redirected.full_url, good_target)
        self.assertFalse(redirected.has_header("Authorization"))

        # Downgrade to http:// rejected
        with self.assertRaises(updater.UpdateSecurityError):
            handler.redirect_request(
                orig_req,
                None,
                302,
                "Found",
                {},
                "http://objects.githubusercontent.com/pkg.zip",
            )

        # Redirect to evil external host rejected
        with self.assertRaises(updater.UpdateSecurityError):
            handler.redirect_request(
                orig_req,
                None,
                302,
                "Found",
                {},
                "https://evil-cdn.example.com/pkg.zip",
            )

    def test_apply_update_rejects_disallowed_url_immediately(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "plugin"
            data = Path(td) / "data"
            _create_fake_plugin_tree(root, version="2.0.0")
            res = updater.apply_update(
                plugin_root=root,
                data_dir=data,
                download_url="http://github.com/rozetkaaaa/agy-harness-kit/archive/main.zip",
            )
            self.assertFalse(res["ok"])
            self.assertEqual(res.get("error_code"), "security_error")

            res2 = updater.apply_update(
                plugin_root=root,
                data_dir=data,
                download_url="https://evil.example.org/payload.zip",
            )
            self.assertFalse(res2["ok"])
            self.assertEqual(res2.get("error_code"), "security_error")


class TestCheckForUpdateAndFallback(unittest.TestCase):
    def test_releases_api_success_with_sha256sums_and_truncation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "plugin"
            data = Path(td) / "data"
            _create_fake_plugin_tree(root, version="2.0.0")

            expected_hash = "a" * 64
            long_notes = "Release line " * 120  # > 600 chars
            release_payload = {
                "tag_name": "v2.2.0",
                "html_url": "https://github.com/rozetkaaaa/agy-harness-kit/releases/tag/v2.2.0",
                "published_at": "2026-12-09T01:00:00Z",
                "body": long_notes,
                "assets": [
                    {
                        "name": "source-extra.zip",
                        "browser_download_url": "https://github.com/rozetkaaaa/agy-harness-kit/releases/download/v2.2.0/source-extra.zip",
                    },
                    {
                        "name": "agy-harness-kit-v2.2.0-portable.zip",
                        "browser_download_url": "https://github.com/rozetkaaaa/agy-harness-kit/releases/download/v2.2.0/agy-harness-kit-v2.2.0-portable.zip",
                    },
                    {
                        "name": "SHA256SUMS.txt",
                        "browser_download_url": "https://github.com/rozetkaaaa/agy-harness-kit/releases/download/v2.2.0/SHA256SUMS.txt",
                    },
                ],
            }
            sums_body = (
                f"{'b' * 64}  source-extra.zip\n"
                f"{expected_hash}  agy-harness-kit-v2.2.0-portable.zip\n"
            ).encode("utf-8")

            seen_ua: list[str] = []

            class _MockOpener:
                def open(self, req: urllib.request.Request, timeout: float = 6.0) -> _FakeHTTPResponse:
                    seen_ua.append(req.get_header("User-agent") or "")
                    if req.full_url.endswith("/releases/latest"):
                        return _FakeHTTPResponse(
                            json.dumps(release_payload).encode("utf-8"),
                            url=req.full_url,
                        )
                    if req.full_url.endswith("/SHA256SUMS.txt"):
                        return _FakeHTTPResponse(sums_body, url=req.full_url)
                    raise AssertionError(f"Unexpected URL: {req.full_url}")

            with mock.patch.object(updater, "_build_https_opener", return_value=_MockOpener()):
                res = updater.check_for_update(plugin_root=root, data_dir=data, force=True)

            self.assertTrue(res["ok"])
            self.assertFalse(res["offline"])
            self.assertEqual(res["source"], "github_releases")
            self.assertEqual(res["current_version"], "2.0.0")
            self.assertEqual(res["latest_version"], "2.2.0")
            self.assertTrue(res["update_available"])
            self.assertEqual(res["expected_sha256"], expected_hash)
            self.assertEqual(res["asset_name"], "agy-harness-kit-v2.2.0-portable.zip")
            self.assertLessEqual(len(res["changelog"]), updater.MAX_CHANGELOG_CHARS)
            self.assertTrue(res["changelog"].endswith("..."))
            self.assertTrue(all(ua == updater.UPDATER_USER_AGENT for ua in seen_ua))

            # State persisted atomically & should_background_check respects interval
            self.assertTrue((data / "update_state.json").is_file())
            self.assertFalse(updater.should_background_check(data_dir=data, interval_hours=6.0))
            cached_res = updater.check_for_update(plugin_root=root, data_dir=data, force=False)
            self.assertTrue(cached_res["ok"])
            self.assertTrue(cached_res["cached"])

            # Make cached timestamp stale -> should_background_check becomes True
            state_data = json.loads((data / "update_state.json").read_text(encoding="utf-8"))
            state_data["checked_ts"] = time.time() - (7 * 3600)
            (data / "update_state.json").write_text(json.dumps(state_data), encoding="utf-8")
            self.assertTrue(updater.should_background_check(data_dir=data, interval_hours=6.0))

    def test_fallback_to_raw_manifest_on_404_and_403(self) -> None:
        for status_code in (404, 403):
            with self.subTest(status_code=status_code), tempfile.TemporaryDirectory() as td:
                root = Path(td) / "plugin"
                data = Path(td) / "data"
                _create_fake_plugin_tree(root, version="2.0.0")

                manifest_sha = "c" * 64
                manifest_payload = {
                    "version": "2.1.5",
                    "changelog": "Manifest fallback changelog",
                    "zip_url": "https://github.com/rozetkaaaa/agy-harness-kit/releases/download/v2.1.5/agy-harness-kit-v2.1.5-portable.zip",
                    "sha256": manifest_sha,
                    "released_at": "2026-12-09T02:00:00Z",
                }

                class _MockOpener:
                    def open(self, req: urllib.request.Request, timeout: float = 6.0) -> _FakeHTTPResponse:
                        if "api.github.com" in req.full_url:
                            raise urllib.error.HTTPError(
                                req.full_url,
                                status_code,
                                "Rate limit / Not found",
                                {},
                                io.BytesIO(b""),
                            )
                        if "raw.githubusercontent.com" in req.full_url:
                            return _FakeHTTPResponse(
                                json.dumps(manifest_payload).encode("utf-8"),
                                url=req.full_url,
                            )
                        raise AssertionError(f"Unexpected URL: {req.full_url}")

                with mock.patch.object(updater, "_build_https_opener", return_value=_MockOpener()):
                    res = updater.check_for_update(plugin_root=root, data_dir=data, force=True)

                self.assertTrue(res["ok"])
                self.assertEqual(res["source"], "raw_manifest")
                self.assertEqual(res["latest_version"], "2.1.5")
                self.assertTrue(res["update_available"])
                self.assertEqual(res["expected_sha256"], manifest_sha)
                self.assertEqual(res["changelog"], "Manifest fallback changelog")

    def test_manifest_uses_fallback_zip_url_when_zip_url_omitted(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "plugin"
            data = Path(td) / "data"
            _create_fake_plugin_tree(root, version="2.0.0")

            manifest_payload = {"version": "2.1.0", "changelog": "No explicit zip_url"}

            class _MockOpener:
                def open(self, req: urllib.request.Request, timeout: float = 6.0) -> _FakeHTTPResponse:
                    if "api.github.com" in req.full_url:
                        raise urllib.error.HTTPError(
                            req.full_url, 404, "Not Found", {}, io.BytesIO(b"")
                        )
                    return _FakeHTTPResponse(
                        json.dumps(manifest_payload).encode("utf-8"),
                        url=req.full_url,
                    )

            with mock.patch.object(updater, "_build_https_opener", return_value=_MockOpener()):
                res = updater.check_for_update(plugin_root=root, data_dir=data, force=True)

            self.assertTrue(res["ok"])
            self.assertEqual(
                res["download_url"],
                updater.DEFAULT_UPDATE_CHANNEL["fallback_zip_url"],
            )

    def test_offline_failure_is_graceful_and_russian(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "plugin"
            data = Path(td) / "data"
            _create_fake_plugin_tree(root, version="2.0.0")

            class _OfflineOpener:
                def open(self, req: urllib.request.Request, timeout: float = 6.0) -> _FakeHTTPResponse:
                    raise urllib.error.URLError("DNS resolution failed")

            with mock.patch.object(updater, "_build_https_opener", return_value=_OfflineOpener()):
                res = updater.check_for_update(plugin_root=root, data_dir=data, force=True)

            self.assertFalse(res["ok"])
            self.assertTrue(res["offline"])
            self.assertIn("Не удалось проверить обновления", res["message"])
            self.assertTrue((data / "update_state.json").is_file())


class TestSecurityDownloadShaAndZipSlip(unittest.TestCase):
    def test_download_cap_enforced_by_header_and_stream(self) -> None:
        url = "https://github.com/rozetkaaaa/agy-harness-kit/releases/download/v2.2.0/huge.zip"

        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "out.zip"

            # 1. Content-Length > cap
            class _HeaderCapOpener:
                def open(self, req: urllib.request.Request, timeout: float = 10.0) -> _FakeHTTPResponse:
                    return _FakeHTTPResponse(
                        b"tiny",
                        url=req.full_url,
                        headers={"Content-Length": str(updater.MAX_DOWNLOAD_BYTES + 1)},
                    )

            with mock.patch.object(updater, "_build_https_opener", return_value=_HeaderCapOpener()):
                with self.assertRaises(updater.UpdateSecurityError):
                    updater._download_to_file(url, dest, timeout_sec=5.0)
            self.assertFalse(dest.exists())

            # 2. Streamed bytes exceed cap (no Content-Length header)
            class _StreamCapOpener:
                def open(self, req: urllib.request.Request, timeout: float = 10.0) -> _FakeHTTPResponse:
                    return _FakeHTTPResponse(b"x" * 2048, url=req.full_url)

            with mock.patch.object(updater, "_build_https_opener", return_value=_StreamCapOpener()):
                with self.assertRaises(updater.UpdateSecurityError):
                    updater._download_to_file(url, dest, timeout_sec=5.0, max_bytes=1024)
            self.assertFalse(dest.exists())

    def test_sha256_mismatch_aborts_before_touching_plugin(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "plugin"
            data = Path(td) / "data"
            stage_src = Path(td) / "stage_src"
            _create_fake_plugin_tree(root, version="2.0.0")
            _create_fake_plugin_tree(stage_src, version="2.2.0")
            zip_bytes, real_sha = _build_zip_bytes(stage_src)
            wrong_sha = ("0" if real_sha[0] != "0" else "1") + real_sha[1:]

            url = "https://github.com/rozetkaaaa/agy-harness-kit/releases/download/v2.2.0/agy-harness-kit-v2.2.0-portable.zip"

            class _ZipOpener:
                def open(self, req: urllib.request.Request, timeout: float = 10.0) -> _FakeHTTPResponse:
                    return _FakeHTTPResponse(zip_bytes, url=req.full_url)

            with mock.patch.object(updater, "_build_https_opener", return_value=_ZipOpener()):
                res = updater.apply_update(
                    plugin_root=root,
                    data_dir=data,
                    download_url=url,
                    expected_sha256=wrong_sha,
                )

            self.assertFalse(res["ok"])
            self.assertEqual(res.get("error_code"), "sha256_mismatch")
            self.assertEqual(res.get("expected_sha256"), wrong_sha)
            self.assertEqual(res.get("actual_sha256"), real_sha)
            self.assertEqual(updater._read_installed_version(root), "2.0.0")

    def test_zip_slip_and_symlink_attacks_rejected(self) -> None:
        malicious_names = [
            "../escape.txt",
            "agy-harness-kit/../../escape.txt",
            "..\\win_escape.txt",
            "/etc/passwd",
            "C:\\Windows\\system32\\evil.dll",
            "\\\\server\\share\\evil.txt",
        ]
        for bad_name in malicious_names:
            with self.subTest(bad_name=bad_name), tempfile.TemporaryDirectory() as td:
                zp = Path(td) / "evil.zip"
                with zipfile.ZipFile(zp, mode="w") as zf:
                    zf.writestr(bad_name, b"pwned")
                with self.assertRaises(updater.UpdateSecurityError):
                    updater._safe_extract_zip(zp, Path(td) / "out")

        # Symlink inside ZIP must also be rejected
        with tempfile.TemporaryDirectory() as td:
            zp = Path(td) / "symlink.zip"
            with zipfile.ZipFile(zp, mode="w") as zf:
                zi = zipfile.ZipInfo("agy-harness-kit/link.txt")
                zi.external_attr = (stat.S_IFLNK | 0o777) << 16
                zf.writestr(zi, b"/etc/passwd")
            with self.assertRaises(updater.UpdateSecurityError):
                updater._safe_extract_zip(zp, Path(td) / "out")

    def test_zip_slip_aborts_apply_update(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "plugin"
            data = Path(td) / "data"
            _create_fake_plugin_tree(root, version="2.0.0")

            buf = io.BytesIO()
            with zipfile.ZipFile(buf, mode="w") as zf:
                zf.writestr("agy-harness-kit/../../pwn.txt", b"bad")
            zip_bytes = buf.getvalue()
            zip_sha = hashlib.sha256(zip_bytes).hexdigest()

            url = "https://codeload.github.com/rozetkaaaa/agy-harness-kit/zip/refs/heads/main"

            class _ZipOpener:
                def open(self, req: urllib.request.Request, timeout: float = 10.0) -> _FakeHTTPResponse:
                    return _FakeHTTPResponse(zip_bytes, url=req.full_url)

            with mock.patch.object(updater, "_build_https_opener", return_value=_ZipOpener()):
                res = updater.apply_update(
                    plugin_root=root,
                    data_dir=data,
                    download_url=url,
                    expected_sha256=zip_sha,
                )

            self.assertFalse(res["ok"])
            self.assertEqual(res.get("error_code"), "zip_security_error")
            self.assertEqual(updater._read_installed_version(root), "2.0.0")


class TestEndToEndApplyAndRollback(unittest.TestCase):
    def test_full_apply_preserves_plugin_data_mcp_config_and_node_modules(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "plugin"
            data = Path(td) / "data"
            stage_src = Path(td) / "release_v220"

            # Installed v2.0.0 with customized `py -3` mcp_config, developer ui/node_modules, and stale file
            _create_fake_plugin_tree(
                root,
                version="2.0.0",
                mcp_command="py",
                mcp_prefix_args=["-3"],
                extra_files={
                    "scripts/old_stale_file.py": "# obsolete\n",
                    "ui/node_modules/esbuild/marker.txt": "keep-dev-deps",
                },
            )

            # Populate PLUGIN_DATA files that MUST remain 100% untouched
            data.mkdir(parents=True, exist_ok=True)
            settings_raw = json.dumps({"schema_version": 2, "anti_sycophancy_mode": "strict"}) + "\n"
            metrics_raw = json.dumps({"schema_version": 2, "turns_audited": 42}) + "\n"
            recent_raw = json.dumps({"files": [{"path": "demo.txt", "pinned": True}]}) + "\n"
            (data / "settings.json").write_text(settings_raw, encoding="utf-8")
            (data / "metrics.json").write_text(metrics_raw, encoding="utf-8")
            (data / "recent_files.json").write_text(recent_raw, encoding="utf-8")

            # Release v2.2.0 packed under `agy-harness-kit-main/` with default `python` command
            _create_fake_plugin_tree(
                stage_src,
                version="2.2.0",
                mcp_command="python",
                mcp_prefix_args=[],
                extra_files={"scripts/new_feature.py": "# v2.2.0 feature\n"},
            )
            zip_bytes, zip_sha = _build_zip_bytes(stage_src, top_dir="agy-harness-kit-main")
            dl_url = "https://github.com/rozetkaaaa/agy-harness-kit/archive/refs/heads/main.zip"

            class _ZipOpener:
                def open(self, req: urllib.request.Request, timeout: float = 10.0) -> _FakeHTTPResponse:
                    return _FakeHTTPResponse(zip_bytes, url=req.full_url)

            # Start local loopback server stub to verify RefreshMcpServers best-effort RPC
            captured_rpc: dict[str, object] = {}

            class _RefreshHandler(http.server.BaseHTTPRequestHandler):
                def do_POST(self) -> None:
                    length = int(self.headers.get("Content-Length", "0"))
                    body = self.rfile.read(length)
                    captured_rpc["path"] = self.path
                    captured_rpc["token"] = self.headers.get("x-codeium-csrf-token")
                    captured_rpc["body"] = json.loads(body.decode("utf-8"))
                    resp_body = b"{}"
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(resp_body)))
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.wfile.write(resp_body)

                def log_message(self, format: str, *args: object) -> None:
                    return

            srv = http.server.HTTPServer(("127.0.0.1", 0), _RefreshHandler)
            srv.timeout = 5.0
            port = srv.server_address[1]
            t = threading.Thread(target=srv.handle_request, daemon=True)
            t.start()
            try:
                env_patch = {
                    "ANTIGRAVITY_CSRF_TOKEN": "test-csrf-token-123",
                    "ANTIGRAVITY_LS_ADDRESS": f"127.0.0.1:{port}",
                }
                with (
                    mock.patch.object(updater, "_build_https_opener", return_value=_ZipOpener()),
                    mock.patch.dict(os.environ, env_patch, clear=False),
                ):
                    res = updater.apply_update(
                        plugin_root=root,
                        data_dir=data,
                        download_url=dl_url,
                        expected_sha256=zip_sha,
                    )
            finally:
                t.join(timeout=2.0)
                srv.server_close()

            self.assertTrue(res["ok"], res)
            self.assertTrue(res["updated"])
            self.assertEqual(res["old_version"], "2.0.0")
            self.assertEqual(res["new_version"], "2.2.0")
            self.assertTrue(res["sha256_verified"])
            self.assertTrue(res["mcp_config_preserved"])
            self.assertTrue(res["mcp_refreshed"])
            self.assertEqual(
                captured_rpc.get("path"),
                "/exa.language_server_pb.LanguageServerService/RefreshMcpServers",
            )
            self.assertEqual(captured_rpc.get("token"), "test-csrf-token-123")
            self.assertEqual(
                captured_rpc.get("body"),
                {"serverName": "agy-harness-kit_harness"},
            )

            # Verify live tree upgraded, stale file removed, new file present
            self.assertEqual(updater._read_installed_version(root), "2.2.0")
            self.assertTrue((root / "scripts" / "new_feature.py").is_file())
            self.assertFalse((root / "scripts" / "old_stale_file.py").exists())
            self.assertIn(
                "card v2.2.0",
                (root / "ui" / "dist" / "harness_card.html").read_text(encoding="utf-8"),
            )

            # Verify adapted `py -3` preserved while new env flag from v2.2.0 kept
            live_mcp = json.loads((root / "mcp_config.json").read_text(encoding="utf-8"))
            harness_srv = live_mcp["mcpServers"]["harness"]
            self.assertEqual(harness_srv["command"], "py")
            self.assertEqual(harness_srv["args"], ["-3", "${PLUGIN_ROOT}/server/mcp_server.py"])
            self.assertEqual(harness_srv["env"]["NEW_FEATURE_FLAG"], "v2.2.0")

            # Verify developer ui/node_modules preserved in live tree and excluded from backup
            self.assertEqual(
                (root / "ui" / "node_modules" / "esbuild" / "marker.txt").read_text(encoding="utf-8"),
                "keep-dev-deps",
            )
            backup_path = Path(res["backup_path"])
            self.assertTrue(backup_path.is_dir())
            self.assertFalse((backup_path / "ui" / "node_modules").exists())
            self.assertEqual(updater._read_installed_version(backup_path), "2.0.0")

            # Verify PLUGIN_DATA files untouched byte-for-byte
            self.assertEqual((data / "settings.json").read_text(encoding="utf-8"), settings_raw)
            self.assertEqual((data / "metrics.json").read_text(encoding="utf-8"), metrics_raw)
            self.assertEqual((data / "recent_files.json").read_text(encoding="utf-8"), recent_raw)

            # Manual rollback_update restores v2.0.0 + stale file while keeping node_modules & PLUGIN_DATA
            with mock.patch.dict(os.environ, {"ANTIGRAVITY_CSRF_TOKEN": ""}, clear=False):
                rb = updater.rollback_update(plugin_root=root, data_dir=data)
            self.assertTrue(rb["ok"], rb)
            self.assertTrue(rb["restored"])
            self.assertEqual(rb["previous_version"], "2.2.0")
            self.assertEqual(rb["restored_version"], "2.0.0")
            self.assertEqual(updater._read_installed_version(root), "2.0.0")
            self.assertTrue((root / "scripts" / "old_stale_file.py").is_file())
            self.assertFalse((root / "scripts" / "new_feature.py").exists())
            self.assertIn(
                "card v2.0.0",
                (root / "ui" / "dist" / "harness_card.html").read_text(encoding="utf-8"),
            )
            self.assertTrue((root / "ui" / "node_modules" / "esbuild" / "marker.txt").is_file())
            self.assertEqual((data / "settings.json").read_text(encoding="utf-8"), settings_raw)

    def test_preserves_python3_mcp_adaptation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "plugin"
            data = Path(td) / "data"
            stage_src = Path(td) / "release"
            _create_fake_plugin_tree(root, version="2.0.0", mcp_command="python3")
            _create_fake_plugin_tree(stage_src, version="2.1.0", mcp_command="python")
            zip_bytes, zip_sha = _build_zip_bytes(stage_src)
            url = "https://github.com/rozetkaaaa/agy-harness-kit/releases/download/v2.1.0/pkg.zip"

            class _ZipOpener:
                def open(self, req: urllib.request.Request, timeout: float = 10.0) -> _FakeHTTPResponse:
                    return _FakeHTTPResponse(zip_bytes, url=req.full_url)

            with (
                mock.patch.object(updater, "_build_https_opener", return_value=_ZipOpener()),
                mock.patch.dict(os.environ, {"ANTIGRAVITY_CSRF_TOKEN": ""}, clear=False),
            ):
                res = updater.apply_update(
                    plugin_root=root,
                    data_dir=data,
                    download_url=url,
                    expected_sha256=zip_sha,
                )

            self.assertTrue(res["ok"], res)
            self.assertTrue(res["mcp_config_preserved"])
            self.assertFalse(res["mcp_refreshed"])
            mcp = json.loads((root / "mcp_config.json").read_text(encoding="utf-8"))
            self.assertEqual(mcp["mcpServers"]["harness"]["command"], "python3")
            self.assertEqual(mcp["mcpServers"]["harness"]["args"], ["${PLUGIN_ROOT}/server/mcp_server.py"])

    def test_corrupt_package_rejected_at_pre_verify_gate(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "plugin"
            data = Path(td) / "data"
            bad_stage = Path(td) / "bad_release"
            _create_fake_plugin_tree(root, version="2.0.0")
            _create_fake_plugin_tree(bad_stage, version="2.3.0", verify_should_pass=False)
            zip_bytes, zip_sha = _build_zip_bytes(bad_stage)
            url = "https://github.com/rozetkaaaa/agy-harness-kit/releases/download/v2.3.0/bad.zip"

            class _ZipOpener:
                def open(self, req: urllib.request.Request, timeout: float = 10.0) -> _FakeHTTPResponse:
                    return _FakeHTTPResponse(zip_bytes, url=req.full_url)

            with mock.patch.object(updater, "_build_https_opener", return_value=_ZipOpener()):
                res = updater.apply_update(
                    plugin_root=root,
                    data_dir=data,
                    download_url=url,
                    expected_sha256=zip_sha,
                )

            self.assertFalse(res["ok"])
            self.assertEqual(res.get("error_code"), "pre_verify_failed")
            self.assertEqual(updater._read_installed_version(root), "2.0.0")

    def test_automatic_rollback_on_post_swap_verification_failure(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "plugin"
            data = Path(td) / "data"
            stage_src = Path(td) / "release"

            # Put a marker inside ui/node_modules (excluded from staging & backup, present ONLY in live root!)
            # so staging verify_plugin passes, then post-swap verify_plugin on live root fails!
            _create_fake_plugin_tree(
                root,
                version="2.0.0",
                extra_files={
                    "scripts/original_marker.py": "v2.0.0-original",
                    "ui/node_modules/trigger_post_fail": "boom",
                },
            )
            _create_fake_plugin_tree(
                stage_src,
                version="2.4.0",
                extra_files={"scripts/bad_v240.py": "should-be-rolled-back"},
                verify_fail_if_marker="ui/node_modules/trigger_post_fail",
            )
            zip_bytes, zip_sha = _build_zip_bytes(stage_src)
            url = "https://github.com/rozetkaaaa/agy-harness-kit/releases/download/v2.4.0/pkg.zip"

            class _ZipOpener:
                def open(self, req: urllib.request.Request, timeout: float = 10.0) -> _FakeHTTPResponse:
                    return _FakeHTTPResponse(zip_bytes, url=req.full_url)

            with mock.patch.object(updater, "_build_https_opener", return_value=_ZipOpener()):
                res = updater.apply_update(
                    plugin_root=root,
                    data_dir=data,
                    download_url=url,
                    expected_sha256=zip_sha,
                )

            self.assertFalse(res["ok"])
            self.assertTrue(res.get("rolled_back"))
            self.assertEqual(res.get("error_code"), "swap_failed_rolled_back")
            self.assertEqual(res.get("current_version"), "2.0.0")
            # Live tree was automatically restored to v2.0.0
            self.assertEqual(updater._read_installed_version(root), "2.0.0")
            self.assertTrue((root / "scripts" / "original_marker.py").is_file())
            self.assertFalse((root / "scripts" / "bad_v240.py").exists())
            self.assertTrue((root / "ui" / "node_modules" / "trigger_post_fail").is_file())

    def test_backup_retention_keeps_only_latest_two(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "plugin"
            data = Path(td) / "data"
            _create_fake_plugin_tree(root, version="2.0.0")

            for next_ver in ("2.1.0", "2.2.0", "2.3.0"):
                stage_src = Path(td) / f"stage_{next_ver}"
                _create_fake_plugin_tree(stage_src, version=next_ver)
                zip_bytes, zip_sha = _build_zip_bytes(stage_src)
                url = f"https://github.com/rozetkaaaa/agy-harness-kit/releases/download/v{next_ver}/pkg.zip"

                class _ZipOpener:
                    def __init__(self, payload: bytes) -> None:
                        self._payload = payload

                    def open(self, req: urllib.request.Request, timeout: float = 10.0) -> _FakeHTTPResponse:
                        return _FakeHTTPResponse(self._payload, url=req.full_url)

                with (
                    mock.patch.object(updater, "_build_https_opener", return_value=_ZipOpener(zip_bytes)),
                    mock.patch.dict(os.environ, {"ANTIGRAVITY_CSRF_TOKEN": ""}, clear=False),
                ):
                    res = updater.apply_update(
                        plugin_root=root,
                        data_dir=data,
                        download_url=url,
                        expected_sha256=zip_sha,
                    )
                self.assertTrue(res["ok"], res)
                time.sleep(0.02)

            backups = updater._list_valid_backups(data)
            self.assertEqual(len(backups), updater.MAX_BACKUPS)
            backup_versions = [updater._read_installed_version(b) for b in backups]
            self.assertEqual(backup_versions, ["2.2.0", "2.1.0"])

    def test_rollback_when_no_backups_exist(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "plugin"
            data = Path(td) / "data"
            _create_fake_plugin_tree(root, version="2.1.0")
            res = updater.rollback_update(plugin_root=root, data_dir=data)
            self.assertFalse(res["ok"])
            self.assertFalse(res["restored"])
            self.assertIn("не найдены", res["message"])

    def test_refuses_downgrade_and_same_version_unless_forced(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "plugin"
            data = Path(td) / "data"
            older_stage = Path(td) / "older_200"
            same_stage = Path(td) / "same_210"
            _create_fake_plugin_tree(root, version="2.1.0")
            _create_fake_plugin_tree(older_stage, version="2.0.0")
            _create_fake_plugin_tree(same_stage, version="2.1.0")

            older_zip, older_sha = _build_zip_bytes(older_stage)
            same_zip, same_sha = _build_zip_bytes(same_stage)
            url_old = "https://github.com/rozetkaaaa/agy-harness-kit/archive/refs/heads/main.zip"
            url_same = "https://github.com/rozetkaaaa/agy-harness-kit/releases/download/v2.1.0/pkg.zip"

            class _PayloadOpener:
                def __init__(self, payload: bytes) -> None:
                    self._payload = payload

                def open(self, req: urllib.request.Request, timeout: float = 10.0) -> _FakeHTTPResponse:
                    return _FakeHTTPResponse(self._payload, url=req.full_url)

            # 1. Downgrade 2.1.0 -> 2.0.0 MUST be blocked by default
            with mock.patch.object(updater, "_build_https_opener", return_value=_PayloadOpener(older_zip)):
                res_down = updater.apply_update(
                    plugin_root=root,
                    data_dir=data,
                    download_url=url_old,
                    expected_sha256=older_sha,
                )
            self.assertTrue(res_down["ok"], res_down)
            self.assertFalse(res_down["updated"])
            self.assertTrue(res_down.get("up_to_date"))
            self.assertTrue(res_down.get("downgrade_blocked"))
            self.assertEqual(updater._read_installed_version(root), "2.1.0")

            # 2. Same version 2.1.0 -> 2.1.0 MUST be skipped by default
            with mock.patch.object(updater, "_build_https_opener", return_value=_PayloadOpener(same_zip)):
                res_same = updater.apply_update(
                    plugin_root=root,
                    data_dir=data,
                    download_url=url_same,
                    expected_sha256=same_sha,
                )
            self.assertTrue(res_same["ok"], res_same)
            self.assertFalse(res_same["updated"])
            self.assertTrue(res_same.get("up_to_date"))
            self.assertFalse(res_same.get("downgrade_blocked"))
            self.assertEqual(updater._read_installed_version(root), "2.1.0")

            # 3. Explicit force=True allows intentional reinstall/downgrade
            with (
                mock.patch.object(updater, "_build_https_opener", return_value=_PayloadOpener(older_zip)),
                mock.patch.dict(os.environ, {"ANTIGRAVITY_CSRF_TOKEN": ""}, clear=False),
            ):
                res_force = updater.apply_update(
                    plugin_root=root,
                    data_dir=data,
                    download_url=url_old,
                    expected_sha256=older_sha,
                    force=True,
                )
            self.assertTrue(res_force["ok"], res_force)
            self.assertTrue(res_force["updated"])
            self.assertEqual(updater._read_installed_version(root), "2.0.0")


class TestCliInterface(unittest.TestCase):
    def test_cli_status_json_and_quiet(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "plugin"
            data = Path(td) / "data"
            _create_fake_plugin_tree(root, version="2.1.0")

            buf = io.StringIO()
            with mock.patch.object(sys, "stdout", buf):
                code = updater.main(
                    ["status", "--json", "--plugin-root", str(root), "--data-dir", str(data)]
                )
            self.assertEqual(code, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["current_version"], "2.1.0")

            quiet_buf = io.StringIO()
            with mock.patch.object(sys, "stdout", quiet_buf):
                code2 = updater.main(
                    ["status", "--quiet", "--plugin-root", str(root), "--data-dir", str(data)]
                )
            self.assertEqual(code2, 0)
            self.assertEqual(quiet_buf.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
