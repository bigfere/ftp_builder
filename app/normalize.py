"""Normalise upstream intervals.icu records into a small, safe shape.

Everything returned to the browser is whitelisted here. This matters most for
the athlete record, which contains the API key and other private fields.
"""

from __future__ import annotations

import html
import math
import re
from datetime import date
from typing import Any

_TAG_RE = re.compile(r"<[^>]+>")
_BREAK_RE = re.compile(r"(?i)<\s*br\s*/?>")
_BLOCK_END_RE = re.compile(r"(?i)</\s*(?:p|div|li|tr|h[1-6]|ul|ol|table)\s*>")
_LI_RE = re.compile(r"(?i)<\s*li[^>]*>")

EVENT_CATEGORY_LABELS = {
    "WORKOUT": "计划训练",
    "RACE_A": "A 级赛事",
    "RACE_B": "B 级赛事",
    "RACE_C": "C 级赛事",
    "NOTE": "日程备注",
    "PLAN": "训练计划",
    "HOLIDAY": "休假",
    "SICK": "生病",
    "INJURED": "受伤",
    "SET_EFTP": "调整 FTP",
    "FITNESS_DAYS": "体能日",
    "SEASON_START": "赛季开始",
    "TARGET": "长期目标",
    "SET_FITNESS": "设置体能",
}

_CYCLING_TYPES = {
    "Ride",
    "VirtualRide",
    "GravelRide",
    "MountainBikeRide",
    "EBikeRide",
    "TrackRide",
    "Cyclocross",
    "EMountainBikeRide",
    "Handcycle",
    "Velomobile",
}
_RUNNING_TYPES = {"Run", "TrailRun", "VirtualRun", "TreadmillRun"}


def is_cycling_type(value: Any) -> bool:
    return str(value or "").strip() in _CYCLING_TYPES


def _to_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(result):
        return None
    return result


def _to_int(value: Any) -> int | None:
    number = _to_float(value)
    if number is None:
        return None
    return int(round(number))


def _first(*values: Any) -> Any:
    for value in values:
        if value is not None:
            return value
    return None


def _round(value: float | None, digits: int = 2) -> float | None:
    return round(value, digits) if value is not None else None


def _date_part(value: Any) -> str | None:
    if not isinstance(value, str) or len(value) < 10:
        return None
    candidate = value[:10]
    try:
        date.fromisoformat(candidate)
    except ValueError:
        return None
    return candidate


def _time_part(value: Any) -> str | None:
    if not isinstance(value, str) or "T" not in value:
        return None
    candidate = value.split("T", 1)[1][:5]
    if re.fullmatch(r"\d{2}:\d{2}", candidate):
        return candidate
    return None


def plain_text(value: Any, limit: int = 2000) -> str:
    """Turn upstream description HTML into readable plain text."""
    if not isinstance(value, str) or not value.strip():
        return ""
    text = value.replace("\r\n", "\n").replace("\r", "\n")
    text = _BREAK_RE.sub("\n", text)
    text = _BLOCK_END_RE.sub("\n", text)
    text = _LI_RE.sub("• ", text)
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text).replace("\xa0", " ").replace("\u200b", "")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if limit and len(text) > limit:
        text = text[:limit].rstrip() + "…"
    return text


def _pace_secs_per_km(speed_or_pace: Any) -> int | None:
    """intervals.icu stores threshold_pace as metres/second; accept sec/km too."""
    value = _to_float(speed_or_pace)
    if value is None or value <= 0:
        return None
    if value > 20:  # already seconds per km
        secs = value
    else:
        secs = 1000.0 / value
    if not (120 <= secs <= 1800):
        return None
    return int(round(secs))


def _zone_list(value: Any, max_items: int = 12) -> list:
    if not isinstance(value, list):
        return []
    result: list = []
    for item in value[:max_items]:
        if isinstance(item, bool):
            continue
        if isinstance(item, (int, float)):
            result.append(round(item, 2) if isinstance(item, float) else item)
        elif isinstance(item, str):
            result.append(item)
    return result


