"""In-browser bridge used by the pure-frontend direct mode (Pyodide).

The browser owns networking (intervals.icu CORS) and localStorage. This module
reuses the existing pure-Python analytics/coach/storage logic and exposes a
small async action dispatcher. It is embedded into index.html by
scripts/build_direct_index.py; it is not used by the local FastAPI server.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import types
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

# --- Stubs for the server-only modules imported by coach_service ------------
_RAW_DATA: dict[str, Any] = {}
_CURRENT_ATHLETE_ID = "0"
_CURRENT_API_BASE = "https://intervals.icu/api/v1"


class _StubIntervalsClient:
    """Serves raw upstream data already fetched by the browser."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        pass

    async def fetch_athlete(self, *, force: bool = False, settings: Any = None) -> Any:
        return _RAW_DATA.get("athlete")

    async def fetch_activities(self, oldest: str, newest: str) -> list[dict]:
        return _RAW_DATA.get("activities") or []

    async def fetch_wellness(self, oldest: str, newest: str) -> list[dict]:
        return _RAW_DATA.get("wellness") or []

    async def fetch_events(self, oldest: str, newest: str) -> list[dict]:
        return _RAW_DATA.get("events") or []

    async def bulk_create_events(self, events: list[dict], *, upsert: bool = True) -> list[dict]:
        raise RuntimeError("Direct mode performs calendar writes from JavaScript.")


def _stub_get_settings() -> SimpleNamespace:
    return SimpleNamespace(
        api_key="embedded",
        athlete_id=_CURRENT_ATHLETE_ID,
        api_base=_CURRENT_API_BASE,
    )


def _stub_public_status(settings: Any = None) -> dict:
    return {
        "configured": True,
        "apiKeySet": True,
        "apiKeyMasked": "••••••••",
        "apiKeyValid": True,
        "athleteId": _CURRENT_ATHLETE_ID,
        "athleteIdValid": True,
        "apiBase": _CURRENT_API_BASE,
        "apiBaseValid": True,
        "configError": None,
        "version": "1.2.0",
    }


def _install_stubs() -> None:
    config_mod = types.ModuleType("app.config")
    config_mod.get_settings = _stub_get_settings
    config_mod.public_status = _stub_public_status
    sys.modules["app.config"] = config_mod

    intervals_mod = types.ModuleType("app.intervals")
    intervals_mod.IntervalsClient = _StubIntervalsClient
    sys.modules["app.intervals"] = intervals_mod


_install_stubs()

from .analytics import (  # noqa: E402
    build_goal_events,
    build_planning,
    find_latest_data_date,
    summarize_day,
    utc_now,
)
from .coach import (  # noqa: E402
    build_calendar_event,
    build_mobility_plans,
    build_workout_text,
    default_coach_profile,
    normalize_coach_profile,
)
from .coach_service import (  # noqa: E402
    _normalize_activities,
    _normalize_events,
    _normalize_wellness,
    build_coach_payload,
    coach_plan_for_day,
    save_coach_profile,
    validate_strength_checkin,
)
from .errors import AppError  # noqa: E402
from .normalize import (  # noqa: E402
    event_overlaps_day,
    normalize_activity,
    normalize_athlete,
    normalize_event,
    normalize_wellness,
)
from .storage import LocalStore, validate_iso_date  # noqa: E402


DATA_DIR = Path(os.environ.get("BUILDUP_BRIDGE_DATA_DIR", "/buildup/data"))


