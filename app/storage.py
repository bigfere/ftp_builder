"""Small, atomic local JSON store for reviews and long-term goals."""

from __future__ import annotations

import copy
import json
import logging
import os
import re
import threading
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from .errors import AppError

logger = logging.getLogger("buildup.storage")

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
GOAL_PRIORITIES = {"A", "B", "C"}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def validate_iso_date(value: str, field_name: str = "日期") -> str:
    if not isinstance(value, str) or not DATE_RE.fullmatch(value):
        raise AppError(400, "invalid_date", f"{field_name}格式应为 YYYY-MM-DD。")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise AppError(400, "invalid_date", f"{field_name}不是有效日期。") from exc
    return value


def empty_review(day: str) -> dict:
    return {
        "date": day,
        "ratings": {"rpe": None, "fatigue": None, "mood": None},
        "highlights": "",
        "issues": "",
        "adjustments": "",
        "createdAt": None,
        "updatedAt": None,
    }


def _coerce_review(day: str, raw: Any) -> dict:
    base = empty_review(day)
    if not isinstance(raw, dict):
        return base
    ratings = raw.get("ratings") if isinstance(raw.get("ratings"), dict) else {}
    base["ratings"] = {
        key: int(ratings[key])
        if isinstance(ratings.get(key), (int, float)) and not isinstance(ratings.get(key), bool)
        and 1 <= int(ratings[key]) <= 5
        else None
        for key in ("rpe", "fatigue", "mood")
    }
    for field in ("highlights", "issues", "adjustments"):
        value = raw.get(field)
        base[field] = str(value) if isinstance(value, str) else ""
    for meta in ("createdAt", "updatedAt"):
        value = raw.get(meta)
        base[meta] = value if isinstance(value, str) else None
    return base


