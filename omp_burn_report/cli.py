"""Core read-only engine and CLI for omp-burn-report (Python 3.11+ stdlib only)."""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
import json
import os
from pathlib import Path
import sqlite3
import sys
from typing import Any, Mapping

from .i18n import SUPPORTED_LANGS, resolve_lang, tr

DEFAULT_AUX_BG_PURPOSES = (
    "composer-prediction",
    "recap",
    "title",
    "compaction",
    "completion",
    "job-caption",
    "widget",
)
DEFAULT_OMP_ROUTING_PURPOSES = (
    "find",
    "auto-thinking",
    "auto-graph",
)
BUCKET_ORDER = (
    "work_warm",
    "work_cold",
    "aux_bg",
    "aux_custom",
    "omp_routing",
)


def resolve_default_agent_dir(env: Mapping[str, str] | None = None) -> Path:
    """Resolve OMP agent directory via OMP_AGENT_DIR -> PI_CODING_AGENT_DIR -> ~/.omp/agent."""
    env_map = env if env is not None else os.environ
    for key in ("OMP_AGENT_DIR", "PI_CODING_AGENT_DIR"):
        raw = env_map.get(key, "").strip()
        if raw:
            return Path(raw).expanduser()
    return Path.home() / ".omp" / "agent"


@dataclass
class BucketStats:
    requests: int = 0
    uncached_in: int = 0
    cache_read: int = 0
    cache_write: int = 0
    output: int = 0
    cost_usd: float = 0.0

    def add(
        self,
        uncached_in: int,
        cache_read: int,
        cache_write: int,
        output: int,
        cost_usd: float,
    ) -> None:
        self.requests += 1
        self.uncached_in += uncached_in
        self.cache_read += cache_read
        self.cache_write += cache_write
        self.output += output
        self.cost_usd += cost_usd

    @property
    def total_tokens(self) -> int:
        return self.uncached_in + self.cache_read + self.cache_write + self.output

    @property
    def cache_hit_pct(self) -> float:
        denom = self.uncached_in + self.cache_read
        return (self.cache_read / denom * 100.0) if denom > 0 else 0.0


@dataclass
class ProviderStats:
    provider: str
    buckets: dict[str, BucketStats] = field(
        default_factory=lambda: {b: BucketStats() for b in BUCKET_ORDER}
    )
    models: dict[str, BucketStats] = field(
        default_factory=lambda: defaultdict(BucketStats)
    )
    first_ts: float | None = None
    last_ts: float | None = None

    def record(
        self,
        bucket: str,
        model: str,
        ts: float | None,
        uncached_in: int,
        cache_read: int,
        cache_write: int,
        output: int,
        cost_usd: float,
    ) -> None:
        if bucket not in self.buckets:
            self.buckets[bucket] = BucketStats()
        self.buckets[bucket].add(uncached_in, cache_read, cache_write, output, cost_usd)
        self.models[model].add(uncached_in, cache_read, cache_write, output, cost_usd)
        if ts is not None:
            if self.first_ts is None or ts < self.first_ts:
                self.first_ts = ts
            if self.last_ts is None or ts > self.last_ts:
                self.last_ts = ts

    def total(self) -> BucketStats:
        agg = BucketStats()
        for b in self.buckets.values():
            agg.requests += b.requests
            agg.uncached_in += b.uncached_in
            agg.cache_read += b.cache_read
            agg.cache_write += b.cache_write
            agg.output += b.output
            agg.cost_usd += b.cost_usd
        return agg


@dataclass
class QuotaWindow:
    provider: str
    account_display: str
    limit_id: str
    window_label: str
    used_fraction: float
    status: str
    resets_at_ms: int | None
    recorded_at_ms: int


@dataclass(frozen=True)
class ClassificationRules:
    auxiliary_purposes: tuple[str, ...] = DEFAULT_AUX_BG_PURPOSES
    routing_purposes: tuple[str, ...] = DEFAULT_OMP_ROUTING_PURPOSES
    routing_models: tuple[str, ...] = ()
    auxiliary_tool_prefixes: tuple[str, ...] = ()


def default_subscriptions_config() -> dict[str, Any]:
    return {
        "autoDiscoverUnknownProviders": True,
        "coldMissInputThreshold": 20000,
        "subscriptions": {},
        "routingModels": [],
        "auxiliaryPurposes": [],
        "auxiliaryToolPrefixes": [],
    }


def load_subscriptions_config(path: Path | None) -> dict[str, Any]:
    if path is None or not path.is_file():
        return default_subscriptions_config()
    try:
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return default_subscriptions_config()
    if not isinstance(data, dict):
        return default_subscriptions_config()
    merged = default_subscriptions_config()
    merged.update(data)
    return merged


