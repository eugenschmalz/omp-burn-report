"""Unit and integration tests for omp-burn-report (stdlib unittest only)."""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import unittest

from omp_burn_report.cli import (
    main,
    read_live_quotas,
    read_smart_cache_events,
    resolve_default_agent_dir,
)

CYRILLIC_RE = re.compile(r"[\u0400-\u04FF]")


def _create_usage_db(db_path: Path) -> None:
    conn = sqlite3.connect(db_path)
    with conn:
        conn.execute(
            """
            CREATE TABLE usage_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                provider TEXT NOT NULL,
                account_key TEXT NOT NULL,
                email TEXT,
                limit_id TEXT NOT NULL,
                window_label TEXT,
                label TEXT,
                used_fraction REAL,
                status TEXT,
                resets_at INTEGER,
                recorded_at INTEGER NOT NULL
            )
            """
        )
        conn.execute(
            """
            INSERT INTO usage_history
            (provider, account_key, email, limit_id, window_label, label, used_fraction, status, resets_at, recorded_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "provider-alpha",
                "account:abcdef123456",
                "alice.dev@example.com",
                "5h",
                "5h",
                "5h",
                0.42,
                "ok",
                1_900_000_000_000,
                1_800_000_000_000,
            ),
        )
    conn.close()


def _write_synthetic_sessions(sessions_dir: Path) -> None:
    proj = sessions_dir / "proj-a"
    proj.mkdir(parents=True, exist_ok=True)
    record_warm = {
        "type": "message",
        "id": "msg-1",
        "timestamp": "2026-12-25T10:00:00+00:00",
        "message": {
            "role": "assistant",
            "provider": "provider-alpha",
            "model": "model-1",
            "usage": {
                "input": 2_000,
                "cacheRead": 80_000,
                "cacheWrite": 0,
                "output": 1_200,
                "cost": {"total": 0.05},
            },
        },
    }
    record_cold = {
        "type": "message",
        "id": "msg-2",
        "timestamp": "2026-12-25T12:00:00+00:00",
        "message": {
            "role": "assistant",
            "provider": "provider-alpha",
            "model": "model-1",
            "usage": {
                "input": 35_000,
                "cacheRead": 0,
                "cacheWrite": 0,
                "output": 900,
                "cost": {"total": 0.12},
            },
        },
    }
    record_routing = {
        "type": "model_usage",
        "id": "mu-1",
        "timestamp": "2026-12-25T12:05:00+00:00",
        "purpose": "find",
        "model": {"provider": "provider-beta", "id": "fast-router"},
        "usage": {
            "input": 1_500,
            "cacheRead": 0,
            "cacheWrite": 0,
            "output": 200,
            "cost": {"total": 0.01},
        },
    }

    # Main session file
    (proj / "sess-1.jsonl").write_text(
        "\n".join(json.dumps(r) for r in (record_warm, record_cold, record_routing)) + "\n",
        encoding="utf-8",
    )
    # Branched duplicate containing the exact same msg-1 entry (must deduplicate!)
    (proj / "sess-1-branch.jsonl").write_text(
        json.dumps(record_warm) + "\n",
        encoding="utf-8",
    )


def _write_smart_cache_events(events_path: Path) -> None:
    events = [
        {
            "kind": "pre_dispatch_compact",
            "ts": 1_766_650_000_000,
            "iso": "2026-12-25T12:00:00.000Z",
            "sessionId": "sess-1",
            "provider": "provider-alpha",
            "model": "model-1",
            "reason": "survival_below_breakeven",
            "contextTokens": 145_000,
            "postCompactTokens": 55_000,
            "gapMin": 40.0,
            "effectiveTtlMin": 15.0,
            "survivalProb": 0.2,
            "breakevenProb": 0.62,
            "expectedTokenSavings": 61_000,
            "outcome": "ok",
        },
        {
            "kind": "cascade_detected",
            "ts": 1_766_650_600_000,
            "iso": "2026-12-25T12:10:00.000Z",
            "sessionId": "sess-1",
            "provider": "provider-alpha",
            "model": "model-1",
            "contextTokens": 92_000,
            "cascadeCount": 2,
            "windowMin": 5.0,
            "hookInjected": True,
        },
    ]
    events_path.write_text(
        "\n".join(json.dumps(ev) for ev in events) + "\n",
        encoding="utf-8",
    )


class TestOmpBurnReport(unittest.TestCase):
    def test_resolve_default_agent_dir_env_precedence(self) -> None:
        self.assertEqual(
            resolve_default_agent_dir({"OMP_AGENT_DIR": "/tmp/a", "PI_CODING_AGENT_DIR": "/tmp/b"}),
            Path("/tmp/a"),
        )
        self.assertEqual(
            resolve_default_agent_dir({"PI_CODING_AGENT_DIR": "/tmp/b"}),
            Path("/tmp/b"),
        )

    def test_english_default_zero_cyrillic_masked_accounts_and_dedup(self) -> None:
        with tempfile.TemporaryDirectory(prefix="burn-test-") as td:
            root = Path(td)
            agent_dir = root / "agent"
            agent_dir.mkdir()
            _create_usage_db(agent_dir / "agent.db")
            _write_synthetic_sessions(agent_dir / "sessions")
            _write_smart_cache_events(agent_dir / "smart-cache-compact.events.jsonl")

            # Human EN output (default)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main(["--omp-dir", str(agent_dir), "--all"])
            self.assertEqual(rc, 0)
            out = buf.getvalue()
            self.assertIsNone(CYRILLIC_RE.search(out))
            self.assertIn("OMP QUOTA & TOKEN BURN REPORT", out)
            self.assertIn("al***@example.com", out)
            self.assertNotIn("alice.dev@example.com", out)
            self.assertIn("COMPACT OK", out)
            self.assertIn("CASCADE", out)

            # JSON EN output (default) — verifies deduplication (2 reqs, not 3) and masking
            jbuf = io.StringIO()
            with contextlib.redirect_stdout(jbuf):
                rc_json = main(["--omp-dir", str(agent_dir), "--all", "--json"])
            self.assertEqual(rc_json, 0)
            raw_json = jbuf.getvalue()
            self.assertIsNone(CYRILLIC_RE.search(raw_json))
            payload = json.loads(raw_json)
            self.assertEqual(payload["lang"], "en")
            self.assertEqual(payload["quotas"][0]["account"], "al***@example.com")
            by_prov = {p["provider"]: p for p in payload["providers"]}
            self.assertEqual(by_prov["provider-alpha"]["total"]["requests"], 2)
            self.assertEqual(by_prov["provider-alpha"]["total"]["uncachedInput"], 37_000)
            self.assertEqual(by_prov["provider-beta"]["buckets"]["omp_routing"]["requests"], 1)
            self.assertEqual(payload["smartCacheCompact"]["okCompacts"], 1)
            self.assertEqual(payload["smartCacheCompact"]["cascadeCount"], 1)
            self.assertEqual(payload["smartCacheCompact"]["estSavedTokens"], 61_000)

    def test_show_accounts_and_ru_lang(self) -> None:
        with tempfile.TemporaryDirectory(prefix="burn-test-ru-") as td:
            agent_dir = Path(td) / "agent"
            agent_dir.mkdir()
            _create_usage_db(agent_dir / "agent.db")
            _write_synthetic_sessions(agent_dir / "sessions")

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main(["--omp-dir", str(agent_dir), "--all", "--lang", "ru", "--show-accounts"])
            self.assertEqual(rc, 0)
            out = buf.getvalue()
            self.assertIn("alice.dev@example.com", out)
            self.assertIn("OMP КОНТРОЛЬ ЛИМИТОВ", out)
            self.assertIn("Срабатываний пока не было", out)

    def test_corrupted_sqlite_and_missing_events_degrade_safely(self) -> None:
        with tempfile.TemporaryDirectory(prefix="burn-test-corrupt-") as td:
            agent_dir = Path(td) / "agent"
            agent_dir.mkdir()
            bad_db = agent_dir / "agent.db"
            bad_db.write_text("not-a-sqlite-database", encoding="utf-8")

            self.assertEqual(read_live_quotas(bad_db), [])
            audit = read_smart_cache_events(agent_dir, None, [], None, env={})
            self.assertFalse(audit["exists"])
            self.assertEqual(audit["totalCompacts"], 0)

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main(["--omp-dir", str(agent_dir), "--all"])
            self.assertEqual(rc, 0)
            self.assertIn("No records in usage_history", buf.getvalue())

    def test_symlink_loop_skipped_in_sessions_dir(self) -> None:
        with tempfile.TemporaryDirectory(prefix="burn-test-sym-") as td:
            agent_dir = Path(td) / "agent"
            sessions_dir = agent_dir / "sessions"
            _write_synthetic_sessions(sessions_dir)
            proj = sessions_dir / "proj-a"
            os.symlink(proj, proj / "loop-self")

            jbuf = io.StringIO()
            with contextlib.redirect_stdout(jbuf):
                rc = main(["--omp-dir", str(agent_dir), "--all", "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(jbuf.getvalue())
            by_prov = {p["provider"]: p for p in payload["providers"]}
            self.assertEqual(by_prov["provider-alpha"]["total"]["requests"], 2)


if __name__ == "__main__":
    unittest.main()