class LocalStore:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.reviews_path = data_dir / "reviews.json"
        self.goals_path = data_dir / "goals.json"
        self.coach_path = data_dir / "coach.json"
        self._lock = threading.RLock()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._ensure_file(self.reviews_path, {"version": 1, "reviews": {}})
        self._ensure_file(self.goals_path, {"version": 1, "goals": []})
        self._ensure_file(
            self.coach_path,
            {
                "version": 1,
                "profile": None,
                "strengthCheckins": {},
                "pushedEvents": [],
            },
        )

    def _ensure_file(self, path: Path, default: dict) -> None:
        with self._lock:
            if not path.exists():
                self._write_json(path, default)

    def _read_json(self, path: Path, default: dict) -> dict:
        with self._lock:
            if not path.exists():
                self._write_json(path, default)
                return copy.deepcopy(default)
            try:
                # utf-8-sig tolerates a BOM added by Windows editors such as Notepad.
                data = json.loads(path.read_text(encoding="utf-8-sig"))
                if not isinstance(data, dict):
                    raise ValueError("top-level JSON value must be an object")
                return data
            except (OSError, ValueError, TypeError) as exc:
                logger.warning("could not read %s (%s); moving it aside", path.name, exc)
                self._quarantine(path)
                self._write_json(path, default)
                return copy.deepcopy(default)

    def _quarantine(self, path: Path) -> None:
        if not path.exists():
            return
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = path.with_name(f"{path.name}.corrupt-{stamp}.bak")
        try:
            os.replace(path, target)
            logger.warning("corrupt data file backed up as %s", target.name)
        except OSError:
            logger.warning("could not back up corrupt data file %s", path.name)

    def _write_json(self, path: Path, data: dict) -> None:
        payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        temp_path = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
        try:
            temp_path.write_text(payload, encoding="utf-8")
            os.replace(temp_path, path)
        except OSError as exc:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise AppError(
                500,
                "storage_write_failed",
                "无法写入本地数据文件，请检查 data/ 目录的权限。",
            ) from exc

    # Reviews -----------------------------------------------------------------

    def get_review(self, day: str) -> dict:
        validate_iso_date(day)
        with self._lock:
            data = self._read_json(self.reviews_path, {"version": 1, "reviews": {}})
            reviews = data.get("reviews") if isinstance(data.get("reviews"), dict) else {}
            return _coerce_review(day, reviews.get(day))

    def save_review(self, day: str, payload: dict) -> dict:
        validate_iso_date(day)
        with self._lock:
            data = self._read_json(self.reviews_path, {"version": 1, "reviews": {}})
            reviews = data.get("reviews")
            if not isinstance(reviews, dict):
                reviews = {}
                data["reviews"] = reviews
            existing = _coerce_review(day, reviews.get(day))
            now = _now_iso()
            ratings = payload.get("ratings") if isinstance(payload.get("ratings"), dict) else {}
            saved = {
                "date": day,
                "ratings": {
                    key: int(ratings[key])
                    if isinstance(ratings.get(key), (int, float))
                    and not isinstance(ratings.get(key), bool)
                    and 1 <= int(ratings[key]) <= 5
                    else None
                    for key in ("rpe", "fatigue", "mood")
                },
                "highlights": str(payload.get("highlights") or "").strip(),
                "issues": str(payload.get("issues") or "").strip(),
                "adjustments": str(payload.get("adjustments") or "").strip(),
                "createdAt": existing.get("createdAt") or now,
                "updatedAt": now,
            }
            reviews[day] = saved
            data["version"] = data.get("version") or 1
            self._write_json(self.reviews_path, data)
            return _coerce_review(day, saved)

    def delete_review(self, day: str) -> bool:
        validate_iso_date(day)
        with self._lock:
            data = self._read_json(self.reviews_path, {"version": 1, "reviews": {}})
            reviews = data.get("reviews")
            if not isinstance(reviews, dict) or day not in reviews:
                return False
            reviews.pop(day, None)
            self._write_json(self.reviews_path, data)
            return True

    # Goals -------------------------------------------------------------------

    def _goals(self) -> tuple[dict, list[dict]]:
        data = self._read_json(self.goals_path, {"version": 1, "goals": []})
        goals = data.get("goals")
        if not isinstance(goals, list):
            goals = []
            data["goals"] = goals
        return data, goals

    @staticmethod
    def _sorted_goals(goals: list[dict]) -> list[dict]:
        return sorted(
            [g for g in goals if isinstance(g, dict)],
            key=lambda g: (g.get("eventDate") or "9999-12-31", g.get("createdAt") or "", g.get("name") or ""),
        )

    def list_goals(self) -> list[dict]:
        with self._lock:
            _, goals = self._goals()
            return self._sorted_goals(goals)

    def _clean_goal_payload(self, payload: dict) -> dict:
        def optional_number(key: str, cast):
            value = payload.get(key)
            if value is None or value == "":
                return None
            return cast(value)

        event_date = validate_iso_date(str(payload.get("eventDate") or ""), "目标日期")
        priority = str(payload.get("priority") or "B").upper()
        if priority not in GOAL_PRIORITIES:
            raise AppError(422, "invalid_goal", "优先级只能是 A、B 或 C。")
        return {
            "name": str(payload.get("name") or "").strip(),
            "eventDate": event_date,
            "priority": priority,
            "targetFtp": optional_number("targetFtp", float),
            "targetPaceSecs": optional_number("targetPaceSecs", int),
            "targetCtl": optional_number("targetCtl", float),
            "weeklyHours": optional_number("weeklyHours", float),
            "weeklyLoad": optional_number("weeklyLoad", float),
            "notes": str(payload.get("notes") or "").strip(),
        }

    def create_goal(self, payload: dict) -> dict:
        clean = self._clean_goal_payload(payload)
        with self._lock:
            data, goals = self._goals()
            now = _now_iso()
            goal = {"id": "g_" + uuid.uuid4().hex[:10], **clean, "createdAt": now, "updatedAt": now}
            goals.append(goal)
            data["goals"] = goals
            data["version"] = data.get("version") or 1
            self._write_json(self.goals_path, data)
            return goal

    def update_goal(self, goal_id: str, payload: dict) -> dict:
        clean = self._clean_goal_payload(payload)
        with self._lock:
            data, goals = self._goals()
            for index, existing in enumerate(goals):
                if isinstance(existing, dict) and existing.get("id") == goal_id:
                    updated = {
                        **existing,
                        **clean,
                        "id": goal_id,
                        "createdAt": existing.get("createdAt") or _now_iso(),
                        "updatedAt": _now_iso(),
                    }
                    goals[index] = updated
                    data["goals"] = goals
                    data["version"] = data.get("version") or 1
                    self._write_json(self.goals_path, data)
                    return updated
            raise AppError(404, "goal_not_found", "未找到该长线目标，可能已被删除。")

    def delete_goal(self, goal_id: str) -> None:
        with self._lock:
            data, goals = self._goals()
            remaining = [g for g in goals if not (isinstance(g, dict) and g.get("id") == goal_id)]
            if len(remaining) == len(goals):
                raise AppError(404, "goal_not_found", "未找到该长线目标，可能已被删除。")
            data["goals"] = remaining
            data["version"] = data.get("version") or 1
            self._write_json(self.goals_path, data)

    # Coach -------------------------------------------------------------------

    def _coach_state(self) -> tuple[dict, dict]:
        data = self._read_json(
            self.coach_path,
            {
                "version": 1,
                "profile": None,
                "strengthCheckins": {},
                "pushedEvents": [],
            },
        )
        if not isinstance(data.get("strengthCheckins"), dict):
            data["strengthCheckins"] = {}
        if not isinstance(data.get("pushedEvents"), list):
            data["pushedEvents"] = []
        if data.get("profile") is not None and not isinstance(data.get("profile"), dict):
            data["profile"] = None
        return data, data

    def get_coach_profile(self) -> dict | None:
        with self._lock:
            data, _ = self._coach_state()
            return copy.deepcopy(data.get("profile")) if isinstance(data.get("profile"), dict) else None

    def save_coach_profile(self, profile: dict) -> dict:
        with self._lock:
            data, _ = self._coach_state()
            now = _now_iso()
            existing = data.get("profile") if isinstance(data.get("profile"), dict) else {}
            saved = {
                **profile,
                "createdAt": existing.get("createdAt") or now,
                "updatedAt": now,
            }
            data["profile"] = saved
            data["version"] = data.get("version") or 1
            self._write_json(self.coach_path, data)
            return copy.deepcopy(saved)

    def get_strength_checkins(self) -> dict:
        with self._lock:
            data, _ = self._coach_state()
            return copy.deepcopy(data.get("strengthCheckins") or {})

    def save_strength_checkin(self, day: str, routine_id: str, completed: list[str]) -> dict:
        validate_iso_date(day)
        with self._lock:
            data, _ = self._coach_state()
            checkins = data.get("strengthCheckins")
            if not isinstance(checkins, dict):
                checkins = {}
                data["strengthCheckins"] = checkins
            record = {
                "date": day,
                "routineId": routine_id,
                "completed": list(dict.fromkeys(str(item) for item in completed)),
                "updatedAt": _now_iso(),
            }
            checkins[day] = record
            data["version"] = data.get("version") or 1
            self._write_json(self.coach_path, data)
            return copy.deepcopy(record)

    def list_pushed_events(self) -> list[dict]:
        with self._lock:
            data, _ = self._coach_state()
            return copy.deepcopy([item for item in data.get("pushedEvents", []) if isinstance(item, dict)])

    def add_pushed_event(self, record: dict) -> None:
        with self._lock:
            data, _ = self._coach_state()
            pushed = data.get("pushedEvents")
            if not isinstance(pushed, list):
                pushed = []
                data["pushedEvents"] = pushed
            pushed.append(record)
            # Keep the history bounded; we only ever need recent dates.
            data["pushedEvents"] = pushed[-120:]
            data["version"] = data.get("version") or 1
            self._write_json(self.coach_path, data)