def build_classification_rules(subs_cfg: Mapping[str, Any]) -> ClassificationRules:
    extra_aux = tuple(
        str(x).strip().lower()
        for x in (subs_cfg.get("auxiliaryPurposes") or [])
        if isinstance(x, str) and x.strip()
    )
    routing_models = tuple(
        str(x).strip().lower()
        for x in (subs_cfg.get("routingModels") or [])
        if isinstance(x, str) and x.strip()
    )
    tool_prefixes = tuple(
        str(x).strip().lower()
        for x in (subs_cfg.get("auxiliaryToolPrefixes") or [])
        if isinstance(x, str) and x.strip()
    )
    return ClassificationRules(
        auxiliary_purposes=DEFAULT_AUX_BG_PURPOSES + extra_aux,
        routing_purposes=DEFAULT_OMP_ROUTING_PURPOSES,
        routing_models=routing_models,
        auxiliary_tool_prefixes=tool_prefixes,
    )


def sanitize_account_label(
    account_key: str,
    email: str | None,
    mask_accounts: bool,
) -> str:
    if email:
        if not mask_accounts:
            return email
        parts = email.split("@", 1)
        prefix = parts[0][:2] + "***"
        domain = parts[1] if len(parts) > 1 else ""
        return f"{prefix}@{domain}" if domain else prefix
    if "secret:" in account_key:
        tail = account_key.split("secret:", 1)[1].split("|", 1)[0][:6]
        return f"api_key:**{tail}"
    if "account:" in account_key:
        acc = account_key.split("account:", 1)[1].split("|", 1)[0]
        if mask_accounts and len(acc) > 4:
            return f"oauth:{acc[:4]}***"
        return f"oauth:{acc[:8]}"
    if mask_accounts and len(account_key) > 6:
        return f"{account_key[:4]}***"
    return account_key[:18]


def read_live_quotas(
    db_path: Path,
    mask_accounts: bool = True,
) -> list[QuotaWindow]:
    if not db_path.is_file():
        return []
    uri = f"file:{db_path}?mode=ro"
    windows: list[QuotaWindow] = []
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=3.0)
        with conn:
            cur = conn.cursor()
            has_table = cur.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='usage_history'"
            ).fetchone()
            if not has_table:
                return []
            rows = cur.execute(
                """
                SELECT provider, account_key, email, limit_id,
                       COALESCE(window_label, label, limit_id),
                       COALESCE(used_fraction, 0.0),
                       COALESCE(status, 'unknown'),
                       resets_at, recorded_at
                FROM usage_history
                WHERE id IN (
                    SELECT MAX(id)
                    FROM usage_history
                    GROUP BY provider, account_key, limit_id
                )
                ORDER BY provider, account_key, limit_id
                """
            ).fetchall()
            for r in rows:
                windows.append(
                    QuotaWindow(
                        provider=str(r[0]),
                        account_display=sanitize_account_label(
                            str(r[1] or ""),
                            str(r[2]) if r[2] else None,
                            mask_accounts,
                        ),
                        limit_id=str(r[3]),
                        window_label=str(r[4]),
                        used_fraction=float(r[5]),
                        status=str(r[6]),
                        resets_at_ms=int(r[7]) if r[7] is not None else None,
                        recorded_at_ms=int(r[8]),
                    )
                )
    except sqlite3.Error:
        return []
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass
    return windows


def parse_iso_ts(raw: str | None) -> float | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw).timestamp()
    except ValueError:
        return None


def classify_model_usage(
    purpose: str,
    provider: str,
    model: str,
    rules: ClassificationRules,
) -> str:
    low_p = purpose.lower()
    low_m = model.lower()
    low_prov = provider.lower()
    if any(low_p.startswith(x) or x in low_p for x in rules.routing_purposes):
        return "omp_routing"
    if rules.routing_models and any(
        token in low_m or token in low_prov for token in rules.routing_models
    ):
        if not any(x in low_p for x in rules.auxiliary_purposes):
            return "aux_custom"
    return "aux_bg"


def is_configured_auxiliary_turn(
    content: Any,
    rules: ClassificationRules,
) -> bool:
    if not rules.auxiliary_tool_prefixes or not isinstance(content, list):
        return False
    tool_calls = [
        part
        for part in content
        if isinstance(part, dict) and part.get("type") == "toolCall"
    ]
    if not tool_calls:
        return False
    for tc in tool_calls:
        name = str(tc.get("name") or "").lower()
        if not any(name.startswith(prefix) for prefix in rules.auxiliary_tool_prefixes):
            return False
    return True


