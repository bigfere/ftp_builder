"""Derived training metrics: daily summaries, PMC series, weekly load, risk."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from .normalize import event_overlaps_day

SEVERITY = {"danger": 0, "warn": 1, "info": 2, "good": 3}
EVENT_ORDER = {
    "WORKOUT": 0,
    "RACE_A": 1,
    "RACE_B": 1,
    "RACE_C": 1,
    "TARGET": 2,
    "NOTE": 3,
    "SICK": 4,
    "INJURED": 4,
    "HOLIDAY": 4,
    "PLAN": 5,
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _round(value: float | None, digits: int = 2) -> float | None:
    return round(value, digits) if value is not None else None


def _signed(value: float, digits: int = 1) -> str:
    return f"{value:+.{digits}f}"


def _sum_optional(values: list[float | None]) -> float | None:
    present = [v for v in values if v is not None]
    if not present:
        return None
    return round(sum(present), 1)


def _sort_activities(items: list[dict]) -> list[dict]:
    return sorted(items, key=lambda a: (a.get("startTime") or "", a.get("name") or ""))


def _sort_events(items: list[dict]) -> list[dict]:
    return sorted(
        items,
        key=lambda e: (
            EVENT_ORDER.get(e.get("category") or "", 9),
            e.get("startTime") or "",
            e.get("startDate") or "",
            e.get("name") or "",
        ),
    )


def summarize_day(activities: list[dict], events: list[dict], wellness: dict | None) -> dict:
    activities = _sort_activities(activities)
    events = _sort_events(events)
    actual_load = _sum_optional([a.get("trainingLoad") for a in activities])
    planned_load = _sum_optional([e.get("plannedLoad") for e in events])
    duration_values = [a.get("durationSecs") for a in activities if a.get("durationSecs") is not None]
    duration = round(sum(duration_values), 1) if duration_values else None
    distance_values = [
        a.get("distanceMeters") for a in activities if (a.get("distanceMeters") or 0) > 0
    ]
    distance = round(sum(distance_values), 1) if distance_values else None
    completion = None
    if planned_load is not None and planned_load > 0 and actual_load is not None:
        completion = round(actual_load / planned_load * 100, 1)
    form = build_tsb_form(wellness.get("tsb") if wellness else None)
    return {
        "activities": activities,
        "events": events,
        "wellness": wellness,
        "form": form,
        "totals": {
            "load": actual_load,
            "plannedLoad": planned_load,
            "completionPct": completion,
            "durationSecs": _round(duration, 1),
            "distanceMeters": _round(distance, 1),
            "activityCount": len(activities),
            "eventCount": len(events),
            "workoutCount": sum(
                1
                for e in events
                if e.get("category") == "WORKOUT"
                or e.get("isRace")
                or e.get("category") == "TARGET"
            ),
        },
    }


def tsb_zone(tsb: float | None) -> dict:
    if tsb is None:
        return {"zone": "unknown", "label": "数据不足", "tone": "muted"}
    if tsb > 25:
        return {"zone": "detrained", "label": "高度减量", "tone": "info"}
    if tsb > 10:
        return {"zone": "fresh", "label": "新鲜", "tone": "good"}
    if tsb >= -10:
        return {"zone": "balanced", "label": "平衡", "tone": "good"}
    if tsb >= -30:
        return {"zone": "fatigued", "label": "疲劳", "tone": "warn"}
    return {"zone": "deep_fatigue", "label": "深度疲劳", "tone": "danger"}


def build_tsb_form(tsb: float | None) -> dict:
    zone = tsb_zone(tsb)
    if tsb is None:
        message = "当天暂无恢复数据；记录 wellness 后即可查看状态评估。"
    elif tsb > 25:
        message = f"TSB {_signed(tsb)}，高于 +25：疲劳已充分消退，适合比赛或减量周；长期停留在此区间需留意训练刺激不足。"
    elif tsb > 10:
        message = f"TSB {_signed(tsb)}，处于 +10 ~ +25：状态新鲜，适合比赛或高质量训练。"
    elif tsb >= -10:
        message = f"TSB {_signed(tsb)}，位于 -10 ~ +10：训练负荷与恢复基本平衡，可正常执行计划。"
    elif tsb >= -30:
        message = f"TSB {_signed(tsb)}，位于 -30 ~ -10：疲劳正在累积，关注睡眠与 HRV，必要时降低强度或安排恢复日。"
    else:
        message = f"TSB {_signed(tsb)}，低于 -30：负荷已明显超出恢复能力，优先减量、补觉，避免高强度训练。"
    return {"tsb": _round(tsb, 2), **zone, "message": message}


def build_alerts(tsb: float | None, ramp_rate: float | None) -> list[dict]:
    alerts: list[dict] = []
    if ramp_rate is not None:
        if ramp_rate > 8:
            alerts.append(
                {
                    "code": "ramp_high",
                    "level": "danger",
                    "title": "负荷增长过快",
                    "message": (
                        f"周体能增长率 {_signed(ramp_rate)}，高于 +8 的快速上升区间；"
                        "受伤与过度训练风险偏高，建议控制强度并增加恢复。"
                    ),
                }
            )
        elif ramp_rate > 5:
            alerts.append(
                {
                    "code": "ramp_elevated",
                    "level": "warn",
                    "title": "提升节奏偏快",
                    "message": (
                        f"周体能增长率 {_signed(ramp_rate)}，处于 +5 ~ +8 的积极提升区间；"
                        "连续两周偏高时，记得主动减量。"
                    ),
                }
            )
        elif ramp_rate < -8:
            alerts.append(
                {
                    "code": "ramp_negative",
                    "level": "info",
                    "title": "体能回落明显",
                    "message": (
                        f"周体能增长率 {_signed(ramp_rate)}，下降幅度较大；"
                        "如果这不是计划内的减量周，留意训练连续性。"
                    ),
                }
            )
    if tsb is not None:
        if tsb < -30:
            alerts.append(
                {
                    "code": "tsb_deep_fatigue",
                    "level": "danger",
                    "title": "深度疲劳",
                    "message": (
                        f"TSB {_signed(tsb)}，低于 -30；负荷已明显超出恢复能力，"
                        "优先减量、睡眠与补给。"
                    ),
                }
            )
        elif tsb < -10:
            alerts.append(
                {
                    "code": "tsb_fatigued",
                    "level": "warn",
                    "title": "疲劳累积",
                    "message": (
                        f"TSB {_signed(tsb)}，处于 -30 ~ -10；训练刺激有效，"
                        "但恢复不足时容易堆积疲劳，关注睡眠与 HRV。"
                    ),
                }
            )
        elif tsb > 25:
            alerts.append(
                {
                    "code": "tsb_detrained",
                    "level": "info",
                    "title": "减量较深",
                    "message": (
                        f"TSB {_signed(tsb)}，高于 +25；赛前减量是好事，"
                        "但非赛前阶段长时间过高，可能意味着训练刺激不足。"
                    ),
                }
            )
        elif tsb > 10:
            alerts.append(
                {
                    "code": "tsb_fresh",
                    "level": "good",
                    "title": "状态新鲜",
                    "message": f"TSB {_signed(tsb)}，处于 +10 ~ +25；疲劳已消退，适合比赛或高质量课。",
                }
            )
        else:
            alerts.append(
                {
                    "code": "tsb_balanced",
                    "level": "good",
                    "title": "恢复与负荷平衡",
                    "message": f"TSB {_signed(tsb)}，位于 -10 ~ +10；当前负荷与恢复基本匹配。",
                }
            )
    alerts.sort(key=lambda a: SEVERITY.get(a["level"], 9))
    return alerts[:3]


def build_series(
    chart_dates: list[date],
    wellness: list[dict],
    activities: list[dict],
) -> list[dict]:
    wellness_by_date = {w["date"]: w for w in wellness if w.get("date")}
    activities_by_date: dict[str, list[dict]] = defaultdict(list)
    for activity in activities:
        if activity.get("startDate"):
            activities_by_date[activity["startDate"]].append(activity)
    series: list[dict] = []
    for day in chart_dates:
        iso = day.isoformat()
        record = wellness_by_date.get(iso)
        day_activities = activities_by_date.get(iso, [])
        load = round(sum(a.get("trainingLoad") or 0 for a in day_activities), 1)
        duration = sum(a.get("durationSecs") or 0 for a in day_activities)
        ctl = record.get("ctl") if record else None
        atl = record.get("atl") if record else None
        tsb = record.get("tsb") if record else None
        ramp = record.get("rampRate") if record else None
        if ramp is None and ctl is not None:
            prior = wellness_by_date.get((day - timedelta(days=7)).isoformat())
            if prior and prior.get("ctl") is not None:
                ramp = round(ctl - prior["ctl"], 2)
        series.append(
            {
                "date": iso,
                "ctl": _round(ctl, 2),
                "atl": _round(atl, 2),
                "tsb": _round(tsb, 2),
                "rampRate": _round(ramp, 2),
                "load": load,
                "durationSecs": round(duration, 1),
                "activityCount": len(day_activities),
            }
        )
    return series


def week_bounds(today: date) -> dict:
    monday = today - timedelta(days=today.weekday())
    sunday = monday + timedelta(days=6)
    previous_monday = monday - timedelta(days=7)
    previous_sunday = monday - timedelta(days=1)
    same_period_end = previous_monday + timedelta(days=today.weekday())
    return {
        "monday": monday,
        "sunday": sunday,
        "previous_monday": previous_monday,
        "previous_sunday": previous_sunday,
        "same_period_end": same_period_end,
    }


def _week_totals(activities: list[dict], start: date, end: date) -> dict:
    start_iso = start.isoformat()
    end_iso = end.isoformat()
    selected = [
        a
        for a in activities
        if a.get("startDate") and start_iso <= a["startDate"] <= end_iso
    ]
    load = round(sum(a.get("trainingLoad") or 0 for a in selected), 1)
    duration = round(sum(a.get("durationSecs") or 0 for a in selected), 1)
    distance = round(sum(a.get("distanceMeters") or 0 for a in selected), 1)
    active_days = len({a.get("startDate") for a in selected if a.get("startDate")})
    return {
        "start": start_iso,
        "end": end_iso,
        "load": load,
        "durationSecs": duration,
        "distanceMeters": distance,
        "activityCount": len(selected),
        "activeDays": active_days,
    }


def _change_pct(current: float, previous: float) -> float | None:
    if previous <= 0:
        return None
    return round((current - previous) / previous * 100, 1)


def build_weekly(today: date, activities: list[dict]) -> dict:
    bounds = week_bounds(today)
    current = _week_totals(activities, bounds["monday"], today)
    previous = _week_totals(activities, bounds["previous_monday"], bounds["previous_sunday"])
    previous_same = _week_totals(activities, bounds["previous_monday"], bounds["same_period_end"])
    return {
        "current": current,
        "previous": previous,
        "previousSamePeriod": previous_same,
        "changePct": {
            "load": _change_pct(current["load"], previous_same["load"]),
            "duration": _change_pct(current["durationSecs"], previous_same["durationSecs"]),
        },
        "weekStart": bounds["monday"].isoformat(),
        "weekEnd": bounds["sunday"].isoformat(),
        "daysElapsed": today.weekday() + 1,
        "daysInWeek": 7,
    }


def build_current(
    athlete: dict,
    activities: list[dict],
    wellness: list[dict],
) -> dict:
    ordered_wellness = sorted(
        [w for w in wellness if w.get("date")], key=lambda w: w["date"]
    )
    latest = ordered_wellness[-1] if ordered_wellness else None
    ctl = latest.get("ctl") if latest else None
    atl = latest.get("atl") if latest else None
    tsb = latest.get("tsb") if latest else None
    ramp = latest.get("rampRate") if latest else None
    if latest and (ramp is None or tsb is None):
        wellness_by_date = {w["date"]: w for w in ordered_wellness}
        prior = wellness_by_date.get(
            (date.fromisoformat(latest["date"]) - timedelta(days=7)).isoformat()
        )
        if ramp is None and ctl is not None and prior and prior.get("ctl") is not None:
            ramp = round(ctl - prior["ctl"], 2)
        if tsb is None and ctl is not None and atl is not None:
            tsb = round(ctl - atl, 2)

    ordered_activities = sorted(
        [a for a in activities if a.get("startDate")],
        key=lambda a: (a["startDate"], a.get("startTime") or ""),
    )
    ftp = athlete.get("ftp")
    pace = athlete.get("thresholdPaceSecs")
    if ftp is None:
        for activity in reversed(ordered_activities):
            if activity.get("icuFtp"):
                ftp = activity["icuFtp"]
                break
    if pace is None:
        for activity in reversed(ordered_activities):
            if activity.get("thresholdPaceSecs"):
                pace = activity["thresholdPaceSecs"]
                break

    return {
        "date": latest.get("date") if latest else None,
        "ctl": _round(ctl, 2),
        "atl": _round(atl, 2),
        "tsb": _round(tsb, 2),
        "rampRate": _round(ramp, 2),
        "ftp": ftp,
        "thresholdPaceSecs": pace,
        "weight": _round(
            athlete.get("weight") if athlete.get("weight") is not None else (latest.get("weight") if latest else None),
            1,
        ),
        "restingHR": athlete.get("restingHR")
        if athlete.get("restingHR") is not None
        else (latest.get("restingHR") if latest else None),
    }


def build_goal_events(events: list[dict], today: date) -> list[dict]:
    today_iso = today.isoformat()
    goal_events: list[dict] = []
    for event in events:
        if not event.get("isGoal") or not event.get("startDate"):
            continue
        start = event["startDate"]
        end = event.get("endDate")
        if start > (today + timedelta(days=365)).isoformat():
            continue
        if end and end > start:
            if end <= today_iso:
                continue
        elif start < today_iso:
            continue
        event = dict(event)
        try:
            event["daysUntil"] = max(0, (date.fromisoformat(start) - today).days)
        except ValueError:
            event["daysUntil"] = None
        goal_events.append(event)
    goal_events.sort(
        key=lambda e: (
            e.get("startDate") or "9999-12-31",
            {"A": 0, "B": 1, "C": 2}.get(e.get("priority") or "", 3),
            e.get("name") or "",
        )
    )
    return goal_events


def build_planning(
    today: date,
    days: int,
    athlete: dict,
    activities: list[dict],
    wellness: list[dict],
    events: list[dict],
) -> dict:
    chart_start = today - timedelta(days=days - 1)
    chart_dates = [chart_start + timedelta(days=offset) for offset in range(days)]
    series = build_series(chart_dates, wellness, activities)
    weekly = build_weekly(today, activities)
    current = build_current(athlete, activities, wellness)
    form = build_tsb_form(current.get("tsb"))
    form["asOf"] = current.get("date")
    form["rampRate"] = current.get("rampRate")
    alerts = build_alerts(current.get("tsb"), current.get("rampRate"))
    return {
        "today": today.isoformat(),
        "days": days,
        "athlete": athlete,
        "series": series,
        "weekly": weekly,
        "current": current,
        "form": form,
        "alerts": alerts,
        "goalEvents": build_goal_events(events, today),
        "generatedAt": utc_now(),
    }


def filter_day_events(events: list[dict], day: str) -> list[dict]:
    return _sort_events([e for e in events if event_overlaps_day(e, day)])


def find_latest_data_date(
    today: date,
    events: list[dict],
    activities: list[dict],
    wellness: list[dict],
    lookback_days: int = 30,
) -> str:
    """Today if it has any plan/actual/wellness signal, else the latest prior day with data."""
    today_iso = today.isoformat()
    lower_iso = (today - timedelta(days=lookback_days - 1)).isoformat()
    candidates: set[str] = set()
    for activity in activities:
        day = activity.get("startDate")
        if day and lower_iso <= day <= today_iso:
            candidates.add(day)
    for record in wellness:
        day = record.get("date")
        if day and lower_iso <= day <= today_iso:
            candidates.add(day)
    for event in events:
        day = event.get("startDate")
        if day and lower_iso <= day <= today_iso:
            candidates.add(day)
    if any(event_overlaps_day(event, today_iso) for event in events):
        candidates.add(today_iso)
    return max(candidates) if candidates else today_iso
