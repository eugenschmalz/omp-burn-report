# Architecture

## Overview

`omp-burn-report` is a zero-dependency Python `3.11+` read-only CLI that aggregates OMP quota snapshots, deduplicated session token usage, and optional `omp-smart-cache-compact` audit events.

## Module Topology

| File | Responsibility |
|---|---|
| `omp_burn_report/i18n.py` | Bilingual (`en` default, `ru` optional) string catalog and language resolver (`resolve_lang`, `tr`) |
| `omp_burn_report/cli.py` | Read-only SQLite quota reader (`read_live_quotas`), symlink-safe JSONL session scanner with global `(type, id, timestamp)` deduplication (`scan_sessions`), `smart-cache-compact.events.jsonl` reader (`read_smart_cache_events`), report formatters, JSON builder, and CLI `main()` |
| `omp_burn_report/__init__.py` | Package entry point exporting `main` and `__version__` |
| `omp-burn-report.py` | Standalone executable wrapper for running directly without installation |
| `examples/subscriptions.example.json` | Sanitized example catalog for custom provider labels, ordering, visibility, and optional `routingModels` / `auxiliaryPurposes` / `auxiliaryToolPrefixes` rules |
| `tests/test_burn_report.py` | Stdlib `unittest` suite using isolated synthetic SQLite, JSONL, and event fixtures |
| `scripts/ci_check.py` | Offline CI verifier: hygiene, privacy, doc Cyrillic gate, `ast.parse`, and `unittest` |

## Safety & Privacy Invariants

- **Read-only SQLite (`?mode=ro`):** Never writes to `agent.db` and never queries credential/secret tables. All `sqlite3.Error` exceptions (corrupted, locked, or missing DB/table) degrade cleanly to `[]`.
- **Privacy by default:** OAuth email addresses and account keys are masked unless `--show-accounts` is explicitly passed.
- **Symlink-loop protection:** `iter_session_files()` traverses `sessions/` with `os.walk(..., followlinks=False)` and skips symlinked directories and `.jsonl` files.
- **Zero external dependencies:** Runs on Python `3.11+` stdlib alone.
