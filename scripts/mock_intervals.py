"""A tiny local stand-in for the intervals.icu API v1 (demo / tests only).

It serves deterministic, date-relative sample data with the same authentication
and core routes the app uses. Never use real credentials here.

Run:
    python scripts/mock_intervals.py --port 8765 --key demo-key

Then point the app at it:
    INTERVALS_API_KEY=demo-key
    INTERVALS_ATHLETE_ID=0
    INTERVALS_API_BASE=http://127.0.0.1:8765/api/v1
"""

from __future__ import annotations

import argparse
import base64
import hmac
import json
import math
import os
import re
import threading
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

DEFAULT_KEY = "demo-key"
ACCEPTED_ATHLETES = {"0", "i12345"}
MOCK_API_KEY_LEAK_CANARY = "demo-secret-must-never-leak"

WEEKDAY_SESSIONS = {
    0: {
        "name": "恢复骑行 · 60 分钟",
        "type": "Ride",
        "load": 42,
        "time": 3600,
        "distance": 25000,
        "description": "<p>Z1 轻松踩踏，促进血液循环。</p><p>踏频 85–90 rpm，保持鼻呼吸；结束后拉伸 8 分钟。</p>",
    },
    1: {
        "name": "阈值间歇 · 4 × 8 分钟",
        "type": "Ride",
        "load": 88,
        "time": 4500,
        "distance": 38000,
        "description": "<p><strong>目标：</strong>提升持续功率输出。</p><p>1. 热身 15 分钟 Z2</p><p>2. 4 × 8 分钟 @ 95–100% FTP，组间 4 分钟恢复</p><p>3. 放松 10 分钟 Z1</p>",
    },
    2: {
        "name": "有氧耐力 · 75 分钟",
        "type": "Ride",
        "load": 58,
        "time": 4500,
        "distance": 33000,
        "description": "<p>Z2 有氧耐力，保持稳定输出。</p><p>心率控制在 135–150 bpm，途中补充 500 ml 水。</p>",
    },
    3: {
        "name": "甜区训练 · 3 × 15 分钟",
        "type": "Ride",
        "load": 76,
        "time": 4800,
        "distance": 40000,
        "description": "<p>3 × 15 分钟甜区（88–94% FTP），组间 5 分钟 Z1。</p><p>专注保持踏频与呼吸节奏，不要冲到阈值以上。</p>",
    },
    4: {
        "name": "主动恢复 · 核心与灵活性",
        "type": "WeightTraining",
        "load": 22,
        "time": 1800,
        "distance": 0,
        "description": "<p>核心稳定 + 髋部灵活性 + 拉伸。</p><p>平板支撑 3 × 45 秒、死虫 3 × 10 次、侧桥 2 × 30 秒/侧。</p>",
    },
    5: {
        "name": "长距离耐力 · 3 小时",
        "type": "Ride",
        "load": 135,
        "time": 10800,
        "distance": 84000,
        "description": "<p>长距离 Z2，练习补给与配速。</p><p>每小时 60 g 碳水 + 600 ml 电解质水；最后 30 分钟可渐加速。</p>",
    },
    6: {
        "name": "轻松跑 · 45 分钟",
        "type": "Run",
        "load": 48,
        "time": 2700,
        "distance": 7500,
        "description": "<p>轻松跑，能完整说短句的强度。</p><p>跑后做 5 分钟小腿与髋部拉伸。</p>",
    },
}

TODAY_SESSION = {
    "name": "阈值节奏 · 3 × 10 分钟",
    "type": "Ride",
    "load": 84,
    "time": 4500,
    "distance": 40000,
    "description": (
        "<p><strong>目标：</strong>在可控疲劳下完成 3 组阈值节奏，提升持续输出能力。</p>"
        "<p>1. 热身 15 分钟 Z2，逐步加到 75% FTP</p>"
        "<p>2. 3 × 10 分钟 @ 95–100% FTP（约 236–248 W），组间 4 分钟 Z1 恢复</p>"
        "<p>3. 放松 12 分钟 Z1，补足碳水与水分</p>"
        "<p>备注：保持踏频 85–95 rpm，RPE 控制在 8/10 以内。</p>"
    ),
}

