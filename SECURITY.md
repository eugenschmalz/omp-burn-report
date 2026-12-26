# Security Policy

## Supported Versions

Security fixes are applied to the `main` branch and the latest tagged release.

## Security Model

`omp-burn-report` is a local, strictly read-only CLI utility:

- **Zero network and subprocess calls:** Performs no HTTP requests and spawns no external commands.
- **Read-only SQLite access:** Opens `agent.db` with `file:<path>?mode=ro` and queries only `usage_history`; never accesses `auth_credentials`, `user_secrets`, or token tables.
- **Privacy by default:** Masks OAuth emails and account identifiers in both terminal and `--json` output unless `--show-accounts` is explicitly passed.
- **Symlink-loop protection:** Skips symlinked directories and files while scanning `sessions/`.
- **Corrupted-input resilience:** Malformed JSONL lines, invalid `subscriptions.json`, or corrupted/locked SQLite databases degrade safely without exposing stack traces.

## Reporting a Vulnerability

Please do **not** open a public GitHub issue for security vulnerabilities.
Use GitHub Security Advisories ("Report a vulnerability" in the repository Security tab) or contact the maintainer privately with reproduction steps and impact.
