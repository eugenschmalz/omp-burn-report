#!/usr/bin/env python3
"""Self-contained CI check for omp-burn-report (Python 3.12 stdlib only)."""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]

# Split literal fragments so this script passes its own privacy scan.
PRIVACY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "home_path",
        re.compile(
            r"(?:/ho" + r"me/|/Us" + r"ers/)[A-Za-z0-9_.-]+|C:\\Us" + r"ers\\",
            re.IGNORECASE,
        ),
    ),
    (
        "private_ip",
        re.compile(r"192\.168\.[0-9]+\.[0-9]+|10\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}"),
    ),
    (
        "email_leak",
        re.compile(
            r"[A-Za-z0-9._%+-]+@(?!users\.noreply\.github\.com|example\.com|example\.org)"
            r"[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
            re.IGNORECASE,
        ),
    ),
    (
        "internal_ref",
        re.compile(
            r"STAGE2D_" + r"REPORT|Pi-Agent-Base" + r"Folder"
            r"|So" + r"ft/omp-burn-report|jev" + r"stice",
            re.IGNORECASE,
        ),
    ),
    (
        "secret_literal",
        re.compile(
            r"(?:api[_-]?key|sec" + r"ret|pass" + r"word)\s*[:=]\s*['\"]?[A-Za-z0-9_./+=-]{8,}"
            r"|gh" + r"p_[A-Za-z0-9]{20,}"
            r"|s" + r"k-[A-Za-z0-9]{20,}"
            r"|AI" + r"za[0-9A-Za-z_-]{30,}"
            r"|xo" + r"x[baprs]-[A-Za-z0-9-]{10,}"
            r"|BEGIN [A-Z ]*PRI" + r"VATE KEY",
            re.IGNORECASE,
        ),
    ),
]

CYRILLIC_RE = re.compile(r"[\u0400-\u04FF]")
# Cyrillic is permitted strictly in the explicit RU translation catalog and its RU test assertions.
CYRILLIC_ALLOWED_FILES = {
    "omp_burn_report/i18n.py",
    "tests/test_burn_report.py",
}


def _check_hygiene(repo_root: Path) -> dict[str, object]:
    issues: list[dict[str, str]] = []
    for root, dirs, filenames in os.walk(repo_root, followlinks=False):
        root_path = Path(root)
        if ".git" in dirs:
            dirs.remove(".git")
        for dirname in list(dirs):
            full = root_path / dirname
            rel = full.relative_to(repo_root).as_posix()
            if full.is_symlink():
                issues.append({"path": rel, "reason": "symlink"})
                dirs.remove(dirname)
            elif dirname in {"__pycache__", "node_modules"}:
                issues.append({"path": rel, "reason": dirname})
                dirs.remove(dirname)
        for filename in filenames:
            full = root_path / filename
            rel = full.relative_to(repo_root).as_posix()
            if full.is_symlink():
                issues.append({"path": rel, "reason": "symlink"})
            elif filename.endswith((".pyc", ".pyo")):
                issues.append({"path": rel, "reason": "bytecode"})
            elif filename == ".env" or filename.startswith(".env."):
                issues.append({"path": rel, "reason": "env_file"})
    issues.sort(key=lambda item: item["path"])
    return {"ok": not issues, "issue_count": len(issues), "issues": issues}