RACES = [
    (
        38,
        "RACE_A",
        "环太湖公路挑战赛",
        "Ride",
        "<p><strong>Distance:</strong> 128 km · <strong>Elevation:</strong> 860 m</p>"
        "<p>年度 A 级目标赛。前 80 km 保持集团节奏，最后两段爬坡按阈值输出；赛前 7 天开始减量。</p>",
    ),
    (
        72,
        "RACE_B",
        "莫干山爬坡赛",
        "Ride",
        "<p><strong>Distance:</strong> 76 km · <strong>Elevation:</strong> 1,480 m</p>"
        "<p>重点检验爬坡节奏与低踏频功率输出，作为 A 级赛前的强度刺激。</p>",
    ),
    (
        110,
        "RACE_C",
        "秋季绕圈赛",
        "Ride",
        "<p><strong>Distance:</strong> 60 km</p><p>以赛代练，练习集团位置与最后 2 km 的冲刺时机。</p>",
    ),
    (
        160,
        "TARGET",
        "赛季目标：FTP 280 W",
        "Ride",
        "<p>赛季中期的能力里程碑：将 FTP 从 248 W 提升到 280 W，同时把 CTL 稳定在 70 左右。</p>",
    ),
    (
        240,
        "RACE_B",
        "千岛湖耐力赛",
        "Ride",
        "<p><strong>Distance:</strong> 160 km</p><p>长距离耐力与补给策略的期末检验。</p>",
    ),
    (
        330,
        "RACE_C",
        "冬季越野赛",
        "Run",
        "<p><strong>Distance:</strong> 21 km</p><p>休赛期前的趣味越野赛，以稳定完赛为目标。</p>",
    ),
]


def _round(value: float, digits: int = 1) -> float:
    return round(value, digits)


def _iso_day(day: date) -> str:
    return day.isoformat()


def _start_iso(day: date, hour: int = 7, minute: int = 10) -> str:
    return f"{day.isoformat()}T{hour:02d}:{minute:02d}:00"


def _next_day_iso(day: date) -> str:
    return f"{(day + timedelta(days=1)).isoformat()}T00:00:00"


def _event_base_id(day: date) -> int:
    return int(day.strftime("%Y%m%d")) * 10


def _make_wellness(day: date, index: int, total: int, ctl_series: list[float]) -> dict:
    ctl = ctl_series[index]
    # A mild fatigue wave; the last few weeks deliberately sit slightly tired.
    fatigue = 8.2 + 3.8 * math.sin(index / 9.0 + 0.8) + 1.0 * math.sin(index / 21.0)
    fatigue += max(0.0, 1.8 * (index - (total - 12)) / 12) if index >= total - 12 else 0.0
    atl = ctl + fatigue
    ramp = 4.6 + 1.8 * math.sin(index / 12.0 + 0.4)
    hrv = 63 + 9 * math.sin(index / 8.0 + 0.8) + 2.5 * math.sin(index / 23.0)
    rhr = 49 + 2.0 * math.sin(index / 7.0 + 0.2) + 0.7 * math.sin(index / 17.0)
    sleep = 7.35 + 0.55 * math.sin(index / 5.0 + 1.4)
    weight = 68.4 + 0.25 * math.sin(index / 30.0)
    record: dict[str, Any] = {
        "id": _iso_day(day),
        "ctl": _round(ctl, 2),
        "atl": _round(atl, 2),
        "rampRate": _round(ramp, 2),
        "restingHR": int(round(rhr)),
        "hrv": _round(hrv, 1),
        "sleepSecs": int(round(sleep * 3600)),
        "sleepScore": int(round(78 + 9 * math.sin(index / 6.0 + 0.5))),
        "weight": _round(weight, 1),
        "readiness": int(round(3.4 + 1.0 * math.sin(index / 8.0 + 0.3))),
        "comments": "",
    }
    return record


