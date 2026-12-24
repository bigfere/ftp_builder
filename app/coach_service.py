"""Service layer for the local coach: fetch data, call the pure model, persist state."""

from __future__ import annotations

import asyncio
import logging
from datetime import date, timedelta
from typing import Any

from .coach import (
    build_calendar_event,
    build_coach_week,
    default_coach_profile,
    monday_of,
    normalize_coach_profile,
)
from .config import get_settings, public_status
from .errors import AppError
from .intervals import IntervalsClient
from .normalize import normalize_activity, normalize_athlete, normalize_event, normalize_wellness
from .storage import LocalStore, validate_iso_date

logger = logging.getLogger("buildup.coach")

PLAN_LOOKBACK_DAYS = 28
PLAN_EVENT_HORIZON_DAYS = 90
PROFILE_FIELDS = (
    "ftpOverride",
    "targetFtp",
    "targetEventDate",
    "targetEventName",
    "phaseMode",
    "manualPhase",
    "availability",
)


def upcoming_week_anchor(today: date) -> date:
    """Monday of the upcoming training week: today if Monday, else next Monday."""
    monday = today - timedelta(days=today.weekday())
    return monday if today.weekday() == 0 else monday + timedelta(days=7)


def _parse_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _normalize_activities(raw_items: list[dict], start: date, end: date) -> list[dict]:
    items: list[dict] = []
    for raw in raw_items or []:
        if not isinstance(raw, dict):
            continue
        item = normalize_activity(raw)
        day = item.get("startDate")
        if day and start.isoformat() <= day <= end.isoformat():
            items.append(item)
    return sorted(items, key=lambda item: (item.get("startDate") or "", item.get("startTime") or ""))


def _normalize_wellness(raw_items: list[dict], start: date, end: date) -> list[dict]:
    items: list[dict] = []
    for raw in raw_items or []:
        if not isinstance(raw, dict):
            continue
        item = normalize_wellness(raw)
        if item and start.isoformat() <= item["date"] <= end.isoformat():
            items.append(item)
    return sorted(items, key=lambda item: item["date"])


def _normalize_events(raw_items: list[dict]) -> list[dict]:
    items: list[dict] = []
    for raw in raw_items or []:
        if isinstance(raw, dict):
            item = normalize_event(raw, description_limit=1200)
            if item.get("startDate"):
                items.append(item)
    return items


def get_or_create_profile(store: LocalStore, today: date) -> dict:
    stored = store.get_coach_profile()
    if not stored:
        stored = store.save_coach_profile(default_coach_profile(today))
    return normalize_coach_profile(stored, today)


def _status_error(exc: AppError) -> dict:
    return {"code": exc.code, "message": exc.message}


async def _fetch_coach_data(
    client: IntervalsClient,
    today: date,
    *,
    refresh: bool = False,
    strict: bool = False,
) -> dict:
    settings = get_settings()
    status = public_status(settings)
    context: dict[str, Any] = {
        "configured": status["configured"],
        "usedUpstream": False,
        "upstreamError": None,
        "warnings": [],
        "athlete": None,
        "activities": [],
        "wellness": [],
        "events": [],
    }
    if not status["configured"]:
        message = status.get("configError") or "尚未配置 intervals.icu API Key。"
        if strict:
            raise AppError(
                503,
                "not_configured",
                "配置 intervals.icu API Key 后才能推送到日历。" + (f"（{status['configError']}）" if status.get("configError") else ""),
            )
        context["warnings"].append(
            f"{message} 当前使用本地画像与可用时间离线排课；FTP 若未手动设置将按 200 W 估算。"
        )
        return context

    start = today - timedelta(days=PLAN_LOOKBACK_DAYS - 1)
    end_events = today + timedelta(days=PLAN_EVENT_HORIZON_DAYS)
    try:
        raw_athlete, raw_activities, raw_wellness, raw_events = await asyncio.gather(
            client.fetch_athlete(force=refresh),
            client.fetch_activities(start.isoformat(), today.isoformat()),
            client.fetch_wellness(start.isoformat(), today.isoformat()),
            client.fetch_events(today.isoformat(), end_events.isoformat()),
        )
    except AppError as exc:
        if strict:
            raise
        logger.warning("coach degraded due to upstream error: %s", exc.code)
        context["upstreamError"] = _status_error(exc)
        context["warnings"].append(
            "未能读取 intervals.icu 数据："
            + exc.message
            + " 已使用本地画像离线排课；恢复相关保护暂不可用。"
        )
        return context

    context.update(
        {
            "usedUpstream": True,
            "athlete": normalize_athlete(raw_athlete),
            "activities": _normalize_activities(raw_activities, start, today),
            "wellness": _normalize_wellness(raw_wellness, start, today),
            "events": _normalize_events(raw_events),
        }
    )
    return context


