"""BUILDUP FastAPI application: local API proxy, analytics and static SPA."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import date, timedelta

import httpx
from fastapi import FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__
from .analytics import (
    build_goal_events,
    build_planning,
    find_latest_data_date,
    summarize_day,
    utc_now,
)
from .coach import build_mobility_plans
from .coach_service import (
    build_coach_payload,
    coach_plan_for_day,
    push_coach_plan,
    save_coach_profile as save_coach_profile_service,
    save_strength_checkin as save_strength_checkin_service,
)
from .config import (
    DATA_DIR,
    DEFAULT_API_BASE,
    STATIC_DIR,
    Settings,
    get_settings,
    is_valid_api_base,
    is_valid_api_key,
    is_valid_athlete_id,
    public_status,
    update_env_file,
)
from .errors import AppError
from .intervals import IntervalsClient
from .models import (
    CoachProfilePayload,
    CoachPushPayload,
    ConnectionTestPayload,
    GoalPayload,
    ReviewPayload,
    SettingsUpdate,
    StrengthCheckinPayload,
)
from .normalize import (
    event_overlaps_day,
    normalize_activity,
    normalize_athlete,
    normalize_event,
    normalize_wellness,
)
from .storage import LocalStore, validate_iso_date

logger = logging.getLogger("buildup")

APP_VERSION = __version__
DAY_LOOKBACK_DAYS = 30
DEFAULT_RANGE_DAYS = 30
MAX_RANGE_DAYS = 400
PLANNING_EVENT_HORIZON_DAYS = 365

store = LocalStore(DATA_DIR)


@asynccontextmanager
async def lifespan(app: FastAPI):
    timeout = httpx.Timeout(22.0, connect=8.0)
    app.state.http = httpx.AsyncClient(timeout=timeout, follow_redirects=True)
    app.state.intervals = IntervalsClient(app.state.http, get_settings)
    try:
        yield
    finally:
        await app.state.http.aclose()


app = FastAPI(
    title="BUILDUP API",
    description="Local proxy and analytics for the BUILDUP intervals.icu training review dashboard.",
    version=APP_VERSION,
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# --- Helpers -----------------------------------------------------------------


def _intervals(request: Request) -> IntervalsClient:
    return request.app.state.intervals


def _parse_date(value: str | None, field_name: str, default: date | None = None) -> date:
    if value is None or value == "":
        if default is not None:
            return default
        raise AppError(400, "invalid_date", f"{field_name} 不能为空，格式应为 YYYY-MM-DD。")
    try:
        return date.fromisoformat(value)
    except (ValueError, TypeError) as exc:
        raise AppError(400, "invalid_date", f"{field_name} 格式应为 YYYY-MM-DD。") from exc


def _parse_range(
    oldest: str | None,
    newest: str | None,
    *,
    default_oldest: date,
    default_newest: date,
    max_days: int = MAX_RANGE_DAYS,
) -> tuple[date, date]:
    start = _parse_date(oldest, "oldest", default_oldest)
    end = _parse_date(newest, "newest", default_newest)
    if start > end:
        raise AppError(400, "invalid_range", "开始日期不能晚于结束日期。")
    if (end - start).days > max_days:
        raise AppError(
            400,
            "range_too_large",
            f"查询范围过大，单次最多支持 {max_days} 天。",
        )
    return start, end


def _event_in_range(event: dict, start: date, end: date) -> bool:
    start_iso = start.isoformat()
    end_iso = end.isoformat()
    event_start = event.get("startDate")
    event_end = event.get("endDate")
    if not event_start:
        return False
    if event_end and event_end > event_start:
        return event_start <= end_iso and event_end > start_iso
    return start_iso <= event_start <= end_iso


def _normalize_activities(raw_items: list[dict], start: date, end: date) -> list[dict]:
    result = []
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        item = normalize_activity(raw)
        day = item.get("startDate")
        if day and start.isoformat() <= day <= end.isoformat():
            result.append(item)
    return sorted(
        result,
        key=lambda a: (a.get("startDate") or "", a.get("startTime") or "", a.get("name") or ""),
    )


def _normalize_wellness(raw_items: list[dict], start: date, end: date) -> list[dict]:
    result = []
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        item = normalize_wellness(raw)
        if item and start.isoformat() <= item["date"] <= end.isoformat():
            result.append(item)
    return sorted(result, key=lambda w: w["date"])


def _normalize_events(
    raw_items: list[dict],
    *,
    description_limit: int = 2000,
) -> list[dict]:
    result = []
    for raw in raw_items:
        if isinstance(raw, dict):
            item = normalize_event(raw, description_limit=description_limit)
            if item.get("startDate"):
                result.append(item)
    return result


# --- Error handling ----------------------------------------------------------


@app.exception_handler(AppError)
async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"ok": False, "error": {"code": exc.code, "message": exc.message}},
    )


@app.exception_handler(RequestValidationError)
async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    fields = []
    for error in exc.errors():
        location = [
            str(part) for part in error.get("loc", []) if part not in ("body", "query", "path")
        ]
        fields.append(
            {
                "field": ".".join(location) or "request",
                "message": str(error.get("msg") or "invalid value"),
            }
        )
    return JSONResponse(
        status_code=422,
        content={
            "ok": False,
            "error": {
                "code": "validation_error",
                "message": "请求参数校验失败，请检查输入内容。",
                "fields": fields,
            },
        },
    )


@app.exception_handler(StarletteHTTPException)
async def handle_http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    if exc.status_code == 404:
        code, message = "not_found", "请求的资源不存在。"
    elif exc.status_code == 405:
        code, message = "method_not_allowed", "该接口不支持此请求方法。"
    else:
        code, message = "http_error", "请求失败，请稍后重试。"
    return JSONResponse(
        status_code=exc.status_code,
        content={"ok": False, "error": {"code": code, "message": message}},
    )


@app.exception_handler(Exception)
async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("unexpected error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={
            "ok": False,
            "error": {
                "code": "internal_error",
                "message": "本地服务发生未预期错误，请查看终端日志后重试。",
            },
        },
    )


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


# --- App / config routes ------------------------------------------------------


@app.get("/api/health")
async def health() -> dict:
    return {
        "ok": True,
        "service": "BUILDUP",
        "version": APP_VERSION,
        "time": utc_now(),
    }


@app.get("/api/status")
async def status() -> dict:
    return {**public_status(), "version": APP_VERSION}


@app.post("/api/settings")
async def save_settings(request: Request, payload: SettingsUpdate) -> dict:
    updates: dict[str, str] = {}
    if payload.clear_api_key:
        updates["INTERVALS_API_KEY"] = ""
    elif payload.api_key is not None and payload.api_key.strip():
        key = payload.api_key.strip()
        if not is_valid_api_key(key):
            raise AppError(
                400,
                "invalid_settings",
                "API Key 格式不正确：请检查是否含有换行或不可见字符。",
            )
        updates["INTERVALS_API_KEY"] = key
    if payload.athlete_id is not None:
        athlete_id = payload.athlete_id.strip()
        if not athlete_id:
            raise AppError(
                400,
                "invalid_settings",
                "Athlete ID 不能为空；默认请填写 0（当前 API Key 所属运动员）。",
            )
        if not is_valid_athlete_id(athlete_id):
            raise AppError(
                400,
                "invalid_settings",
                "Athlete ID 格式不正确：请填写 0 或类似 i12345 的 ID。",
            )
        updates["INTERVALS_ATHLETE_ID"] = athlete_id
    if payload.api_base is not None:
        api_base = payload.api_base.strip() or DEFAULT_API_BASE
        if not is_valid_api_base(api_base):
            raise AppError(
                400,
                "invalid_settings",
                "API Base 地址格式不正确：请使用 http(s):// 开头的完整地址。",
            )
        updates["INTERVALS_API_BASE"] = api_base.rstrip("/")
    try:
        update_env_file(updates)
    except OSError as exc:
        logger.exception("failed to write .env")
        raise AppError(
            500,
            "config_write_failed",
            "无法写入 .env 文件，请检查项目目录权限，或手动编辑 .env 后重启服务。",
        ) from exc
    _intervals(request).clear_cache()
    return {**public_status(), "savedAt": utc_now(), "version": APP_VERSION}


@app.post("/api/connection/test")
async def test_connection(request: Request, payload: ConnectionTestPayload) -> dict:
    stored = get_settings()
    api_key = (payload.api_key or "").strip() or stored.api_key
    athlete_id = (payload.athlete_id or "").strip() or stored.athlete_id
    api_base = ((payload.api_base or "").strip() or stored.api_base).rstrip("/")
    if not api_key:
        raise AppError(400, "missing_api_key", "请先填写 API Key，再测试连接。")
    if not is_valid_api_key(api_key):
        raise AppError(400, "invalid_settings", "API Key 格式不正确，请检查是否含有换行或不可见字符。")
    if not is_valid_athlete_id(athlete_id):
        raise AppError(400, "invalid_settings", "Athlete ID 格式不正确：请填写 0 或类似 i12345 的 ID。")
    if not is_valid_api_base(api_base):
        raise AppError(400, "invalid_settings", "API Base 地址格式不正确：请使用 http(s):// 开头的完整地址。")
    test_settings = Settings(api_key=api_key, athlete_id=athlete_id, api_base=api_base)
    raw, elapsed_ms = await _intervals(request).test_connection(test_settings)
    athlete = normalize_athlete(raw)
    return {
        "ok": True,
        "message": "连接成功，已读取运动员档案。",
        "latencyMs": elapsed_ms,
        "athlete": athlete,
    }


# --- intervals.icu proxy routes ------------------------------------------------


@app.get("/api/athlete")
async def get_athlete(request: Request, refresh: bool = Query(default=False)) -> dict:
    raw = await _intervals(request).fetch_athlete(force=refresh)
    return {
        "athlete": normalize_athlete(raw),
        "fetchedAt": utc_now(),
    }


@app.get("/api/activities")
async def get_activities(
    request: Request,
    oldest: str | None = Query(default=None),
    newest: str | None = Query(default=None),
) -> dict:
    today = date.today()
    start, end = _parse_range(
        oldest,
        newest,
        default_oldest=today - timedelta(days=DEFAULT_RANGE_DAYS - 1),
        default_newest=today,
    )
    raw = await _intervals(request).fetch_activities(start.isoformat(), end.isoformat())
    items = _normalize_activities(raw, start, end)
    return {
        "oldest": start.isoformat(),
        "newest": end.isoformat(),
        "activities": items,
        "fetchedAt": utc_now(),
    }


@app.get("/api/wellness")
async def get_wellness(
    request: Request,
    oldest: str | None = Query(default=None),
    newest: str | None = Query(default=None),
) -> dict:
    today = date.today()
    start, end = _parse_range(
        oldest,
        newest,
        default_oldest=today - timedelta(days=DEFAULT_RANGE_DAYS - 1),
        default_newest=today,
    )
    raw = await _intervals(request).fetch_wellness(start.isoformat(), end.isoformat())
    items = _normalize_wellness(raw, start, end)
    return {
        "oldest": start.isoformat(),
        "newest": end.isoformat(),
        "wellness": items,
        "fetchedAt": utc_now(),
    }


@app.get("/api/events")
async def get_events(
    request: Request,
    oldest: str | None = Query(default=None),
    newest: str | None = Query(default=None),
) -> dict:
    today = date.today()
    start, end = _parse_range(
        oldest,
        newest,
        default_oldest=today,
        default_newest=today + timedelta(days=DEFAULT_RANGE_DAYS - 1),
    )
    raw = await _intervals(request).fetch_events(start.isoformat(), end.isoformat())
    events = _normalize_events(raw)
    events = [event for event in events if _event_in_range(event, start, end)]
    events.sort(key=lambda e: (e.get("startDate") or "", e.get("startTime") or "", e.get("name") or ""))
    return {
        "oldest": start.isoformat(),
        "newest": end.isoformat(),
        "events": events,
        "fetchedAt": utc_now(),
    }


@app.get("/api/day")
async def get_day(
    request: Request,
    day: str | None = Query(default=None, alias="date"),
    today: str | None = Query(default=None),
    refresh: bool = Query(default=False),
) -> dict:
    client = _intervals(request)
    today_date = _parse_date(today, "today", date.today())
    auto_mode = day is None or day == ""

    if auto_mode:
        range_start = today_date - timedelta(days=DAY_LOOKBACK_DAYS - 1)
        range_end = today_date
        athlete_raw, raw_activities, raw_wellness, raw_events = await asyncio.gather(
            client.fetch_athlete(force=refresh),
            client.fetch_activities(range_start.isoformat(), range_end.isoformat()),
            client.fetch_wellness(range_start.isoformat(), range_end.isoformat()),
            client.fetch_events(range_start.isoformat(), range_end.isoformat()),
        )
        activities = _normalize_activities(raw_activities, range_start, range_end)
        wellness = _normalize_wellness(raw_wellness, range_start, range_end)
        events = _normalize_events(raw_events)
        selected_iso = find_latest_data_date(
            today_date,
            events,
            activities,
            wellness,
            lookback_days=DAY_LOOKBACK_DAYS,
        )
    else:
        selected_date = _parse_date(day, "date")
        selected_iso = selected_date.isoformat()
        event_start = selected_date - timedelta(days=7)
        athlete_raw, raw_activities, raw_wellness, raw_events = await asyncio.gather(
            client.fetch_athlete(force=refresh),
            client.fetch_activities(selected_iso, selected_iso),
            client.fetch_wellness(selected_iso, selected_iso),
            client.fetch_events(event_start.isoformat(), selected_iso),
        )
        activities = _normalize_activities(raw_activities, selected_date, selected_date)
        wellness = _normalize_wellness(raw_wellness, selected_date, selected_date)
        events = _normalize_events(raw_events)

    day_activities = [a for a in activities if a.get("startDate") == selected_iso]
    day_wellness = next((w for w in wellness if w.get("date") == selected_iso), None)
    day_events = [e for e in events if event_overlaps_day(e, selected_iso)]
    summary = summarize_day(day_activities, day_events, day_wellness)

    # Post-ride mobility is always available when cycling activities exist.
    mobility_plans = build_mobility_plans(summary["activities"])

    # If intervals.icu has no calendar events for the day, fall back to the local
    # coach prescription and use its estimated load for the plan completion KPI.
    plan_source = "calendar" if day_events else "none"
    coach_plan = None
    if not day_events:
        selected_date = date.fromisoformat(selected_iso)
        normalized_athlete = normalize_athlete(athlete_raw)
        try:
            coach_plan = await coach_plan_for_day(
                client,
                store,
                today_date,
                selected_date,
                athlete=normalized_athlete,
                activities_context=activities if auto_mode else None,
                wellness_context=wellness if auto_mode else None,
                refresh=refresh,
            )
        except AppError as exc:
            logger.warning("coach daily fallback unavailable: %s", exc.code)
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

    return {
        "date": selected_iso,
        "today": today_date.isoformat(),
        "auto": auto_mode,
        "autoSelected": auto_mode and selected_iso != today_date.isoformat(),
        "athlete": normalize_athlete(athlete_raw),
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


@app.get("/api/planning")
async def get_planning(
    request: Request,
    days: int = Query(default=90, ge=7, le=365),
    today: str | None = Query(default=None),
    refresh: bool = Query(default=False),
) -> dict:
    client = _intervals(request)
    today_date = _parse_date(today, "today", date.today())
    chart_start = today_date - timedelta(days=days - 1)
    monday = today_date - timedelta(days=today_date.weekday())
    previous_monday = monday - timedelta(days=7)
    data_start = min(chart_start, previous_monday)
    events_end = today_date + timedelta(days=PLANNING_EVENT_HORIZON_DAYS)

    athlete_raw, raw_activities, raw_wellness, raw_events = await asyncio.gather(
        client.fetch_athlete(force=refresh),
        client.fetch_activities(data_start.isoformat(), today_date.isoformat()),
        client.fetch_wellness(data_start.isoformat(), today_date.isoformat()),
        client.fetch_events(today_date.isoformat(), events_end.isoformat()),
    )
    athlete = normalize_athlete(athlete_raw)
    activities = _normalize_activities(raw_activities, data_start, today_date)
    wellness = _normalize_wellness(raw_wellness, data_start, today_date)
    events = _normalize_events(raw_events, description_limit=1000)
    payload = build_planning(today_date, days, athlete, activities, wellness, events)
    payload["goalEvents"] = build_goal_events(events, today_date)
    return payload


# --- Local persistence routes --------------------------------------------------


@app.get("/api/reviews/{day}")
async def get_review(day: str) -> dict:
    validate_iso_date(day)
    return store.get_review(day)


@app.put("/api/reviews/{day}")
async def save_review(day: str, payload: ReviewPayload) -> dict:
    validate_iso_date(day)
    return store.save_review(day, payload.model_dump())


@app.delete("/api/reviews/{day}", status_code=204)
async def delete_review(day: str) -> Response:
    validate_iso_date(day)
    store.delete_review(day)
    return Response(status_code=204)


@app.get("/api/goals")
async def list_goals() -> dict:
    return {"goals": store.list_goals()}


@app.post("/api/goals", status_code=201)
async def create_goal(payload: GoalPayload) -> dict:
    return store.create_goal(payload.model_dump())


@app.put("/api/goals/{goal_id}")
async def update_goal(goal_id: str, payload: GoalPayload) -> dict:
    return store.update_goal(goal_id, payload.model_dump())


@app.delete("/api/goals/{goal_id}", status_code=204)
async def delete_goal(goal_id: str) -> Response:
    store.delete_goal(goal_id)
    return Response(status_code=204)


# --- Coach routes --------------------------------------------------------------


@app.get("/api/coach")
async def get_coach(
    request: Request,
    today: str | None = Query(default=None),
    refresh: bool = Query(default=False),
) -> dict:
    today_date = _parse_date(today, "today", date.today())
    return await build_coach_payload(
        _intervals(request),
        store,
        today_date,
        refresh=refresh,
    )


@app.put("/api/coach/profile")
async def update_coach_profile(
    request: Request,
    payload: CoachProfilePayload,
    today: str | None = Query(default=None),
) -> dict:
    today_date = _parse_date(today, "today", date.today())
    updates = payload.model_dump(exclude_unset=True)
    return await save_coach_profile_service(
        _intervals(request),
        store,
        today_date,
        updates,
    )


@app.put("/api/coach/strength/{day}")
async def save_strength(day: str, payload: StrengthCheckinPayload) -> dict:
    validate_iso_date(day)
    record = save_strength_checkin_service(
        store,
        day,
        payload.routineId,
        payload.completed,
    )
    return {"checkin": record}


@app.post("/api/coach/push")
async def push_coach(
    request: Request,
    payload: CoachPushPayload,
) -> dict:
    if not payload.confirmed:
        raise AppError(400, "confirmation_required", "请先确认要推送的课程，再写入 intervals.icu 日历。")
    today_date = _parse_date(payload.today, "today", date.today())
    return await push_coach_plan(
        _intervals(request),
        store,
        today_date,
        payload.scope,
    )


# --- Static SPA ----------------------------------------------------------------


@app.get("/coach-model", include_in_schema=False)
async def coach_model_doc() -> FileResponse:
    """Serve the local model document so the UI's auditability link works offline."""
    model_path = STATIC_DIR.parent / "COACH_MODEL.md"
    return FileResponse(
        model_path,
        media_type="text/plain; charset=utf-8",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/", include_in_schema=False)
async def index() -> FileResponse:
    index_path = STATIC_DIR / "index.html"
    return FileResponse(index_path, headers={"Cache-Control": "no-cache"})


@app.get("/favicon.svg", include_in_schema=False)
async def favicon() -> FileResponse:
    return FileResponse(STATIC_DIR / "favicon.svg")