def _make_activity(
    day: date,
    session: dict,
    *,
    event_id: int,
    sequence: int = 1,
    missed: bool = False,
    force: bool = False,
) -> dict | None:
    if missed and not force:
        return None
    load = session["load"]
    is_ride = session["type"] in {"Ride", "VirtualRide", "GravelRide", "MountainBikeRide"}
    is_run = session["type"] in {"Run", "TrailRun"}
    is_strength = session["type"] in {"WeightTraining", "Workout"}
    duration = session["time"]
    distance = session["distance"]
    if is_strength:
        load = max(8, load - 2)
        duration = max(900, duration - 300)
        distance = 0
    name = session["name"]
    if is_ride and "阈值" in name:
        actual_load = max(12, load - 16)
        duration = duration - 180
        distance = distance * 0.96
        intensity = 86.0
        np = 213
        avg_hr = 152
        rpe = 7
        compliance = 97.6
        description = "完成 3 组阈值，最后一组平均 242 W，踏频 91 rpm。体感偏吃力但可控。"
    elif is_ride and "甜区" in name:
        actual_load = load
        intensity = 89.0
        np = 221
        avg_hr = 148
        rpe = 6
        compliance = 101.0
        description = "三组甜区都稳定在目标区间，最后一组略微加速。"
    elif is_ride and "长距离" in name:
        actual_load = load - 4
        duration = duration - 240
        distance = distance * 0.97
        intensity = 69.0
        np = 171
        avg_hr = 132
        rpe = 6
        compliance = 98.8
        description = "天气很好，补给按计划完成；最后 30 分钟渐加速。"
    elif is_ride:
        actual_load = max(10, load - 2)
        intensity = 69.0 if "恢复" in name else 72.0
        np = 171 if "恢复" in name else 181
        avg_hr = 118 if "恢复" in name else 131
        rpe = 3 if "恢复" in name else 4
        compliance = 99.0
        description = "按计划完成，整体体感轻松。" if "恢复" not in name else "轻松恢复，腿部感觉更松了。"
    elif is_run:
        actual_load = load
        intensity = 74.0
        np = None
        avg_hr = 139
        rpe = 4
        compliance = 100.0
        description = "配速稳定，呼吸节奏舒服。"
    else:
        actual_load = load
        intensity = None
        np = None
        avg_hr = 101
        rpe = 3
        compliance = 100.0
        description = "核心激活完成，髋部灵活性比上周好一些。"
    track = None
    if is_ride:
        track = {
            "name": name,
            "type": session["type"],
            "start_date_local": _start_iso(day, 7, 20),
            "moving_time": duration,
            "elapsed_time": duration + 300,
            "distance": _round(distance, 1),
            "icu_training_load": actual_load,
            "icu_intensity": intensity,
            "icu_weighted_avg_watts": np,
            "icu_average_watts": (np - 14) if np else None,
            "average_heartrate": avg_hr,
            "max_heartrate": avg_hr + 18,
            "icu_rpe": rpe,
            "feel": 4,
            "compliance": compliance,
            "paired_event_id": event_id,
            "trainer": False,
            "race": False,
            "description": description,
        }
    elif is_run:
        track = {
            "name": name,
            "type": session["type"],
            "start_date_local": _start_iso(day, 6, 45),
            "moving_time": duration,
            "elapsed_time": duration + 180,
            "distance": _round(distance, 1),
            "icu_training_load": actual_load,
            "icu_intensity": intensity,
            "icu_weighted_avg_watts": None,
            "icu_average_watts": None,
            "average_heartrate": avg_hr,
            "max_heartrate": avg_hr + 16,
            "icu_rpe": rpe,
            "feel": 4,
            "compliance": compliance,
            "paired_event_id": event_id,
            "trainer": False,
            "race": False,
            "description": description,
        }
    else:
        track = {
            "name": name,
            "type": session["type"],
            "start_date_local": _start_iso(day, 19, 30),
            "moving_time": duration,
            "elapsed_time": duration + 120,
            "distance": None,
            "icu_training_load": actual_load,
            "icu_intensity": None,
            "icu_weighted_avg_watts": None,
            "icu_average_watts": None,
            "average_heartrate": avg_hr,
            "max_heartrate": None,
            "icu_rpe": rpe,
            "feel": 4,
            "compliance": compliance,
            "paired_event_id": event_id,
            "trainer": False,
            "race": False,
            "description": description,
        }
    track["id"] = f"a{day.strftime('%Y%m%d')}-{sequence}"
    track["source"] = "UPLOAD"
    return track