def _data_status_from_context(context: dict, payload: dict, today: date) -> dict:
    warnings = list(context.get("warnings") or [])
    if context.get("usedUpstream"):
        current = payload.get("inputs", {}).get("current") or {}
        if not current.get("asOf"):
            warnings.append("未读取到 wellness 数据，无法评估 TSB/HRV/RHR/睡眠。")
        elif current.get("asOf") != today.isoformat():
            warnings.append(f"最新 wellness 记录为 {current['asOf']}，并非今天。")
        if not context.get("activities"):
            warnings.append("近 28 天没有活动数据，近期强度分布为空。")
    ftp_warning = (payload.get("ftp") or {}).get("warning")
    if ftp_warning:
        warnings.append(ftp_warning)
    # Deduplicate while preserving order.
    seen: set[str] = set()
    clean_warnings = []
    for warning in warnings:
        if warning and warning not in seen:
            seen.add(warning)
            clean_warnings.append(warning)
    return {
        "configured": bool(context.get("configured")),
        "usedUpstream": bool(context.get("usedUpstream")),
        "upstreamError": context.get("upstreamError"),
        "warnings": clean_warnings,
        "latestWellnessDate": (payload.get("inputs", {}).get("current") or {}).get("asOf"),
        "athleteId": public_status(get_settings()).get("athleteId"),
    }


def _push_info(payload: dict, pushed_events: list[dict], context: dict) -> dict:
    available = bool(context.get("configured") and context.get("usedUpstream") and not context.get("upstreamError"))
    if not available:
        if context.get("upstreamError"):
            reason = "intervals.icu 数据读取失败，暂时无法推送。"
        else:
            reason = "未连接 intervals.icu，配置 API Key 后才能推送。"
    else:
        reason = None
    pushed_by_date: dict[str, dict] = {}
    for record in pushed_events or []:
        if isinstance(record, dict) and record.get("date"):
            pushed_by_date[str(record["date"])] = record

    def day_info(day: dict) -> dict:
        ride = day.get("ride")
        calendar = day.get("calendar") or {}
        has_coach_event = bool(calendar.get("hasCoachEvent"))
        has_legacy_event = bool(calendar.get("hasLegacyCoachEvent"))
        has_other_plan = bool(calendar.get("hasOtherPlanEvent"))
        pushed_record = pushed_by_date.get(day["date"]) or {}
        pushed_is_current = str(pushed_record.get("externalId") or "").startswith("buildup_coach_")
        info = {
            "date": day["date"],
            "weekdayLabel": day.get("weekdayLabel"),
            "hasRide": bool(ride and not day.get("race")),
            "name": ride.get("name") if ride else None,
            "estTss": ride.get("estTss") if ride else None,
            "durationMin": ride.get("durationMin") if ride else None,
            "pushable": False,
            "reason": None,
            "alreadyPushed": day["date"] in pushed_by_date,
            "willUpdate": False,
            "isPast": bool(day.get("isPast")),
            "hasCalendarPlan": bool(calendar.get("hasPlanEvent")),
            "hasCoachEvent": has_coach_event,
            "hasLegacyCoachEvent": has_legacy_event,
            "hasOtherPlanEvent": has_other_plan,
            "externalId": f"buildup_coach_{day['date']}",
        }
        if not info["hasRide"]:
            info["reason"] = "当日没有可推送的骑行课程"
        elif info["isPast"]:
            info["reason"] = "已过去日期，不推送"
        elif info["hasOtherPlanEvent"]:
            info["reason"] = "日历已有非 BUILDUP 计划事件，跳过以避免覆盖"
        elif info["hasLegacyCoachEvent"]:
            info["reason"] = "日历中有旧版 BUILDUP 课程，请先在 intervals.icu 删除旧事件后再推送，避免重复"
        elif not available:
            info["reason"] = reason
        else:
            info["pushable"] = True
            info["willUpdate"] = bool(has_coach_event or (info["alreadyPushed"] and pushed_is_current))
        return info

    schedule = payload.get("schedule") or []
    focus = payload.get("focus") or {}
    today_info = day_info(focus) if focus else {"pushable": False, "reason": "无今日处方"}
    week_infos = [day_info(day) for day in schedule if day.get("ride") and not day.get("race")]
    return {
        "available": available,
        "reason": reason,
        "today": today_info,
        "week": week_infos,
        "weekStart": payload.get("weekStart"),
        "weekEnd": payload.get("weekEnd"),
        "weekLabel": payload.get("weekLabel"),
        "todayPushable": bool(today_info.get("pushable")),
        "weekPushableDates": [item["date"] for item in week_infos if item.get("pushable")],
    }


