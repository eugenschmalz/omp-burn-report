# Contributing to `omp-burn-report`

Bug fixes, tests, and documentation improvements are welcome.

## Guidelines

- **Zero external dependencies:** Keep the tool on Python `3.11+` standard library only.
- **Privacy by default:** Never weaken default account masking or add personal paths/configs to the repository.
- **Bilingual catalog:** Add new user-visible strings to both `"en"` and `"ru"` tables in `omp_burn_report/i18n.py`; keep public documentation strictly in English.
- **Read-only guarantee:** Never open `agent.db` in read-write mode or mutate OMP state.

## Local Verification

Run the unified CI check before opening a pull request (identical to GitHub Actions):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/ci_check.py --json
```