def build_dataset(today: date | None = None, scenario: str = "normal") -> dict:
    today = today or date.today()
    scenario = scenario if scenario in {"normal", "coach", "fatigue", "lowctl"} else "normal"
    start = today - timedelta(days=240)
    total_days = 241
    ctl_series = [
        46 + 17 * (i / (total_days - 1)) + 2.0 * math.sin(i / 20.0 + 0.3)
        for i in range(total_days)
    ]
    wellness: list[dict] = []
    activities: list[dict] = []
    events: list[dict] = []

    for i in range(total_days):
        day = start + timedelta(days=i)
        wellness.append(_make_wellness(day, i, total_days, ctl_series))
        is_today = day == today
        future = day > today
        session = dict(TODAY_SESSION if is_today else WEEKDAY_SESSIONS[day.weekday()])
        event_id = _event_base_id(day) + 1
        hide_events_for_this_day = is_today and scenario in {"coach", "fatigue", "lowctl"}
        if day >= today - timedelta(days=120) and day <= today + timedelta(days=45) and not hide_events_for_this_day:
            event = {
                "id": event_id,
                "athlete_id": "i12345",
                "start_date_local": _start_iso(day, 0, 0),
                "end_date_local": _next_day_iso(day),
                "category": "WORKOUT",
                "name": session["name"],
                "description": session["description"],
                "type": session["type"],
                "load_target": session["load"],
                "time_target": session["time"],
                "distance_target": session["distance"] or None,
                "tags": ["demo", "plan"],
                "updated": _start_iso(day, 6, 0),
            }
            events.append(event)
        if is_today and not hide_events_for_this_day:
            events.append(
                {
                    "id": event_id + 1,
                    "athlete_id": "i12345",
                    "start_date_local": _start_iso(day, 0, 0),
                    "end_date_local": _next_day_iso(day),
                    "category": "NOTE",
                    "name": "睡眠优先",
                    "description": "今晚 22:30 前休息，补足碳水与蛋白质；明早记录晨脉与 HRV。",
                    "type": None,
                    "updated": _start_iso(day, 6, 0),
                }
            )
        if future:
            continue
        missed = (i % 19 == 0) and not is_today
        main_activity = _make_activity(
            day,
            session,
            event_id=event_id,
            sequence=1,
            missed=missed,
            force=is_today,
        )
        if main_activity:
            activities.append(main_activity)
        if is_today:
            extra = {
                "id": f"a{day.strftime('%Y%m%d')}-2",
                "name": "核心与灵活性",
                "type": "WeightTraining",
                "start_date_local": _start_iso(day, 19, 30),
                "moving_time": 1200,
                "elapsed_time": 1320,
                "distance": None,
                "icu_training_load": 14,
                "icu_intensity": None,
                "icu_weighted_avg_watts": None,
                "icu_average_watts": None,
                "average_heartrate": 102,
                "max_heartrate": 124,
                "icu_rpe": 3,
                "feel": 5,
                "compliance": None,
                "paired_event_id": None,
                "trainer": False,
                "race": False,
                "description": "核心激活与髋部拉伸，作为今天的恢复补充。",
                "source": "UPLOAD",
            }
            activities.append(extra)
        elif day.weekday() == 5:
            # A short evening mobility add-on on long-ride days.
            activities.append(
                {
                    "id": f"a{day.strftime('%Y%m%d')}-2",
                    "name": "拉伸与放松",
                    "type": "Yoga",
                    "start_date_local": _start_iso(day, 20, 30),
                    "moving_time": 900,
                    "elapsed_time": 960,
                    "distance": None,
                    "icu_training_load": 8,
                    "icu_intensity": None,
                    "icu_weighted_avg_watts": None,
                    "icu_average_watts": None,
                    "average_heartrate": None,
                    "max_heartrate": None,
                    "icu_rpe": 2,
                    "feel": 5,
                    "compliance": None,
                    "paired_event_id": None,
                    "trainer": False,
                    "race": False,
                    "description": "",
                    "source": "UPLOAD",
                }
            )

    # Scenario overrides are applied to the latest wellness record so the coach
    # engine can be exercised against boundary data (TSB=-25, low CTL, etc.).
    if scenario == "fatigue":
        wellness[-1].update(
            {
                "ctl": 58.0,
                "atl": 83.0,
                "rampRate": 7.5,
                "restingHR": 61,
                "hrv": 42.0,
                "sleepSecs": 17100,
            }
        )
    elif scenario == "lowctl":
        wellness[-1].update(
            {
                "ctl": 22.0,
                "atl": 39.0,
                "rampRate": 4.0,
                "restingHR": 50,
                "hrv": 60.0,
                "sleepSecs": 26400,
            }
        )

    race_id = 900000
    for offset, category, name, sport, description in RACES:
        race_day = today + timedelta(days=offset)
        race_id += 1
        events.append(
            {
                "id": race_id,
                "athlete_id": "i12345",
                "start_date_local": _start_iso(race_day, 8, 0),
                "end_date_local": _next_day_iso(race_day),
                "category": category,
                "name": name,
                "description": description,
                "type": sport,
                "tags": ["demo", "race" if category.startswith("RACE_") else "target"],
                "updated": _start_iso(today, 6, 0),
            }
        )

    athlete = {
        "id": "i12345",
        "name": "林澈",
        "firstname": "澈",
        "lastname": "林",
        "email": "lin.che@example.com",
        "sex": "M",
        "timezone": "Asia/Shanghai",
        "weight": 68.4,
        "icu_weight": 68.4,
        "icu_resting_hr": 48,
        "icu_api_key": MOCK_API_KEY_LEAK_CANARY,
        "sportSettings": [
            {
                "id": 101,
                "types": ["Ride", "VirtualRide", "GravelRide", "MountainBikeRide"],
                "ftp": 248,
                "indoor_ftp": 240,
                "lthr": 168,
                "max_hr": 190,
                "power_zones": [55, 75, 90, 105, 120, 150, 999],
                "power_zone_names": ["Z1 恢复", "Z2 耐力", "Z3 节奏", "Z4 阈值", "Z5 VO2max", "Z6 无氧", "Z7 神经"],
                "hr_zones": [135, 148, 158, 168, 178, 190],
                "hr_zone_names": ["Z1", "Z2", "Z3", "Z4", "Z5", "Z6"],
            },
            {
                "id": 102,
                "types": ["Run", "TrailRun", "VirtualRun"],
                "threshold_pace": 3.66,
                "pace_units": "MINS_KM",
                "lthr": 170,
                "max_hr": 190,
                "hr_zones": [135, 148, 158, 170, 180, 190],
            },
            {
                "id": 103,
                "types": ["Swim", "OpenWaterSwim"],
                "lthr": 162,
                "max_hr": 185,
            },
        ],
    }

    return {
        "today": _iso_day(today),
        "athlete": athlete,
        "activities": sorted(activities, key=lambda a: a["start_date_local"]),
        "wellness": wellness,
        "events": events,
    }