def _set_context(payload: dict) -> None:
    global _RAW_DATA, _CURRENT_ATHLETE_ID, _CURRENT_API_BASE
    raw = payload.get("raw")
    _RAW_DATA = raw if isinstance(raw, dict) else {}
    settings = payload.get("settings") if isinstance(payload.get("settings"), dict) else {}
    _CURRENT_ATHLETE_ID = str(settings.get("athleteId") or "0")
    _CURRENT_API_BASE = str(settings.get("apiBase") or "https://intervals.icu/api/v1")


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _write_state(state: dict | None) -> LocalStore:
    state = state if isinstance(state, dict) else {}
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    reviews = state.get("reviews")
    goals = state.get("goals")
    coach = state.get("coach")
    if not isinstance(coach, dict):
        coach = {}
    _write_json(
        DATA_DIR / "reviews.json",
        {"version": 1, "reviews": reviews if isinstance(reviews, dict) else {}},
    )
    _write_json(
        DATA_DIR / "goals.json",
        {"version": 1, "goals": goals if isinstance(goals, list) else []},
    )
    coach_file = {
        "version": 1,
        "profile": state.get("coachProfile") if isinstance(state.get("coachProfile"), dict) else None,
        "strengthCheckins": state.get("strengthCheckins") if isinstance(state.get("strengthCheckins"), dict) else {},
        "pushedEvents": state.get("pushedEvents") if isinstance(state.get("pushedEvents"), list) else [],
    }
    _write_json(DATA_DIR / "coach.json", coach_file)
    return LocalStore(DATA_DIR)


def _collect_state() -> dict:
    def read(name: str, default: Any) -> Any:
        path = DATA_DIR / name
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return default

    reviews_file = read("reviews.json", {})
    goals_file = read("goals.json", {})
    coach_file = read("coach.json", {})
    return {
        "reviews": reviews_file.get("reviews") if isinstance(reviews_file, dict) else {},
        "goals": goals_file.get("goals") if isinstance(goals_file, dict) else [],
        "coachProfile": coach_file.get("profile") if isinstance(coach_file, dict) else None,
        "strengthCheckins": coach_file.get("strengthCheckins") if isinstance(coach_file, dict) else {},
        "pushedEvents": coach_file.get("pushedEvents") if isinstance(coach_file, dict) else [],
    }


def _normalize_events_for_main(raw_items: Any, limit: int = 2000) -> list[dict]:
    items: list[dict] = []
    for raw in raw_items or []:
        if isinstance(raw, dict):
            item = normalize_event(raw, description_limit=limit)
            if item.get("startDate"):
                items.append(item)
    return items


def _normalize_events_service(raw_items: Any, limit: int = 1200) -> list[dict]:
    return _normalize_events(raw_items or [], description_limit=limit)


def _normalize_athlete_safe(raw: Any) -> dict:
    return normalize_athlete(raw if isinstance(raw, dict) else {})


def _validate_profile_updates(updates: dict) -> dict:
    clean = dict(updates or {})
    for key in ("ftpOverride", "targetFtp"):
        if key in clean:
            value = clean[key]
            if value in (None, ""):
                clean[key] = None
            else:
                try:
                    number = float(value)
                except (TypeError, ValueError):
                    raise AppError(422, "invalid_profile", f"{key} 必须是数字。") from None
                if number < 100 or number > 600:
                    raise AppError(422, "invalid_profile", "FTP 必须在 100–600 W 之间。")
                clean[key] = number
    if "targetEventDate" in clean:
        value = clean["targetEventDate"]
        if value in (None, ""):
            clean["targetEventDate"] = None
        else:
            try:
                date.fromisoformat(str(value))
            except ValueError:
                raise AppError(422, "invalid_profile", "目标赛事日期格式应为 YYYY-MM-DD。") from None
    if "targetEventName" in clean:
        value = str(clean.get("targetEventName") or "")
        if len(value) > 80:
            raise AppError(422, "invalid_profile", "目标赛事名称最多 80 个字符。")
        clean["targetEventName"] = value
    if "phaseMode" in clean:
        if clean["phaseMode"] not in ("auto", "manual"):
            raise AppError(422, "invalid_profile", "阶段模式必须是 auto 或 manual。")
    if "manualPhase" in clean and clean["manualPhase"] not in (None, "base", "build", "peak", "recovery"):
        raise AppError(422, "invalid_profile", "手动阶段必须是 base/build/peak/recovery。")
    if "availability" in clean:
        raw = clean.get("availability")
        if not isinstance(raw, list) or len(raw) != 7:
            raise AppError(422, "invalid_profile", "可用时间必须包含周一至周日 7 天。")
        values: list[int] = []
        for item in raw:
            try:
                minutes = int(item)
            except (TypeError, ValueError):
                raise AppError(422, "invalid_profile", "可用分钟数必须是整数。") from None
            if minutes != 0 and (minutes < 20 or minutes > 360):
                raise AppError(422, "invalid_profile", "每天可支配分钟数必须为 0，或在 20–360 分钟之间。")
            values.append(minutes)
        if sum(values) < 20:
            raise AppError(422, "invalid_profile", "每周至少需要一天可支配骑行时间（≥20 分钟）。")
        clean["availability"] = values
    if "cycleAnchorDate" in clean and clean["cycleAnchorDate"] not in (None, ""):
        try:
            date.fromisoformat(str(clean["cycleAnchorDate"]))
        except ValueError:
            raise AppError(422, "invalid_profile", "周期锚点日期格式应为 YYYY-MM-DD。") from None
    return clean


