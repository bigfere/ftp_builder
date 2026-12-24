"""Local, deterministic cycling FTP coach model.

This module is intentionally pure: it takes the profile, intervals.icu data
(already normalised), local reviews and goals and returns fully explained
prescriptions. No network calls and no external LLM are used here.

The rules are documented in COACH_MODEL.md. Keep the two in sync.
"""

from __future__ import annotations

import copy
import math
import re
from datetime import date, timedelta
from typing import Any

from .analytics import utc_now
from .normalize import event_overlaps_day, is_cycling_type

DEFAULT_AVAILABILITY = [60, 0, 60, 0, 60, 180, 120]  # Monday .. Sunday, cycling minutes
DEFAULT_FTP = 200
HIGH_VOLUME_HOURS = 10.0
PHASES = ("base", "build", "peak", "recovery")

PHASE_LABELS = {
    "base": "Base 基础期",
    "build": "Build 强化期",
    "peak": "Peak 赛前减量期",
    "recovery": "Recovery 恢复周",
}
MODEL_LABELS = {
    "pyramidal": "金字塔模型 Pyramidal",
    "polarized": "极化模型 Polarized",
    "recovery": "恢复周 Recovery",
}
WEEKDAY_LABELS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
WEEKDAY_SHORT = ["一", "二", "三", "四", "五", "六", "日"]

ZONE_META = {
    "recovery": {"label": "Z1 主动恢复", "pct": [50, 58]},
    "zone2": {"label": "Z2 有氧耐力", "pct": [62, 72]},
    "sweetspot": {"label": "Sweet Spot 甜区", "pct": [88, 94]},
    "threshold": {"label": "阈值", "pct": [95, 100]},
    "vo2max": {"label": "VO2max", "pct": [108, 118]},
}
CADENCE = {
    "recovery": "80–90 rpm",
    "zone2": "85–95 rpm",
    "sweetspot": "85–95 rpm",
    "threshold": "85–95 rpm",
    "vo2max": "95–105 rpm",
}
PLAN_CALENDAR_CATEGORIES = {"WORKOUT", "RACE_A", "RACE_B", "RACE_C", "TARGET", "PLAN"}
HIGH_INTENSITY_KEYWORDS = re.compile(
    r"阈值|间歇|爬坡|甜区|vo2|threshold|interval|climb|sweet\s*spot|ftp", re.IGNORECASE
)


# ---------------------------------------------------------------------------
# Strength library
# ---------------------------------------------------------------------------

STRENGTH_ROUTINES: dict[str, dict[str, Any]] = {
    "A": {
        "routineId": "A",
        "name": "自重力量 A · 核心抗伸展 + 臀肌激活",
        "shortName": "核心 + 臀肌激活",
        "durationMin": 22,
        "estTss": 10,
        "focus": ["核心抗伸展", "核心抗旋转", "臀肌激活"],
        "purpose": "稳定骨盆与躯干，唤醒久坐后失活的臀肌，减少股四头肌与腰椎代偿。",
        "notes": [
            "全程骨盆中立、肋骨下沉；不要憋气，动作慢而稳。",
            "每侧动作左右次数一致；出现膝、腰、髋疼痛立即停止并缩小幅度。",
            "组间休息 45–60 秒；动作间休息 60–90 秒。",
        ],
        "exercises": [
            {
                "id": "dead-bug",
                "name": "死虫式 Dead Bug",
                "target": "核心抗伸展",
                "prescription": "3 × 8 次/侧",
                "cues": "仰卧，腰背贴地；呼气时对侧手脚缓慢下放，骨盆不旋转；不要憋气。",
            },
            {
                "id": "bird-dog",
                "name": "鸟狗式 Bird-Dog",
                "target": "核心抗旋转",
                "prescription": "3 × 8 次/侧",
                "cues": "四点支撑，先收紧核心；呼气时伸展对侧手脚、吸气还原；骨盆保持水平，不要塌腰或抬髋过高。",
            },
            {
                "id": "front-plank",
                "name": "前臂平板支撑",
                "target": "核心抗伸展",
                "prescription": "3 × 30–40 秒",
                "cues": "肘在肩正下方，臀部微收、肋骨下沉；骨盆中立，均匀呼吸。",
            },
            {
                "id": "side-plank",
                "name": "侧平板支撑",
                "target": "侧腹 / 抗侧屈",
                "prescription": "2 × 25–30 秒/侧",
                "cues": "身体成直线，支撑肩推离地面；骨盆保持中立、髋部不塌，呼气收紧侧腹。",
            },
            {
                "id": "glute-bridge",
                "name": "臀桥",
                "target": "臀大肌激活",
                "prescription": "3 × 12 次（顶峰停 2 秒）",
                "cues": "脚跟发力，抬髋时呼气、下放时吸气；先收臀再抬髋，骨盆保持中立，避免腰椎过度伸展；顶峰夹紧臀部。",
            },
            {
                "id": "single-leg-glute-bridge",
                "name": "单腿臀桥",
                "target": "单侧臀肌 / 骨盆稳定",
                "prescription": "2 × 8 次/侧",
                "cues": "抬髋时呼气、下放时吸气；骨盆保持水平，支撑腿发力，避免骨盆向一侧旋转或塌陷。",
            },
        ],
    },
    "B": {
        "routineId": "B",
        "name": "自重力量 B · 单腿力量 + 后链稳定",
        "shortName": "单腿力量 + 后链",
        "durationMin": 24,
        "estTss": 11,
        "focus": ["单腿力量", "左右对称", "后链稳定"],
        "purpose": "提升单腿承重与髋伸能力，改善左右不对称与踩踏后半程塌髋。",
        "notes": [
            "骨盆保持正对前方；膝盖朝向第二脚趾，不内扣。",
            "下蹲/下放时吸气，站起/伸髋时呼气；不要憋气。",
            "后脚搭沙发或床沿即可，无需器械；动作质量优先于次数。",
        ],
        "exercises": [
            {
                "id": "dead-bug",
                "name": "死虫式 Dead Bug",
                "target": "热身激活 / 核心",
                "prescription": "2 × 8 次/侧",
                "cues": "腰背贴地，呼气下放；作为热身激活，骨盆始终保持稳定。",
            },
            {
                "id": "single-leg-glute-bridge",
                "name": "单腿臀桥",
                "target": "臀大肌 / 单侧后链",
                "prescription": "3 × 8 次/侧",
                "cues": "抬髋时呼气、下放时吸气；骨盆水平，支撑腿脚跟发力；顶峰收紧臀肌，避免腰椎代偿。",
            },
            {
                "id": "bulgarian-split-squat",
                "name": "自重保加利亚分腿蹲",
                "target": "单腿力量 / 臀腿",
                "prescription": "3 × 8 次/侧",
                "cues": "后脚搭沙发或床沿；前脚膝盖朝向第二脚趾，骨盆保持中立，躯干微前倾但腰背挺直；下蹲吸气、站起呼气。",
            },
            {
                "id": "reverse-lunge",
                "name": "后撤弓箭步",
                "target": "单腿力量 / 髋伸展",
                "prescription": "2 × 10 次/侧",
                "cues": "后撤一步，下蹲吸气、站起呼气；前腿承重，骨盆保持中立并正对前方，膝盖不内扣。",
            },
            {
                "id": "single-leg-rdl",
                "name": "单腿罗马尼亚硬拉（徒手）",
                "target": "后链 / 本体感觉",
                "prescription": "3 × 8 次/侧",
                "cues": "下放时吸气、起身时呼气；微屈膝，髋部向后推，背部中立，骨盆保持中立不旋转；支撑腿臀肌发力。",
            },
            {
                "id": "side-plank",
                "name": "侧平板支撑",
                "target": "侧腹 / 抗侧屈",
                "prescription": "2 × 25 秒/侧",
                "cues": "身体成直线，骨盆保持中立、髋部不塌；呼气收紧侧腹。",
            },
        ],
    },
}


def exercise_ids_for_routine(routine_id: str) -> set[str]:
    routine = STRENGTH_ROUTINES.get(routine_id)
    return {exercise["id"] for exercise in routine["exercises"]} if routine else set()


# ---------------------------------------------------------------------------
# Mobility library
# ---------------------------------------------------------------------------

MOBILITY_BASE = [
    {
        "id": "hip-flexor",
        "name": "跪姿髋屈肌拉伸",
        "target": "髂腰肌",
        "dose": "每侧 60 秒",
        "timerSecs": 60,
        "sides": 2,
        "group": "base",
        "cues": "单膝跪地，骨盆后倾、收紧臀肌，身体整体前移；不要塌腰。保持缓慢呼吸。",
    },
    {
        "id": "figure-four",
        "name": "仰卧 / 坐姿 4 字拉伸",
        "target": "梨状肌与臀外侧",
        "dose": "每侧 60 秒",
        "timerSecs": 60,
        "sides": 2,
        "group": "base",
        "cues": "脚踝搭在对侧膝上，髋部保持放松；缓慢把膝盖拉向胸口，不耸肩、不憋气。",
    },
    {
        "id": "quad",
        "name": "靠墙 / 沙发股四头肌拉伸",
        "target": "股直肌",
        "dose": "每侧 45 秒",
        "timerSecs": 45,
        "sides": 2,
        "group": "base",
        "cues": "骨盆后倾、尾骨微收，膝盖朝下；不要把膝盖向外掰，保持骨盆中立。",
    },
    {
        "id": "hamstring",
        "name": "坐姿 / 站姿腘绳肌拉伸",
        "target": "腘绳肌",
        "dose": "每侧 45 秒",
        "timerSecs": 45,
        "sides": 2,
        "group": "base",
        "cues": "从髋部向前折叠，腰背保持挺直；不要弓背去够脚尖，膝盖可微屈。",
    },
    {
        "id": "child-pose",
        "name": "婴儿式 + 侧向伸展",
        "target": "胸椎、背阔肌与下背",
        "dose": "60 秒（左右各 30 秒）",
        "timerSecs": 60,
        "sides": 1,
        "group": "base",
        "cues": "臀部坐向脚跟，额头放松；双手向一侧走，感受背阔肌与胸椎打开，缓慢呼吸。",
    },
    {
        "id": "calf",
        "name": "小腿腓肠肌与比目鱼肌拉伸",
        "target": "小腿后侧",
        "dose": "每侧 45 秒",
        "timerSecs": 45,
        "sides": 2,
        "group": "intensity",
        "cues": "前脚掌踩墙或台阶，脚跟下沉；先伸直膝拉腓肠肌，再微屈膝拉比目鱼肌。",
    },
    {
        "id": "plantar",
        "name": "足底筋膜放松",
        "target": "足底筋膜",
        "dose": "每侧 45 秒（网球 / 水瓶滚动）",
        "timerSecs": 45,
        "sides": 2,
        "group": "intensity",
        "cues": "坐姿，用网球或装满水的瓶子在足底缓慢滚动；避开骨头，不追求疼痛。",
    },
    {
        "id": "neck",
        "name": "颈部斜方肌放松",
        "target": "颈肩 / 斜方肌上束",
        "dose": "左右各 30 秒（合计 60 秒）",
        "timerSecs": 60,
        "sides": 1,
        "group": "duration",
        "cues": "肩膀下沉，耳朵缓慢靠向同侧肩膀；不要用手硬拉，保持深呼吸，左右交替。",
    },
    {
        "id": "thoracic",
        "name": "胸椎俯卧 / 坐姿旋转松解",
        "target": "胸椎旋转",
        "dose": "每侧 45 秒",
        "timerSecs": 45,
        "sides": 2,
        "group": "duration",
        "cues": "骨盆保持稳定，从胸椎旋转而不是扭腰；呼气时增加一点旋转幅度。",
    },
]

GROUP_LABELS = {
    "base": "基础必选",
    "intensity": "高强度加练",
    "duration": "长距离加练",
}


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _parse_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def monday_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _round_to_step(value: float, step: int = 5) -> int:
    return int(math.floor(value / step) * step)


def _scaled_budget(available: int, factor: float) -> int:
    if available <= 0:
        return 0
    return max(20, min(available, _round_to_step(available * factor, 5)))


def _power(ftp: float, low: float, high: float) -> list[int]:
    return [max(1, int(round(ftp * low / 100.0))), max(1, int(round(ftp * high / 100.0)))]