async def build_coach_payload(
    client: IntervalsClient,
    store: LocalStore,
    today: date,
    *,
    refresh: bool = False,
    strict_upstream: bool = False,
) -> dict:
    profile = get_or_create_profile(store, today)
    context = await _fetch_coach_data(client, today, refresh=refresh, strict=strict_upstream)
    yesterday_review = store.get_review((today - timedelta(days=1)).isoformat())
    goals = store.list_goals()
    current_monday = today - timedelta(days=today.weekday())
    weekly_anchor = upcoming_week_anchor(today)
    weekly_payload = build_coach_week(
        weekly_anchor,
        profile,
        context.get("athlete"),
        context.get("activities") or [],
        context.get("wellness") or [],
        context.get("events") or [],
        goals,
        yesterday_review,
        None,
        apply_fatigue=(weekly_anchor == today),
        display_today=today,
    )
    if weekly_anchor == today:
        focus_payload = weekly_payload
    else:
        focus_payload = build_coach_week(
            today,
            profile,
            context.get("athlete"),
            context.get("activities") or [],
            context.get("wellness") or [],
            context.get("events") or [],
            goals,
            yesterday_review,
            None,
            apply_fatigue=True,
            display_today=today,
        )
    payload = dict(focus_payload)
    focus_day = focus_payload["focus"]
    weekly_summary = dict(weekly_payload["weekly"])
    weekly_summary.update(
        {
            "weekLabel": "本周" if weekly_anchor == current_monday else "下周",
            "isUpcoming": weekly_anchor != current_monday,
            "anchorDate": weekly_anchor.isoformat(),
            "focusWeekStart": current_monday.isoformat(),
            "focusWeekEnd": (current_monday + timedelta(days=6)).isoformat(),
            "phaseReason": weekly_payload.get("phase", {}).get("reason"),
            "modelReason": weekly_payload.get("model", {}).get("reason"),
        }
    )
    payload.update(
        {
            "today": today.isoformat(),
            "weekStart": weekly_payload["weekStart"],
            "weekEnd": weekly_payload["weekEnd"],
            "weekLabel": weekly_summary["weekLabel"],
            "focusWeekStart": current_monday.isoformat(),
            "focusWeekEnd": (current_monday + timedelta(days=6)).isoformat(),
            "schedule": weekly_payload["schedule"],
            "strengthSessions": weekly_payload["strengthSessions"],
            "weekly": weekly_summary,
            "focus": focus_day,
        }
    )
    payload["meta"] = {
        **(focus_payload.get("meta") or {}),
        "weekStart": weekly_payload["weekStart"],
        "weekEnd": weekly_payload["weekEnd"],
        "weekLabel": weekly_summary["weekLabel"],
        "weekPhaseKey": weekly_summary.get("phaseKey"),
        "weekModelKey": weekly_summary.get("modelKey"),
        "focusWeekStart": current_monday.isoformat(),
        "focusWeekEnd": (current_monday + timedelta(days=6)).isoformat(),
    }
    status = _data_status_from_context(context, focus_payload, today)
    payload["dataStatus"] = status
    payload["focus"]["dataStatus"] = status
    if context.get("athlete"):
        payload["athlete"] = context["athlete"]
    payload["strengthCheckins"] = store.get_strength_checkins()
    payload["push"] = _push_info(payload, store.list_pushed_events(), context)
    return payload