_dataset_cache: dict[str, Any] = {"day": None, "scenario": None, "data": None}
_dataset_lock = threading.Lock()


def get_dataset(scenario: str = "normal") -> dict:
    today = date.today()
    with _dataset_lock:
        if _dataset_cache["day"] != today or _dataset_cache["scenario"] != scenario:
            _dataset_cache["day"] = today
            _dataset_cache["scenario"] = scenario
            _dataset_cache["data"] = build_dataset(today, scenario=scenario)
        return _dataset_cache["data"]


def reset_dataset() -> None:
    """Drop the cached mock dataset (used when restarting a scenario in-process)."""
    with _dataset_lock:
        _dataset_cache["day"] = None
        _dataset_cache["scenario"] = None
        _dataset_cache["data"] = None


def _auth_ok(header: str | None, expected_key: str) -> bool:
    if not header or not header.startswith("Basic "):
        return False
    expected = base64.b64encode(f"API_KEY:{expected_key}".encode("utf-8")).decode("ascii")
    return hmac.compare_digest(header[6:].strip(), expected)


def _parse_day(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


class MockHandler(BaseHTTPRequestHandler):
    server_version = "BUILDUP-Mock/1.0"
    expected_key = DEFAULT_KEY
    scenario = "normal"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        if os.environ.get("MOCK_QUIET") == "1":
            return
        print(f"[mock] {self.address_string()} {format % args}")

    def _send(self, status: int, payload: Any | None = None) -> None:
        body = b"" if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        # Dev mock: allow direct-mode (file:// Origin: null) browser requests.
        origin = self.headers.get("Origin")
        self.send_header("Access-Control-Allow-Origin", origin or "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "authorization, content-type, accept")
        self.send_header("Access-Control-Max-Age", "3600")
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        origin = self.headers.get("Origin")
        self.send_header("Access-Control-Allow-Origin", origin or "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "authorization, content-type, accept")
        self.send_header("Access-Control-Max-Age", "3600")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            self._send(200, {"ok": True, "service": "BUILDUP mock intervals.icu"})
            return
        if not _auth_ok(self.headers.get("Authorization"), self.expected_key):
            self._send(401, {"message": "Unauthorized"})
            return
        match = re.fullmatch(r"/api/v1/athlete/([^/]+)(?:/(activities|wellness|events))?", parsed.path)
        if not match:
            self._send(404, {"message": "Not found"})
            return
        athlete_id, resource = match.group(1), match.group(2)
        if athlete_id not in ACCEPTED_ATHLETES:
            self._send(404, {"message": "Athlete not found"})
            return
        data = get_dataset(self.scenario)
        if resource is None:
            self._send(200, data["athlete"])
            return
        query = parse_qs(parsed.query)
        oldest_raw = (query.get("oldest") or [None])[0]
        newest_raw = (query.get("newest") or [None])[0]
        oldest = _parse_day(oldest_raw)
        newest = _parse_day(newest_raw)
        if oldest_raw and oldest is None:
            self._send(400, {"message": "Invalid oldest date"})
            return
        if newest_raw and newest is None:
            self._send(400, {"message": "Invalid newest date"})
            return
        if oldest and newest and oldest > newest:
            self._send(400, {"message": "oldest must not be after newest"})
            return

        if resource == "activities":
            rows = data["activities"]
            if oldest:
                rows = [r for r in rows if _parse_day(r["start_date_local"]) >= oldest]
            if newest:
                rows = [r for r in rows if _parse_day(r["start_date_local"]) <= newest]
            self._send(200, rows)
            return
        if resource == "wellness":
            rows = data["wellness"]
            if oldest:
                rows = [r for r in rows if _parse_day(r["id"]) >= oldest]
            if newest:
                rows = [r for r in rows if _parse_day(r["id"]) <= newest]
            self._send(200, rows)
            return
        # events overlap the query window (end date is exclusive)
        rows = []
        for row in data["events"]:
            start = _parse_day(row["start_date_local"])
            end = _parse_day(row.get("end_date_local")) or start
            if start is None:
                continue
            if newest and start > newest:
                continue
            if oldest and end <= oldest:
                continue
            rows.append(row)
        self._send(200, rows)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if not _auth_ok(self.headers.get("Authorization"), self.expected_key):
            self._send(401, {"message": "Unauthorized"})
            return
        bulk_match = re.fullmatch(r"/api/v1/athlete/([^/]+)/events/bulk", parsed.path)
        single_match = re.fullmatch(r"/api/v1/athlete/([^/]+)/events", parsed.path)
        match = bulk_match or single_match
        if not match:
            self._send(404, {"message": "Not found"})
            return
        athlete_id = match.group(1)
        if athlete_id not in ACCEPTED_ATHLETES:
            self._send(404, {"message": "Athlete not found"})
            return
        try:
            length = int(self.headers.get("Content-Length") or "0")
            raw = self.rfile.read(length) if length else b""
            payload = json.loads(raw.decode("utf-8")) if raw else {}
        except (ValueError, UnicodeDecodeError):
            self._send(400, {"message": "Invalid JSON body"})
            return
        if bulk_match:
            if not isinstance(payload, list):
                self._send(400, {"message": "Bulk body must be an array"})
                return
            items = payload
        elif not isinstance(payload, dict):
            self._send(400, {"message": "JSON body must be an object"})
            return
        else:
            items = [payload]

        prepared: list[dict] = []
        for item in items:
            if not isinstance(item, dict):
                self._send(400, {"message": "Each event must be an object"})
                return
            start_raw = str(item.get("start_date_local") or "")
            start_day = _parse_day(start_raw)
            name = str(item.get("name") or "").strip()
            if not name or start_day is None:
                self._send(400, {"message": "name and start_date_local are required"})
                return
            if not str(item.get("category") or "").strip():
                self._send(400, {"message": "category is required"})
                return
            prepared.append(
                {
                    "payload": item,
                    "start_raw": start_raw if "T" in start_raw else f"{start_day.isoformat()}T00:00:00",
                    "start_day": start_day,
                    "name": name,
                }
            )

        query = parse_qs(parsed.query)
        upsert = bool(bulk_match) and str(query.get("upsert", ["false"])[0]).lower() in {"true", "1", "yes"}
        data = get_dataset(self.scenario)
        results: list[dict] = []
        with _dataset_lock:
            for prepared_item in prepared:
                item = prepared_item["payload"]
                start_day = prepared_item["start_day"]
                existing = None
                external_id = str(item.get("external_id") or "").strip() or None
                if upsert and external_id:
                    existing = next(
                        (
                            event
                            for event in data["events"]
                            if str(event.get("external_id") or "") == external_id
                        ),
                        None,
                    )
                if existing is None:
                    next_id = max(
                        (int(event.get("id") or 0) for event in data["events"]),
                        default=900000,
                    ) + 1
                    event = {
                        "id": next_id,
                        "athlete_id": athlete_id,
                        "start_date_local": prepared_item["start_raw"],
                        "end_date_local": item.get("end_date_local") or _next_day_iso(start_day),
                        "category": item.get("category") or "WORKOUT",
                        "name": prepared_item["name"],
                        "description": item.get("description") or "",
                        "type": item.get("type") or "Ride",
                        "load_target": item.get("load_target"),
                        "time_target": item.get("time_target"),
                        "distance_target": item.get("distance_target"),
                        "tags": item.get("tags") or [],
                        "external_id": external_id,
                        "indoor": bool(item.get("indoor", False)),
                        "updated": _start_iso(start_day, 6, 0),
                        "_mock_created": True,
                    }
                    data["events"].append(event)
                else:
                    event = existing
                    event.update(
                        {
                            "start_date_local": prepared_item["start_raw"],
                            "end_date_local": item.get("end_date_local") or _next_day_iso(start_day),
                            "category": item.get("category") or "WORKOUT",
                            "name": prepared_item["name"],
                            "description": item.get("description") or "",
                            "type": item.get("type") or "Ride",
                            "load_target": item.get("load_target"),
                            "time_target": item.get("time_target"),
                            "distance_target": item.get("distance_target"),
                            "tags": item.get("tags") or [],
                            "external_id": external_id,
                            "indoor": bool(item.get("indoor", False)),
                            "updated": _start_iso(start_day, 6, 0),
                            "_mock_created": True,
                        }
                    )
                results.append(event)
        self._send(200, results if bulk_match else results[0])


def make_server(host: str, port: int, key: str, scenario: str = "normal") -> ThreadingHTTPServer:
    handler = type(
        "ConfiguredMockHandler",
        (MockHandler,),
        {"expected_key": key, "scenario": scenario},
    )
    server = ThreadingHTTPServer((host, port), handler)
    server.daemon_threads = True
    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the BUILDUP mock intervals.icu API")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--key", default=os.environ.get("MOCK_API_KEY", DEFAULT_KEY))
    parser.add_argument(
        "--scenario",
        default="normal",
        choices=["normal", "coach", "fatigue", "lowctl"],
        help="normal: default demo; coach: hide today's calendar events (daily coach fallback); fatigue: TSB=-25 boundary; lowctl: low CTL guard",
    )
    args = parser.parse_args()
    server = make_server(args.host, args.port, args.key, scenario=args.scenario)
    print(f"BUILDUP mock intervals.icu → http://{args.host}:{args.port}/api/v1")
    print(f"API key: {args.key}  ·  Athlete ID: 0 or i12345")
    if args.scenario != "normal":
        print(f"Scenario: {args.scenario}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping mock server.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