def _target_text(low: float, high: float, unit: str = "% FTP") -> str:
    return f"{low:g}–{high:g}{unit}"


def _zone_block(
    *,
    role: str,
    label: str,
    duration_min: int,
    zone: str,
    pct: tuple[int, int],
    ftp: float,
    cadence: str,
    note: str = "",
) -> dict:
    meta = ZONE_META[zone]
    return {
        "role": role,
        "label": label,
        "kind": "steady",
        "durationMin": max(1, int(duration_min)),
        "zone": zone,
        "zoneLabel": meta["label"],
        "powerPct": [int(pct[0]), int(pct[1])],
        "powerWatts": _power(ftp, pct[0], pct[1]),
        "cadence": cadence,
        "note": note,
    }


def _intervals_block(
    *,
    role: str,
    label: str,
    reps: int,
    work_min: int,
    rest_min: int,
    work_zone: str,
    work_pct: tuple[int, int],
    ftp: float,
    cadence: str,
    note: str = "",
    rest_pct: tuple[int, int] = (50, 58),
) -> dict:
    work_meta = ZONE_META[work_zone]
    rest_meta = ZONE_META["recovery"]
    block: dict[str, Any] = {
        "role": role,
        "label": label,
        "kind": "intervals",
        "repeats": int(reps),
        "zone": work_zone,
        "zoneLabel": work_meta["label"],
        "work": {
            "durationMin": int(work_min),
            "powerPct": [int(work_pct[0]), int(work_pct[1])],
            "powerWatts": _power(ftp, work_pct[0], work_pct[1]),
            "zone": work_zone,
            "zoneLabel": work_meta["label"],
            "cadence": cadence,
        },
        "rest": None,
        "note": note,
    }
    if reps > 1 and rest_min > 0:
        block["rest"] = {
            "durationMin": int(rest_min),
            "powerPct": [int(rest_pct[0]), int(rest_pct[1])],
            "powerWatts": _power(ftp, rest_pct[0], rest_pct[1]),
            "zone": "recovery",
            "zoneLabel": rest_meta["label"],
            "cadence": "80–90 rpm",
        }
    return block


def _block_minutes(block: dict) -> int:
    if block.get("kind") == "intervals":
        reps = int(block.get("repeats") or 1)
        work = int((block.get("work") or {}).get("durationMin") or 0) * reps
        rest = int((block.get("rest") or {}).get("durationMin") or 0) * max(0, reps - 1)
        return work + rest
    return int(block.get("durationMin") or 0)


def _block_segments(block: dict) -> list[tuple[float, float]]:
    """Return (minutes, IF_mid) segments for a block."""
    if block.get("kind") == "intervals":
        reps = int(block.get("repeats") or 1)
        work = block.get("work") or {}
        rest = block.get("rest") or {}
        segments: list[tuple[float, float]] = []
        work_min = int(work.get("durationMin") or 0) * reps
        if work_min > 0:
            pct = work.get("powerPct") or [0, 0]
            segments.append((float(work_min), (float(pct[0]) + float(pct[1])) / 2.0))
        rest_min = int(rest.get("durationMin") or 0) * max(0, reps - 1)
        if rest_min > 0:
            pct = rest.get("powerPct") or [50, 58]
            segments.append((float(rest_min), (float(pct[0]) + float(pct[1])) / 2.0))
        return segments
    pct = block.get("powerPct") or [0, 0]
    minutes = int(block.get("durationMin") or 0)
    return [(float(minutes), (float(pct[0]) + float(pct[1])) / 2.0)] if minutes > 0 else []


def session_duration_minutes(blocks: list[dict]) -> int:
    return sum(_block_minutes(block) for block in blocks)


def estimate_tss(blocks: list[dict]) -> float:
    tss = 0.0
    for block in blocks:
        for minutes, mid in _block_segments(block):
            intensity = mid / 100.0
            tss += (minutes / 60.0) * intensity * intensity * 100.0
    return round(tss, 1)


def _intensity_seconds(blocks: list[dict]) -> dict[str, float]:
    result = {"low": 0.0, "mid": 0.0, "high": 0.0, "total": 0.0}
    for block in blocks:
        for minutes, mid in _block_segments(block):
            if mid < 76:
                result["low"] += minutes
            elif mid < 95:
                result["mid"] += minutes
            else:
                result["high"] += minutes
            result["total"] += minutes
    return result


# ---------------------------------------------------------------------------
# FTP, profile, phases and models
# ---------------------------------------------------------------------------


def default_coach_profile(today: date) -> dict:
    return {
        "ftpOverride": None,
        "targetFtp": None,
        "targetEventDate": None,
        "targetEventName": "",
        "phaseMode": "auto",
        "manualPhase": None,
        "availability": list(DEFAULT_AVAILABILITY),
        "cycleAnchorDate": monday_of(today).isoformat(),
        "createdAt": None,
        "updatedAt": None,
    }


def normalize_coach_profile(profile: dict | None, today: date) -> dict:
    base = default_coach_profile(today)
    if not isinstance(profile, dict):
        return base
    merged = {**base, **profile}
    availability = merged.get("availability")
    if not isinstance(availability, list) or len(availability) != 7:
        availability = list(DEFAULT_AVAILABILITY)
    cleaned: list[int] = []
    for item in availability:
        try:
            minutes = int(item)
        except (TypeError, ValueError):
            minutes = 0
        if minutes != 0 and not (20 <= minutes <= 360):
            minutes = 0
        cleaned.append(minutes)
    if sum(cleaned) < 20:
        cleaned = list(DEFAULT_AVAILABILITY)
    merged["availability"] = cleaned
    merged["phaseMode"] = "manual" if merged.get("phaseMode") == "manual" else "auto"
    if merged["phaseMode"] == "manual":
        merged["manualPhase"] = merged.get("manualPhase") if merged.get("manualPhase") in PHASES else "base"
    else:
        merged["manualPhase"] = None
    anchor = _parse_date(merged.get("cycleAnchorDate")) or monday_of(today)
    merged["cycleAnchorDate"] = monday_of(anchor).isoformat()
    target_date = _parse_date(merged.get("targetEventDate"))
    merged["targetEventDate"] = target_date.isoformat() if target_date else None
    if not merged.get("targetEventName"):
        merged["targetEventName"] = ""
    for key in ("ftpOverride", "targetFtp"):
        value = merged.get(key)
        if value is None or value == "":
            merged[key] = None
        else:
            try:
                merged[key] = float(value)
            except (TypeError, ValueError):
                merged[key] = None
    return merged


def effective_ftp(profile: dict, athlete: dict | None, activities: list[dict]) -> dict:
    override = profile.get("ftpOverride")
    override = float(override) if isinstance(override, (int, float)) and override > 0 else None
    auto = None
    if isinstance(athlete, dict) and athlete.get("ftp"):
        auto = float(athlete["ftp"])
    if auto is None:
        for activity in sorted(activities or [], key=lambda a: (a.get("startDate") or "", a.get("startTime") or ""), reverse=True):
            if activity.get("icuFtp"):
                auto = float(activity["icuFtp"])
                break
    if override is not None:
        return {
            "effective": int(round(override)),
            "auto": int(round(auto)) if auto is not None else None,
            "override": override,
            "source": "manual",
            "warning": None,
        }
    if auto is not None:
        return {
            "effective": int(round(auto)),
            "auto": int(round(auto)),
            "override": None,
            "source": "auto",
            "warning": None,
        }
    return {
        "effective": DEFAULT_FTP,
        "auto": None,
        "override": None,
        "source": "default",
        "warning": f"尚未获取到 FTP，暂按 {DEFAULT_FTP} W 估算；请连接 intervals.icu 或手动填写当前 FTP。",
    }


def _cycle_week(day: date, anchor: date) -> int:
    index = (day - monday_of(anchor)).days // 7
    return (max(0, index) % 4) + 1


def _phase_for_date(
    day: date,
    profile: dict,
    anchor: date,
    target_date: date | None,
    target_name: str,
    ctl: float | None,
) -> dict:
    week = _cycle_week(day, anchor)
    if profile.get("phaseMode") == "manual" and profile.get("manualPhase") in PHASES:
        key = profile["manualPhase"]
        return {
            "key": key,
            "label": PHASE_LABELS[key],
            "source": "manual",
            "reason": "手动指定阶段；3:1 周序与目标赛事不会自动覆盖。",
            "cycleWeek": week,
            "weekInCycle": week,
            "daysToEvent": max(0, (target_date - day).days) if target_date and target_date >= day else None,
            "targetEventDate": target_date.isoformat() if target_date else None,
            "targetEventName": target_name or None,
        }

    delta = (target_date - day).days if target_date else None
    key = "base"
    reason = "持续提升模式：以有氧底座与渐进阈值能力为主。"
    if delta is not None and 0 <= delta <= 14:
        key = "peak"
        reason = f"距离目标赛事「{target_name}」还有 {delta} 天，进入赛前减量窗口。"
    elif delta is not None and -2 <= delta < 0:
        key = "recovery"
        reason = "目标赛事刚结束，48 小时内以恢复与主动恢复为主。"
    elif week == 4:
        key = "recovery"
        reason = "3:1 周期第 4 周：减量恢复周，骑行负荷降至常规周的约 60–70%。"
    elif ctl is not None and ctl < 35 and not (delta is not None and 0 <= delta <= 14):
        key = "base"
        reason = f"当前 CTL {ctl:.1f} < 35，先打有氧底座，暂不进入高强度 Build。"
    elif delta is not None and 15 <= delta <= 42:
        key = "build"
        reason = f"距离目标赛事「{target_name}」还有 {delta} 天，进入 Build 强化期。"
    elif delta is not None and delta > 42:
        key = "base"
        reason = f"距目标赛事「{target_name}」还有 {delta} 天，先积累有氧与阈值底座。"
    elif delta is not None and delta < -2:
        key = "base" if week == 1 else "build"
        reason = "目标赛事日期已过，按持续提升模式排课；可在画像中更新下一场目标。"
    else:
        key = "base" if week == 1 else "build"
        reason = (
            "持续提升模式 · 第 1 周：建立有氧与阈值底座。"
            if week == 1
            else "持续提升模式 · 第 2–3 周：在底座上推进阈值 TTE 与高强度刺激。"
        )
    return {
        "key": key,
        "label": PHASE_LABELS[key],
        "source": "auto",
        "reason": reason,
        "cycleWeek": week,
        "weekInCycle": week,
        "daysToEvent": delta if delta is not None and delta >= 0 else None,
        "targetEventDate": target_date.isoformat() if target_date else None,
        "targetEventName": target_name or None,
    }


def _model_for(phase_key: str, weekly_hours: float, guard: bool) -> dict:
    if phase_key == "recovery":
        return {
            "key": "recovery",
            "label": MODEL_LABELS["recovery"],
            "reason": "Recovery 周只保留 Z2 轻量与力量维护，优先恢复。",
            "highVolume": weekly_hours > HIGH_VOLUME_HOURS,
            "weeklyAvailableHours": round(weekly_hours, 1),
        }
    if guard:
        return {
            "key": "pyramidal",
            "label": MODEL_LABELS["pyramidal"],
            "reason": "低 CTL 保护生效：本周取消质量课，仅做 Z2 有氧积累 + 力量激活。",
            "highVolume": weekly_hours > HIGH_VOLUME_HOURS,
            "weeklyAvailableHours": round(weekly_hours, 1),
        }
    if weekly_hours > HIGH_VOLUME_HOURS or phase_key in ("build", "peak"):
        reason = (
            f"周可支配骑行 {weekly_hours:.1f} 小时 > {HIGH_VOLUME_HOURS:g} 小时，向极化模型倾斜。"
            if weekly_hours > HIGH_VOLUME_HOURS
            else f"处于 {PHASE_LABELS[phase_key]}，向极化模型倾斜（80% 低强度 + 20% 高强度），压缩灰区。"
        )
        return {
            "key": "polarized",
            "label": MODEL_LABELS["polarized"],
            "reason": reason,
            "highVolume": weekly_hours > HIGH_VOLUME_HOURS,
            "weeklyAvailableHours": round(weekly_hours, 1),
        }
    return {
        "key": "pyramidal",
        "label": MODEL_LABELS["pyramidal"],
        "reason": f"周可支配骑行 {weekly_hours:.1f} 小时 ≤ {HIGH_VOLUME_HOURS:g} 小时，采用金字塔模型，以 Z2 + Sweet Spot + Threshold 提高单位时间效率。",
        "highVolume": False,
        "weeklyAvailableHours": round(weekly_hours, 1),
    }