async def save_coach_profile(
    client: IntervalsClient,
    store: LocalStore,
    today: date,
    updates: dict,
    *,
    refresh: bool = False,
) -> dict:
    existing = get_or_create_profile(store, today)
    merged = dict(existing)
    for field in PROFILE_FIELDS:
        if field in updates:
            merged[field] = updates[field]
    if updates.get("cycleAnchorDate"):
        anchor = _parse_date(updates["cycleAnchorDate"])
        if anchor:
            merged["cycleAnchorDate"] = monday_of(anchor).isoformat()
    if merged.get("phaseMode") == "manual":
        if merged.get("manualPhase") not in ("base", "build", "peak", "recovery"):
            raise AppError(400, "invalid_phase", "手动阶段模式需要选择 Base / Build / Peak / Recovery。")
    else:
        merged["manualPhase"] = None
    merged["ftpOverride"] = merged.get("ftpOverride") if merged.get("ftpOverride") not in ("",) else None
    merged["targetFtp"] = merged.get("targetFtp") if merged.get("targetFtp") not in ("",) else None
    if merged.get("targetEventName") is None:
        merged["targetEventName"] = ""
    store.save_coach_profile(merged)
    payload = await build_coach_payload(client, store, today, refresh=refresh)
    payload["saved"] = True
    return payload


def validate_strength_checkin(
    routine_id: str,
    completed: list[str],
) -> list[str]:
    from .coach import exercise_ids_for_routine

    allowed = exercise_ids_for_routine(routine_id)
    cleaned: list[str] = []
    for item in completed or []:
        value = str(item or "").strip()
        if not value:
            continue
        if value not in allowed:
            raise AppError(422, "invalid_exercise", f"动作 {value} 不属于力量 routine {routine_id}。")
        if value not in cleaned:
            cleaned.append(value)
    return cleaned


def save_strength_checkin(
    store: LocalStore,
    day: str,
    routine_id: str,
    completed: list[str],
) -> dict:
    validate_iso_date(day)
    cleaned = validate_strength_checkin(routine_id, completed)
    return store.save_strength_checkin(day, routine_id, cleaned)