def iter_session_files(sessions_dir: Path, session_filter: str | None) -> list[Path]:
    if not sessions_dir.is_dir():
        return []
    found: list[Path] = []
    for root, dirs, filenames in os.walk(sessions_dir, followlinks=False):
        root_path = Path(root)
        dirs[:] = [d for d in dirs if not (root_path / d).is_symlink()]
        for name in filenames:
            if name == "changes.jsonl" or not name.endswith(".jsonl"):
                continue
            full = root_path / name
            if full.is_symlink():
                continue
            found.append(full)
    try:
        all_files = sorted(found, key=lambda p: p.stat().st_mtime)
    except OSError:
        all_files = sorted(found)
    if not all_files or not session_filter:
        return all_files
    if session_filter == "latest":
        top_level = [p for p in all_files if p.parent.parent == sessions_dir]
        target = top_level[-1] if top_level else all_files[-1]
        stem_dir = target.with_suffix("")
        sub_files: list[Path] = []
        if stem_dir.is_dir() and not stem_dir.is_symlink():
            sub_files = iter_session_files(stem_dir, None)
        return [target] + sub_files
    return [
        p
        for p in all_files
        if session_filter in p.name or session_filter in str(p.parent)
    ]


def scan_sessions(
    files: list[Path],
    since_ts: float | None,
    until_ts: float | None,
    cold_threshold: int,
    rules: ClassificationRules | None = None,
) -> dict[str, ProviderStats]:
    active_rules = rules or ClassificationRules()
    stats: dict[str, ProviderStats] = {}
    seen_entries: set[tuple[str, str, str]] = set()

    for path in files:
        if until_ts is not None and since_ts is not None and since_ts > until_ts:
            break
        try:
            fh = path.open("r", encoding="utf-8", errors="replace")
        except OSError:
            continue
        with fh:
            for line in fh:
                if '"usage"' not in line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(entry, dict):
                    continue
                etype = str(entry.get("type") or "")
                eid = str(entry.get("id") or "")
                raw_ts = str(entry.get("timestamp") or "")
                dedup_key = (etype, eid, raw_ts)
                if eid and dedup_key in seen_entries:
                    continue
                if eid:
                    seen_entries.add(dedup_key)

                ts = parse_iso_ts(raw_ts)
                if since_ts is not None and (ts is None or ts < since_ts):
                    continue
                if until_ts is not None and (ts is None or ts >= until_ts):
                    continue

                if etype == "message":
                    msg = entry.get("message")
                    if not isinstance(msg, dict) or msg.get("role") != "assistant":
                        continue
                    provider = str(msg.get("provider") or "unknown")
                    model = str(msg.get("model") or "unknown")
                    usage = msg.get("usage") or {}
                    uncached_in = int(usage.get("input") or 0)
                    cache_read = int(usage.get("cacheRead") or 0)
                    cache_write = int(usage.get("cacheWrite") or 0)
                    output = int(usage.get("output") or 0)
                    cost_usd = float((usage.get("cost") or {}).get("total") or 0.0)
                    if (
                        uncached_in == 0
                        and cache_read == 0
                        and cache_write == 0
                        and output == 0
                    ):
                        continue
                    if is_configured_auxiliary_turn(msg.get("content"), active_rules):
                        bucket = "aux_custom"
                    elif cache_read == 0 and uncached_in >= cold_threshold:
                        bucket = "work_cold"
                    else:
                        bucket = "work_warm"
                    pstat = stats.setdefault(provider, ProviderStats(provider))
                    pstat.record(
                        bucket,
                        model,
                        ts,
                        uncached_in,
                        cache_read,
                        cache_write,
                        output,
                        cost_usd,
                    )

                elif etype == "model_usage":
                    purpose = str(entry.get("purpose") or "auxiliary")
                    m_obj = entry.get("model")
                    if isinstance(m_obj, dict):
                        provider = str(m_obj.get("provider") or "unknown")
                        model = str(m_obj.get("id") or "unknown")
                    else:
                        provider = str(entry.get("provider") or "unknown")
                        model = str(m_obj or "unknown")
                    usage = entry.get("usage") or {}
                    uncached_in = int(usage.get("input") or 0)
                    cache_read = int(usage.get("cacheRead") or 0)
                    cache_write = int(usage.get("cacheWrite") or 0)
                    output = int(usage.get("output") or 0)
                    cost_usd = float((usage.get("cost") or {}).get("total") or 0.0)
                    if (
                        uncached_in == 0
                        and cache_read == 0
                        and cache_write == 0
                        and output == 0
                    ):
                        continue
                    bucket = classify_model_usage(purpose, provider, model, active_rules)
                    pstat = stats.setdefault(provider, ProviderStats(provider))
                    pstat.record(
                        bucket,
                        f"{model} [{purpose}]",
                        ts,
                        uncached_in,
                        cache_read,
                        cache_write,
                        output,
                        cost_usd,
                    )
    return stats