# --- Actions ----------------------------------------------------------------


async def _day(payload: dict) -> dict:
    _set_context(payload)
    today = date.fromisoformat(str(payload.get("today") or date.today().isoformat()))
    selected_raw = str(payload.get("date") or "")
    auto_mode = not selected_raw
    raw = _RAW_DATA
    raw_activities = raw.get("activities") or []
    raw_wellness = raw.get("wellness") or []
    raw_events = raw.get("events") or []

    if auto_mode:
        range_start = today - timedelta(days=29)
        activities = _normalize_activities(raw_activities, range_start, today)
        wellness = _normalize_wellness(raw_wellness, range_start, today)
        events = _normalize_events_for_main(raw_events)
        selected_date = date.fromisoformat(
            find_latest_data_date(
                today,
                events,
                activities,
                wellness,
                lookback_days=30,
            )
        )
    else:
        selected_date = date.fromisoformat(selected_raw)
        activities = _normalize_activities(raw_activities, selected_date, selected_date)
        wellness = _normalize_wellness(raw_wellness, selected_date, selected_date)
        events = _normalize_events_for_main(raw_events)
    selected_iso = selected_date.isoformat()

    day_activities = [a for a in activities if a.get("startDate") == selected_iso]
    day_wellness = next((w for w in wellness if w.get("date") == selected_iso), None)
    day_events = [e for e in events if event_overlaps_day(e, selected_iso)]
    summary = summarize_day(day_activities, day_events, day_wellness)
    mobility_plans = build_mobility_plans(summary["activities"])

    state = payload.get("state")
    store = _write_state(state)
    athlete_norm = _normalize_athlete_safe(raw.get("athlete"))

    plan_source = "calendar" if day_events else "none"
    coach_plan = None
    if not day_events:
        try:
            coach_plan = await coach_plan_for_day(
                _StubIntervalsClient(),
                store,
                today,
                selected_date,
                athlete=athlete_norm,
                activities_context=activities if auto_mode else None,
                wellness_context=wellness if auto_mode else None,
                review=None,
            )
        except AppError:
            coach_plan = None
        if coach_plan:
            plan_source = "coach"
            coach_tss = round(float(coach_plan.get("estTss") or 0), 1)
            if coach_tss > 0:
                actual_load = summary["totals"].get("load")
                summary["totals"]["plannedLoad"] = coach_tss
                summary["totals"]["completionPct"] = (
                    round(actual_load / coach_tss * 100, 1) if actual_load is not None else None
                )
            else:
                summary["totals"]["plannedLoad"] = None
                summary["totals"]["completionPct"] = None

    result = {
        "date": selected_iso,
        "today": today.isoformat(),
        "auto": auto_mode,
        "autoSelected": auto_mode and selected_iso != today.isoformat(),
        "athlete": athlete_norm,
        "activities": summary["activities"],
        "events": summary["events"],
        "wellness": summary["wellness"],
        "form": summary["form"],
        "totals": summary["totals"],
        "planSource": plan_source,
        "coachPlan": coach_plan,
        "mobilityPlans": mobility_plans,
        "generatedAt": utc_now(),
    }
    return {"day": result, "state": _collect_state()}