async def push_coach_plan(
    client: IntervalsClient,
    store: LocalStore,
    today: date,
    scope: str,
    *,
    refresh: bool = False,
) -> dict:
    payload = await build_coach_payload(client, store, today, refresh=refresh, strict_upstream=True)
    schedule = payload.get("schedule") or []
    focus = payload.get("focus") or {}
    pushed_by_date: dict[str, dict] = {}
    for record in store.list_pushed_events():
        if isinstance(record, dict) and record.get("date"):
            pushed_by_date[str(record["date"])] = record
    skipped: list[dict] = []
    if scope == "today":
        target_days = [focus] if focus else []
    else:
        target_days = [day for day in schedule if day.get("ride") and not day.get("race")]
    eligible: list[dict] = []
    for day in target_days:
        ride = day.get("ride")
        if not ride or day.get("race"):
            skipped.append(
                {
                    "date": day.get("date"),
                    "reason": "当日没有可推送的骑行课程（力量/恢复/比赛日不推送）。",
                }
            )
            continue
        if day.get("isPast"):
            skipped.append({"date": day["date"], "reason": "已过去日期，不推送。"})
            continue
        if (day.get("calendar") or {}).get("hasOtherPlanEvent"):
            skipped.append(
                {
                    "date": day["date"],
                    "reason": "intervals.icu 日历已有非 BUILDUP 计划事件，跳过以避免覆盖。",
                }
            )
            continue
        if (day.get("calendar") or {}).get("hasLegacyCoachEvent"):
            skipped.append(
                {
                    "date": day["date"],
                    "reason": "intervals.icu 日历中有旧版 BUILDUP 课程；请先在 intervals.icu 删除旧事件后再推送新版，避免重复。",
                }
            )
            continue
        eligible.append(day)

    created: list[dict] = []
    updated: list[dict] = []
    if eligible:
        events = [build_calendar_event(day["ride"], day) for day in eligible]
        raw_events = await client.bulk_create_events(events, upsert=True)
        if not raw_events:
            raise AppError(
                502,
                "upstream_invalid_response",
                "intervals.icu 未返回已写入的日程，请稍后刷新确认后再试。",
            )
        by_external = {
            str(item.get("external_id") or item.get("externalId") or ""): item
            for item in raw_events
        }
        for index, (day, event) in enumerate(zip(eligible, events)):
            ride = day["ride"]
            raw = by_external.get(event["external_id"]) or (
                raw_events[index] if index < len(raw_events) else {}
            )
            pushed_record = pushed_by_date.get(day["date"]) or {}
            was_existing = bool(
                (day.get("calendar") or {}).get("hasCoachEvent")
                or (
                    day["date"] in pushed_by_date
                    and str(pushed_record.get("externalId") or "").startswith("buildup_coach_")
                )
            )
            record = {
                "date": day["date"],
                "eventId": raw.get("id") if isinstance(raw, dict) else None,
                "name": ride["name"],
                "estTss": ride.get("estTss"),
                "sessionType": ride.get("type"),
                "pushedAt": payload.get("generatedAt"),
                "externalId": event.get("external_id"),
                "updated": was_existing,
                "weekStart": payload.get("weekStart"),
                "weekEnd": payload.get("weekEnd"),
                "weekLabel": payload.get("weekLabel"),
                "scope": scope,
            }
            store.add_pushed_event(record)
            created.append(record)
            if was_existing:
                updated.append(record)
    if created:
        updated_count = len(updated)
        message = f"已推送/更新 {len(created)} 节骑行课到 intervals.icu 日历"
        if updated_count:
            message += f"（其中 {updated_count} 节为覆盖更新）"
        message += "。"
    else:
        message = "没有可推送的骑行课程。"
    return {
        "scope": scope,
        "today": today.isoformat(),
        "weekStart": payload.get("weekStart"),
        "weekEnd": payload.get("weekEnd"),
        "weekLabel": payload.get("weekLabel"),
        "created": created,
        "updated": updated,
        "updatedCount": len(updated),
        "skipped": skipped,
        "errors": [],
        "message": message,
    }