# ---------------------------------------------------------------------------
# Session builders
# ---------------------------------------------------------------------------


def _session_base(
    *,
    date_str: str,
    session_type: str,
    name: str,
    purpose: str,
    duration_min: int,
    est_tss: float,
    blocks: list[dict],
    notes: list[str],
    category: str,
    quality: bool,
    high_intensity: bool,
    target_summary: str,
    extra: dict | None = None,
) -> dict:
    session = {
        "id": f"ride-{date_str}",
        "date": date_str,
        "kind": "ride",
        "type": session_type,
        "category": category,
        "name": name,
        "purpose": purpose,
        "durationMin": int(duration_min),
        "estTss": round(float(est_tss), 1),
        "targetSummary": target_summary,
        "blocks": blocks,
        "notes": notes,
        "quality": quality,
        "highIntensity": high_intensity,
        "source": "coach",
    }
    if extra:
        session.update(extra)
    return session


def build_recovery_ride(date_str: str, ftp: float, available: int) -> dict | None:
    if available < 30:
        return None
    duration = min(45, max(30, available))
    warmup = 5
    cooldown = 5
    main = max(5, duration - warmup - cooldown)
    duration = warmup + main + cooldown
    blocks = [
        _zone_block(
            role="warmup",
            label="热身",
            duration_min=warmup,
            zone="recovery",
            pct=(50, 55),
            ftp=ftp,
            cadence="80–90 rpm",
            note="轻松踩踏，让心率与呼吸缓慢进入状态。",
        ),
        _zone_block(
            role="main",
            label="Z1 主动恢复",
            duration_min=main,
            zone="recovery",
            pct=(50, 58),
            ftp=ftp,
            cadence="80–90 rpm",
            note="完全对话强度，不追功率、不追心率；以促进血流与恢复为目标。",
        ),
        _zone_block(
            role="cooldown",
            label="冷身",
            duration_min=cooldown,
            zone="recovery",
            pct=(50, 55),
            ftp=ftp,
            cadence="80–90 rpm",
            note="缓慢收尾，结束后做骑后拉伸。",
        ),
    ]
    return _session_base(
        date_str=date_str,
        session_type="recovery",
        name="主动恢复 Z1 · 促进血流",
        purpose="疲劳熔断后的恢复骑：用低强度活动促进血液循环，不制造额外训练压力。",
        duration_min=session_duration_minutes(blocks),
        est_tss=estimate_tss(blocks),
        blocks=blocks,
        notes=[
            "强度上限 58% FTP；如果腿部沉重或心率偏高，直接改为休息或缩短到 20–30 分钟。",
            "踏频轻快、呼吸放松；不要为了“补训练”而加速。",
        ],
        category="recovery",
        quality=False,
        high_intensity=False,
        target_summary="Z1 50–58% FTP",
    )


def build_zone2_ride(
    date_str: str,
    ftp: float,
    available: int,
    *,
    phase_key: str = "base",
    guard: bool = False,
    recovery_week: bool = False,
    peak: bool = False,
    long_ride: bool = False,
    volume_factor: float = 1.0,
) -> dict:
    budget = _scaled_budget(available, volume_factor)
    if budget < 20:
        budget = 20
    warmup = int(_clamp(round(budget * 0.15), 5, 12))
    cooldown = int(_clamp(round(budget * 0.12), 5, 10))
    main = budget - warmup - cooldown
    if main < 5:
        warmup = 5
        cooldown = 5
        main = max(5, budget - 10)
    duration = warmup + main + cooldown

    if recovery_week or phase_key == "recovery":
        name = "恢复周 · Z2 轻量巡航"
        purpose = "把骑行负荷压到常规周的约 60–70%，维持有氧刺激与血液循环，不安排任何质量课。"
    elif guard:
        name = "低 CTL 保护 · Z2 有氧积累"
        purpose = "低 CTL 起步期保护：用 Z2 有氧积累与力量激活先稳住底座，避免负荷骤增。"
    elif peak or phase_key == "peak":
        name = "赛前减量 · Z2 有氧保持"
        purpose = "赛前减量：保持有氧与神经肌肉唤醒，缩短时长、避免额外疲劳。"
    elif long_ride or budget >= 120:
        name = "周末 Z2 长距离 · 补给与姿势耐久"
        purpose = "建立有氧底座与脂肪氧化能力，同时演练补给、踏频与长时间姿势耐久。"
    elif budget >= 90:
        name = "Z2 耐力巡航 · 90 分钟"
        purpose = "San Millán 线粒体 Z2：稳定在有氧区间，提升脂肪氧化与乳酸清除底座。"
    else:
        name = "San Millán 线粒体 Z2 巡航"
        purpose = "San Millán 线粒体 Z2：61–72% FTP 稳定巡航，提升线粒体密度与脂肪氧化能力。"

    blocks = [
        _zone_block(
            role="warmup",
            label="热身",
            duration_min=warmup,
            zone="zone2",
            pct=(55, 68),
            ftp=ftp,
            cadence="85–95 rpm",
            note="从 Z2 下限逐步进入，让心率与呼吸跟上。",
        ),
        _zone_block(
            role="main",
            label="Z2 有氧巡航",
            duration_min=main,
            zone="zone2",
            pct=(62, 72),
            ftp=ftp,
            cadence="85–95 rpm",
            note="能完整说短句的强度；功率稳定，不追冲刺。Zone 2 定义区间为 56–75% FTP。",
        ),
        _zone_block(
            role="cooldown",
            label="冷身",
            duration_min=cooldown,
            zone="recovery",
            pct=(50, 58),
            ftp=ftp,
            cadence="80–90 rpm",
            note="降低功率，让心率平稳回落。",
        ),
    ]
    notes = [
        "踏频 85–95 rpm；如果心率飘到阈值区，降低功率而不是硬撑。",
        "室内骑行注意散热与补水；长距离请提前准备补给。",
    ]
    if budget >= 120 or long_ride:
        notes.append("长骑补给：每小时约 60–90 g 碳水 + 500–750 ml 电解质水；每 20 分钟调整一次坐姿与握把。")
    if phase_key == "recovery":
        notes.append("恢复周不追求功率；如果疲劳感明显，可再缩短 10–20 分钟。")
    if guard:
        notes.append("低 CTL 保护：本周不做阈值/VO2max/甜区；优先完成 Z2 与两次自重力量。")
    return _session_base(
        date_str=date_str,
        session_type="zone2",
        name=name,
        purpose=purpose,
        duration_min=session_duration_minutes(blocks),
        est_tss=estimate_tss(blocks),
        blocks=blocks,
        notes=notes,
        category="endurance",
        quality=False,
        high_intensity=False,
        target_summary=f"Z2 62–72% FTP · {duration} 分钟",
        extra={"long": bool(long_ride or budget >= 120), "ftPct": [62, 72]},
    )