def normalize_athlete(raw: Any) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    settings_raw = raw.get("sportSettings") or raw.get("sport_settings") or []
    sport_settings = [item for item in settings_raw if isinstance(item, dict)] if isinstance(settings_raw, list) else []

    def types_of(item: dict) -> list[str]:
        types = item.get("types") or []
        return [str(t) for t in types] if isinstance(types, list) else []

    cycling = next((s for s in sport_settings if any(t in _CYCLING_TYPES for t in types_of(s))), None)
    running = next((s for s in sport_settings if any(t in _RUNNING_TYPES for t in types_of(s))), None)
    if cycling is None:
        cycling = next((s for s in sport_settings if s.get("ftp") not in (None, 0)), None)
    if running is None:
        running = next((s for s in sport_settings if s.get("threshold_pace") not in (None, 0)), None)

    zone_source = cycling or running or (sport_settings[0] if sport_settings else {})
    ftp_source = cycling or next((s for s in sport_settings if s.get("ftp") not in (None, 0)), {})
    hr_source = cycling or next(
        (s for s in sport_settings if s.get("lthr") not in (None, 0) or s.get("max_hr") not in (None, 0)),
        {},
    )
    pace_source = running or next(
        (s for s in sport_settings if s.get("threshold_pace") not in (None, 0)), {}
    )

    name = raw.get("name")
    if not (isinstance(name, str) and name.strip()):
        parts = [raw.get("firstname"), raw.get("lastname")]
        name = " ".join(str(p).strip() for p in parts if isinstance(p, str) and p.strip())
    name = str(name).strip() if name else "运动员"

    return {
        "id": str(raw.get("id") or ""),
        "name": name,
        "timezone": raw.get("timezone") or None,
        "sex": raw.get("sex") or None,
        "weight": _round(_to_float(_first(raw.get("icu_weight"), raw.get("weight"))), 1),
        "restingHR": _to_int(raw.get("icu_resting_hr")),
        "ftp": _to_int(ftp_source.get("ftp")),
        "indoorFtp": _to_int(ftp_source.get("indoor_ftp")),
        "lthr": _to_int(_first(hr_source.get("lthr"), cycling.get("lthr") if cycling else None)),
        "maxHr": _to_int(_first(hr_source.get("max_hr"), cycling.get("max_hr") if cycling else None)),
        "thresholdPaceSecs": _pace_secs_per_km(pace_source.get("threshold_pace")),
        "powerZones": _zone_list(zone_source.get("power_zones")),
        "powerZoneNames": _zone_list(zone_source.get("power_zone_names")),
        "hrZones": _zone_list(zone_source.get("hr_zones")),
        "hrZoneNames": _zone_list(zone_source.get("hr_zone_names")),
        "cyclingTypes": types_of(cycling) if cycling else [],
        "runningTypes": types_of(running) if running else [],
    }


def _normalized_intensity(value: Any) -> float | None:
    number = _to_float(value)
    if number is None or number <= 0:
        return None
    factor = number / 100.0 if number > 2 else number
    if factor > 3:
        return None
    return round(factor, 3)


def _normalized_compliance(value: Any) -> float | None:
    number = _to_float(value)
    if number is None or number < 0:
        return None
    percent = number * 100.0 if number <= 1.5 else number
    return round(min(percent, 200.0), 1)


def normalize_activity(raw: Any) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    start = _first(raw.get("start_date_local"), raw.get("start_date"))
    moving = _to_int(raw.get("moving_time"))
    elapsed = _to_int(raw.get("elapsed_time"))
    duration = moving if moving and moving > 0 else elapsed
    if duration is not None and duration <= 0:
        duration = None
    distance = _to_float(_first(raw.get("distance"), raw.get("icu_distance")))
    distance = round(distance, 1) if distance is not None and distance > 0 else None
    load = _first(raw.get("icu_training_load"), raw.get("training_load"))
    if load is None:
        for key in ("icu_training_load_data", "training_load"):
            load = raw.get(key)
            if load is not None:
                break
    load = _round(_to_float(load), 1)
    normalized_power = _to_int(
        _first(
            raw.get("icu_weighted_avg_watts"),
            raw.get("icu_normalized_watts"),
            raw.get("normalized_watts"),
        )
    )
    average_power = _to_int(_first(raw.get("icu_average_watts"), raw.get("average_watts")))
    rpe = _to_float(_first(raw.get("icu_rpe"), raw.get("perceived_exertion")))
    if rpe is not None and not (1 <= rpe <= 10):
        rpe = None
    feel = _to_int(raw.get("feel"))
    if feel is not None and not (1 <= feel <= 5):
        feel = None
    tags_raw = raw.get("tags")
    tags = [str(t) for t in tags_raw][:12] if isinstance(tags_raw, list) else []
    return {
        "id": str(raw.get("id") or ""),
        "name": (str(raw.get("name")).strip() if raw.get("name") else "") or "未命名训练",
        "type": str(raw.get("type") or ""),
        "startDate": _date_part(start),
        "startTime": _time_part(start),
        "durationSecs": duration,
        "distanceMeters": distance,
        "trainingLoad": load,
        "intensityFactor": _normalized_intensity(raw.get("icu_intensity")),
        "normalizedPower": normalized_power if normalized_power and normalized_power > 0 else None,
        "averagePower": average_power if average_power and average_power > 0 else None,
        "averageHeartRate": _to_int(raw.get("average_heartrate")) or None,
        "maxHeartRate": _to_int(raw.get("max_heartrate")) or None,
        "rpe": round(rpe, 1) if rpe is not None else None,
        "feel": feel,
        "compliancePct": _normalized_compliance(raw.get("compliance")),
        "pairedEventId": raw.get("paired_event_id") if raw.get("paired_event_id") is not None else None,
        "icuFtp": _to_int(raw.get("icu_ftp")),
        "thresholdPaceSecs": _pace_secs_per_km(raw.get("threshold_pace")),
        "description": plain_text(raw.get("description"), limit=1200),
        "trainer": bool(raw.get("trainer")),
        "isRace": bool(raw.get("race")) or str(raw.get("sub_type") or "").upper() == "RACE",
        "tags": tags,
    }