def fmt_tokens(num: int) -> str:
    if num >= 1_000_000:
        return f"{num / 1_000_000:.2f}M"
    if num >= 1_000:
        return f"{num / 1_000:.1f}k"
    return str(num)


def fmt_reset(resets_at_ms: int | None, now_ts: float, lang: str = "en") -> str:
    if not resets_at_ms:
        return tr(lang, "reset_none")
    reset_ts = resets_at_ms / 1000.0
    dt_local = datetime.fromtimestamp(reset_ts).astimezone()
    delta_sec = int(reset_ts - now_ts)
    stamp = dt_local.strftime("%Y-%m-%d %H:%M") if lang == "en" else dt_local.strftime("%d.%m %H:%M")
    if delta_sec <= 0:
        return tr(lang, "reset_expired", stamp=stamp)
    days, rem = divmod(delta_sec, 86400)
    hours, rem = divmod(rem, 3600)
    mins = rem // 60
    if days > 0:
        return tr(lang, "reset_days", stamp=stamp, days=days, hours=hours)
    return tr(lang, "reset_hours", stamp=stamp, hours=hours, mins=mins)


def resolve_provider_order(
    discovered: set[str],
    subs_cfg: Mapping[str, Any],
    include_hidden: bool,
    lang: str = "en",
) -> list[tuple[str, dict[str, Any], bool]]:
    known: dict[str, Any] = dict(subs_cfg.get("subscriptions") or {})
    auto_discover = bool(subs_cfg.get("autoDiscoverUnknownProviders", True))
    all_ids = set(known.keys()) | (discovered if auto_discover else set())
    items: list[tuple[int, str, dict[str, Any], bool]] = []
    for pid in all_ids:
        meta = known.get(pid)
        is_auto = meta is None
        if meta is None:
            meta = {
                "label": f"{pid} {tr(lang, 'auto_discovered_tag')}",
                "kind": "auto-discovered",
                "order": 500,
                "hidden": False,
                "notes": tr(lang, "auto_discovered_notes"),
            }
        if meta.get("hidden") and not include_hidden:
            continue
        items.append((int(meta.get("order", 500)), pid, meta, is_auto))
    items.sort(key=lambda x: (x[0], x[1]))
    return [(pid, meta, is_auto) for _, pid, meta, is_auto in items]


def parse_user_timestamp(spec: str, config_path: Path, lang: str = "en") -> float:
    if spec == "auto":
        if config_path.is_file():
            return config_path.stat().st_mtime
        raise SystemExit(tr(lang, "err_compare_auto_missing", path=config_path))
    try:
        dt = datetime.fromisoformat(spec)
    except ValueError as exc:
        raise SystemExit(tr(lang, "err_bad_date", spec=spec)) from exc
    if dt.tzinfo is None:
        dt = dt.astimezone()
    return dt.timestamp()


