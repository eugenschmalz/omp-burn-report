"""Bilingual (EN/RU) string catalog for omp-burn-report (stdlib only)."""

from __future__ import annotations

import os
from typing import Mapping

SUPPORTED_LANGS = ("en", "ru")

STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "cli_desc": (
            "Local read-only OMP subscription quota and token burn calculator "
            "(0 LLM tokens, auto-discovers providers)."
        ),
        "arg_omp_dir": "Path to OMP agent directory (default: $OMP_AGENT_DIR, $PI_CODING_AGENT_DIR, or ~/.omp/agent).",
        "arg_config": "Path to optional subscriptions.json catalog.",
        "arg_hours": "Analyze session logs from the last N hours.",
        "arg_days": "Analyze session logs from the last N days (default: 7).",
        "arg_since": "Analyze session logs starting from YYYY-MM-DD or YYYY-MM-DDTHH:MM.",
        "arg_all": "Analyze all stored sessions without a date filter.",
        "arg_session": "Inspect a single session: 'latest' or a UUID substring.",
        "arg_compare": "Compare burn BEFORE and AFTER a split point: 'auto' (config.yml mtime) or YYYY-MM-DDTHH:MM.",
        "arg_models": "Show per-model token breakdown inside each provider.",
        "arg_include_hidden": "Include providers marked hidden=true in subscriptions.json.",
        "arg_show_accounts": "Display unmasked OAuth email addresses and account identifiers.",
        "arg_mask_accounts": "Mask account emails/identifiers (enabled by default; kept for compatibility).",
        "arg_lang": "Output language: 'en' (default) or 'ru' (or set OMP_BURN_REPORT_LANG).",
        "arg_json": "Emit machine-readable JSON output.",
        "bucket_work_warm": "Productive work (warm cache)",
        "bucket_work_cold": "Cold prefix replay (cacheRead=0, >=threshold)",
        "bucket_aux_bg": "Background auxiliary tasks (predictions/recap/title)",
        "bucket_aux_custom": "Configured auxiliary/routing workload",
        "bucket_omp_routing": "Built-in OMP routing (find/auto-thinking/auto-graph)",
        "auto_discovered_tag": "[auto-discovered]",
        "auto_discovered_notes": "Auto-discovered provider (customize label/order in subscriptions.json).",
        "err_compare_auto_missing": "Config file not found for --compare auto: {path}",
        "err_bad_date": "Invalid date format '{spec}'. Use YYYY-MM-DD or YYYY-MM-DDTHH:MM.",
        "reset_none": "-",
        "reset_expired": "{stamp} (window expired, refreshes on next request)",
        "reset_days": "{stamp} (in {days}d {hours}h)",
        "reset_hours": "{stamp} (in {hours}h {mins:02d}m)",
        "period_all": "all available sessions",
        "period_session": "session '{session}'",
        "period_since": "since {since}",
        "period_hours": "last {hours:g}h",
        "period_days": "last {days:g}d",
        "report_title": "OMP QUOTA & TOKEN BURN REPORT | Log period: {period}",
        "sec1_title": "1. LIVE SUBSCRIPTION QUOTAS (from agent.db -> usage_history)",
        "sec1_reset": "resets",
        "sec1_no_server_pct": "{title} ({pid}): no server quota % in usage_history (tracked by tokens below)",
        "sec1_empty": "  No records in usage_history (run `omp usage` to refresh quotas).",
        "sec2_title": "2. TOKEN BURN SUMMARY BY PROVIDER ({period})",
        "sec2_note": "   Note: subscription limits are primarily consumed by 'Uncached In' and 'Output'.",
        "col_provider": "Provider / Subscription",
        "col_reqs": "Reqs",
        "col_uncached": "Uncached In",
        "col_cache_read": "Cache Read",
        "col_output": "Output",
        "col_cache_hit": "CacheHit",
        "col_bg_pct": "Aux%",
        "sec2_empty": "  No session requests found for the selected period.",
        "sec3_title": "3. TOKEN BURN BREAKDOWN BY PROVIDER",
        "sec3_prov_line": "{label} ({pid}) - {reqs} reqs, Uncached In: {uncached}, Output: {output}",
        "sec3_reqs_unit": "reqs",
        "sec3_models": "    Models:",
        "sec4_title": "4. SMART-CACHE-COMPACT AUDIT (smart-cache-compact.events.jsonl)",
        "sec4_empty": "  No events recorded yet (created automatically on the first compaction or cascade event).",
        "sec4_summary": "  Pre-dispatch snapcompact: {total} (ok={ok}, err/timeout={failed}) | Est. Uncached In saved: ~{saved} | Cascades: {cascades}",
        "sec4_recent": "  Recent events:",
        "sec4_cascade_line": "    - [{stamp}Z] CASCADE         | {prov} | {cnt}x in {win:.1f}m at ctx={ctx} | handoffHook={hook}",
        "cmp_title": "BEFORE VS AFTER COMPARISON | Split point: {split}",
        "cmp_windows": "BEFORE window: {since} to {split} | AFTER window: {split} to now",
        "cmp_since_start": "log start",
        "cmp_col_prov": "Provider",
        "cmp_col_period": "Period",
        "cmp_col_avg": "In / Req",
        "cmp_col_bg": "Aux%",
        "cmp_col_hit": "CacheHit%",
        "cmp_before": "BEFORE",
        "cmp_after": "AFTER",
    },
    "ru": {
        "cli_desc": (
            "Локальный read-only калькулятор квот подписок и причин расхода токенов OMP "
            "(0 токенов LLM, автообнаружение провайдеров)."
        ),
        "arg_omp_dir": "Путь к каталогу профиля OMP (по умолчанию: $OMP_AGENT_DIR, $PI_CODING_AGENT_DIR или ~/.omp/agent).",
        "arg_config": "Путь к опциональному каталогу подписок subscriptions.json.",
        "arg_hours": "Анализировать логи только за последние N часов.",
        "arg_days": "Анализировать логи за последние N дней (по умолчанию: 7).",
        "arg_since": "Анализировать логи начиная с даты YYYY-MM-DD или YYYY-MM-DDTHH:MM.",
        "arg_all": "Анализировать все сохранённые сессии без ограничения по дате.",
        "arg_session": "Разбор одной сессии: 'latest' (последняя) или подстрока UUID.",
        "arg_compare": "Сравнить расход ДО и ПОСЛЕ точки раздела: 'auto' (mtime config.yml) или YYYY-MM-DDTHH:MM.",
        "arg_models": "Показать детальную разбивку по конкретным моделям внутри подписок.",
        "arg_include_hidden": "Показать подписки с флагом hidden=true из subscriptions.json.",
        "arg_show_accounts": "Показать немаскированные email и идентификаторы аккаунтов.",
        "arg_mask_accounts": "Маскировать email аккаунтов (включено по умолчанию; флаг сохранён для совместимости).",
        "arg_lang": "Язык вывода: 'en' (по умолчанию) или 'ru' (или переменная OMP_BURN_REPORT_LANG).",
        "arg_json": "Вывести отчёт в машиночитаемом формате JSON.",
        "bucket_work_warm": "Полезная работа (горячий кэш)",
        "bucket_work_cold": "Холодный перезалив (cacheRead=0, >=порога)",
        "bucket_aux_bg": "Фоновые функции (predictions/recap/title)",
        "bucket_aux_custom": "Настроенные вспомогательные/роутинговые вызовы",
        "bucket_omp_routing": "Встроенный роутинг OMP (find/auto-thinking/auto-graph)",
        "auto_discovered_tag": "[автообнаружена]",
        "auto_discovered_notes": "Новый провайдер (можно описать в subscriptions.json).",
        "err_compare_auto_missing": "Файл конфига не найден для --compare auto: {path}",
        "err_bad_date": "Неверный формат даты '{spec}'. Используйте YYYY-MM-DD или YYYY-MM-DDTHH:MM.",
        "reset_none": "—",
        "reset_expired": "{stamp} (окно истекло, обновится при запросе)",
        "reset_days": "{stamp} (через {days}д {hours}ч)",
        "reset_hours": "{stamp} (через {hours}ч {mins:02d}м)",
        "period_all": "все доступные сессии",
        "period_session": "сессия '{session}'",
        "period_since": "с {since}",
        "period_hours": "последние {hours:g} ч.",
        "period_days": "последние {days:g} дн.",
        "report_title": "OMP КОНТРОЛЬ ЛИМИТОВ И РАСХОДА ТОКЕНОВ | Период логов: {period}",
        "sec1_title": "1. ТЕКУЩИЕ КВОТЫ ПОДПИСОК (из agent.db -> usage_history)",
        "sec1_reset": "сброс",
        "sec1_no_server_pct": "{title} ({pid}): серверную шкалу % в usage_history не отдаёт (учёт ниже по токенам)",
        "sec1_empty": "  Нет записей в usage_history (выполните `omp usage` для опроса квот).",
        "sec2_title": "2. СВОДКА РАСХОДА ТОКЕНОВ ПО ПОДПИСКАМ ({period})",
        "sec2_note": "   Примечание: квоты подписок сжигаются прежде всего колонкой 'Uncached In' и 'Output'.",
        "col_provider": "Подписка / Провайдер",
        "col_reqs": "Запр.",
        "col_uncached": "Uncached In",
        "col_cache_read": "Cache Read",
        "col_output": "Output",
        "col_cache_hit": "CacheHit",
        "col_bg_pct": "Фон%",
        "sec2_empty": "  За выбранный период запросов в логах сессий не найдено.",
        "sec3_title": "3. ПРИЧИНЫ РАСХОДА ВНУТРИ КАЖДОЙ ПОДПИСКИ",
        "sec3_prov_line": "{label} ({pid}) — всего {reqs} запр., Uncached In: {uncached}, Output: {output}",
        "sec3_reqs_unit": "запр.",
        "sec3_models": "    Модели:",
        "sec4_title": "4. НАБЛЮДЕНИЕ SMART-CACHE-COMPACT (smart-cache-compact.events.jsonl)",
        "sec4_empty": "  Срабатываний пока не было (журнал создастся автоматически при первом событии).",
        "sec4_summary": "  Pre-dispatch snapcompact: {total} (ok={ok}, err/timeout={failed}) | Оценка экономии Uncached In: ~{saved} | Каскадов Snapcompact: {cascades}",
        "sec4_recent": "  Последние события:",
        "sec4_cascade_line": "    - [{stamp}Z] CASCADE         | {prov} | {cnt}x за {win:.1f}m на ctx={ctx} | handoffHook={hook}",
        "cmp_title": "СРАВНЕНИЕ ДО И ПОСЛЕ СМЕНЫ НАСТРОЕК | Точка раздела: {split}",
        "cmp_windows": "Окно 'ДО': с {since} по {split} | Окно 'ПОСЛЕ': с {split} по сейчас",
        "cmp_since_start": "начала логов",
        "cmp_col_prov": "Подписка",
        "cmp_col_period": "Период",
        "cmp_col_avg": "In / Запр.",
        "cmp_col_bg": "Фон(Aux)%",
        "cmp_col_hit": "CacheHit%",
        "cmp_before": "ДО",
        "cmp_after": "ПОСЛЕ",
    },
}


def resolve_lang(explicit: str | None = None, env: Mapping[str, str] | None = None) -> str:
    """Resolve UI language ('en' default, 'ru' optional) from CLI flag or env."""
    source = explicit
    if not source:
        env_map = env if env is not None else os.environ
        source = env_map.get("OMP_BURN_REPORT_LANG", "")
    normalized = source.strip().lower()
    return normalized if normalized in SUPPORTED_LANGS else "en"


def tr(lang: str, key: str, **kwargs: object) -> str:
    """Translate a catalog key for `lang` with English fallback."""
    table = STRINGS.get(lang, STRINGS["en"])
    template = table.get(key, STRINGS["en"][key])
    return template.format(**kwargs) if kwargs else template
