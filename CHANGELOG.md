# Changelog

All notable changes to `omp-burn-report` are documented in this file.

## [0.1.0] - 2026-12-26

### Added
- Standalone Python `3.11+` stdlib-only package (`omp_burn_report/`, `omp-burn-report.py`, `pyproject.toml`) with zero external dependencies.
- Bilingual CLI (`--lang en|ru` and `OMP_BURN_REPORT_LANG`, defaulting to English with stable English `--json`).
- Privacy-by-default account masking (`--show-accounts` to opt into unmasked labels; `--mask-accounts` preserved as a compatible no-op).
- Neutral configurable workload classification (`routingModels`, `auxiliaryPurposes`, `auxiliaryToolPrefixes`) and sanitized `examples/subscriptions.example.json`.
- Hardened read-only SQLite quota reader (`try ... except sqlite3.Error`), symlink-safe session scanning, unified `OMP_AGENT_DIR` / `PI_CODING_AGENT_DIR` resolution, and optional `omp-smart-cache-compact` Section 4 audit integration (`OMP_SMART_CACHE_EVENTS_PATH`).
- Stdlib `unittest` suite, OSS Trust Pack, `scripts/ci_check.py`, and GitHub Actions CI workflow (pinned Python `3.12`).
