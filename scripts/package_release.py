#!/usr/bin/env python3
"""Portable release packager for Antigravity Harness Kit (agy-harness-kit).

Stdlib-only (compatible with `python -S`, zero hardcoded user paths/usernames).
Builds clean, privacy-safe GitHub release trees and portable `.zip` archives:
  - Excludes node_modules, __pycache__, .git, *.pyc, logs, secrets, and personal
    runtime data (recent_files.json, metrics.json, turn_state/, plugin-data/).
  - Embeds sanitized `defaults/settings.preset.json` (optionally refreshed from
    live PLUGIN_DATA/settings.json via `--sync-live-preset`).
  - Runs a strict portability & privacy scan on every staged file before writing
    the ZIP archive so zero usernames or home paths can ever leak.
  - Preserves POSIX +x permissions on `.sh` and `scripts/*.py` inside the ZIP.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import shutil
import stat
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

# Ensure sibling scripts/ directory is importable even under `python -S`
_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import verify_plugin as vp  # noqa: E402

EXCLUDED_DIRS = frozenset(
    {
        "node_modules",
        "__pycache__",
        ".git",
        ".venv",
        "venv",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".vscode",
        ".idea",
        "turn_state",
        "plugin-data",
        "plugin_data",
        "screenshots",
    }
)

EXCLUDED_FILES = frozenset(
    {
        "recent_files.json",
        "metrics.json",
        "settings.json",
        "config.json",
        ".env",
        ".coverage",
        ".DS_Store",
        "Thumbs.db",
        "package-lock.json",
    }
)

EXCLUDED_EXTS = frozenset(
    {".pyc", ".pyo", ".pyd", ".log", ".tmp", ".lock", ".bak", ".pem", ".key"}
)

# Files owned exclusively by a standalone release repository (preserved during sync)
REPO_WRAPPER_FILES = frozenset(
    {"install.ps1", "install.sh", "uninstall.ps1", "LICENSE", ".gitignore"}
)

DEFAULT_PRESET_FALLBACK: dict[str, Any] = {
    "schema_version": 2,
    "anti_sycophancy_mode": "balanced",
    "epistemic_symmetry": True,
    "verify_before_edit_gate": True,
    "devils_advocate_mode": False,
    "force_copyable_file_paths": True,
    "inject_file_path_footer": False,
    "auto_track_file_deck": True,
    "compact_file_rows": True,
    "safe_script_confirm": True,
}


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _clean_env_path(key: str) -> str:
    val = os.environ.get(key, "").strip()
    if not val or "${" in val or "%PLUGIN_" in val.upper():
        return ""
    return val


def _resolve_live_data_dir() -> Path:
    env_dir = _clean_env_path("PLUGIN_DATA")
    if env_dir:
        return Path(env_dir)
    app_data = _clean_env_path("ANTIGRAVITY_APP_DATA_DIR")
    if app_data:
        return Path(app_data) / "plugin_data" / "agy-harness-kit"
    live_app_dir = Path.home() / ".gemini" / "antigravity" / "plugin_data" / "agy-harness-kit"
    if live_app_dir.is_dir() or live_app_dir.parent.is_dir():
        return live_app_dir
    return Path.home() / ".gemini" / "config" / "plugin-data" / "agy-harness-kit"


def sanitize_preset(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Filter arbitrary settings dict to strictly portable v2.0 toggle keys only."""
    base = dict(DEFAULT_PRESET_FALLBACK)
    if isinstance(raw, dict):
        mode = raw.get("anti_sycophancy_mode")
        if mode in {"off", "balanced", "strict"}:
            base["anti_sycophancy_mode"] = mode
        for key in vp.REQUIRED_PRESET_BOOL_KEYS:
            if key in raw and isinstance(raw[key], bool):
                base[key] = raw[key]
        if isinstance(raw.get("updated_at"), str) and raw["updated_at"].strip():
            base["updated_at"] = raw["updated_at"].strip()
    if "updated_at" not in base:
        base["updated_at"] = (
            datetime.datetime.now(datetime.timezone.utc)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )
    return base


def load_clean_preset(plugin_root: Path, *, sync_live_preset: bool = False) -> dict[str, Any]:
    preset_data: dict[str, Any] | None = None
    existing_preset = plugin_root / "defaults" / "settings.preset.json"
    if existing_preset.is_file():
        try:
            preset_data = json.loads(existing_preset.read_text(encoding="utf-8"))
        except Exception:
            preset_data = None

    if sync_live_preset:
        live_settings = _resolve_live_data_dir() / "settings.json"
        if live_settings.is_file():
            try:
                live_data = json.loads(live_settings.read_text(encoding="utf-8"))
                if isinstance(live_data, dict):
                    merged = dict(preset_data or {})
                    merged.update(live_data)
                    preset_data = merged
            except Exception:
                pass

    return sanitize_preset(preset_data)