async def coach_plan_for_day(
    client: IntervalsClient,
    store: LocalStore,
    today: date,
    selected_date: date,
    *,
    athlete: dict | None = None,
    activities_context: list[dict] | None = None,
    wellness_context: list[dict] | None = None,
    review: dict | None = None,
    refresh: bool = False,
) -> dict | None:
    """Return the coach prescription for one date, for the daily review fallback.

    * Today comes from the current week's live focus plan (same as the Coach
      Center's "今日教练处方").
    * Dates in the upcoming weekly-plan week come from that week's plan, so the
      daily view matches the week shown/pushed in Coach Center.
    * Other dates in the current week use the current-week plan.
    * Dates outside those weeks get a standalone plan for the week containing
      the selected date (no live HRV/TSB circuit).
    """
    profile = get_or_create_profile(store, today)
    settings = get_settings()
    status = public_status(settings)
    configured = bool(status["configured"])
    current_monday = today - timedelta(days=today.weekday())
    weekly_anchor = upcoming_week_anchor(today)
    if selected_date == today:
        mode = "focus"
        anchor = today
        apply_fatigue = True
    elif weekly_anchor != today and weekly_anchor <= selected_date <= weekly_anchor + timedelta(days=6):
        mode = "weekly"
        anchor = weekly_anchor
        apply_fatigue = False
    elif current_monday <= selected_date <= current_monday + timedelta(days=6):
        mode = "current"
        anchor = today
        apply_fatigue = True
    else:
        mode = "standalone"
        anchor = selected_date
        apply_fatigue = False
    target_index = selected_date.weekday()
    needs_context = mode in ("focus", "current", "weekly")
    warnings: list[str] = []
    upstream_error = None
    used_upstream = False
    ctx_activities: list[dict] = []
    ctx_wellness: list[dict] = []

    if needs_context:
        ctx_activities = activities_context or []
        ctx_wellness = wellness_context or []
        if activities_context is None or wellness_context is None:
            if configured:
                start = today - timedelta(days=PLAN_LOOKBACK_DAYS - 1)
                try:
                    raw_acts, raw_well = await asyncio.gather(
                        client.fetch_activities(start.isoformat(), today.isoformat()),
                        client.fetch_wellness(start.isoformat(), today.isoformat()),
                    )
                    ctx_activities = _normalize_activities(raw_acts, start, today)
                    ctx_wellness = _normalize_wellness(raw_well, start, today)
                    used_upstream = True
                except AppError as exc:
                    upstream_error = _status_error(exc)
                    warnings.append(
                        "读取恢复/活动上下文失败：" + exc.message + " 已用本地画像离线排课。"
                    )
                    ctx_activities = []
                    ctx_wellness = []
            else:
                ctx_activities = []
                ctx_wellness = []
        else:
            used_upstream = True
        if athlete is None and configured:
            try:
                athlete = normalize_athlete(await client.fetch_athlete(force=refresh))
                used_upstream = True
            except AppError as exc:
                upstream_error = _status_error(exc)
                warnings.append("读取运动员档案失败：" + exc.message + " 已使用本地画像/默认 FTP 离线排课。")
        elif athlete is None and not configured:
            warnings.append("未连接 intervals.icu，使用本地画像/默认 FTP 离线排课。")
        if review is None:
            review = store.get_review((today - timedelta(days=1)).isoformat())
        data_status = {
            "configured": configured,
            "usedUpstream": used_upstream and not upstream_error,
            "upstreamError": upstream_error,
            "warnings": warnings,
        }
    else:
        # Standalone: outside the current and upcoming weekly-plan windows.
        if athlete is None and configured:
            try:
                athlete = normalize_athlete(await client.fetch_athlete(force=refresh))
                used_upstream = True
            except AppError as exc:
                upstream_error = _status_error(exc)
                warnings.append("读取运动员档案失败：" + exc.message + " 已使用本地画像/默认 FTP 离线排课。")
        if athlete is None and not configured:
            warnings.append("未连接 intervals.icu，使用本地画像/默认 FTP 离线排课。")
        review = None
        data_status = {
            "configured": configured,
            "usedUpstream": used_upstream,
            "upstreamError": upstream_error,
            "warnings": warnings
            + ["该日期不在当前周/下一周计划范围内，按所选日期所在周静态排课（不套用实时 HRV/TSB 熔断）。"],
        }

    payload = build_coach_week(
        anchor,
        profile,
        athlete,
        ctx_activities,
        ctx_wellness,
        [],
        [],
        review,
        data_status,
        apply_fatigue=apply_fatigue,
        display_today=today,
    )
    focus = dict(payload["schedule"][target_index])
    day_model = focus.get("model") or payload["model"]
    focus["model"] = {
        **day_model,
        "guard": bool(payload["model"].get("guard")),
        "qualitySessions": payload["weekly"].get("qualitySessions"),
    }
    focus["alerts"] = payload["alerts"]
    focus["dynamic"] = mode != "standalone"
    focus["source"] = "coach"
    focus["dataStatus"] = payload["dataStatus"]
    focus["cycle"] = focus.get("phase") or payload["phase"]
    focus["weekScope"] = mode
    focus["weekStart"] = payload["weekStart"]
    focus["weekEnd"] = payload["weekEnd"]
    focus["weekLabel"] = "当前周" if mode in ("focus", "current") else ("周计划" if mode == "weekly" else "静态周")
    focus["isPastDate"] = selected_date < today
    return focus