def build_sweetspot_ride(
    date_str: str,
    ftp: float,
    available: int,
    *,
    volume_factor: float = 1.0,
) -> dict | None:
    budget = _scaled_budget(available, volume_factor)
    if budget < 45:
        return None
    short = budget < 55
    reps = 3
    rest = 4
    warmup = 8 if short else 10
    cooldown = 5 if short else 6
    work = int((budget - warmup - cooldown - (reps - 1) * rest) // reps)
    work = int(_clamp(work, 8, 15))
    used = warmup + cooldown + (reps - 1) * rest + reps * work
    leftover = budget - used
    if leftover > 0:
        if leftover >= 4:
            padding = leftover
        else:
            cooldown += leftover
            padding = 0
    else:
        padding = 0
    blocks: list[dict] = [
        _zone_block(
            role="warmup",
            label="热身",
            duration_min=warmup,
            zone="zone2",
            pct=(55, 68),
            ftp=ftp,
            cadence="85–95 rpm",
            note="逐步进入 Z2，最后 2 分钟可略提高到 70% FTP。",
        ),
        _intervals_block(
            role="main",
            label="Sweet Spot 甜区",
            reps=reps,
            work_min=work,
            rest_min=rest,
            work_zone="sweetspot",
            work_pct=(88, 94),
            ftp=ftp,
            cadence="85–95 rpm",
            note="组间 4 分钟 Z1；保持稳定输出，不冲到阈值以上；RPE 约 7/10。",
        ),
    ]
    if padding >= 4:
        blocks.append(
            _zone_block(
                role="padding",
                label="Z2 有氧补量",
                duration_min=padding,
                zone="zone2",
                pct=(62, 70),
                ftp=ftp,
                cadence="85–95 rpm",
                note="用 Z2 补足可用时间，不额外增加甜区压力。",
            )
        )
    blocks.append(
        _zone_block(
            role="cooldown",
            label="冷身",
            duration_min=cooldown,
            zone="recovery",
            pct=(50, 58),
            ftp=ftp,
            cadence="80–90 rpm",
            note="缓慢放松，结束后补碳水与水分。",
        )
    )
    return _session_base(
        date_str=date_str,
        session_type="sweetspot",
        name=f"甜区耐力 · {reps}×{work}m",
        purpose="以 88–94% FTP 的甜区刺激提升有氧-阈值衔接能力；在时间有限时最大化单位时间收益。",
        duration_min=session_duration_minutes(blocks),
        est_tss=estimate_tss(blocks),
        blocks=blocks,
        notes=[
            "踏频 85–95 rpm；全程保持圆滑踩踏，不做冲刺。",
            "RPE 约 7/10；如果心率飙升或踏频掉到 80 rpm 以下，降低到 88% FTP 下限。",
        ],
        category="quality",
        quality=True,
        high_intensity=False,
        target_summary=f"{reps}×{work}m @ 88–94% FTP",
    )


def build_threshold_ride(
    date_str: str,
    ftp: float,
    available: int,
    *,
    cycle_week: int,
    volume_factor: float = 1.0,
) -> dict | None:
    budget = _scaled_budget(available, volume_factor)
    if budget < 45:
        return None
    week = 1 if cycle_week not in (1, 2, 3) else cycle_week
    if week == 1:
        reps, target_work, rest = 3, 12, 4
        tte_label = "3×12 分钟"
    elif week == 2:
        reps, target_work, rest = 2, 20, 4
        tte_label = "2×20 分钟"
    else:
        reps, target_work, rest = 1, 40, 0
        tte_label = "1×40 分钟"
    short = budget < 55
    warmup = 8 if short else 10
    cooldown = 5 if short else 6
    max_work = (budget - warmup - cooldown - (reps - 1) * rest) // reps
    work = int(_clamp(min(target_work, max_work), 6, 45))
    used = warmup + cooldown + (reps - 1) * rest + reps * work
    leftover = budget - used
    padding = 0
    if leftover > 0:
        if leftover >= 4:
            padding = leftover
        else:
            cooldown += leftover

    blocks: list[dict] = [
        _zone_block(
            role="warmup",
            label="热身",
            duration_min=warmup,
            zone="zone2",
            pct=(55, 68),
            ftp=ftp,
            cadence="85–95 rpm",
            note="逐步进入 Z2，最后 2 分钟可带 2 次 30 秒轻快踏频唤醒。",
        ),
        _intervals_block(
            role="main",
            label="阈值 TTE",
            reps=reps,
            work_min=work,
            rest_min=rest,
            work_zone="threshold",
            work_pct=(95, 100),
            ftp=ftp,
            cadence="85–95 rpm",
            note=f"第 {week} 周 TTE 目标：{tte_label}；组间 4 分钟 Z1。保持均匀呼吸与稳定输出，RPE 约 8/10。",
        ),
    ]
    if padding >= 4:
        blocks.append(
            _zone_block(
                role="padding",
                label="Z2 有氧补量",
                duration_min=padding,
                zone="zone2",
                pct=(62, 70),
                ftp=ftp,
                cadence="85–95 rpm",
                note="用 Z2 补足可用时间，把额外时间留给有氧底座。",
            )
        )
    blocks.append(
        _zone_block(
            role="cooldown",
            label="冷身",
            duration_min=cooldown,
            zone="recovery",
            pct=(50, 58),
            ftp=ftp,
            cadence="80–90 rpm",
            note="低功率放松，让心率缓慢回落；结束后补碳水。",
        )
    )
    return _session_base(
        date_str=date_str,
        session_type="threshold",
        name=f"渐进阈值 TTE 延伸 · {reps}×{work}m",
        purpose="在可控疲劳下延长阈值持续时间（TTE），提升乳酸清除与持续功率输出能力。",
        duration_min=session_duration_minutes(blocks),
        est_tss=estimate_tss(blocks),
        blocks=blocks,
        notes=[
            f"TTE 渐进：第 {week} 周目标 {tte_label}；强度 95–100% FTP，不追求超过 100% FTP。",
            "踏频 85–95 rpm；如果最后一组功率下降超过 5%，下次先缩短每组 2 分钟，而不是硬顶。",
            "组间休息 4 分钟 Z1，保持轻松踩踏；RPE 约 8/10。",
        ],
        category="quality",
        quality=True,
        high_intensity=True,
        target_summary=f"{reps}×{work}m @ 95–100% FTP",
        extra={"cycleWeek": week, "tteTarget": tte_label},
    )


def build_vo2_ride(
    date_str: str,
    ftp: float,
    available: int,
    *,
    volume_factor: float = 1.0,
) -> dict | None:
    budget = _scaled_budget(available, volume_factor)
    if budget < 40:
        return None
    reps = 5 if budget >= 58 else 4
    if budget < 45:
        reps = 3
    while reps > 3 and 12 + 8 + reps * 4 + max(0, reps - 1) * 4 > budget:
        reps -= 1
    warmup = 12 if budget >= 55 else 10
    cooldown = 8 if budget >= 55 else 6
    work = 4
    rest = 4
    used = warmup + cooldown + reps * work + max(0, reps - 1) * rest
    if used > budget:
        # Shrink warmup/cooldown down to fit before reducing reps further.
        deficit = used - budget
        cut = min(deficit, max(0, warmup - 8))
        warmup -= cut
        deficit -= cut
        cut = min(deficit, max(0, cooldown - 5))
        cooldown -= cut
        used = warmup + cooldown + reps * work + max(0, reps - 1) * rest
    leftover = max(0, budget - used)
    padding = leftover if leftover >= 4 else 0
    if 0 < leftover < 4:
        cooldown += leftover
    blocks: list[dict] = [
        _zone_block(
            role="warmup",
            label="热身",
            duration_min=warmup,
            zone="zone2",
            pct=(55, 68),
            ftp=ftp,
            cadence="85–95 rpm",
            note="充分热身，最后加入 2 次 20 秒轻快踏频唤醒神经肌肉。",
        ),
        _intervals_block(
            role="main",
            label="VO2max 4 分钟间歇",
            reps=reps,
            work_min=work,
            rest_min=rest,
            work_zone="vo2max",
            work_pct=(108, 118),
            ftp=ftp,
            cadence="95–105 rpm",
            note="组间 4 分钟 Z1；每组的功率目标优先于踏频；RPE 约 9/10，最后 1 分钟最难。",
        ),
    ]
    if padding >= 4:
        blocks.append(
            _zone_block(
                role="padding",
                label="Z2 有氧补量",
                duration_min=padding,
                zone="zone2",
                pct=(62, 70),
                ftp=ftp,
                cadence="85–95 rpm",
                note="用 Z2 补足可用时间，避免额外增加高强度组数。",
            )
        )
    blocks.append(
        _zone_block(
            role="cooldown",
            label="冷身",
            duration_min=cooldown,
            zone="recovery",
            pct=(50, 58),
            ftp=ftp,
            cadence="80–90 rpm",
            note="低功率放松 5–10 分钟，让呼吸与心率回落。",
        )
    )
    return _session_base(
        date_str=date_str,
        session_type="vo2max",
        name=f"VO2max 4 分钟间歇 · {reps}×4m",
        purpose="用 4 分钟高强度间歇提升 VO2max 与高强度耐受；每周最多 1 节，保证休息与踏频质量。",
        duration_min=session_duration_minutes(blocks),
        est_tss=estimate_tss(blocks),
        blocks=blocks,
        notes=[
            "高强度日不叠加甜区/阈值；组间休息完整，不压缩。",
            "踏频 95–105 rpm；如果功率明显掉出区间，以完成质量为先，必要时少做 1 组。",
            "RPE 约 9/10；训练前保证睡眠与碳水，训练后补足蛋白质与碳水。",
        ],
        category="quality",
        quality=True,
        high_intensity=True,
        target_summary=f"{reps}×4m @ 108–118% FTP",
    )


def build_race_day(date_str: str, target_name: str) -> dict:
    return {
        "id": f"race-{date_str}",
        "date": date_str,
        "kind": "race",
        "type": "race",
        "category": "race",
        "name": f"目标赛事日{(' · ' + target_name) if target_name else ''}",
        "purpose": "按赛事策略、补给计划与赛前热身执行；教练课表不叠加额外骑行或力量。",
        "durationMin": 0,
        "estTss": 0,
        "targetSummary": "比赛日",
        "blocks": [],
        "notes": [
            "赛前 2 小时完成简单碳水早餐；提前 1 小时到达，按 15–20 分钟渐进热身。",
            "前半程控制强度，别被集团或情绪带快；按计划补给，赛后 30 分钟内补碳水与蛋白质。",
        ],
        "quality": False,
        "highIntensity": False,
        "source": "coach",
        "race": True,
    }


# ---------------------------------------------------------------------------
# Mobility (post-ride)
# ---------------------------------------------------------------------------


def _activity_intensity(activity: dict) -> tuple[float | None, bool]:
    """Return (estimated IF, was_estimated)."""
    if_value = activity.get("intensityFactor")
    if isinstance(if_value, (int, float)) and if_value > 0:
        return float(if_value), False
    duration = activity.get("durationSecs")
    load = activity.get("trainingLoad")
    if isinstance(duration, (int, float)) and duration > 0 and isinstance(load, (int, float)):
        hours = duration / 3600.0
        if hours > 0:
            estimated = math.sqrt(max(0.0, load / (hours * 100.0)))
            if estimated > 0:
                return round(estimated, 2), True
    return None, False


def _mobility_estimate_minutes(exercises: list[dict]) -> int:
    active_seconds = sum(int(item.get("timerSecs") or 0) * int(item.get("sides") or 1) for item in exercises)
    return max(10, int(math.floor((active_seconds + 90) / 60.0 + 0.5)))


def build_mobility_for_activity(activity: dict) -> dict | None:
    if not is_cycling_type(activity.get("type")):
        return None
    if_value, if_estimated = _activity_intensity(activity)
    load = activity.get("trainingLoad") if isinstance(activity.get("trainingLoad"), (int, float)) else None
    duration = activity.get("durationSecs") if isinstance(activity.get("durationSecs"), (int, float)) else 0
    text = f"{activity.get('name') or ''} {activity.get('description') or ''}"
    keyword_hit = bool(HIGH_INTENSITY_KEYWORDS.search(text))
    high_by_if = if_value is not None and if_value > 0.85
    # "高 TSS 间歇/爬坡" means a high-load session that is actually interval/climb-like.
    # A long steady Z2 ride with high TSS belongs to the long-duration trigger instead.
    high_by_tss = load is not None and load >= 85 and keyword_hit
    high_intensity = bool(high_by_if or high_by_tss)
    long_ride = duration > 9000  # > 2.5 h

    reasons: list[str] = []
    if high_by_if:
        suffix = "（估算）" if if_estimated else ""
        reasons.append(f"强度偏高：IF {if_value:.2f}{suffix} > 0.85")
    elif high_by_tss:
        reasons.append(f"高负荷间歇/爬坡：TSS {load:.0f} ≥ 85")
    if long_ride:
        hours = int(duration // 3600)
        minutes = int((duration % 3600) // 60)
        reasons.append(f"骑行时长较长：{hours}h {minutes:02d}m > 2.5h")

    exercises: list[dict] = []
    for item in MOBILITY_BASE:
        if item["group"] == "base" or (item["group"] == "intensity" and high_intensity) or (
            item["group"] == "duration" and long_ride
        ):
            exercises.append({**copy.deepcopy(item), "groupLabel": GROUP_LABELS[item["group"]]})

    if not exercises:
        return None
    estimate = _mobility_estimate_minutes(exercises)
    tags = ["基础必选"]
    if high_intensity:
        tags.append("高强度加练")
    if long_ride:
        tags.append("长距离加练")
    return {
        "id": f"mobility-{activity.get('id') or activity.get('startDate') or 'ride'}",
        "activityId": activity.get("id"),
        "activityName": activity.get("name") or "骑行",
        "activityType": activity.get("type"),
        "date": activity.get("startDate"),
        "startTime": activity.get("startTime"),
        "durationSecs": duration,
        "trainingLoad": load,
        "intensityFactor": round(if_value, 2) if if_value is not None else None,
        "ifEstimated": if_estimated,
        "highIntensity": high_intensity,
        "longRide": long_ride,
        "triggers": reasons,
        "tags": tags,
        "estimatedMinutes": estimate,
        "exercises": exercises,
        "source": "coach",
    }


def build_mobility_plans(activities: list[dict]) -> list[dict]:
    plans: list[dict] = []
    for activity in activities or []:
        plan = build_mobility_for_activity(activity)
        if plan:
            plans.append(plan)
    return plans


# ---------------------------------------------------------------------------
# Context & fatigue analysis
# ---------------------------------------------------------------------------


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def _current_state(today: date, wellness: list[dict]) -> dict:
    ordered = sorted(
        [item for item in (wellness or []) if item.get("date") and item["date"] <= today.isoformat()],
        key=lambda item: item["date"],
    )
    latest = ordered[-1] if ordered else None
    if not latest:
        return {
            "asOf": None,
            "ctl": None,
            "atl": None,
            "tsb": None,
            "rampRate": None,
            "rhr": None,
            "hrv": None,
            "sleepSecs": None,
            "hrvBaseline": None,
            "rhrBaseline": None,
            "hrvSamples": 0,
            "rhrSamples": 0,
        }
    ctl = latest.get("ctl")
    atl = latest.get("atl")
    tsb = latest.get("tsb")
    if tsb is None and ctl is not None and atl is not None:
        tsb = round(ctl - atl, 2)
    ramp = latest.get("rampRate")
    if ramp is None and ctl is not None:
        prior = next((item for item in ordered if item.get("date") == (date.fromisoformat(latest["date"]) - timedelta(days=7)).isoformat()), None)
        if prior and prior.get("ctl") is not None:
            ramp = round(ctl - prior["ctl"], 2)
    prior_hrv = [
        float(item["hrv"])
        for item in ordered
        if item.get("date") != latest.get("date")
        and item.get("hrv") is not None
        and (date.fromisoformat(latest["date"]) - date.fromisoformat(item["date"])).days <= 7
    ]
    prior_rhr = [
        float(item["restingHR"])
        for item in ordered
        if item.get("date") != latest.get("date")
        and item.get("restingHR") is not None
        and (date.fromisoformat(latest["date"]) - date.fromisoformat(item["date"])).days <= 7
    ]
    return {
        "asOf": latest.get("date"),
        "ctl": round(float(ctl), 2) if isinstance(ctl, (int, float)) else None,
        "atl": round(float(atl), 2) if isinstance(atl, (int, float)) else None,
        "tsb": round(float(tsb), 2) if isinstance(tsb, (int, float)) else None,
        "rampRate": round(float(ramp), 2) if isinstance(ramp, (int, float)) else None,
        "rhr": latest.get("restingHR"),
        "hrv": latest.get("hrv"),
        "sleepSecs": latest.get("sleepSecs"),
        "hrvBaseline": _mean(prior_hrv) if len(prior_hrv) >= 3 else None,
        "rhrBaseline": _mean(prior_rhr) if len(prior_rhr) >= 3 else None,
        "hrvSamples": len(prior_hrv),
        "rhrSamples": len(prior_rhr),
    }


def _recent_intensity(today: date, activities: list[dict]) -> dict:
    # Use the previous seven complete days (excluding today) so a session that
    # is already completed today does not double-count against today's plan.
    start = (today - timedelta(days=7)).isoformat()
    end = (today - timedelta(days=1)).isoformat()
    low = mid = high = 0.0
    count = 0
    for activity in activities or []:
        day = activity.get("startDate")
        if not day or not (start <= day <= end):
            continue
        if not is_cycling_type(activity.get("type")):
            continue
        duration = activity.get("durationSecs")
        if not isinstance(duration, (int, float)) or duration <= 0:
            continue
        if_value, _ = _activity_intensity(activity)
        if if_value is None:
            continue
        count += 1
        minutes = duration / 60.0
        if if_value <= 0.80:
            low += minutes
        elif if_value <= 0.94:
            mid += minutes
        else:
            high += minutes
    total = low + mid + high
    if total > 0:
        low_pct = round(low / total * 100, 1)
        mid_pct = round(mid / total * 100, 1)
        high_pct = round(high / total * 100, 1)
    else:
        low_pct = mid_pct = high_pct = 0.0
    return {
        "window": {"start": start, "end": end},
        "lowPct": low_pct,
        "midPct": mid_pct,
        "highPct": high_pct,
        "lowMinutes": round(low, 1),
        "midMinutes": round(mid, 1),
        "highMinutes": round(high, 1),
        "totalMinutes": round(total, 1),
        "sessionCount": count,
        "heavy": bool(total >= 60 and (high_pct > 20 or (mid_pct + high_pct) > 35)),
    }


def _analyse_fatigue(current: dict, yesterday_review: dict | None) -> dict:
    hard_flags: list[dict] = []
    soft_flags: list[dict] = []
    tsb = current.get("tsb")
    ramp = current.get("rampRate")
    hrv = current.get("hrv")
    rhr = current.get("rhr")
    sleep = current.get("sleepSecs")
    hrv_base = current.get("hrvBaseline")
    rhr_base = current.get("rhrBaseline")
    review = yesterday_review or {}
    fatigue_rating = (review.get("ratings") or {}).get("fatigue")
    rpe_rating = (review.get("ratings") or {}).get("rpe")

    if tsb is not None and tsb < -20:
        hard_flags.append(
            {
                "code": "tsb_low",
                "label": "TSB 过低",
                "value": f"{tsb:+.1f}",
                "threshold": "< -20",
                "detail": f"TSB {tsb:+.1f} 低于 -20",
            }
        )
    if ramp is not None and ramp > 7:
        hard_flags.append(
            {
                "code": "ramp_high",
                "label": "Ramp Rate 过高",
                "value": f"{ramp:+.1f}",
                "threshold": "> +7",
                "detail": f"Ramp Rate {ramp:+.1f} 高于 +7",
            }
        )
    if hrv is not None and hrv_base is not None and hrv <= hrv_base * 0.80:
        hard_flags.append(
            {
                "code": "hrv_low",
                "label": "HRV 明显低于基线",
                "value": f"{float(hrv):.1f} ms",
                "threshold": f"≤ {hrv_base * 0.80:.1f} ms（基线 80%）",
                "detail": f"HRV {float(hrv):.1f} ms 低于近 7 天均值 {hrv_base:.1f} ms 的 80%",
            }
        )
    if rhr is not None and rhr_base is not None and rhr >= rhr_base + 7:
        hard_flags.append(
            {
                "code": "rhr_high",
                "label": "RHR 异常偏高",
                "value": f"{float(rhr):.0f} bpm",
                "threshold": f"≥ {rhr_base + 7:.0f} bpm（基线 +7）",
                "detail": f"RHR {float(rhr):.0f} bpm 高于近 7 天均值 {rhr_base:.1f} bpm 至少 7 bpm",
            }
        )
    if fatigue_rating == 5:
        hard_flags.append(
            {
                "code": "subjective_fatigue",
                "label": "昨日主观疲劳极高",
                "value": "5 / 5",
                "threshold": "= 5 / 5",
                "detail": "昨日复盘疲劳度 5/5" + (f"、RPE {rpe_rating}/5" if rpe_rating else ""),
            }
        )
    if sleep is not None and sleep < 5 * 3600:
        hours = sleep / 3600.0
        hard_flags.append(
            {
                "code": "sleep_low",
                "label": "严重睡眠不足",
                "value": f"{hours:.1f} h",
                "threshold": "< 5 h",
                "detail": f"睡眠 {hours:.1f} 小时，低于 5 小时",
            }
        )
    if sleep is not None and 5 * 3600 <= sleep < 6 * 3600:
        hours = sleep / 3600.0
        soft_flags.append(
            {
                "code": "sleep_short",
                "label": "睡眠偏短",
                "value": f"{hours:.1f} h",
                "threshold": "5–6 h",
                "detail": f"睡眠 {hours:.1f} 小时，今日不安排质量课",
            }
        )

    triggered = bool(hard_flags)
    codes = {flag["code"] for flag in hard_flags}
    severe = (
        (tsb is not None and tsb < -25)
        or ("hrv_low" in codes and "rhr_high" in codes)
        or ("subjective_fatigue" in codes and "sleep_low" in codes)
        or len(hard_flags) >= 3
    )
    return {
        "triggered": triggered,
        "severity": "severe" if severe else ("moderate" if triggered else "none"),
        "hardFlags": hard_flags,
        "softFlags": soft_flags,
        "recoveryDays": 2 if severe else (1 if triggered else 0),
        "restToday": bool(severe),
        "reasons": [flag["detail"] for flag in hard_flags],
    }


# ---------------------------------------------------------------------------
# Schedule construction
# ---------------------------------------------------------------------------


def _choose_quality_days(
    candidates: list[int],
    q_target: int,
    budgets: dict[int, int],
    phases: dict[int, str],
    target_index: int | None,
    model_keys: dict[int, str] | None = None,
    today_model_key: str | None = None,
    future_index: int | None = None,
) -> list[int]:
    if q_target <= 0 or not candidates:
        return []
    from itertools import combinations

    pool = list(candidates)
    if len(pool) <= q_target:
        return sorted(pool)

    def day_score(i: int) -> float:
        budget = budgets.get(i, 0)
        if 45 <= budget <= 80:
            return 10.0
        if 81 <= budget <= 100:
            return 7.0
        if 101 <= budget <= 130:
            return 4.0
        return 1.0

    best_combo: tuple[int, ...] | None = None
    best_score = -1e9
    for combo in combinations(pool, q_target):
        ordered = sorted(combo)
        ordered_tuple = tuple(ordered)
        score = sum(day_score(i) for i in ordered)
        if future_index is not None:
            score += sum(40.0 for i in ordered if i >= future_index)
        for a, b in zip(ordered, ordered[1:]):
            gap = b - a
            if gap <= 1:
                score -= 12.0
            elif gap == 2:
                score += 0.0
            else:
                score += 6.0
        if model_keys and today_model_key:
            for i in ordered:
                if model_keys.get(i) == today_model_key:
                    score += 8.0
        if target_index is not None:
            # Prefer earlier quality sessions in a taper week.
            for i in ordered:
                if phases.get(i) == "peak" and i < target_index:
                    score += max(0, 6 - i) * 0.2
        if best_combo is None or score > best_score + 1e-9 or (abs(score - best_score) <= 1e-9 and ordered_tuple < best_combo):
            best_combo = ordered_tuple
            best_score = score
    return list(best_combo or [])


def _quality_types_for(
    selected: list[int],
    phases: dict[int, dict],
    models: dict[int, dict],
) -> dict[int, str]:
    """Assign Threshold/Sweet Spot/VO2max according to each day's model."""
    result: dict[int, str] = {}
    groups: dict[str, list[int]] = {}
    for i in selected:
        model_key = models[i]["key"]
        groups.setdefault(model_key, []).append(i)
    for model_key, indices in groups.items():
        indices = sorted(indices)
        if model_key == "polarized":
            for pos, i in enumerate(indices):
                if len(indices) >= 2:
                    result[i] = "threshold" if pos == 0 else "vo2max"
                else:
                    result[i] = "vo2max" if phases[i]["key"] == "peak" else "threshold"
        elif model_key == "pyramidal":
            for pos, i in enumerate(indices):
                if len(indices) >= 2:
                    result[i] = "threshold" if pos == 0 else "sweetspot"
                else:
                    result[i] = "threshold"
        else:
            # Should not happen (recovery dates are excluded from candidates).
            result[i] = "threshold"
    return result


def _strength_pair_score(
    pair: tuple[int, int],
    days: list[dict],
    availability: list[int],
    quality_indices: set[int],
    target_index: int | None,
    today_index: int = 0,
) -> float:
    i, j = pair
    score = 0.0
    for idx in pair:
        day = days[idx]
        if idx >= today_index:
            score += 60.0
        ride = day.get("ride")
        if ride is None:
            score += 30.0
        elif ride.get("type") == "recovery":
            score += 22.0
        elif ride.get("type") == "zone2":
            score += 18.0 if not ride.get("long") else 12.0
        else:
            score += 2.0
        if day.get("phase", {}).get("key") == "recovery":
            score += 3.0
        if day.get("guard"):
            score += 4.0
        if ride and ride.get("durationMin", 0) >= 120:
            score -= 5.0
        if availability[idx] >= 150:
            score -= 3.0
        if idx == 6:
            score -= 6.0
        if day.get("strengthProtected"):
            score -= 15.0
        if day.get("strengthFallbackPenalty"):
            score -= 10.0
        if day.get("beforeQuality"):
            score -= 12.0
        if target_index is not None and target_index - 2 <= idx <= target_index:
            score -= 20.0
        if target_index is not None and target_index < idx <= target_index + 2:
            score -= 20.0
        if idx in quality_indices:
            score -= 50.0
    gap = abs(j - i)
    if gap <= 1:
        score -= 8.0
    elif gap == 2:
        score += 3.0
    else:
        score += 8.0
    return score


def _select_strength_days(
    days: list[dict],
    availability: list[int],
    target_index: int | None,
    today_index: int = 0,
) -> list[int]:
    from itertools import combinations

    quality_indices = {i for i, day in enumerate(days) if day.get("ride") and day["ride"].get("quality")}
    race_indices = {i for i, day in enumerate(days) if day.get("race")}
    post_race_indices = (
        {target_index + 1, target_index + 2} if target_index is not None else set()
    )
    # Clear previous flags.
    for day in days:
        day.pop("strengthFallbackPenalty", None)
        day.pop("beforeQuality", None)

    def is_before_quality(i: int) -> bool:
        if i + 1 >= len(days):
            return False
        nxt = days[i + 1]
        return bool(nxt.get("race") or (nxt.get("ride") and nxt["ride"].get("quality")))

    chosen: list[int] = []
    for level in range(1, 5):
        candidates: list[int] = []
        for i in range(len(days)):
            day = days[i]
            if i in race_indices:
                continue
            if level < 4 and i in quality_indices:
                continue
            if target_index is not None and target_index - 2 <= i <= target_index and level < 3:
                continue
            if i in post_race_indices and level < 3:
                continue
            if day.get("strengthProtected") and level < 2:
                continue
            if i == 6 and level < 2:
                continue
            if is_before_quality(i) and level < 3:
                continue
            if target_index is not None and i == target_index:
                continue
            candidates.append(i)
        if len(candidates) >= 2:
            chosen = candidates
            break
        chosen = candidates
    if len(chosen) < 2:
        # Absolute fallback: any non-race days (including quality days if unavoidable).
        fallback = [i for i, day in enumerate(days) if not day.get("race")]
        chosen = fallback[:2] if len(fallback) >= 2 else fallback

    # Mark penalties so the pair scorer can still prefer safer days.
    for i in chosen:
        if is_before_quality(i):
            days[i]["beforeQuality"] = True
        if i == 6 or days[i].get("strengthProtected"):
            days[i]["strengthFallbackPenalty"] = True

    if len(chosen) == 2:
        return chosen
    if len(chosen) < 2:
        return chosen

    best_pair: tuple[int, int] | None = None
    best_score = -1e9
    for pair in combinations(sorted(chosen), 2):
        score = _strength_pair_score(
            pair, days, availability, quality_indices, target_index, today_index
        )
        if best_pair is None or score > best_score + 1e-9 or (abs(score - best_score) <= 1e-9 and pair < best_pair):
            best_pair = pair
            best_score = score
    return list(best_pair) if best_pair else chosen[:2]


def _strength_session(date_str: str, routine_id: str, day_context: dict) -> dict:
    routine = copy.deepcopy(STRENGTH_ROUTINES[routine_id])
    notes = list(routine["notes"])
    if day_context.get("phaseKey") == "recovery":
        notes.insert(0, "恢复周：动作放慢、保留 2 组即可，RPE 控制在 4–5；不追求力竭。")
    if day_context.get("guard"):
        notes.insert(0, "低 CTL 保护：优先臀肌激活与核心稳定；动作质量优先，不追求次数。")
    return {
        "id": f"strength-{date_str}",
        "date": date_str,
        "kind": "strength",
        "routineId": routine_id,
        "name": routine["name"],
        "shortName": routine["shortName"],
        "focus": routine["focus"],
        "purpose": routine["purpose"],
        "durationMin": routine["durationMin"],
        "estTss": routine["estTss"],
        "exercises": routine["exercises"],
        "notes": notes,
        "quality": False,
        "highIntensity": False,
        "category": "strength",
        "source": "coach",
    }


def _pushable(day: dict) -> bool:
    return bool(day.get("ride") and not day.get("race") and day["ride"].get("estTss", 0) > 0)


def _block_sentence(block: dict) -> str:
    if block.get("kind") == "intervals":
        work = block.get("work") or {}
        rest = block.get("rest") or {}
        wp = work.get("powerPct") or [0, 0]
        ww = work.get("powerWatts") or [0, 0]
        text = (
            f"{block.get('repeats', 1)} × {work.get('durationMin', 0)} 分钟 @ "
            f"{work.get('zoneLabel') or block.get('zoneLabel')} "
            f"{wp[0]}–{wp[1]}% FTP（{ww[0]}–{ww[1]} W）"
        )
        if block.get("rest"):
            rp = rest.get("powerPct") or [50, 58]
            rw = rest.get("powerWatts") or [0, 0]
            text += (
                f"，组间 {rest.get('durationMin', 0)} 分钟 {rest.get('zoneLabel') or 'Z1 主动恢复'} "
                f"{rp[0]}–{rp[1]}% FTP（{rw[0]}–{rw[1]} W）"
            )
        if work.get("cadence"):
            text += f"，踏频 {work.get('cadence')}"
        return text
    pct = block.get("powerPct") or [0, 0]
    watts = block.get("powerWatts") or [0, 0]
    text = (
        f"{block.get('durationMin', 0)} 分钟 @ {block.get('zoneLabel') or ''} "
        f"{pct[0]}–{pct[1]}% FTP（{watts[0]}–{watts[1]} W）"
    )
    if block.get("cadence"):
        text += f"，踏频 {block.get('cadence')}"
    return text


def _workout_cadence(cadence: str | None) -> str:
    """Convert UI cadence text (e.g. '85–95 rpm') to Intervals syntax."""
    if not cadence:
        return ""
    numbers = re.findall(r"\d+", str(cadence))
    if len(numbers) >= 2:
        return f"{numbers[0]}-{numbers[1]}rpm"
    if len(numbers) == 1:
        return f"{numbers[0]}rpm"
    return ""


def _workout_pct(power_pct: list | tuple | None) -> str:
    pct = list(power_pct or [50, 50])
    if len(pct) == 1:
        return f"{pct[0]}%"
    low, high = pct[0], pct[1]
    return f"{low}%" if low == high else f"{low}-{high}%"


def _workout_step_line(
    duration_min: int,
    power_pct: list | tuple | None,
    cadence: str | None = None,
    *,
    ramp: bool = False,
    ramp_down: bool = False,
) -> str:
    minutes = max(1, int(round(float(duration_min or 0))))
    pct = list(power_pct or [50, 50])
    target = _workout_pct(pct)
    if ramp:
        if len(pct) >= 2 and ramp_down:
            target = f"ramp {pct[1]}-{pct[0]}%"
        else:
            target = f"ramp {pct[0]}-{pct[-1]}%"
    cadence_text = _workout_cadence(cadence)
    return f"- {minutes}m {target}" + (f" {cadence_text}" if cadence_text else "")


def build_workout_text(session: dict) -> str:
    """Build strict intervals.icu Workout Builder text (Zwift-compatible).

    Only step lines, blank lines and power/cadence targets are emitted here.
    Intervals are expanded into explicit work + recovery steps so the workout
    matches our exact duration/TSS (a `Nx` repeat block would repeat recovery
    after the final rep as well).
    """
    sections: list[str] = []
    for block in session.get("blocks") or []:
        role = block.get("role") or "main"
        if block.get("kind") == "intervals":
            work = block.get("work") or {}
            rest = block.get("rest") or {}
            reps = max(1, int(block.get("repeats") or 1))
            lines: list[str] = []
            for index in range(reps):
                lines.append(
                    _workout_step_line(
                        work.get("durationMin", 0),
                        work.get("powerPct"),
                        work.get("cadence"),
                    )
                )
                if index < reps - 1 and rest:
                    lines.append(
                        _workout_step_line(
                            rest.get("durationMin", 0),
                            rest.get("powerPct"),
                            rest.get("cadence") or "80-90 rpm",
                        )
                    )
            sections.append("\n".join(lines))
        else:
            lines = [
                _workout_step_line(
                    block.get("durationMin", 0),
                    block.get("powerPct"),
                    block.get("cadence"),
                    ramp=role in ("warmup", "cooldown"),
                    ramp_down=role == "cooldown",
                )
            ]
            sections.append("\n".join(lines))
    return "\n\n".join(section for section in sections if section.strip())


def _coach_event_kind(event: dict) -> str | None:
    """Classify a BUILDUP-created event: 'current' (upsertable) or 'legacy'.

    New pushes always use `buildup_coach_YYYY-MM-DD`. Legacy v1.1 events used
    `buildup-coach-YYYY-MM-DD` (and/or the BUILDUP tag) and cannot be matched by
    the new external_id upsert; treating them as upsertable would silently
    create duplicates, so the push layer skips them with an explicit reason.
    """
    external_id = str(event.get("externalId") or event.get("external_id") or "")
    if external_id.startswith("buildup_coach_"):
        return "current"
    if external_id.startswith("buildup-coach-"):
        return "legacy"
    tags = event.get("tags") or []
    if any(str(tag).strip().upper() == "BUILDUP" for tag in tags):
        return "legacy"
    return None


def build_calendar_event(session: dict, day: dict, ftp: float | None = None) -> dict:
    """Build the EventEx payload for the intervals.icu bulk upsert endpoint."""
    load_target = int(round(float(session.get("estTss") or 0)))
    time_target = int(round(float(session.get("durationMin") or 0) * 60))
    return {
        "category": "WORKOUT",
        "start_date_local": f"{day['date']}T00:00:00",
        "type": "Ride",
        "name": session["name"],
        "description": build_workout_text(session),
        "external_id": f"buildup_coach_{day['date']}",
        "load_target": load_target,
        "time_target": time_target,
        "tags": ["BUILDUP", "coach"],
        "indoor": False,
    }


def _suggested_target(today: date, goals: list[dict], events: list[dict]) -> dict | None:
    candidates: list[dict] = []
    for goal in goals or []:
        goal_date = _parse_date(goal.get("eventDate"))
        if goal_date and goal_date >= today:
            candidates.append(
                {
                    "name": goal.get("name") or "本地目标",
                    "date": goal_date.isoformat(),
                    "priority": goal.get("priority"),
                    "source": "goal",
                    "daysUntil": (goal_date - today).days,
                }
            )
    for event in events or []:
        if not event.get("isGoal"):
            continue
        event_date = _parse_date(event.get("startDate"))
        if event_date and event_date >= today:
            candidates.append(
                {
                    "name": event.get("name") or "日历赛事",
                    "date": event_date.isoformat(),
                    "priority": event.get("priority"),
                    "source": "calendar",
                    "daysUntil": (event_date - today).days,
                }
            )
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item["date"], {"A": 0, "B": 1, "C": 2}.get(item.get("priority"), 3)))
    return candidates[0]


def _build_day_badges(
    *,
    day_info: dict,
    phase: dict,
    guard: bool,
    circuit: dict,
    today_iso: str,
    target_name: str,
    calendar_info: dict,
    strength: dict | None,
    model: dict,
) -> list[dict]:
    badges: list[dict] = []
    if day_info["date"] == today_iso:
        badges.append({"label": "今天", "tone": "today"})
    if day_info.get("isPast"):
        badges.append({"label": "已过", "tone": "muted"})
    if day_info["race"]:
        badges.append({"label": "比赛日", "tone": "race"})
    if day_info.get("circuitDay"):
        badges.append({"label": "疲劳熔断", "tone": "danger"})
    if guard:
        badges.append({"label": "低 CTL 保护", "tone": "warn"})
    if phase["key"] == "recovery" and not day_info["race"]:
        badges.append({"label": "恢复周", "tone": "info"})
    if phase["key"] == "peak" and not day_info["race"]:
        badges.append({"label": "赛前减量", "tone": "info"})
    if strength:
        badges.append({"label": f"力量 {strength['routineId']}", "tone": "strength"})
    if calendar_info.get("hasOtherPlanEvent"):
        badges.append({"label": "日历已有安排", "tone": "muted"})
    elif calendar_info.get("hasLegacyCoachEvent"):
        badges.append({"label": "旧版教练课", "tone": "warn"})
    elif calendar_info.get("hasCoachEvent"):
        badges.append({"label": "已推送", "tone": "info"})
    if any("前瞻" in adjustment for adjustment in day_info.get("adjustments", [])):
        badges.append({"label": "前瞻保护", "tone": "warn"})
    if model["key"] == "polarized":
        badges.append({"label": "极化", "tone": "muted"})
    elif model["key"] == "pyramidal" and not guard:
        badges.append({"label": "金字塔", "tone": "muted"})
    return badges


def build_coach_week(
    today: date,
    profile: dict,
    athlete: dict | None,
    activities: list[dict],
    wellness: list[dict],
    events: list[dict],
    goals: list[dict],
    yesterday_review: dict | None = None,
    data_status: dict | None = None,
    *,
    generated_at: str | None = None,
    apply_fatigue: bool = True,
    display_today: date | None = None,
) -> dict:
    profile = normalize_coach_profile(profile, today)
    availability = list(profile["availability"])
    weekly_hours = sum(availability) / 60.0
    anchor = date.fromisoformat(profile["cycleAnchorDate"])
    target_date = _parse_date(profile.get("targetEventDate"))
    target_name = profile.get("targetEventName") or "目标赛事"
    ftp_info = effective_ftp(profile, athlete, activities)
    ftp = float(ftp_info["effective"])

    current = _current_state(today, wellness)
    yesterday_review = yesterday_review or {}
    fatigue = _analyse_fatigue(current, yesterday_review)
    ctl = current.get("ctl")
    tsb = current.get("tsb")
    guard = bool(ctl is not None and tsb is not None and ctl < 25 and tsb < -15)
    recent = _recent_intensity(today, activities)

    # The plan is always a calendar week Monday .. Sunday containing the anchor
    # date (`today`). The Coach Center uses an upcoming-week anchor; the daily
    # focus plan uses the current week anchor.
    week_start = monday_of(today)
    dates = [week_start + timedelta(days=offset) for offset in range(7)]
    today_index = today.weekday()
    display_today_date = display_today or today
    display_today_iso = display_today_date.isoformat()
    # Profile availability is indexed Monday=0 .. Sunday=6.
    availability_by_index = [availability[day.weekday()] for day in dates]
    phases: dict[int, dict] = {
        i: _phase_for_date(day, profile, anchor, target_date, target_name, ctl)
        for i, day in enumerate(dates)
    }
    models: dict[int, dict] = {
        i: _model_for(phases[i]["key"], weekly_hours, guard) for i in range(7)
    }
    today_phase = phases[today_index]
    today_model = models[today_index]
    target_index = next((i for i, day in enumerate(dates) if target_date and day == target_date), None)

    # --- Ride budgets, phase factors and long-day designation -----------------
    factors: dict[int, float] = {}
    budgets: dict[int, int] = {}
    for i, phase in phases.items():
        if phase["key"] == "recovery":
            factor = 0.70
        elif phase["key"] == "peak":
            factor = 0.75
        elif guard:
            factor = 0.90
        else:
            factor = 1.0
        factors[i] = factor
        budgets[i] = _scaled_budget(availability_by_index[i], factor) if availability_by_index[i] > 0 else 0

    ride_indices = [i for i in range(7) if availability_by_index[i] > 0]
    ride_days = len(ride_indices)
    long_candidates = [
        i
        for i in ride_indices
        if phases[i]["key"] in ("base", "build") and budgets[i] >= 100
    ]
    long_index = max(long_candidates, key=lambda i: (budgets[i], -i)) if long_candidates else None
    if long_index is not None and target_index is not None and long_index == target_index:
        long_index = None

    # --- Quality target -------------------------------------------------------
    if today_phase["key"] in ("recovery",) or guard:
        q_target = 0
    elif today_phase["key"] == "peak":
        q_target = 1 if ride_days >= 2 else 0
    elif ride_days == 1:
        q_target = 1 if today_phase["key"] == "build" and availability_by_index[ride_indices[0]] >= 45 else 0
    elif ride_days == 2:
        q_target = 1
    elif ride_days == 3:
        q_target = 2 if today_model["key"] == "pyramidal" else 1
    else:
        q_target = 2
    q_initial = q_target
    if apply_fatigue and fatigue["triggered"]:
        q_target = max(0, q_target - (2 if fatigue["severity"] == "severe" else 1))
    if apply_fatigue and recent["heavy"]:
        q_target = max(0, q_target - 1)
    soft_sleep = apply_fatigue and any(
        flag["code"] == "sleep_short" for flag in fatigue["softFlags"]
    )
    if soft_sleep:
        q_target = max(0, q_target - 1)

    # Eligible quality days.
    quality_candidates: list[int] = []
    for i in ride_indices:
        if phases[i]["key"] == "recovery":
            continue
        if budgets[i] < 45:
            continue
        if i in (target_index if target_index is not None else -1,):
            continue
        if target_index is not None:
            if target_index - 2 <= i <= target_index:
                continue
            if i > target_index:
                continue
        if soft_sleep and i == today_index:
            continue
        if long_index is not None and i == long_index:
            continue
        quality_candidates.append(i)
    if len(quality_candidates) < q_target and long_index is not None:
        # If we excluded the long day and now have too few, allow it as a last resort.
        if long_index in ride_indices and phases[long_index]["key"] != "recovery" and budgets[long_index] >= 45:
            extra = long_index
            if extra not in quality_candidates and not (target_index is not None and target_index - 2 <= extra <= target_index):
                quality_candidates.append(extra)
    quality_candidates.sort()
    # Midweek replanning: prefer the anchor day and later days so the plan that
    # remains actionable keeps its quality sessions. Past days only fill in when
    # there are not enough future slots.
    if q_target > 0:
        future_candidates = [i for i in quality_candidates if i >= today_index]
        selection_pool = future_candidates if len(future_candidates) >= q_target else quality_candidates
        matching_model = [
            i for i in selection_pool if models[i]["key"] == today_model["key"]
        ]
        if len(matching_model) >= q_target:
            selection_pool = matching_model
        quality_candidates = selection_pool
    q_days = _choose_quality_days(
        quality_candidates,
        min(q_target, len(quality_candidates)),
        budgets,
        {i: phases[i]["key"] for i in range(7)},
        target_index,
        {i: models[i]["key"] for i in range(7)},
        today_model["key"],
        today_index,
    )
    quality_types = _quality_types_for(q_days, phases, models)

    # --- Build initial ride for each day -------------------------------------
    days: list[dict] = []
    for i, day in enumerate(dates):
        date_str = day.isoformat()
        phase = phases[i]
        model = models[i]
        availability_min = availability_by_index[i]
        budget = budgets[i]
        day_adjustments: list[str] = []
        ride: dict | None = None
        race = bool(target_index is not None and i == target_index)

        if race:
            ride = None
        elif availability_min >= 20:
            if guard:
                ride = build_zone2_ride(
                    date_str,
                    ftp,
                    availability_min,
                    phase_key=phase["key"],
                    guard=True,
                    recovery_week=phase["key"] == "recovery",
                    peak=phase["key"] == "peak",
                    long_ride=(i == long_index),
                    volume_factor=factors[i],
                )
            elif i in quality_types:
                qtype = quality_types[i]
                if qtype == "threshold":
                    ride = build_threshold_ride(
                        date_str, ftp, availability_min, cycle_week=_cycle_week(day, anchor), volume_factor=factors[i]
                    )
                elif qtype == "sweetspot":
                    ride = build_sweetspot_ride(date_str, ftp, availability_min, volume_factor=factors[i])
                else:
                    ride = build_vo2_ride(date_str, ftp, availability_min, volume_factor=factors[i])
                if ride is None:
                    ride = build_zone2_ride(
                        date_str,
                        ftp,
                        availability_min,
                        phase_key=phase["key"],
                        guard=False,
                        recovery_week=phase["key"] == "recovery",
                        peak=phase["key"] == "peak",
                        long_ride=(i == long_index),
                        volume_factor=factors[i],
                    )
            else:
                ride = build_zone2_ride(
                    date_str,
                    ftp,
                    availability_min,
                    phase_key=phase["key"],
                    guard=False,
                    recovery_week=phase["key"] == "recovery",
                    peak=phase["key"] == "peak",
                    long_ride=(i == long_index),
                    volume_factor=factors[i],
                )

        days.append(
            {
                "index": i,
                "date": date_str,
                "weekday": day.weekday(),
                "weekdayLabel": WEEKDAY_LABELS[day.weekday()],
                "isToday": day == display_today_date,
                "isPast": day < display_today_date,
                "phase": phase,
                "model": model,
                "availabilityMinutes": availability_min,
                "volumeFactor": factors[i],
                "budgetMinutes": budget,
                "ride": ride,
                "strength": None,
                "race": race,
                "circuitDay": False,
                "strengthProtected": False,
                "adjustments": day_adjustments,
            }
        )

    # --- Fatigue circuit for today (and possibly tomorrow) --------------------
    circuit_notes: list[str] = []
    if apply_fatigue and fatigue["triggered"]:
        summary = "；".join(fatigue["reasons"])
        circuit_notes.append(
            f"疲劳熔断（{fatigue['severity']}）：{summary}。"
            + ("今日改为纯休息，次日主动恢复。" if fatigue["severity"] == "severe" else "今日改为 Z1 主动恢复。")
        )
        for offset in range(fatigue["recoveryDays"]):
            i = today_index + offset
            if i >= 7:
                break
            day = days[i]
            if day["race"]:
                day["adjustments"].append(
                    "疲劳熔断遇到目标赛事日：不自动取消比赛，但请降低目标强度并优先安全完赛。"
                )
                continue
            original = day["ride"]
            new_ride = None
            if fatigue["severity"] == "severe" and offset == 0:
                new_ride = None
            else:
                if availability_by_index[i] >= 30:
                    new_ride = build_recovery_ride(day["date"], ftp, availability_by_index[i])
                else:
                    new_ride = None
            day["ride"] = new_ride
            day["circuitDay"] = True
            day["strengthProtected"] = True
            if original and original.get("quality"):
                reason = f"原计划《{original['name']}》为质量课，已降级。"
            elif original:
                reason = f"原计划《{original['name']}》已缩短/降级。"
            else:
                reason = ""
            if offset == 0:
                action = "纯休息" if new_ride is None else f"改为 {new_ride['name']}（{new_ride['durationMin']} 分钟）"
            else:
                action = "主动恢复" if new_ride is None else f"改为 {new_ride['name']}（{new_ride['durationMin']} 分钟）"
            day["adjustments"].append(
                f"疲劳熔断：{summary}；今日/次日安排 {action}。{reason}".strip()
            )

    # --- Projected TSB guard for subsequent days -----------------------------
    if apply_fatigue and current.get("ctl") is not None and current.get("atl") is not None:
        ctl_p = float(current["ctl"])
        atl_p = float(current["atl"])
        for i in range(today_index, 7):
            day = days[i]
            start_tsb = float(tsb) if i == today_index and tsb is not None else round(ctl_p - atl_p, 2)
            ride = day.get("ride")
            if (
                not day["race"]
                and ride
                and ride.get("quality")
                and i >= today_index + fatigue["recoveryDays"]
            ):
                if start_tsb < -25:
                    new_ride = build_recovery_ride(day["date"], ftp, availability_by_index[i])
                    old_name = ride["name"]
                    day["ride"] = new_ride
                    day["strengthProtected"] = True
                    day["adjustments"].append(
                        f"前瞻熔断：预计当日 TSB {start_tsb:+.1f} < -25，原质量课《{old_name}》改为恢复/休息。"
                    )
                elif start_tsb < -20:
                    new_ride = build_zone2_ride(
                        day["date"],
                        ftp,
                        availability_by_index[i],
                        phase_key=day["phase"]["key"],
                        guard=guard,
                        recovery_week=day["phase"]["key"] == "recovery",
                        peak=day["phase"]["key"] == "peak",
                        long_ride=False,
                        volume_factor=factors[i],
                    )
                    old_name = ride["name"]
                    day["ride"] = new_ride
                    day["strengthProtected"] = True
                    day["adjustments"].append(
                        f"前瞻保护：预计当日 TSB {start_tsb:+.1f} < -20，原质量课《{old_name}》降级为 Z2。"
                    )
            final_ride = day.get("ride")
            tss = float(final_ride.get("estTss") or 0) if final_ride else 0.0
            ctl_p = ctl_p + (tss - ctl_p) / 42.0
            atl_p = atl_p + (tss - atl_p) / 7.0

    # --- Strength placement ---------------------------------------------------
    strength_indices = _select_strength_days(
        days, availability_by_index, target_index, today_index
    )
    for order, idx in enumerate(sorted(strength_indices)):
        routine_id = "A" if order == 0 else "B"
        day = days[idx]
        strength = _strength_session(
            day["date"],
            routine_id,
            {
                "phaseKey": day["phase"]["key"],
                "guard": guard,
            },
        )
        day["strength"] = strength
        if day["phase"]["key"] == "recovery":
            day["adjustments"].append("恢复周力量：保留 2 组、RPE 4–5，作为核心/臀肌维护。")
        if target_index is not None and target_index - 2 <= idx <= target_index:
            day["adjustments"].append(
                "赛事窗口保护：安全力量日不足，本次安排在低强度/休息日；请以轻量维护执行（每动作 2 组、RPE 4–5）。"
            )
        elif target_index is not None and target_index < idx <= target_index + 2:
            day["adjustments"].append(
                "赛后 48 小时：安全力量日不足，本次按轻量恢复执行（每动作 2 组、RPE 4–5，不做力竭）。"
            )

    # --- Calendar annotations -------------------------------------------------
    events_by_date: dict[str, list[dict]] = {}
    for day in days:
        day_events = [event for event in (events or []) if event_overlaps_day(event, day["date"])]
        plan_events = [
            event
            for event in day_events
            if str(event.get("category") or "").upper() in PLAN_CALENDAR_CATEGORIES
            or event.get("isRace")
            or event.get("isGoal")
        ]
        coach_events = [event for event in plan_events if _coach_event_kind(event) == "current"]
        legacy_coach_events = [event for event in plan_events if _coach_event_kind(event) == "legacy"]
        other_plan_events = [event for event in plan_events if _coach_event_kind(event) is None]
        calendar_info = {
            "count": len(day_events),
            "names": [event.get("name") or "未命名事件" for event in day_events[:4]],
            "hasPlanEvent": bool(plan_events),
            "planEventCount": len(plan_events),
            "planEventNames": [event.get("name") or "未命名事件" for event in plan_events[:4]],
            "hasCoachEvent": bool(coach_events),
            "coachEventCount": len(coach_events),
            "coachEventExternalIds": [
                str(event.get("externalId") or "") for event in coach_events if event.get("externalId")
            ],
            "hasLegacyCoachEvent": bool(legacy_coach_events),
            "legacyCoachEventCount": len(legacy_coach_events),
            "legacyCoachEventExternalIds": [
                str(event.get("externalId") or "") for event in legacy_coach_events if event.get("externalId")
            ],
            "hasOtherPlanEvent": bool(other_plan_events),
            "otherPlanEventNames": [
                event.get("name") or "未命名事件" for event in other_plan_events[:4]
            ],
        }
        day["calendar"] = calendar_info
        if plan_events and not day["race"]:
            if other_plan_events:
                day["adjustments"].append(
                    "intervals.icu 日历已有其他骑行计划事件；每日复盘优先展示日历计划，推送本周课表时会跳过该日以避免覆盖。"
                )
            elif legacy_coach_events:
                day["adjustments"].append(
                    "日历中有旧版 BUILDUP 课程（external_id 为 buildup-coach-*）；为避免重复，本次跳过旧版日期，请先在 intervals.icu 删除旧事件后再推送新版。"
                )
            elif coach_events:
                day["adjustments"].append(
                    "日历中已有 BUILDUP 推送的课程；重新推送会按 external_id 覆盖更新，不会产生重复。"
                )
        elif day_events and not plan_events:
            day["adjustments"].append("日历当日仅有备注类事件，教练课表仍可使用。")

    # --- Finalize each day ----------------------------------------------------
    for day in days:
        sessions: list[dict] = []
        if day["race"]:
            sessions = []
        else:
            if day.get("ride"):
                sessions.append(day["ride"])
            if day.get("strength"):
                sessions.append(day["strength"])
        day["sessions"] = sessions
        if day["race"]:
            day["estTss"] = 0.0
            day["durationMin"] = 0
            day["rest"] = False
            day["restReason"] = None
            day["dayFocus"] = f"目标赛事日：{target_name}" if target_name else "目标赛事日"
            day["raceName"] = target_name
            day["badges"] = _build_day_badges(
                day_info=day,
                phase=day["phase"],
                guard=guard,
                circuit=fatigue,
                today_iso=display_today_iso,
                target_name=target_name,
                calendar_info=day["calendar"],
                strength=None,
                model=day["model"],
            )
            continue
        day["estTss"] = round(sum(float(session.get("estTss") or 0) for session in sessions), 1)
        day["durationMin"] = int(sum(int(session.get("durationMin") or 0) for session in sessions))
        day["rest"] = not sessions
        day["raceName"] = None
        if day["rest"]:
            if day["circuitDay"]:
                day["restReason"] = "疲劳熔断：完全休息"
            elif availability_by_index[day["index"]] == 0:
                day["restReason"] = "可用时长为 0，安排完全休息"
            elif day["strengthProtected"]:
                day["restReason"] = "前瞻保护：主动休息"
            else:
                day["restReason"] = "恢复日：骑行与力量均不安排"
            day["dayFocus"] = "完全休息"
        elif day.get("ride") and day.get("strength"):
            day["dayFocus"] = f"{day['ride']['name']} + 力量 {day['strength']['routineId']}"
        elif day.get("ride"):
            day["dayFocus"] = day["ride"]["name"]
        else:
            day["dayFocus"] = day["strength"]["name"]
        day["badges"] = _build_day_badges(
            day_info=day,
            phase=day["phase"],
            guard=guard,
            circuit=fatigue,
            today_iso=display_today_iso,
            target_name=target_name,
            calendar_info=day["calendar"],
            strength=day.get("strength"),
            model=day["model"],
        )

    # --- Weekly summary -------------------------------------------------------
    ride_tss = 0.0
    ride_minutes = 0
    strength_tss = 0.0
    strength_minutes = 0
    quality_sessions = 0
    strength_sessions = 0
    intensity = {"low": 0.0, "mid": 0.0, "high": 0.0, "total": 0.0}
    for day in days:
        ride = day.get("ride")
        if ride and not day["race"]:
            ride_tss += float(ride.get("estTss") or 0)
            ride_minutes += int(ride.get("durationMin") or 0)
            if ride.get("quality"):
                quality_sessions += 1
            for key, value in _intensity_seconds(ride.get("blocks") or []).items():
                intensity[key] = intensity.get(key, 0.0) + value
        strength = day.get("strength")
        if strength:
            strength_tss += float(strength.get("estTss") or 0)
            strength_minutes += int(strength.get("durationMin") or 0)
            strength_sessions += 1
    total_intensity = intensity["total"]
    intensity_distribution = {
        "lowPct": round(intensity["low"] / total_intensity * 100, 1) if total_intensity else 0.0,
        "midPct": round(intensity["mid"] / total_intensity * 100, 1) if total_intensity else 0.0,
        "highPct": round(intensity["high"] / total_intensity * 100, 1) if total_intensity else 0.0,
        "lowMinutes": round(intensity["low"], 1),
        "midMinutes": round(intensity["mid"], 1),
        "highMinutes": round(intensity["high"], 1),
    }
    weekly = {
        "rideTss": round(ride_tss, 1),
        "rideMinutes": ride_minutes,
        "strengthTss": round(strength_tss, 1),
        "strengthMinutes": strength_minutes,
        "totalTss": round(ride_tss + strength_tss, 1),
        "totalMinutes": ride_minutes + strength_minutes,
        "qualitySessions": quality_sessions,
        "strengthSessions": strength_sessions,
        "rideDays": ride_days,
        "recoveryWeek": today_phase["key"] == "recovery",
        "qualityTarget": q_initial,
        "qualityTargetAfterAdjustments": q_target,
        "intensityDistribution": intensity_distribution,
        "weekStart": dates[0].isoformat(),
        "weekEnd": dates[6].isoformat(),
        "phaseKey": today_phase["key"],
        "phaseLabel": today_phase["label"],
        "modelKey": today_model["key"],
        "modelLabel": today_model["label"],
        "todayIndex": today_index,
        "applyFatigue": bool(apply_fatigue),
    }

    # --- Inputs, flags and alerts --------------------------------------------
    guard_info = {
        "triggered": guard,
        "ctl": ctl,
        "tsb": tsb,
        "reason": (
            f"CTL {ctl:.1f} < 25 且 TSB {tsb:+.1f} < -15：进入低 CTL 起步期保护，取消质量课，仅做 Z2 + 力量激活。"
            if guard
            else None
        ),
    }
    yesterday_ratings = (yesterday_review.get("ratings") or {}) if yesterday_review else {}
    yesterday_has_data = any(
        yesterday_ratings.get(key) is not None for key in ("rpe", "fatigue", "mood")
    ) or any(
        str(yesterday_review.get(key) or "").strip()
        for key in ("highlights", "issues", "adjustments")
    )
    inputs = {
        "current": current,
        "yesterdayReview": {
            "date": (today - timedelta(days=1)).isoformat(),
            "hasData": bool(yesterday_has_data),
            "rpe": yesterday_ratings.get("rpe") if yesterday_review else None,
            "fatigue": yesterday_ratings.get("fatigue") if yesterday_review else None,
            "mood": yesterday_ratings.get("mood") if yesterday_review else None,
        },
        "fatigue": fatigue,
        "lowCtlGuard": guard_info,
        "recentIntensity": recent,
        "recentIntensityAdjustment": bool(recent["heavy"]),
        "softSleep": soft_sleep,
    }

    alerts: list[dict] = []
    if fatigue["triggered"]:
        alerts.append(
            {
                "code": "fatigue_circuit",
                "level": "danger",
                "title": "疲劳熔断已触发",
                "message": "；".join(fatigue["reasons"])
                + "。"
                + ("今日改为纯休息，次日主动恢复。" if fatigue["severity"] == "severe" else "今日改为 Z1 主动恢复。")
                + " 恢复日前不安排质量课。",
            }
        )
    if guard:
        alerts.append(
            {
                "code": "low_ctl_guard",
                "level": "warn",
                "title": "低 CTL 起步期保护",
                "message": f"CTL {ctl:.1f} < 25 且 TSB {tsb:+.1f} < -15；本周取消阈值/VO2max/甜区，优先 Z2 有氧积累与核心/臀肌激活。",
            }
        )
    if recent["heavy"]:
        alerts.append(
            {
                "code": "recent_intensity_high",
                "level": "warn",
                "title": "近期中高强度占比偏高",
                "message": (
                    f"近 7 天高强度占 {recent['highPct']:.0f}%、中高强度合计占 "
                    f"{recent['midPct'] + recent['highPct']:.0f}%；本周质量课数量自动 -1，优先补 Z2。"
                ),
            }
        )
    if soft_sleep:
        alerts.append(
            {
                "code": "sleep_short",
                "level": "warn",
                "title": "睡眠偏短，今日强度降级",
                "message": "睡眠 5–6 小时：今日不安排质量课，质量课总数 -1；优先保证今晚睡眠。",
            }
        )
    if today_phase["key"] == "recovery":
        alerts.append(
            {
                "code": "recovery_week",
                "level": "info",
                "title": "减量恢复周",
                "message": "3:1 周期第 4 周：骑行全部改为 Z2 轻量，时长按 70% 安排，目标总负荷约为常规周的 60–70%。",
            }
        )
    if today_phase["key"] == "peak":
        alerts.append(
            {
                "code": "peak_taper",
                "level": "info",
                "title": "赛前减量期",
                "message": f"距离目标赛事还有 {today_phase.get('daysToEvent')} 天；骑行时长降至 75%，质量课最多 1 节，赛前 2 天不做质量课。",
            }
        )
    if target_date and target_date < today - timedelta(days=2):
        alerts.append(
            {
                "code": "target_expired",
                "level": "info",
                "title": "目标赛事日期已过",
                "message": "当前按持续提升模式排课；可在教练画像中更新下一场目标赛事。",
            }
        )
    if ftp_info.get("warning"):
        alerts.append(
            {
                "code": "ftp_default",
                "level": "warn",
                "title": "FTP 使用默认估算",
                "message": ftp_info["warning"],
            }
        )
    if not current.get("asOf"):
        alerts.append(
            {
                "code": "no_wellness",
                "level": "info",
                "title": "暂无恢复数据",
                "message": "当前无法评估 TSB/HRV/RHR/睡眠；课表按周期模型与可用时间生成，接入 wellness 后会启用每日动态保护。",
            }
        )
    if current.get("asOf") and current["asOf"] != today.isoformat():
        alerts.append(
            {
                "code": "stale_wellness",
                "level": "info",
                "title": "恢复数据不是今天",
                "message": f"最新 wellness 记录为 {current['asOf']}；熔断与保护基于该日数据，请留意今天的主观状态。",
            }
        )

    candidate_events = events or []
    suggested_target = _suggested_target(today, goals, candidate_events)

    # --- Today's phase / model recap -----------------------------------------
    phase_payload = dict(today_phase)
    phase_payload.update(
        {
            "cycleAnchorDate": anchor.isoformat(),
            "weeklyAvailableHours": round(weekly_hours, 1),
            "cycleWeek": today_phase["cycleWeek"],
        }
    )
    model_payload = dict(today_model)
    model_payload.update(
        {
            "guard": guard,
            "recoveryWeek": today_phase["key"] == "recovery",
            "cycleWeek": today_phase["cycleWeek"],
            "qualitySessions": quality_sessions,
        }
    )

    focus = {**days[today_index], "model": model_payload, "alerts": alerts}
    # Keep the full schedules; the dataStatus is attached by the service layer.
    return {
        "today": today.isoformat(),
        "anchorDate": today.isoformat(),
        "weekStart": dates[0].isoformat(),
        "weekEnd": dates[6].isoformat(),
        "todayIndex": today_index,
        "applyFatigue": bool(apply_fatigue),
        "generatedAt": generated_at or utc_now(),
        "dynamic": True,
        "profile": profile,
        "ftp": ftp_info,
        "phase": phase_payload,
        "model": model_payload,
        "inputs": inputs,
        "focus": focus,
        "schedule": days,
        "strengthSessions": [
            day["strength"] for day in days if day.get("strength")
        ],
        "weekly": weekly,
        "suggestedTarget": suggested_target,
        "alerts": alerts,
        "dataStatus": data_status or {},
        "meta": {
            "availability": availability,
            "availabilityByIndex": availability_by_index,
            "weeklyAvailableHours": round(weekly_hours, 1),
            "highVolumeThreshold": HIGH_VOLUME_HOURS,
            "qualityTargetInitial": q_initial,
            "qualityTargetFinal": q_target,
            "longRideDate": dates[long_index].isoformat() if long_index is not None else None,
            "targetEventDate": target_date.isoformat() if target_date else None,
            "targetEventName": target_name or None,
            "strengthRoutines": list(STRENGTH_ROUTINES.keys()),
            "zoneDefinitions": ZONE_META,
            "weekStart": dates[0].isoformat(),
            "weekEnd": dates[6].isoformat(),
            "todayIndex": today_index,
        },
    }