async def _planning(payload: dict) -> dict:
    _set_context(payload)
    today = date.fromisoformat(str(payload.get("today") or date.today().isoformat()))
    days = int(payload.get("days") or 90)
    days = max(7, min(365, days))
    chart_start = today - timedelta(days=days - 1)
    monday = today - timedelta(days=today.weekday())
    previous_monday = monday - timedelta(days=7)
    data_start = min(chart_start, previous_monday)
    raw = _RAW_DATA
    athlete = _normalize_athlete_safe(raw.get("athlete"))
    activities = _normalize_activities(raw.get("activities") or [], data_start, today)
    wellness = _normalize_wellness(raw.get("wellness") or [], data_start, today)
    events = _normalize_events_for_main(raw.get("events") or [], limit=1000)
    result = build_planning(today, days, athlete, activities, wellness, events)
    result["goalEvents"] = build_goal_events(events, today)
    return result


async def _coach(payload: dict) -> dict:
    _set_context(payload)
    today = date.fromisoformat(str(payload.get("today") or date.today().isoformat()))
    store = _write_state(payload.get("state"))
    result = await build_coach_payload(_StubIntervalsClient(), store, today)
    return {"payload": result, "state": _collect_state()}


async def _save_profile(payload: dict) -> dict:
    _set_context(payload)
    today = date.fromisoformat(str(payload.get("today") or date.today().isoformat()))
    updates = _validate_profile_updates(payload.get("updates") or {})
    store = _write_state(payload.get("state"))
    result = await save_coach_profile(_StubIntervalsClient(), store, today, updates)
    return {"payload": result, "state": _collect_state()}


async def _save_strength(payload: dict) -> dict:
    _set_context(payload)
    day = str(payload.get("date") or "")
    validate_iso_date(day)
    routine = str(payload.get("routineId") or "A")
    if routine not in ("A", "B"):
        raise AppError(422, "invalid_routine", "力量 routine 必须是 A 或 B。")
    completed = payload.get("completed") if isinstance(payload.get("completed"), list) else []
    cleaned = validate_strength_checkin(routine, completed)
    store = _write_state(payload.get("state"))
    record = store.save_strength_checkin(day, routine, cleaned)
    return {"checkin": record, "state": _collect_state()}


async def _prepare_push(payload: dict) -> dict:
    coach_payload = payload.get("payload") if isinstance(payload.get("payload"), dict) else {}
    scope = str(payload.get("scope") or "week")
    today = str(payload.get("today") or "")
    pushed_events = payload.get("pushedEvents") if isinstance(payload.get("pushedEvents"), list) else []
    pushed_by_date: dict[str, dict] = {}
    for record in pushed_events:
        if isinstance(record, dict) and record.get("date"):
            pushed_by_date[str(record["date"])] = record

    schedule = coach_payload.get("schedule") or []
    focus = coach_payload.get("focus") or {}
    skipped: list[dict] = []
    target_days = [focus] if scope == "today" else [day for day in schedule if day.get("ride") and not day.get("race")]
    eligible: list[dict] = []
    for day in target_days:
        ride = day.get("ride")
        if not ride or day.get("race"):
            skipped.append({"date": day.get("date"), "reason": "当日没有可推送的骑行课程（力量/恢复/比赛日不推送）。"})
            continue
        if day.get("isPast"):
            skipped.append({"date": day["date"], "reason": "已过去日期，不推送。"})
            continue
        if (day.get("calendar") or {}).get("hasOtherPlanEvent"):
            skipped.append({"date": day["date"], "reason": "intervals.icu 日历已有非 BUILDUP 计划事件，跳过以避免覆盖。"})
            continue
        if (day.get("calendar") or {}).get("hasLegacyCoachEvent"):
            skipped.append({"date": day["date"], "reason": "intervals.icu 日历中有旧版 BUILDUP 课程；请先在 intervals.icu 删除旧事件后再推送新版，避免重复。"})
            continue
        eligible.append(day)

    events = [build_calendar_event(day["ride"], day) for day in eligible]
    eligible_info: list[dict] = []
    for day, event in zip(eligible, events):
        ride = day["ride"]
        pushed_record = pushed_by_date.get(day["date"]) or {}
        was_existing = bool(
            (day.get("calendar") or {}).get("hasCoachEvent")
            or (
                day["date"] in pushed_by_date
                and str(pushed_record.get("externalId") or "").startswith("buildup_coach_")
            )
        )
        eligible_info.append(
            {
                "date": day["date"],
                "name": ride.get("name"),
                "estTss": ride.get("estTss"),
                "sessionType": ride.get("type"),
                "externalId": event["external_id"],
                "updated": was_existing,
            }
        )
    return {
        "scope": scope,
        "today": today,
        "weekStart": coach_payload.get("weekStart"),
        "weekEnd": coach_payload.get("weekEnd"),
        "weekLabel": coach_payload.get("weekLabel"),
        "events": events,
        "eligible": eligible_info,
        "skipped": skipped,
    }


