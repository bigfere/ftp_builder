"""End-to-end API checks for the local coach (mock intervals.icu + TestClient).

Runs in an isolated temporary data directory and an in-process mock server, so it
never touches your real .env, data or intervals.icu account.

Covers: Monday–Sunday week plan vs today focus, Pyramidal/Polarized switching,
FTP/watts, daily fallback + mobility, strength check-ins, bulk upsert push with
strict Workout syntax and fixed external_id, conflict skipping, recovery week,
low CTL guard, fatigue boundary and offline mode.

Usage:
    python scripts/coach_api_test.py
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
import threading
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="buildup-coach-api-"))
os.environ["BUILDUP_ENV_FILE"] = str(TMP / ".env")
os.environ["BUILDUP_DATA_DIR"] = str(TMP / "data")
os.environ["INTERVALS_API_KEY"] = "demo-key"
os.environ["INTERVALS_ATHLETE_ID"] = "0"
os.environ["INTERVALS_API_BASE"] = "http://127.0.0.1:1/api/v1"  # replaced per scenario
os.environ["MOCK_QUIET"] = "1"

from scripts.mock_intervals import DEFAULT_KEY, get_dataset, make_server, reset_dataset  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402

today = date.today()
today_iso = today.isoformat()
week_monday = today - timedelta(days=today.weekday())
weekly_anchor = today if today.weekday() == 0 else week_monday + timedelta(days=7)

_mock_server = None


def start_mock(scenario: str) -> None:
    global _mock_server
    if _mock_server is not None:
        _mock_server.shutdown()
        _mock_server.server_close()
        _mock_server = None
    _mock_server = make_server("127.0.0.1", 0, DEFAULT_KEY, scenario=scenario)
    reset_dataset()
    port = _mock_server.server_address[1]
    threading.Thread(target=_mock_server.serve_forever, daemon=True).start()
    os.environ["INTERVALS_API_BASE"] = f"http://127.0.0.1:{port}/api/v1"


class Checks:
    def __init__(self) -> None:
        self.passed = 0
        self.failed = 0

    def check(self, name: str, condition: bool, detail: object = "") -> None:
        if condition:
            self.passed += 1
            print(f"  PASS  {name}")
        else:
            self.failed += 1
            suffix = f" | {str(detail)[:300]}" if detail else ""
            print(f"  FAIL  {name}{suffix}")


def quality_rides(schedule: list[dict]) -> list[dict]:
    return [day["ride"] for day in schedule if day.get("ride") and day["ride"].get("quality")]


def all_rides(schedule: list[dict]) -> list[dict]:
    return [day["ride"] for day in schedule if day.get("ride")]


def default_profile_payload(**overrides) -> dict:
    payload = {
        "ftpOverride": None,
        "targetFtp": None,
        "targetEventDate": None,
        "targetEventName": "",
        "phaseMode": "auto",
        "manualPhase": None,
        "availability": [60, 0, 60, 0, 60, 180, 120],
    }
    payload.update(overrides)
    return payload


def strict_workout_description(description: str) -> bool:
    if not description or not description.startswith("- "):
        return False
    if any("\u4e00" <= ch <= "\u9fff" for ch in description):
        return False
    for line in description.splitlines():
        if line.strip() and not line.startswith("- "):
            return False
    return "%" in description and "rpm" in description and "ramp" in description


def main() -> int:
    checks = Checks()
    client = None
    try:
        start_mock("coach")
        with TestClient(app) as client:
            print("\n[MON–SUN week plan + today focus]")
            r = client.get("/api/coach", params={"today": today_iso})
            data = r.json()
            checks.check("GET /api/coach", r.status_code == 200, r.text[:200])
            schedule = data.get("schedule", [])
            checks.check("schedule has 7 days", len(schedule) == 7, len(schedule))
            checks.check(
                "schedule is Monday → Sunday and matches weekStart/weekEnd",
                bool(schedule)
                and schedule[0]["date"] == data.get("weekStart") == weekly_anchor.isoformat()
                and schedule[-1]["date"] == data.get("weekEnd")
                and date.fromisoformat(schedule[0]["date"]).weekday() == 0
                and date.fromisoformat(schedule[-1]["date"]).weekday() == 6,
                (data.get("weekStart"), data.get("weekEnd"), schedule[:1], schedule[-1:]),
            )
            checks.check(
                "week plan is the upcoming week (today if Monday, else next Monday)",
                data.get("weekStart") == weekly_anchor.isoformat(),
                (data.get("weekStart"), weekly_anchor.isoformat()),
            )
            checks.check(
                "focus is today",
                data["focus"]["date"] == today_iso and data["focus"].get("isToday") is True,
                data["focus"].get("date"),
            )
            if weekly_anchor != today:
                checks.check(
                    "next-week plan does not mark any day as today",
                    not any(day.get("isToday") for day in schedule),
                    [day["date"] for day in schedule if day.get("isToday")],
                )
            else:
                checks.check(
                    "current-week plan marks Monday as today",
                    bool(schedule[0].get("isToday")),
                    schedule[0].get("date"),
                )
            checks.check("FTP auto read from intervals.icu", data["ftp"]["effective"] == 248 and data["ftp"]["source"] == "auto", data.get("ftp"))
            checks.check("today focus is base / pyramidal", data["phase"]["key"] == "base" and data["model"]["key"] == "pyramidal", (data["phase"]["key"], data["model"]["key"]))
            checks.check("today focus has a dayFocus label", bool(data["focus"].get("dayFocus")), data["focus"].get("dayFocus"))
            checks.check("weekly summary has 2 strength sessions and TSS", data["weekly"]["strengthSessions"] == 2 and data["weekly"]["totalTss"] > 0, data["weekly"])
            checks.check("data status reports upstream", data["dataStatus"]["usedUpstream"] is True and not data["dataStatus"]["upstreamError"], data["dataStatus"])
            baseline_tss = data["weekly"]["totalTss"]

            print("\n[daily fallback + mobility]")
            r = client.get("/api/day", params={"today": today_iso})
            day = r.json()
            checks.check("day has planSource + coachPlan", "planSource" in day and (day["planSource"] != "coach" or day.get("coachPlan")), list(day.keys()))
            checks.check("current day uses coach fallback", day["planSource"] == "coach" and bool(day.get("coachPlan")), day.get("planSource"))
            checks.check(
                "today's fallback equals focus and is marked focus",
                bool(day.get("coachPlan"))
                and day["coachPlan"]["date"] == today_iso
                and day["coachPlan"].get("weekScope") == "focus",
                (day.get("coachPlan", {}).get("date"), day.get("coachPlan", {}).get("weekScope")),
            )
            r = client.get("/api/day", params={"date": today_iso, "today": today_iso})
            explicit_day = r.json()
            checks.check(
                "explicit date also uses coach fallback",
                r.status_code == 200
                and explicit_day["planSource"] == "coach"
                and bool(explicit_day.get("coachPlan"))
                and "mobilityPlans" in explicit_day,
                (r.status_code, explicit_day.get("planSource")),
            )
            if weekly_anchor != today:
                upcoming_iso = weekly_anchor.isoformat()
                r = client.get("/api/day", params={"date": upcoming_iso, "today": today_iso})
                upcoming_day = r.json()
                week_day = next((d for d in schedule if d["date"] == upcoming_iso), {})
                checks.check(
                    "upcoming-week daily fallback uses the week plan",
                    r.status_code == 200
                    and upcoming_day["planSource"] == "coach"
                    and bool(upcoming_day.get("coachPlan"))
                    and upcoming_day["coachPlan"]["date"] == upcoming_iso
                    and upcoming_day["coachPlan"].get("weekScope") == "weekly",
                    (upcoming_day.get("planSource"), upcoming_day.get("coachPlan", {}).get("weekScope")),
                )
                checks.check(
                    "upcoming-week fallback matches weekly plan ride type",
                    (upcoming_day.get("coachPlan", {}).get("ride") or {}).get("type")
                    == (week_day.get("ride") or {}).get("type"),
                    ((upcoming_day.get("coachPlan", {}).get("ride") or {}).get("type"), (week_day.get("ride") or {}).get("type")),
                )
            coach_tss = round(float(day["coachPlan"].get("estTss") or 0), 1)
            if coach_tss > 0:
                checks.check("planned load from coach", abs(day["totals"]["plannedLoad"] - coach_tss) < 0.15, (day["totals"]["plannedLoad"], coach_tss))
                expected = round(day["totals"]["load"] / coach_tss * 100, 1) if day["totals"]["load"] is not None else None
                checks.check("completion from coach plan", day["totals"]["completionPct"] == expected, (day["totals"]["completionPct"], expected))
            mobility = day.get("mobilityPlans", [])
            checks.check("mobility plans generated for cycling activity", bool(mobility), mobility[:1])
            if mobility:
                ids = [item["id"] for item in mobility[0]["exercises"]]
                checks.check("base 5 mobility exercises present", all(x in ids for x in ("hip-flexor", "figure-four", "quad", "hamstring", "child-pose")), ids)
                checks.check("today's IF 0.86 triggers calf + plantar", "calf" in ids and "plantar" in ids, ids)
                checks.check("mobility has 10–15 minute estimate", 10 <= mobility[0]["estimatedMinutes"] <= 15, mobility[0]["estimatedMinutes"])
                checks.check("timer durations are 45/60s", all(item["timerSecs"] in (45, 60) for item in mobility[0]["exercises"]), [item["timerSecs"] for item in mobility[0]["exercises"]])

            print("\n[pyramidal weekly plan · manual base · FTP 248]")
            manual_base = default_profile_payload(
                phaseMode="manual",
                manualPhase="base",
                cycleAnchorDate=week_monday.isoformat(),
            )
            r = client.put("/api/coach/profile", params={"today": today_iso}, json=manual_base)
            saved = r.json()
            checks.check("PUT profile manual base", r.status_code == 200 and saved.get("saved") is True, r.text[:200])
            checks.check("manual base → base / pyramidal", saved["phase"]["key"] == "base" and saved["model"]["key"] == "pyramidal", (saved["phase"]["key"], saved["model"]["key"]))
            quality = quality_rides(saved["schedule"])
            types = [ride["type"] for ride in quality]
            checks.check("weekly pyramidal includes threshold + sweet spot", "threshold" in types and "sweetspot" in types, types)
            checks.check("weekly pyramidal has no VO2max", "vo2max" not in types, types)
            checks.check("two quality sessions and two strength sessions", saved["weekly"]["qualitySessions"] == 2 and len(saved["strengthSessions"]) == 2, saved["weekly"])
            thresholds = [ride for ride in quality if ride["type"] == "threshold"]
            work = thresholds[0]["blocks"][1]["work"] if thresholds else {}
            checks.check("FTP 248 threshold watts = 236–248 W", work.get("powerWatts") == [236, 248], work)
            strength_days = [i for i, d in enumerate(saved["schedule"]) if d.get("strength")]
            quality_idx = {i for i, d in enumerate(saved["schedule"]) if d.get("ride") and d["ride"].get("quality")}
            next_quality = {i for i in quality_idx if i - 1 >= 0}
            checks.check("strength avoids quality days", not (set(strength_days) & quality_idx), (strength_days, sorted(quality_idx)))
            checks.check("strength avoids day before quality", not (set(strength_days) & next_quality), strength_days)

            print("\n[strength check-in persistence]")
            strength = saved["strengthSessions"][0]
            completed = [exercise["id"] for exercise in strength["exercises"][:2]]
            r = client.put(f"/api/coach/strength/{strength['date']}", json={"routineId": strength["routineId"], "completed": completed})
            checks.check("PUT strength check-in", r.status_code == 200 and r.json()["checkin"]["completed"] == completed, r.text[:200])
            after = client.get("/api/coach", params={"today": today_iso}).json()
            checks.check("strength check-in persisted", after["strengthCheckins"][strength["date"]]["completed"] == completed, after.get("strengthCheckins"))
            checks.check("bad exercise id rejected", client.put(f"/api/coach/strength/{strength['date']}", json={"routineId": "A", "completed": ["not-an-exercise"]}).status_code == 422)

            print("\n[push to intervals.icu calendar · bulk upsert]")
            r = client.post("/api/coach/push", json={"scope": "week", "today": today_iso, "confirmed": False})
            checks.check("push requires confirmation", r.status_code == 400 and r.json()["error"]["code"] == "confirmation_required", r.text[:200])
            before_push = client.get("/api/coach", params={"today": today_iso}).json()
            checks.check("unconfirmed push writes nothing", before_push["push"]["today"]["alreadyPushed"] is False and before_push["push"]["available"] is True, before_push["push"]["today"])
            push_dates = list(before_push["push"]["weekPushableDates"])
            checks.check("week push has planned dates", len(push_dates) >= 1, before_push["push"]["week"])
            checks.check("week push items expose external_id", all(item.get("externalId", "").startswith("buildup_coach_") for item in before_push["push"]["week"]), before_push["push"]["week"][:1])

            # Single-day push (today) when focus is pushable.
            if before_push["push"]["today"].get("pushable"):
                r = client.post("/api/coach/push", json={"scope": "today", "today": today_iso, "confirmed": True})
                today_result = r.json()
                checks.check(
                    "today push writes exactly today's external_id",
                    r.status_code == 200
                    and len(today_result.get("created", [])) == 1
                    and today_result["created"][0]["date"] == today_iso
                    and today_result["created"][0]["externalId"] == f"buildup_coach_{today_iso}",
                    r.text[:240],
                )

            r = client.post("/api/coach/push", json={"scope": "week", "today": today_iso, "confirmed": True})
            push_result = r.json()
            checks.check("confirmed week push creates events", r.status_code == 200 and len(push_result.get("created", [])) == len(push_dates), r.text[:240])
            checks.check("week push returns week label/range", bool(push_result.get("weekLabel")) and push_result.get("weekStart") == weekly_anchor.isoformat(), push_result)
            raw_created = get_dataset("coach")["events"]
            created_ext = {e.get("external_id") for e in raw_created if e.get("external_id")}
            expected_ext = {f"buildup_coach_{d}" for d in push_dates}
            checks.check(
                "fixed external_id format buildup_coach_YYYY-MM-DD",
                expected_ext <= created_ext
                and all(
                    re.fullmatch(r"buildup_coach_\d{4}-\d{2}-\d{2}", value or "")
                    for value in created_ext
                ),
                sorted(created_ext)[:8],
            )
            pushed_events = [e for e in raw_created if e.get("external_id") in {f"buildup_coach_{d}" for d in push_dates}]
            checks.check(
                "description uses strict Workout text only",
                bool(pushed_events) and all(strict_workout_description(str(e.get("description") or "")) for e in pushed_events),
                [e.get("description", "")[:120] for e in pushed_events[:1]],
            )
            checks.check(
                "pushed events are WORKOUT/Ride with start at T00:00:00",
                all(e.get("category") == "WORKOUT" and e.get("type") == "Ride" and str(e.get("start_date_local", "")).endswith("T00:00:00") for e in pushed_events),
                pushed_events[:1],
            )
            if push_result.get("created"):
                pushed_date = push_result["created"][0]["date"]
                r = client.get("/api/day", params={"date": pushed_date, "today": today_iso})
                push_day = r.json()
                checks.check("pushed date's daily plan becomes calendar", push_day["planSource"] == "calendar" and not push_day.get("coachPlan") and len(push_day["events"]) >= 1, (pushed_date, push_day.get("planSource"), [e.get("name") for e in push_day.get("events", [])]))

            event_count_after_first = len(get_dataset("coach")["events"])
            r = client.post("/api/coach/push", json={"scope": "week", "today": today_iso, "confirmed": True})
            again = r.json()
            checks.check("repeat push updates instead of skipping", r.status_code == 200 and len(again.get("created", [])) == len(push_dates) and again.get("updatedCount", 0) >= 1, r.text[:240])
            checks.check("repeat push does not duplicate events", len(get_dataset("coach")["events"]) == event_count_after_first, len(get_dataset("coach")["events"]))
            refreshed = client.get("/api/coach", params={"today": today_iso}).json()
            checks.check(
                "calendar annotations recognise BUILDUP-owned events",
                all(item.get("hasCoachEvent") and item.get("pushable") and item.get("willUpdate") for item in refreshed["push"]["week"]),
                refreshed["push"]["week"][:1],
            )

            print("\n[conflict: non-BUILDUP plan is skipped, others still upsert]")
            start_mock("coach")
            blocker_date = push_dates[0]
            blocker_day = date.fromisoformat(blocker_date)
            ds = get_dataset("coach")
            ds["events"].append(
                {
                    "id": 777001,
                    "start_date_local": f"{blocker_date}T00:00:00",
                    "end_date_local": f"{(blocker_day + timedelta(days=1)).isoformat()}T00:00:00",
                    "category": "WORKOUT",
                    "name": "用户自有计划",
                    "description": "手写课",
                    "type": "Ride",
                }
            )
            before_conflict = client.get("/api/coach", params={"today": today_iso, "refresh": "true"}).json()
            conflict_item = next((item for item in before_conflict["push"]["week"] if item["date"] == blocker_date), {})
            checks.check("non-BUILDUP plan marks conflict", conflict_item.get("hasOtherPlanEvent") is True and conflict_item.get("pushable") is False, conflict_item)
            r = client.post("/api/coach/push", json={"scope": "week", "today": today_iso, "confirmed": True})
            conflict_result = r.json()
            checks.check(
                "conflicting date is skipped and reported",
                r.status_code == 200
                and any(item.get("date") == blocker_date for item in conflict_result.get("skipped", []))
                and blocker_date not in {item.get("date") for item in conflict_result.get("created", [])},
                (conflict_result.get("skipped"), [item.get("date") for item in conflict_result.get("created", [])]),
            )
            checks.check(
                "conflicting user event is not overwritten",
                any(e.get("name") == "用户自有计划" for e in get_dataset("coach")["events"]),
                [e.get("name") for e in get_dataset("coach")["events"] if e.get("id") == 777001],
            )
            print("\n[legacy event: old external_id is skipped, never duplicated]")
            start_mock("coach")
            legacy_date = push_dates[1] if len(push_dates) > 1 else push_dates[0]
            legacy_day = date.fromisoformat(legacy_date)
            ds = get_dataset("coach")
            ds["events"].append(
                {
                    "id": 777002,
                    "start_date_local": f"{legacy_date}T00:00:00",
                    "end_date_local": f"{(legacy_day + timedelta(days=1)).isoformat()}T00:00:00",
                    "category": "WORKOUT",
                    "name": "旧版 BUILDUP 课程",
                    "description": "legacy",
                    "type": "Ride",
                    "external_id": f"buildup-coach-{legacy_date}",
                    "tags": ["BUILDUP", "coach"],
                }
            )
            legacy_before = client.get("/api/coach", params={"today": today_iso, "refresh": "true"}).json()
            legacy_item = next((item for item in legacy_before["push"]["week"] if item["date"] == legacy_date), {})
            checks.check(
                "legacy BUILDUP event marks conflict and is not upsertable",
                legacy_item.get("hasLegacyCoachEvent") is True
                and legacy_item.get("pushable") is False
                and "旧版" in str(legacy_item.get("reason")),
                legacy_item,
            )
            r = client.post("/api/coach/push", json={"scope": "week", "today": today_iso, "confirmed": True})
            legacy_result = r.json()
            checks.check(
                "legacy date is skipped; no duplicate new-format event created",
                r.status_code == 200
                and any(item.get("date") == legacy_date for item in legacy_result.get("skipped", []))
                and not any(item.get("date") == legacy_date for item in legacy_result.get("created", []))
                and not any(e.get("external_id") == f"buildup_coach_{legacy_date}" for e in get_dataset("coach")["events"]),
                (legacy_result.get("skipped"), [item.get("date") for item in legacy_result.get("created", [])]),
            )
            checks.check(
                "legacy event itself is preserved for manual cleanup",
                any(
                    e.get("external_id") == f"buildup-coach-{legacy_date}" and e.get("name") == "旧版 BUILDUP 课程"
                    for e in get_dataset("coach")["events"]
                ),
                [e.get("external_id") for e in get_dataset("coach")["events"] if e.get("id") == 777002],
            )

            print("\n[target 38 days → build / polarized · FTP 285]")
            start_mock("coach")
            target = (today + timedelta(days=38)).isoformat()
            profile_payload = default_profile_payload(
                ftpOverride=285,
                targetFtp=300,
                targetEventDate=target,
                targetEventName="测试目标赛",
                cycleAnchorDate=week_monday.isoformat(),
            )
            r = client.put("/api/coach/profile", params={"today": today_iso}, json=profile_payload)
            saved = r.json()
            checks.check("PUT profile", r.status_code == 200 and saved.get("saved") is True, r.text[:200])
            checks.check("manual FTP override 285", saved.get("ftp", {}).get("effective") == 285 and saved.get("ftp", {}).get("source") == "manual", saved.get("ftp"))
            checks.check("target 38 days → build / polarized", saved["weekly"]["phaseKey"] == "build" and saved["weekly"]["modelKey"] == "polarized", (saved["weekly"].get("phaseKey"), saved["weekly"].get("modelKey")))
            quality = quality_rides(saved["schedule"])
            types = [ride["type"] for ride in quality]
            checks.check("polarized has threshold + VO2max, no sweet spot", "threshold" in types and "vo2max" in types and "sweetspot" not in types, types)
            thresholds = [ride for ride in quality if ride["type"] == "threshold"]
            work285 = thresholds[0]["blocks"][1]["work"] if thresholds else {}
            checks.check("FTP 285 threshold watts = 271–285 W", work285.get("powerWatts") == [271, 285], work285)
            checks.check(
                "profile validation rejects bad availability",
                client.put(
                    "/api/coach/profile",
                    params={"today": today_iso},
                    json=default_profile_payload(availability=[10, 0, 0, 0, 0, 0, 0]),
                ).status_code
                == 422,
            )

            print("\n[3:1 recovery week]")
            start_mock("normal")
            recovery_profile = default_profile_payload(
                cycleAnchorDate=(weekly_anchor - timedelta(days=21)).isoformat()
            )
            r = client.put("/api/coach/profile", params={"today": today_iso}, json=recovery_profile)
            rec = r.json()
            checks.check("upcoming week 4 → recovery / recovery", rec["weekly"]["phaseKey"] == "recovery" and rec["weekly"]["modelKey"] == "recovery", (rec["weekly"].get("phaseKey"), rec["weekly"].get("modelKey")))
            checks.check("recovery week has zero quality sessions", rec["weekly"]["qualitySessions"] == 0, rec["weekly"]["qualitySessions"])
            checks.check("recovery rides are Z2 only", all(ride["type"] in ("zone2", "recovery") for ride in all_rides(rec["schedule"])), [ride["type"] for ride in all_rides(rec["schedule"])])
            checks.check("recovery week keeps 2 strength sessions", len(rec["strengthSessions"]) == 2, len(rec["strengthSessions"]))
            ratio = rec["weekly"]["totalTss"] / baseline_tss if baseline_tss else 0
            checks.check("recovery load 60–70% of normal week", 0.595 <= ratio <= 0.70, f"{rec['weekly']['totalTss']} / {baseline_tss} = {ratio:.3f}")

            print("\n[low CTL guard]")
            start_mock("lowctl")
            r = client.put("/api/coach/profile", params={"today": today_iso}, json=default_profile_payload(cycleAnchorDate=week_monday.isoformat()))
            low = r.json()
            guard = low["inputs"]["lowCtlGuard"]
            checks.check("low CTL guard triggered", guard["triggered"] is True and low["inputs"]["current"]["ctl"] < 25 and low["inputs"]["current"]["tsb"] < -15, low["inputs"]["current"])
            checks.check("guard removes all quality sessions", low["weekly"]["qualitySessions"] == 0 and low["focus"]["phase"]["key"] in ("base", "recovery"), (low["weekly"]["qualitySessions"], low["focus"]["phase"]["key"]))
            checks.check("guard rides are Z2 only", all(ride["type"] in ("zone2", "recovery") for ride in all_rides(low["schedule"])), [ride["type"] for ride in all_rides(low["schedule"])])
            checks.check("guard keeps 2 strength sessions", len(low["strengthSessions"]) == 2, len(low["strengthSessions"]))
            checks.check("guard alert visible", any(alert["code"] == "low_ctl_guard" for alert in low["alerts"]), [alert["code"] for alert in low["alerts"]])

            print("\n[fatigue circuit · TSB -25 boundary]")
            start_mock("fatigue")
            r = client.put("/api/coach/profile", params={"today": today_iso}, json=default_profile_payload(cycleAnchorDate=week_monday.isoformat()))
            fat = r.json()
            current = fat["inputs"]["current"]
            fatigue = fat["inputs"]["fatigue"]
            checks.check(
                "boundary TSB data read",
                current["tsb"] == -25.0 and current["ctl"] < current["atl"] and current["rampRate"] == 7.5,
                current,
            )
            checks.check("fatigue circuit triggered", fatigue["triggered"] is True and fatigue["severity"] in ("moderate", "severe"), fatigue)
            checks.check("TSB/Ramp/HRV/RHR/sleep flags detected", all(any(f["code"] == code for f in fatigue["hardFlags"]) for code in ("tsb_low", "ramp_high", "hrv_low", "rhr_high", "sleep_low")), [f["code"] for f in fatigue["hardFlags"]])
            focus_ride = fat["focus"].get("ride")
            checks.check("circuit focus is rest or Z1 recovery", fat["focus"].get("rest") is True or (focus_ride and focus_ride["type"] == "recovery"), (fat["focus"].get("rest"), focus_ride and focus_ride["type"]))
            checks.check("circuit alert visible", any(alert["code"] == "fatigue_circuit" for alert in fat["alerts"]), [alert["code"] for alert in fat["alerts"]])
            checks.check("weekly target plan still shows Monday–Sunday", len(fat["schedule"]) == 7 and fat["schedule"][0]["date"] == fat.get("weekStart"), fat.get("weekStart"))

            print("\n[offline local coach without API key]")
            client.put("/api/coach/profile", params={"today": today_iso}, json=default_profile_payload(cycleAnchorDate=week_monday.isoformat()))
            os.environ["INTERVALS_API_KEY"] = ""
            offline = client.get("/api/coach", params={"today": today_iso}).json()
            checks.check("offline coach still returns 200-shaped payload", len(offline.get("schedule", [])) == 7 and offline["phase"]["key"] in ("base", "build", "peak", "recovery"), offline.get("phase"))
            checks.check("offline week plan is still Monday–Sunday", offline["schedule"][0]["date"] == offline.get("weekStart") and date.fromisoformat(offline["schedule"][0]["date"]).weekday() == 0, offline.get("weekStart"))
            checks.check("offline status is local-only", offline["dataStatus"]["configured"] is False and offline["dataStatus"]["usedUpstream"] is False, offline["dataStatus"])
            checks.check("offline FTP falls back to 200 W with warning", offline["ftp"]["effective"] == 200 and offline["ftp"]["source"] == "default" and bool(offline["ftp"]["warning"]), offline["ftp"])
            r = client.post("/api/coach/push", json={"scope": "today", "today": today_iso, "confirmed": True})
            checks.check("offline push returns friendly 503", r.status_code == 503 and r.json()["error"]["code"] == "not_configured", r.text[:200])

        print(f"\n{checks.passed} passed, {checks.failed} failed\n")
        return 0 if checks.failed == 0 else 1
    finally:
        try:
            if _mock_server is not None:
                _mock_server.shutdown()
                _mock_server.server_close()
        except Exception:
            pass
        shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