def normalize_wellness(raw: Any) -> dict | None:
    raw = raw if isinstance(raw, dict) else {}
    day = _date_part(_first(raw.get("id"), raw.get("date")))
    if not day:
        return None
    ctl = _round(_to_float(raw.get("ctl")), 2)
    atl = _round(_to_float(raw.get("atl")), 2)
    tsb = _to_float(_first(raw.get("form"), raw.get("tsb")))
    if tsb is None and ctl is not None and atl is not None:
        tsb = ctl - atl
    hrv = _to_float(_first(raw.get("hrv"), raw.get("hrvSDNN")))
    return {
        "date": day,
        "ctl": ctl,
        "atl": atl,
        "tsb": _round(tsb, 2),
        "rampRate": _round(_to_float(_first(raw.get("rampRate"), raw.get("ramp_rate"))), 2),
        "restingHR": _to_int(raw.get("restingHR")) or None,
        "hrv": _round(hrv, 1),
        "sleepSecs": _to_int(raw.get("sleepSecs")) or None,
        "sleepScore": _round(_to_float(raw.get("sleepScore")), 1),
        "weight": _round(_to_float(raw.get("weight")), 1),
        "readiness": _round(_to_float(raw.get("readiness")), 1),
        "comments": plain_text(raw.get("comments"), limit=1000),
    }


def _priority(raw: dict, category: str) -> str | None:
    if category.startswith("RACE_"):
        suffix = category.rsplit("_", 1)[-1].upper()
        if suffix in {"A", "B", "C"}:
            return suffix
    value = raw.get("priority")
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return {1: "A", 2: "B", 3: "C"}.get(int(value))
    text = str(value).strip().upper()
    if text in {"A", "B", "C"}:
        return text
    if text in {"1", "2", "3"}:
        return {"1": "A", "2": "B", "3": "C"}[text]
    return None


def normalize_event(raw: Any, description_limit: int = 2000) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    category = str(raw.get("category") or "OTHER").strip().upper()
    start = raw.get("start_date_local")
    end = raw.get("end_date_local")
    start_date = _date_part(start)
    end_date = _date_part(end)
    sub_type = str(raw.get("sub_type") or "").upper() or None
    is_race = (
        category.startswith("RACE_")
        or sub_type == "RACE"
        or bool(raw.get("race"))
    )
    is_goal = is_race or category == "TARGET"
    priority = _priority(raw, category)
    if priority is None and raw.get("priority") is not None and category == "TARGET":
        priority = _priority(raw, category)
    planned_load = _to_float(_first(raw.get("load_target"), raw.get("icu_training_load")))
    target_time = _to_int(_first(raw.get("time_target"), raw.get("moving_time")))
    target_distance = _to_float(_first(raw.get("distance_target"), raw.get("distance")))
    if target_time is not None and target_time <= 0:
        target_time = None
    if target_distance is not None and target_distance <= 0:
        target_distance = None
    return {
        "id": raw.get("id") if raw.get("id") is not None else None,
        "name": (str(raw.get("name")).strip() if raw.get("name") else "") or "未命名事件",
        "category": category,
        "categoryLabel": EVENT_CATEGORY_LABELS.get(category, "日程"),
        "startDate": start_date,
        "endDate": end_date,
        "startTime": _time_part(start),
        "description": plain_text(raw.get("description"), limit=description_limit),
        "type": str(raw.get("type") or ""),
        "plannedLoad": _round(planned_load, 1),
        "targetTimeSecs": target_time,
        "targetDistanceMeters": round(target_distance, 1) if target_distance is not None else None,
        "tags": [str(t) for t in raw.get("tags")][:12] if isinstance(raw.get("tags"), list) else [],
        "externalId": str(raw.get("external_id") or "").strip() or None,
        "uid": str(raw.get("uid") or "").strip() or None,
        "subType": sub_type,
        "isRace": is_race,
        "isGoal": is_goal,
        "priority": priority,
    }


def event_overlaps_day(event: dict, day: str) -> bool:
    """intervals.icu end dates are exclusive; a missing end means one day."""
    start = event.get("startDate")
    end = event.get("endDate")
    if not start:
        return False
    if end and end > start:
        return start <= day < end
    return start == day