async def _normalize_athlete(payload: dict) -> dict:
    return {"athlete": _normalize_athlete_safe(payload.get("raw"))}


async def _activities(payload: dict) -> dict:
    _set_context(payload)
    today = date.fromisoformat(str(payload.get("today") or date.today().isoformat()))
    oldest = str(payload.get("oldest") or (today - timedelta(days=29)).isoformat())
    newest = str(payload.get("newest") or today.isoformat())
    start = date.fromisoformat(oldest)
    end = date.fromisoformat(newest)
    items = _normalize_activities(_RAW_DATA.get("activities") or [], start, end)
    return {"oldest": start.isoformat(), "newest": end.isoformat(), "activities": items, "fetchedAt": utc_now()}


async def _wellness(payload: dict) -> dict:
    _set_context(payload)
    today = date.fromisoformat(str(payload.get("today") or date.today().isoformat()))
    oldest = str(payload.get("oldest") or (today - timedelta(days=29)).isoformat())
    newest = str(payload.get("newest") or today.isoformat())
    start = date.fromisoformat(oldest)
    end = date.fromisoformat(newest)
    items = _normalize_wellness(_RAW_DATA.get("wellness") or [], start, end)
    return {"oldest": start.isoformat(), "newest": end.isoformat(), "wellness": items, "fetchedAt": utc_now()}


async def _events(payload: dict) -> dict:
    _set_context(payload)
    today = date.fromisoformat(str(payload.get("today") or date.today().isoformat()))
    oldest = str(payload.get("oldest") or today.isoformat())
    newest = str(payload.get("newest") or (today + timedelta(days=29)).isoformat())
    start = date.fromisoformat(oldest)
    end = date.fromisoformat(newest)
    items = _normalize_events_for_main(_RAW_DATA.get("events") or [])
    items = [
        item
        for item in items
        if event_overlaps_day(item, start.isoformat()) or event_overlaps_day(item, end.isoformat())
        or any(event_overlaps_day(item, (start + timedelta(days=offset)).isoformat()) for offset in range((end - start).days + 1))
    ]
    items.sort(key=lambda e: (e.get("startDate") or "", e.get("startTime") or "", e.get("name") or ""))
    return {"oldest": start.isoformat(), "newest": end.isoformat(), "events": items, "fetchedAt": utc_now()}


ACTIONS = {
    "day": _day,
    "planning": _planning,
    "coach": _coach,
    "save_profile": _save_profile,
    "save_strength": _save_strength,
    "prepare_push": _prepare_push,
    "normalize_athlete": _normalize_athlete,
    "activities": _activities,
    "wellness": _wellness,
    "events": _events,
}


async def call(action: str, payload_json: str) -> str:
    try:
        handler = ACTIONS.get(str(action))
        if handler is None:
            raise AppError(404, "unknown_action", f"未知的直连动作：{action}")
        payload = json.loads(payload_json or "{}")
        result = await handler(payload if isinstance(payload, dict) else {})
        return json.dumps({"ok": True, "data": result}, ensure_ascii=False)
    except AppError as exc:
        return json.dumps(
            {
                "ok": False,
                "error": {"status": exc.status_code, "code": exc.code, "message": exc.message},
            },
            ensure_ascii=False,
        )
    except Exception as exc:  # noqa: BLE001
        return json.dumps(
            {
                "ok": False,
                "error": {
                    "status": 500,
                    "code": "direct_bridge_error",
                    "message": f"本地计算引擎出错：{type(exc).__name__}: {exc}",
                },
            },
            ensure_ascii=False,
        )