def read_smart_cache_events(
    omp_dir: Path,
    since_ts: float | None,
    session_files: list[Path],
    session_arg: str | None,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    env_map = env if env is not None else os.environ
    env_override = env_map.get("OMP_SMART_CACHE_EVENTS_PATH", "").strip()
    events_path = (
        Path(env_override).expanduser()
        if env_override
        else (omp_dir / "smart-cache-compact.events.jsonl")
    )

    target_session_ids: set[str] | None = None
    if session_arg:
        target_session_ids = set()
        for sf in session_files:
            try:
                with sf.open("r", encoding="utf-8") as fh:
                    first = fh.readline().strip()
                if first:
                    hdr = json.loads(first)
                    sid = hdr.get("id")
                    if isinstance(sid, str) and sid:
                        target_session_ids.add(sid)
            except (OSError, json.JSONDecodeError):
                pass

    result: dict[str, Any] = {
        "eventsPath": str(events_path),
        "exists": events_path.is_file(),
        "totalCompacts": 0,
        "okCompacts": 0,
        "errorCompacts": 0,
        "timeoutCompacts": 0,
        "estSavedTokens": 0,
        "cascadeCount": 0,
        "byProvider": {},
        "recent": [],
    }
    if not events_path.is_file():
        return result

    since_ms = since_ts * 1000.0 if since_ts is not None else None
    matched: list[dict[str, Any]] = []
    try:
        with events_path.open("r", encoding="utf-8") as fh:
            for line in fh:
                raw = line.strip()
                if not raw:
                    continue
                try:
                    ev = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if not isinstance(ev, dict):
                    continue
                ts = ev.get("ts")
                if not isinstance(ts, (int, float)):
                    continue
                if since_ms is not None and ts < since_ms:
                    continue
                if target_session_ids is not None:
                    sid = str(ev.get("sessionId") or "")
                    if target_session_ids and sid not in target_session_ids:
                        continue
                matched.append(ev)
    except OSError:
        return result

    by_prov: dict[str, dict[str, int]] = {}
    for ev in matched:
        kind = ev.get("kind")
        prov = str(ev.get("provider") or "unknown")
        p = by_prov.setdefault(
            prov,
            {"compacts": 0, "ok": 0, "estSavedTokens": 0, "cascades": 0},
        )
        if kind == "pre_dispatch_compact":
            result["totalCompacts"] += 1
            p["compacts"] += 1
            outcome = ev.get("outcome")
            if outcome == "ok":
                result["okCompacts"] += 1
                p["ok"] += 1
                saved = max(0, int(ev.get("expectedTokenSavings") or 0))
                result["estSavedTokens"] += saved
                p["estSavedTokens"] += saved
            elif outcome == "timeout":
                result["timeoutCompacts"] += 1
            else:
                result["errorCompacts"] += 1
        elif kind == "cascade_detected":
            result["cascadeCount"] += 1
            p["cascades"] += 1

    result["byProvider"] = by_prov
    result["recent"] = matched[-5:]
    return result


def print_human_report(
    ordered_providers: list[tuple[str, dict[str, Any], bool]],
    quotas: list[QuotaWindow],
    stats: dict[str, ProviderStats],
    period_label: str,
    show_models: bool,
    lang: str = "en",
) -> None:
    now_ts = datetime.now(UTC).timestamp()
    quotas_by_prov: dict[str, list[QuotaWindow]] = defaultdict(list)
    for q in quotas:
        quotas_by_prov[q.provider].append(q)

    print("=" * 94)
    print(tr(lang, "report_title", period=period_label))
    print("=" * 94)

    print(f"\n{tr(lang, 'sec1_title')}")
    print("-" * 94)
    any_quota = False
    for pid, meta, _ in ordered_providers:
        p_quotas = quotas_by_prov.get(pid, [])
        p_has_traffic = pid in stats
        if not p_quotas and not p_has_traffic:
            continue
        title = meta.get("label", pid)
        if p_quotas:
            any_quota = True
            print(f"* {title} ({pid}):")
            for q in p_quotas:
                pct = q.used_fraction * 100.0
                bar_filled = min(10, max(0, round(pct / 10.0)))
                bar = "#" * bar_filled + "-" * (10 - bar_filled)
                rst = fmt_reset(q.resets_at_ms, now_ts, lang)
                print(
                    f"    [{bar}] {pct:5.1f}% | {q.account_display:<28} | "
                    f"{q.window_label:<10} | {tr(lang, 'sec1_reset')}: {rst}"
                )
        elif meta.get("kind") in ("subscription", "auto-discovered"):
            print(f"* {tr(lang, 'sec1_no_server_pct', title=title, pid=pid)}")
    if not any_quota:
        print(tr(lang, "sec1_empty"))

    print(f"\n{tr(lang, 'sec2_title', period=period_label)}")
    print(tr(lang, "sec2_note"))
    print("-" * 94)
    header = (
        f"{tr(lang, 'col_provider'):<34} {tr(lang, 'col_reqs'):>6} "
        f"{tr(lang, 'col_uncached'):>12} {tr(lang, 'col_cache_read'):>11} "
        f"{tr(lang, 'col_output'):>9} {tr(lang, 'col_cache_hit'):>9} "
        f"{tr(lang, 'col_bg_pct'):>6}"
    )
    print(header)
    print("-" * 94)

    active_count = 0
    for pid, meta, _ in ordered_providers:
        pstat = stats.get(pid)
        if pstat is None:
            continue
        active_count += 1
        tot = pstat.total()
        bg_in = pstat.buckets["aux_bg"].uncached_in
        bg_pct = (bg_in / tot.uncached_in * 100.0) if tot.uncached_in > 0 else 0.0
        label = str(meta.get("label", pid))[:33]
        print(
            f"{label:<34} {tot.requests:>6} {fmt_tokens(tot.uncached_in):>12} "
            f"{fmt_tokens(tot.cache_read):>11} {fmt_tokens(tot.output):>9} "
            f"{tot.cache_hit_pct:>8.1f}% {bg_pct:>5.1f}%"
        )
    if active_count == 0:
        print(tr(lang, "sec2_empty"))
        return

    print(f"\n{tr(lang, 'sec3_title')}")
    print("-" * 94)
    reqs_unit = tr(lang, "sec3_reqs_unit")
    for pid, meta, _ in ordered_providers:
        pstat = stats.get(pid)
        if pstat is None:
            continue
        tot = pstat.total()
        print(
            "> "
            + tr(
                lang,
                "sec3_prov_line",
                label=meta.get("label", pid),
                pid=pid,
                reqs=tot.requests,
                uncached=fmt_tokens(tot.uncached_in),
                output=fmt_tokens(tot.output),
            )
        )
        for bkey in BUCKET_ORDER:
            b = pstat.buckets[bkey]
            if b.requests == 0:
                continue
            share = (
                (b.uncached_in / tot.uncached_in * 100.0)
                if tot.uncached_in > 0
                else 0.0
            )
            blabel = tr(lang, f"bucket_{bkey}")
            print(
                f"    - {blabel:<50} | {b.requests:>4} {reqs_unit} | "
                f"in={fmt_tokens(b.uncached_in):>8} ({share:4.1f}%) | "
                f"cache={fmt_tokens(b.cache_read):>8} | out={fmt_tokens(b.output):>7}"
            )
        if show_models:
            print(tr(lang, "sec3_models"))
            sorted_models = sorted(
                pstat.models.items(),
                key=lambda kv: (-kv[1].uncached_in, -kv[1].requests),
            )
            for mname, mb in sorted_models[:12]:
                print(
                    f"      * {mname:<48} | {mb.requests:>4} {reqs_unit} | "
                    f"in={fmt_tokens(mb.uncached_in):>8} | "
                    f"cache={fmt_tokens(mb.cache_read):>8} | "
                    f"out={fmt_tokens(mb.output):>7}"
                )
        print()


def print_smart_cache_section(audit: Mapping[str, Any], lang: str = "en") -> None:
    print(tr(lang, "sec4_title"))
    print("-" * 94)
    if not audit["exists"]:
        print(tr(lang, "sec4_empty"))
        return
    total = int(audit["totalCompacts"])
    ok = int(audit["okCompacts"])
    failed = int(audit["errorCompacts"]) + int(audit["timeoutCompacts"])
    saved = int(audit["estSavedTokens"])
    cascades = int(audit["cascadeCount"])
    print(
        tr(
            lang,
            "sec4_summary",
            total=total,
            ok=ok,
            failed=failed,
            saved=fmt_tokens(saved),
            cascades=cascades,
        )
    )
    for prov, p in sorted(audit["byProvider"].items()):
        print(
            f"    * {prov:<26} | compacts={p['compacts']} (ok={p['ok']}) | "
            f"estSave=~{fmt_tokens(p['estSavedTokens'])} | cascades={p['cascades']}"
        )
    if audit["recent"]:
        print(tr(lang, "sec4_recent"))
        for ev in reversed(audit["recent"]):
            stamp = str(ev.get("iso") or "")[:19].replace("T", " ")
            prov = str(ev.get("provider") or "unknown")
            ctx_tok = int(ev.get("contextTokens") or 0)
            if ev.get("kind") == "pre_dispatch_compact":
                out = str(ev.get("outcome") or "?").upper()
                gap = float(ev.get("gapMin") or 0.0)
                est = max(0, int(ev.get("expectedTokenSavings") or 0))
                print(
                    f"    - [{stamp}Z] COMPACT {out:<7} | {prov} | "
                    f"ctx={fmt_tokens(ctx_tok)} | gap={gap:.1f}m | estSave=~{fmt_tokens(est)}"
                )
            elif ev.get("kind") == "cascade_detected":
                cnt = int(ev.get("cascadeCount") or 0)
                win = float(ev.get("windowMin") or 0.0)
                hook = bool(ev.get("hookInjected"))
                print(
                    tr(
                        lang,
                        "sec4_cascade_line",
                        stamp=stamp,
                        prov=prov,
                        cnt=cnt,
                        win=win,
                        ctx=fmt_tokens(ctx_tok),
                        hook=hook,
                    )
                )


def print_comparison_report(
    ordered_providers: list[tuple[str, dict[str, Any], bool]],
    before_stats: dict[str, ProviderStats],
    after_stats: dict[str, ProviderStats],
    split_ts: float,
    since_ts: float | None,
    lang: str = "en",
) -> None:
    split_str = (
        datetime.fromtimestamp(split_ts).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
    )
    since_str = (
        datetime.fromtimestamp(since_ts).astimezone().strftime("%Y-%m-%d %H:%M")
        if since_ts
        else tr(lang, "cmp_since_start")
    )
    print("=" * 94)
    print(tr(lang, "cmp_title", split=split_str))
    print(tr(lang, "cmp_windows", since=since_str, split=split_str))
    print("=" * 94)
    header = (
        f"{tr(lang, 'cmp_col_prov'):<28} {tr(lang, 'cmp_col_period'):<7} "
        f"{tr(lang, 'col_reqs'):>6} {tr(lang, 'col_uncached'):>12} "
        f"{tr(lang, 'cmp_col_avg'):>11} {tr(lang, 'cmp_col_bg'):>10} "
        f"{tr(lang, 'cmp_col_hit'):>10}"
    )
    print(header)
    print("-" * 94)
    before_tag = tr(lang, "cmp_before")
    after_tag = tr(lang, "cmp_after")
    for pid, meta, _ in ordered_providers:
        b_st = before_stats.get(pid)
        a_st = after_stats.get(pid)
        if b_st is None and a_st is None:
            continue
        label = str(meta.get("label", pid))[:27]
        for tag, st in ((before_tag, b_st), (after_tag, a_st)):
            if st is None or st.total().requests == 0:
                print(
                    f"{label if tag == before_tag else '':<28} {tag:<7} "
                    f"{0:>6} {'0':>12} {'0':>11} {'0.0%':>10} {'-':>10}"
                )
                continue
            tot = st.total()
            avg_in = tot.uncached_in // max(1, tot.requests)
            bg_pct = (
                st.buckets["aux_bg"].uncached_in / tot.uncached_in * 100.0
                if tot.uncached_in > 0
                else 0.0
            )
            print(
                f"{label if tag == before_tag else '':<28} {tag:<7} "
                f"{tot.requests:>6} {fmt_tokens(tot.uncached_in):>12} "
                f"{fmt_tokens(avg_in):>11} {bg_pct:>9.1f}% "
                f"{tot.cache_hit_pct:>9.1f}%"
            )
        print("-" * 94)


def build_json_payload(
    ordered_providers: list[tuple[str, dict[str, Any], bool]],
    quotas: list[QuotaWindow],
    stats: dict[str, ProviderStats],
    period_label: str,
    smart_cache_audit: dict[str, Any] | None = None,
    lang: str = "en",
) -> dict[str, Any]:
    return {
        "generatedAt": datetime.now(UTC).isoformat(),
        "lang": lang,
        "period": period_label,
        "smartCacheCompact": smart_cache_audit,
        "quotas": [
            {
                "provider": q.provider,
                "account": q.account_display,
                "limitId": q.limit_id,
                "window": q.window_label,
                "usedPct": round(q.used_fraction * 100.0, 2),
                "status": q.status,
                "resetsAtMs": q.resets_at_ms,
                "recordedAtMs": q.recorded_at_ms,
            }
            for q in quotas
        ],
        "providers": [
            {
                "provider": pid,
                "label": meta.get("label", pid),
                "kind": meta.get("kind", "unknown"),
                "autoDiscovered": is_auto,
                "total": {
                    "requests": stats[pid].total().requests,
                    "uncachedInput": stats[pid].total().uncached_in,
                    "cacheRead": stats[pid].total().cache_read,
                    "cacheWrite": stats[pid].total().cache_write,
                    "output": stats[pid].total().output,
                    "cacheHitPct": round(stats[pid].total().cache_hit_pct, 2),
                    "costUsd": round(stats[pid].total().cost_usd, 4),
                },
                "buckets": {
                    bkey: {
                        "label": tr(lang, f"bucket_{bkey}"),
                        "requests": stats[pid].buckets[bkey].requests,
                        "uncachedInput": stats[pid].buckets[bkey].uncached_in,
                        "cacheRead": stats[pid].buckets[bkey].cache_read,
                        "output": stats[pid].buckets[bkey].output,
                    }
                    for bkey in BUCKET_ORDER
                },
            }
            for pid, meta, is_auto in ordered_providers
            if pid in stats
        ],
    }


def _preparse_lang(argv: list[str] | None) -> str:
    if argv:
        for idx, token in enumerate(argv):
            if token == "--lang" and idx + 1 < len(argv):
                return resolve_lang(argv[idx + 1])
            if token.startswith("--lang="):
                return resolve_lang(token.split("=", 1)[1])
    return resolve_lang()


def build_arg_parser(lang: str = "en") -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=tr(lang, "cli_desc"))
    parser.add_argument(
        "--omp-dir",
        type=Path,
        default=resolve_default_agent_dir(),
        help=tr(lang, "arg_omp_dir"),
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help=tr(lang, "arg_config"),
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--hours", type=float, help=tr(lang, "arg_hours"))
    group.add_argument("--days", type=float, default=7.0, help=tr(lang, "arg_days"))
    group.add_argument("--since", type=str, help=tr(lang, "arg_since"))
    group.add_argument("--all", action="store_true", help=tr(lang, "arg_all"))
    parser.add_argument("--session", type=str, help=tr(lang, "arg_session"))
    parser.add_argument("--compare", type=str, help=tr(lang, "arg_compare"))
    parser.add_argument("--models", action="store_true", help=tr(lang, "arg_models"))
    parser.add_argument(
        "--include-hidden",
        action="store_true",
        help=tr(lang, "arg_include_hidden"),
    )
    parser.add_argument(
        "--show-accounts",
        action="store_true",
        help=tr(lang, "arg_show_accounts"),
    )
    parser.add_argument(
        "--mask-accounts",
        action="store_true",
        help=tr(lang, "arg_mask_accounts"),
    )
    parser.add_argument(
        "--lang",
        choices=SUPPORTED_LANGS,
        default=None,
        help=tr(lang, "arg_lang"),
    )
    parser.add_argument("--json", action="store_true", help=tr(lang, "arg_json"))
    return parser


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    help_lang = _preparse_lang(raw_argv)
    parser = build_arg_parser(help_lang)
    args = parser.parse_args(raw_argv)
    lang = resolve_lang(args.lang)

    omp_dir: Path = args.omp_dir.expanduser().resolve()
    db_path = omp_dir / "agent.db"
    sessions_dir = omp_dir / "sessions"
    omp_config_yml = omp_dir / "config.yml"

    config_path: Path | None = None
    if args.config is not None:
        config_path = args.config.expanduser().resolve()
    else:
        local_default = Path.cwd() / "subscriptions.json"
        if local_default.is_file():
            config_path = local_default

    subs_cfg = load_subscriptions_config(config_path)
    cold_threshold = int(subs_cfg.get("coldMissInputThreshold", 20000))
    rules = build_classification_rules(subs_cfg)
    mask_accounts = not bool(args.show_accounts)

    now_dt = datetime.now(UTC)
    since_ts: float | None = None
    period_label = tr(lang, "period_all")
    if args.session:
        since_ts = None
        period_label = tr(lang, "period_session", session=args.session)
    elif args.all:
        since_ts = None
        period_label = tr(lang, "period_all")
    elif args.since:
        since_ts = parse_user_timestamp(args.since, omp_config_yml, lang)
        period_label = tr(lang, "period_since", since=args.since)
    elif args.hours is not None:
        since_ts = (now_dt - timedelta(hours=args.hours)).timestamp()
        period_label = tr(lang, "period_hours", hours=args.hours)
    elif args.days is not None:
        since_ts = (now_dt - timedelta(days=args.days)).timestamp()
        period_label = tr(lang, "period_days", days=args.days)

    session_files = iter_session_files(sessions_dir, args.session)
    quotas = read_live_quotas(db_path, mask_accounts=mask_accounts)

    if args.compare:
        split_ts = parse_user_timestamp(args.compare, omp_config_yml, lang)
        before_stats = scan_sessions(session_files, since_ts, split_ts, cold_threshold, rules)
        after_stats = scan_sessions(session_files, split_ts, None, cold_threshold, rules)
        discovered = (
            {q.provider for q in quotas}
            | set(before_stats.keys())
            | set(after_stats.keys())
        )
        ordered = resolve_provider_order(discovered, subs_cfg, args.include_hidden, lang)
        print_comparison_report(ordered, before_stats, after_stats, split_ts, since_ts, lang)
        return 0

    stats = scan_sessions(session_files, since_ts, None, cold_threshold, rules)
    smart_cache_audit = read_smart_cache_events(
        omp_dir, since_ts, session_files, args.session
    )
    discovered = {q.provider for q in quotas} | set(stats.keys())
    ordered = resolve_provider_order(discovered, subs_cfg, args.include_hidden, lang)

    if args.json:
        json_lang = lang if args.lang is not None or os.environ.get("OMP_BURN_REPORT_LANG") else "en"
        payload = build_json_payload(
            ordered, quotas, stats, period_label, smart_cache_audit, lang=json_lang
        )
        json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
        return 0

    print_human_report(ordered, quotas, stats, period_label, args.models, lang)
    print_smart_cache_section(smart_cache_audit, lang)
    return 0