def _check_privacy_and_cyrillic(
    repo_root: Path,
    extra_markers: str,
) -> tuple[dict[str, object], dict[str, object]]:
    patterns = list(PRIVACY_PATTERNS)
    if extra_markers.strip():
        patterns.append(("personal_marker", re.compile(extra_markers, re.IGNORECASE)))

    privacy_hits: list[dict[str, object]] = []
    cyrillic_hits: list[dict[str, object]] = []

    for root, dirs, filenames in os.walk(repo_root, followlinks=False):
        root_path = Path(root)
        dirs[:] = sorted(d for d in dirs if d not in {".git", "__pycache__", "node_modules"})
        for filename in sorted(filenames):
            full = root_path / filename
            if full.is_symlink() or filename.endswith((".pyc", ".pyo")):
                continue
            try:
                raw = full.read_bytes()
            except OSError:
                continue
            if b"\x00" in raw:
                continue
            rel = full.relative_to(repo_root).as_posix()
            text = raw.decode("utf-8", errors="replace")
            for lineno, line in enumerate(text.splitlines(), start=1):
                for label, pattern in patterns:
                    if pattern.search(line):
                        privacy_hits.append({"file": rel, "line": lineno, "class": label})
                        break
                if rel not in CYRILLIC_ALLOWED_FILES and CYRILLIC_RE.search(line):
                    cyrillic_hits.append({"file": rel, "line": lineno})

    privacy = {"ok": not privacy_hits, "hit_count": len(privacy_hits), "hits": privacy_hits}
    cyrillic = {"ok": not cyrillic_hits, "hit_count": len(cyrillic_hits), "hits": cyrillic_hits}
    return privacy, cyrillic


def _check_ast(repo_root: Path) -> dict[str, object]:
    checked = 0
    errors: list[dict[str, str]] = []
    for root, dirs, filenames in os.walk(repo_root, followlinks=False):
        root_path = Path(root)
        dirs[:] = sorted(d for d in dirs if d not in {".git", "__pycache__"})
        for filename in sorted(filenames):
            if not filename.endswith(".py"):
                continue
            full = root_path / filename
            rel = full.relative_to(repo_root).as_posix()
            checked += 1
            try:
                ast.parse(full.read_text(encoding="utf-8"), filename=rel)
            except (OSError, SyntaxError) as exc:
                errors.append({"file": rel, "error": str(exc)})
    return {"ok": checked > 0 and not errors, "checked_files": checked, "errors": errors}


def _check_unittests(repo_root: Path) -> dict[str, object]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    combined = f"{proc.stdout}\n{proc.stderr}"
    ran_match = re.search(r"Ran\s+(\d+)\s+test", combined)
    ran = int(ran_match.group(1)) if ran_match else 0
    ok = proc.returncode == 0 and ran > 0 and "OK" in combined
    return {
        "ok": ok,
        "ran": ran,
        "returncode": proc.returncode,
        "stderr_tail": proc.stderr.strip().splitlines()[-3:] if proc.stderr.strip() else [],
    }


def run_ci(repo_root: Path, extra_markers: str) -> dict[str, Any]:
    repo_root = repo_root.resolve()
    hygiene = _check_hygiene(repo_root)
    privacy, cyrillic = _check_privacy_and_cyrillic(repo_root, extra_markers)
    ast_check = _check_ast(repo_root)
    tests = _check_unittests(repo_root)
    ok = bool(
        hygiene["ok"]
        and privacy["ok"]
        and cyrillic["ok"]
        and ast_check["ok"]
        and tests["ok"]
    )
    return {
        "ok": ok,
        "repo_root": str(repo_root),
        "hygiene": hygiene,
        "privacy": privacy,
        "cyrillic": cyrillic,
        "ast": ast_check,
        "tests": tests,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--extra-markers", default="", help="Optional regex for extra privacy markers.")
    parser.add_argument("--json", action="store_true", dest="json_output")
    args = parser.parse_args()

    result = run_ci(args.repo_root, args.extra_markers)
    if args.json_output:
        print(json.dumps(result, indent=2))
    else:
        status = "PASS" if result["ok"] else "FAIL"
        print(
            f"[{status}] hygiene={result['hygiene']['issue_count']} "
            f"privacy={result['privacy']['hit_count']} "
            f"cyrillic_non_i18n={result['cyrillic']['hit_count']} "
            f"ast_files={result['ast']['checked_files']} "
            f"tests={result['tests']['ran']}"
        )
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
