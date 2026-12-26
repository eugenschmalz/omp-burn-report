# omp-burn-report

Read-only local subscription quota and token burn calculator for **Oh My Pi (OMP)** — zero LLM tokens, zero network calls, zero third-party dependencies.

`omp-burn-report` inspects OMP's local SQLite quota snapshots (`<agentDir>/agent.db` `usage_history`) and session transcripts (`<agentDir>/sessions/**/*.jsonl`) to show live subscription usage, exact `Uncached In` vs. `Cache Read` burn per provider, before/after configuration comparisons (`--compare`), and optional compaction/cascade telemetry from [`omp-smart-cache-compact`](https://github.com/eugenschmalz/omp-smart-cache-compact).

## Compatibility

- **Runtime:** Python `3.11+` (tested on Python `3.12` in CI), standard library only (`0` external dependencies).
- **Data Access:** Strictly read-only (`agent.db` opened with `?mode=ro`, never reads `auth_credentials` or `user_secrets`, skips symlinks when scanning `sessions/`).
- **Privacy by Default:** OAuth email addresses and account identifiers are masked by default in both terminal and `--json` output (pass `--show-accounts` to display unmasked labels).
- **Bilingual CLI:** English (`--lang en`) by default; Russian (`--lang ru` or `OMP_BURN_REPORT_LANG=ru`) supported natively with zero external i18n libraries.

## Why Use `omp-burn-report`

| Need | Manual Inspection / Built-In `omp usage` | `omp-burn-report` |
|---|---|---|
| Live quota % + reset countdown across providers | Snapshot only; no token-burn attribution | Combines `usage_history` quota bars with exact token burn per provider |
| Why a subscription limit burned fast | Hard to separate warm cache reads from cold prefix replays | Separates `Uncached In` (burns quota) from `Cache Read` and breaks down warm work, cold prefix replays, background tasks, and OMP routing |
| Branched `/tree` or forked sessions | Naive JSONL sums double-count shared ancestors | Global deduplication by `(type, id, timestamp)` prevents double-counting |
| Measuring config tuning impact | Guesswork | `--compare auto` (or `--compare YYYY-MM-DDTHH:MM`) compares BEFORE vs. AFTER `config.yml` changes |
| Safe sharing in bug reports / dashboards | Raw emails can leak | Masks emails/account keys by default; emits clean `--json` |
| Auditing cache-compaction savings | Requires manual JSONL parsing | Built-in Section 4 summarizes `smart-cache-compact.events.jsonl` |

## Installation & Quick Start

Run directly from a local clone (no installation required):

```bash
python3 omp-burn-report.py
```

Or install the `omp-burn-report` console script with `pipx` / `pip`:

```bash
pip install --no-deps -e .
omp-burn-report
```

### Common Commands

```bash
# Default 7-day report in English (accounts masked by default)
python3 omp-burn-report.py

# Last 5 hours with per-model breakdown
python3 omp-burn-report.py --hours 5 --models

# Single latest session (including subagent transcripts)
python3 omp-burn-report.py --session latest --models

# Compare burn BEFORE vs AFTER the last ~/.omp/agent/config.yml edit
python3 omp-burn-report.py --compare auto

# Machine-readable JSON output (masked by default)
python3 omp-burn-report.py --json

# Explicitly display unmasked OAuth emails/account keys
python3 omp-burn-report.py --show-accounts

# Russian UI output (or export OMP_BURN_REPORT_LANG=ru)
python3 omp-burn-report.py --lang ru

# Optional custom provider catalog (labels, ordering, hidden providers, routing rules)
python3 omp-burn-report.py --config examples/subscriptions.example.json
```

When `--config` is omitted and no local `subscriptions.json` exists, `omp-burn-report` runs cleanly with automatic provider discovery.

## Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `OMP_AGENT_DIR` | `~/.omp/agent` | Base OMP agent directory (`agent.db`, `sessions/`, `config.yml`, events) |
| `PI_CODING_AGENT_DIR` | *(fallback if `OMP_AGENT_DIR` is unset)* | Compatibility fallback for Pi agent directory resolution |
| `OMP_SMART_CACHE_EVENTS_PATH` | `<agentDir>/smart-cache-compact.events.jsonl` | Override path for Section 4 compaction/cascade audit events |
| `OMP_BURN_REPORT_LANG` | `en` | Default output language (`en` or `ru`) |

## Optional Integration with `omp-smart-cache-compact`

`omp-burn-report` natively reads the bounded JSONL audit log emitted by [`eugenschmalz/omp-smart-cache-compact`](https://github.com/eugenschmalz/omp-smart-cache-compact) (`<agentDir>/smart-cache-compact.events.jsonl`, or `OMP_SMART_CACHE_EVENTS_PATH`):

- **`pre_dispatch_compact` events:** aggregates total/ok/error/timeout compactions and estimated `Uncached In` token savings per provider.
- **`cascade_detected` events:** tracks repeated low-context auto-compaction loops and whether the one-shot handoff directive was armed.
- **Zero coupling:** if `omp-smart-cache-compact` is not installed or no events file exists yet, Section 4 degrades gracefully without errors.

## Portability & Adapting to Other Agents

`omp-burn-report` is specifically built for Oh My Pi / Pi local storage:
- `read_live_quotas()` queries OMP's SQLite `agent.db` (`usage_history` table).
- `scan_sessions()` parses OMP/Pi session JSONL records (`type: "message"` with `message.usage` and `type: "model_usage"` with `purpose`).

To adapt it for another coding agent or proxy:
1. Replace or extend `scan_sessions()` to map your agent's transcript format into `ProviderStats.record(...)`.
2. Replace or omit `read_live_quotas()` if your agent does not maintain a `usage_history` SQLite table.
3. Keep `BucketStats`, `ProviderStats`, `print_human_report()`, `print_comparison_report()`, and `build_json_payload()` unchanged.

See [docs/architecture.md](docs/architecture.md) for module boundaries and safety invariants.

## Development & Verification

Run the unified CI check locally (identical to `.github/workflows/ci.yml`):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/ci_check.py --json
```

Run tests directly:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

## License

[MIT](LICENSE)