def _should_exclude_rel(rel_parts: tuple[str, ...], filename: str) -> bool:
    for part in rel_parts[:-1]:
        if part in EXCLUDED_DIRS:
            return True
    fname_lower = filename.lower()
    if filename in EXCLUDED_FILES or fname_lower in EXCLUDED_FILES:
        return True
    if fname_lower.startswith(".env."):
        return True
    if Path(filename).suffix.lower() in EXCLUDED_EXTS:
        return True
    return False


def collect_clean_files(source_dir: Path) -> list[tuple[Path, str]]:
    """Return sorted list of (abs_path, posix_rel_path) excluding junk & personal files."""
    collected: list[tuple[Path, str]] = []
    source_root = source_dir.resolve()

    for root, dirs, files in os.walk(source_root):
        dirs[:] = sorted(d for d in dirs if d not in EXCLUDED_DIRS)
        for fname in sorted(files):
            abs_p = Path(root) / fname
            rel_p = abs_p.relative_to(source_root)
            if _should_exclude_rel(rel_p.parts, fname):
                continue
            collected.append((abs_p, rel_p.as_posix()))

    return collected


def stage_into_repo(
    plugin_root: Path,
    repo_dir: Path,
    *,
    preset: dict[str, Any],
    keep_repo_readme: bool = False,
) -> list[str]:
    """Sync clean plugin files into a standalone GitHub repository directory."""
    repo_dir = repo_dir.resolve()
    repo_dir.mkdir(parents=True, exist_ok=True)

    source_files = collect_clean_files(plugin_root)
    desired_rels = {rel for _, rel in source_files}
    desired_rels.add("defaults/settings.preset.json")

    # Remove stale synced plugin files in repo_dir while keeping .git and repo wrapper files
    for root, dirs, files in os.walk(repo_dir):
        dirs[:] = [d for d in dirs if d != ".git"]
        for fname in files:
            abs_p = Path(root) / fname
            rel = abs_p.relative_to(repo_dir).as_posix()
            if rel in REPO_WRAPPER_FILES or (keep_repo_readme and rel == "README.md"):
                continue
            if rel not in desired_rels:
                abs_p.unlink(missing_ok=True)

    synced: list[str] = []
    for abs_src, rel in source_files:
        if keep_repo_readme and rel == "README.md" and (repo_dir / "README.md").is_file():
            continue
        dest = repo_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(abs_src, dest)
        synced.append(rel)

    # Always write sanitized defaults/settings.preset.json
    preset_dest = repo_dir / "defaults" / "settings.preset.json"
    preset_dest.parent.mkdir(parents=True, exist_ok=True)
    preset_dest.write_text(
        json.dumps(preset, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if "defaults/settings.preset.json" not in synced:
        synced.append("defaults/settings.preset.json")

    return sorted(synced)


def build_portable_zip(
    source_dir: Path,
    zip_out: Path,
    *,
    top_dir_name: str = "agy-harness-kit",
    preset: dict[str, Any],
) -> dict[str, Any]:
    """Create a deterministic, privacy-verified portable `.zip` archive."""
    source_dir = source_dir.resolve()
    zip_out = zip_out.resolve()
    zip_out.parent.mkdir(parents=True, exist_ok=True)

    # First run strict portability & privacy scan on source_dir
    home_variants, usernames = vp._runtime_user_patterns()
    port_res = vp.check_portability_scan(source_dir, home_variants, usernames)
    if not port_res["passed"]:
        raise RuntimeError(
            f"Portability/privacy scan failed on {source_dir}: {port_res['summary']} -> {port_res['details']}"
        )

    files = collect_clean_files(source_dir)
    if not files:
        raise RuntimeError(f"No packagable files found in {source_dir}")

    preset_bytes = (json.dumps(preset, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    written_entries: list[str] = []

    tmp_zip = zip_out.with_suffix(zip_out.suffix + f".tmp.{os.getpid()}")
    try:
        with zipfile.ZipFile(tmp_zip, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            has_preset = False
            for abs_p, rel in files:
                arcname = f"{top_dir_name}/{rel}" if top_dir_name else rel
                data = preset_bytes if rel == "defaults/settings.preset.json" else abs_p.read_bytes()
                if rel.endswith(".sh"):
                    data = data.replace(b"\r\n", b"\n")
                if rel == "defaults/settings.preset.json":
                    has_preset = True

                zi = zipfile.ZipInfo(arcname)
                zi.date_time = (2026, 12, 7, 10, 0, 0)
                zi.compress_type = zipfile.ZIP_DEFLATED
                is_exec = (
                    rel.endswith(".sh")
                    or (rel.startswith("scripts/") and rel.endswith(".py"))
                    or rel == "server/mcp_server.py"
                )
                mode = (stat.S_IFREG | 0o755) if is_exec else (stat.S_IFREG | 0o644)
                zi.external_attr = mode << 16
                zf.writestr(zi, data)
                written_entries.append(arcname)

            if not has_preset:
                arcname = (
                    f"{top_dir_name}/defaults/settings.preset.json"
                    if top_dir_name
                    else "defaults/settings.preset.json"
                )
                zi = zipfile.ZipInfo(arcname)
                zi.date_time = (2026, 12, 7, 10, 0, 0)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = (stat.S_IFREG | 0o644) << 16
                zf.writestr(zi, preset_bytes)
                written_entries.append(arcname)

        os.replace(tmp_zip, zip_out)
    finally:
        if tmp_zip.exists():
            tmp_zip.unlink(missing_ok=True)

    size_bytes = zip_out.stat().st_size
    return {
        "zip_path": str(zip_out),
        "size_bytes": size_bytes,
        "size_kib": round(size_bytes / 1024, 2),
        "file_count": len(written_entries),
        "entries": written_entries,
    }


def verify_zip_archive(
    zip_path: Path,
    *,
    top_dir_name: str = "agy-harness-kit",
    run_tests: bool = False,
) -> dict[str, Any]:
    """Extract ZIP to a clean temp directory and run verify_plugin.py against it."""
    tmp_dir = Path(tempfile.mkdtemp(prefix="agy-harness-zip-verify-"))
    try:
        with zipfile.ZipFile(zip_path, mode="r") as zf:
            names = zf.namelist()
            # Guard against zip-slip or accidental node_modules/__pycache__/personal data
            bad_entries = [
                n
                for n in names
                if ".." in Path(n).parts
                or any(part in EXCLUDED_DIRS for part in Path(n).parts)
                or Path(n).name.lower() in EXCLUDED_FILES
            ]
            if bad_entries:
                return {
                    "passed": False,
                    "error": f"Forbidden entries inside ZIP: {bad_entries[:10]}",
                }
            zf.extractall(tmp_dir)

        extracted_root = tmp_dir / top_dir_name if top_dir_name else tmp_dir
        report = vp.run_all_checks(extracted_root, skip_tests=not run_tests)
        return report
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = argparse.ArgumentParser(
        description="Package agy-harness-kit into a clean GitHub repo and/or portable .zip."
    )
    parser.add_argument(
        "--plugin-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Source plugin directory (default: parent of scripts/).",
    )
    parser.add_argument(
        "--repo-dir",
        type=Path,
        default=None,
        help="Optional standalone GitHub repo directory to sync clean plugin files into.",
    )
    parser.add_argument(
        "--keep-repo-readme",
        action="store_true",
        help="When syncing into --repo-dir, preserve an existing repo-root README.md.",
    )
    parser.add_argument(
        "--zip-out",
        type=Path,
        default=None,
        help="Optional output path for portable .zip archive.",
    )
    parser.add_argument(
        "--sync-live-preset",
        action="store_true",
        help="Read sanitized toggles from live PLUGIN_DATA/settings.json for defaults/settings.preset.json.",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Extract built ZIP into a temp dir and run static verify_plugin checks.",
    )
    parser.add_argument(
        "--verify-full",
        action="store_true",
        help="Extract built ZIP into a temp dir and run full verify_plugin checks including all unit tests.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print JSON output only.",
    )
    args = parser.parse_args(argv)

    plugin_root = args.plugin_root.resolve()
    preset = load_clean_preset(plugin_root, sync_live_preset=args.sync_live_preset)

    result: dict[str, Any] = {
        "ok": True,
        "preset": preset,
    }

    if args.repo_dir is not None:
        synced = stage_into_repo(
            plugin_root,
            args.repo_dir,
            preset=preset,
            keep_repo_readme=args.keep_repo_readme,
        )
        result["repo_dir"] = str(args.repo_dir.resolve())
        result["repo_synced_count"] = len(synced)

    if args.zip_out is not None:
        zip_source = args.repo_dir.resolve() if args.repo_dir is not None else plugin_root
        zip_info = build_portable_zip(zip_source, args.zip_out, preset=preset)
        result["zip"] = {
            "path": zip_info["zip_path"],
            "size_bytes": zip_info["size_bytes"],
            "size_kib": zip_info["size_kib"],
            "file_count": zip_info["file_count"],
        }

        if args.verify or args.verify_full:
            verify_report = verify_zip_archive(
                args.zip_out.resolve(), run_tests=args.verify_full
            )
            result["zip_verify"] = {
                "passed": bool(verify_report.get("passed")),
                "passed_count": verify_report.get("passed_count"),
                "total_checks": verify_report.get("total_checks"),
                "failed_count": verify_report.get("failed_count"),
                "error": verify_report.get("error"),
            }
            if not verify_report.get("passed"):
                result["ok"] = False
                result["zip_verify_checks"] = verify_report.get("checks", [])

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("=== Antigravity Harness Kit Release Packager ===")
        if "repo_dir" in result:
            print(f"  [SYNC] Synced {result['repo_synced_count']} clean files -> {result['repo_dir']}")
        if "zip" in result:
            z = result["zip"]
            print(f"  [ZIP]  Built {z['file_count']} files ({z['size_kib']} KiB) -> {z['path']}")
        if "zip_verify" in result:
            zv = result["zip_verify"]
            badge = "PASS" if zv["passed"] else "FAIL"
            print(
                f"  [{badge}] Extracted ZIP verification: "
                f"{zv.get('passed_count')}/{zv.get('total_checks')} checks passed"
            )
        print(json.dumps(result, ensure_ascii=False, indent=2))

    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
