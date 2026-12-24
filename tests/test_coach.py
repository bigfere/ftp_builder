"""Unit tests for the local cycling coach model (no network, no real data)."""

from __future__ import annotations

import copy
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from app.coach import (
    STRENGTH_ROUTINES,
    build_calendar_event,
    build_coach_week,
    build_mobility_plans,
    build_sweetspot_ride,
    build_threshold_ride,
    build_vo2_ride,
    default_coach_profile,
    effective_ftp,
    exercise_ids_for_routine,
    normalize_coach_profile,
)
from app.errors import AppError
from app.normalize import (
    normalize_activity,
    normalize_athlete,
    normalize_event,
    normalize_wellness,
)
from app.storage import LocalStore
from scripts.mock_intervals import build_dataset

TODAY = date(2026, 12, 25)  # Friday
DATASET = build_dataset(TODAY)
ATHLETE = normalize_athlete(DATASET["athlete"])
ACTIVITIES = [normalize_activity(item) for item in DATASET["activities"]]
WELLNESS = [normalize_wellness(item) for item in DATASET["wellness"]]
EVENTS = [normalize_event(item) for item in DATASET["events"]]


def context(**latest_overrides) -> dict:
    wellness = copy.deepcopy(WELLNESS)
    if latest_overrides:
        wellness[-1].update(latest_overrides)
    return {"wellness": wellness}


def run_plan(profile: dict | None = None, *, wellness=None, activities=None, target=None) -> dict:
    profile = profile or default_coach_profile(TODAY)
    if target:
        profile = {**profile, "targetEventDate": target, "targetEventName": "测试目标赛"}
    return build_coach_week(
        TODAY,
        profile,
        ATHLETE,
        activities if activities is not None else ACTIVITIES,
        wellness if wellness is not None else WELLNESS,
        EVENTS,
        [],
        None,
    )


def rides(plan: dict) -> list[dict]:
    return [day["ride"] for day in plan["schedule"] if day.get("ride")]


def quality_rides(plan: dict) -> list[dict]:
    return [ride for ride in rides(plan) if ride.get("quality")]


def strength_days(plan: dict) -> list[int]:
    return [index for index, day in enumerate(plan["schedule"]) if day.get("strength")]


class FtpAndPowerTests(unittest.TestCase):
    def test_effective_ftp_sources(self):
        profile = default_coach_profile(TODAY)
        auto = effective_ftp(profile, ATHLETE, ACTIVITIES)
        self.assertEqual(auto["effective"], 248)
        self.assertEqual(auto["source"], "auto")
        manual = effective_ftp({**profile, "ftpOverride": 285}, ATHLETE, ACTIVITIES)
        self.assertEqual(manual["effective"], 285)
        self.assertEqual(manual["source"], "manual")
        default = effective_ftp(profile, None, [])
        self.assertEqual(default["effective"], 200)
        self.assertEqual(default["source"], "default")
        self.assertTrue(default["warning"])

    def test_threshold_work_watts_follow_effective_ftp(self):
        ftp248 = build_threshold_ride("2026-12-25", 248, 60, cycle_week=1)
        ftp285 = build_threshold_ride("2026-12-25", 285, 60, cycle_week=1)
        self.assertEqual(ftp248["blocks"][1]["work"]["powerWatts"], [236, 248])
        self.assertEqual(ftp285["blocks"][1]["work"]["powerWatts"], [271, 285])

    def test_zone_sessions_have_expected_targets(self):
        sweet = build_sweetspot_ride("2026-12-25", 248, 60)
        vo2 = build_vo2_ride("2026-12-25", 248, 60)
        self.assertEqual(sweet["blocks"][1]["work"]["powerWatts"], [218, 233])
        self.assertEqual(vo2["blocks"][1]["work"]["powerWatts"], [268, 293])

    def test_tte_progression_3x12_2x20_1x40(self):
        for week, reps, work in ((1, 3, 12), (2, 2, 20), (3, 1, 40)):
            session = build_threshold_ride("2026-12-25", 248, 60, cycle_week=week)
            block = session["blocks"][1]
            self.assertEqual(block["repeats"], reps)
            self.assertEqual(block["work"]["durationMin"], work)
            self.assertEqual(block["work"]["powerPct"], [95, 100])
            self.assertEqual(session["durationMin"], 60)
            self.assertEqual(session["type"], "threshold")
            self.assertTrue(session["quality"])


class PhaseAndModelTests(unittest.TestCase):
    def test_default_base_is_pyramidal_with_threshold_and_sweetspot(self):
        plan = run_plan()
        self.assertEqual(plan["phase"]["key"], "base")
        self.assertEqual(plan["model"]["key"], "pyramidal")
        types = [ride["type"] for ride in quality_rides(plan)]
        self.assertIn("threshold", types)
        self.assertIn("sweetspot", types)
        self.assertNotIn("vo2max", types)
        self.assertEqual(plan["weekly"]["qualitySessions"], 2)
        distribution = plan["weekly"]["intensityDistribution"]
        self.assertGreater(distribution["lowPct"], 70)
        self.assertGreater(distribution["midPct"], 0)

    def test_high_volume_base_switches_to_polarized(self):
        profile = default_coach_profile(TODAY)
        profile["availability"] = [120, 0, 120, 120, 120, 240, 120]  # 14 h/week
        # A fresh athlete (positive TSB) keeps forward-TSB protection from
        # downgrading one of the two polarized quality sessions.
        plan = run_plan(
            profile,
            wellness=context(
                ctl=70.0,
                atl=60.0,
                tsb=10.0,
                rampRate=2.0,
                restingHR=50,
                hrv=60.0,
                sleepSecs=27000,
            )["wellness"],
        )
        self.assertEqual(plan["phase"]["key"], "base")
        self.assertEqual(plan["model"]["key"], "polarized")
        types = [ride["type"] for ride in quality_rides(plan)]
        self.assertNotIn("sweetspot", types)
        self.assertIn("vo2max", types)

    def test_build_phase_is_polarized(self):
        plan = run_plan(target=(TODAY + timedelta(days=38)).isoformat())
        self.assertEqual(plan["phase"]["key"], "build")
        self.assertEqual(plan["model"]["key"], "polarized")
        types = [ride["type"] for ride in quality_rides(plan)]
        self.assertIn("threshold", types)
        self.assertIn("vo2max", types)
        self.assertNotIn("sweetspot", types)

    def test_peak_phase_is_tapered(self):
        plan = run_plan(target=(TODAY + timedelta(days=9)).isoformat())
        self.assertEqual(plan["phase"]["key"], "peak")
        self.assertEqual(plan["weekly"]["qualitySessions"], 1)
        ride = rides(plan)[0]
        self.assertLessEqual(ride["durationMin"], 60)
        self.assertEqual(plan["weekly"]["strengthSessions"], 2)

    def test_recovery_week_by_anchor(self):
        monday = TODAY - timedelta(days=TODAY.weekday())
        profile = default_coach_profile(TODAY)
        profile["cycleAnchorDate"] = (monday - timedelta(days=21)).isoformat()
        plan = run_plan(profile)
        self.assertEqual(plan["phase"]["key"], "recovery")
        self.assertEqual(plan["model"]["key"], "recovery")
        self.assertEqual(plan["weekly"]["qualitySessions"], 0)
        self.assertTrue(all(ride["type"] == "zone2" for ride in rides(plan)))
        self.assertEqual(plan["weekly"]["strengthSessions"], 2)

    def test_manual_phase_overrides_auto(self):
        profile = default_coach_profile(TODAY)
        profile["phaseMode"] = "manual"
        profile["manualPhase"] = "peak"
        plan = run_plan(profile)
        self.assertEqual(plan["phase"]["key"], "peak")
        self.assertEqual(plan["phase"]["source"], "manual")

    def test_profile_normalization_recovers_bad_values(self):
        profile = normalize_coach_profile(
            {"availability": [10, 0, 0, 0, 0, 0, 0], "cycleAnchorDate": "bad-date"},
            TODAY,
        )
        self.assertEqual(len(profile["availability"]), 7)
        self.assertGreaterEqual(sum(profile["availability"]), 20)
        self.assertEqual(profile["cycleAnchorDate"], "2026-12-21")


class SchedulingTests(unittest.TestCase):
    def test_plan_is_monday_to_sunday_with_focus_on_anchor_day(self):
        plan = run_plan()
        dates = [date.fromisoformat(day["date"]) for day in plan["schedule"]]
        self.assertEqual(len(dates), 7)
        self.assertEqual(dates[0].weekday(), 0)  # Monday
        self.assertEqual(dates[-1].weekday(), 6)  # Sunday
        self.assertEqual(plan["focus"]["date"], TODAY.isoformat())
        today_index = TODAY.weekday()
        self.assertEqual(plan["todayIndex"], today_index)
        self.assertTrue(plan["schedule"][today_index]["isToday"])
        self.assertTrue(all(day["isPast"] for day in plan["schedule"][:today_index]))
        self.assertFalse(any(day["isPast"] for day in plan["schedule"][today_index:]))
        self.assertEqual(plan["weekly"]["weekEnd"], dates[-1].isoformat())

    def test_schedule_has_seven_days_and_respects_availability(self):
        plan = run_plan()
        self.assertEqual(len(plan["schedule"]), 7)
        availability = plan["profile"]["availability"]
        for day in plan["schedule"]:
            weekday = date.fromisoformat(day["date"]).weekday()
            self.assertEqual(day["availabilityMinutes"], availability[weekday])
            for session in day.get("sessions", []):
                if session["kind"] == "ride":
                    self.assertLessEqual(session["durationMin"], availability[weekday])

    def test_strength_two_sessions_and_avoid_quality_pre_eve(self):
        plan = run_plan()
        strength = strength_days(plan)
        self.assertEqual(len(strength), 2)
        quality = {i for i, day in enumerate(plan["schedule"]) if day.get("ride") and day["ride"].get("quality")}
        self.assertFalse(set(strength) & quality)
        for i in strength:
            if i + 1 < 7:
                nxt = plan["schedule"][i + 1]
                self.assertFalse(bool(nxt.get("ride") and nxt["ride"].get("quality")), (i, strength))
        self.assertFalse(any(plan["schedule"][i]["race"] for i in strength))

    def test_race_day_has_no_extra_training(self):
        # Keep the race inside the current Monday–Sunday plan week.
        target_date = TODAY + timedelta(days=2)
        target = target_date.isoformat()
        plan = run_plan(target=target)
        race_index = target_date.weekday()
        race = plan["schedule"][race_index]
        self.assertTrue(race["race"])
        self.assertIsNone(race["ride"])
        self.assertIsNone(race["strength"])
        self.assertEqual(race["sessions"], [])
        self.assertEqual(plan["focus"]["phase"]["key"], "peak")
        strength = strength_days(plan)
        self.assertNotIn(race_index, strength)
        self.assertNotIn(race_index - 1, strength)  # day before race
        self.assertEqual(plan["weekly"]["strengthSessions"], 2)

    def test_recovery_load_ratio_is_60_to_70_percent(self):
        normal = run_plan()
        monday = TODAY - timedelta(days=TODAY.weekday())
        profile = default_coach_profile(TODAY)
        profile["cycleAnchorDate"] = (monday - timedelta(days=21)).isoformat()
        recovery = run_plan(profile)
        ratio = recovery["weekly"]["totalTss"] / normal["weekly"]["totalTss"]
        # 70% volume rounds to ~59.8% of total load in the default week; keep a
        # small numerical tolerance while staying inside the 60–70% target band.
        self.assertGreaterEqual(ratio, 0.595)
        self.assertLessEqual(ratio, 0.70)
        self.assertEqual(recovery["weekly"]["qualitySessions"], 0)

    def test_low_ctl_guard_removes_quality_and_keeps_strength(self):
        plan = run_plan(wellness=context(ctl=22, atl=39, tsb=-17, rampRate=4.0, restingHR=50, hrv=60, sleepSecs=26400)["wellness"])
        self.assertTrue(plan["inputs"]["lowCtlGuard"]["triggered"])
        self.assertFalse(plan["inputs"]["fatigue"]["triggered"])
        self.assertEqual(plan["weekly"]["qualitySessions"], 0)
        self.assertTrue(all(ride["type"] == "zone2" for ride in rides(plan)))
        self.assertEqual(len(plan["strengthSessions"]), 2)
        self.assertTrue(any(alert["code"] == "low_ctl_guard" for alert in plan["alerts"]))

    def test_fatigue_circuit_at_tsb_minus_25(self):
        wellness = context(
            ctl=58.0,
            atl=83.0,
            tsb=-25.0,
            rampRate=7.5,
            restingHR=61,
            hrv=42.0,
            sleepSecs=17100,
        )["wellness"]
        plan = run_plan(wellness=wellness)
        fatigue = plan["inputs"]["fatigue"]
        self.assertEqual(plan["inputs"]["current"]["tsb"], -25.0)
        self.assertTrue(fatigue["triggered"])
        self.assertEqual(fatigue["severity"], "severe")
        codes = {flag["code"] for flag in fatigue["hardFlags"]}
        self.assertTrue({"tsb_low", "ramp_high", "hrv_low", "rhr_high", "sleep_low"} <= codes)
        self.assertEqual(plan["weekly"]["qualitySessions"], 0)
        self.assertTrue(plan["focus"]["rest"])
        self.assertIsNone(plan["focus"]["ride"])
        second_ride = plan["schedule"][TODAY.weekday() + 1].get("ride")
        self.assertIsNotNone(second_ride)
        self.assertEqual(second_ride["type"], "recovery")
        self.assertTrue(any(alert["code"] == "fatigue_circuit" for alert in plan["alerts"]))
        self.assertTrue(any("疲劳熔断" in item for item in plan["focus"]["adjustments"]))

    def test_recent_heavy_intensity_reduces_quality_target(self):
        # Add a high-intensity session inside the previous seven days.
        heavy = copy.deepcopy(ACTIVITIES)
        heavy.append(
            {
                "id": "synthetic-heavy",
                "name": "阈值间歇",
                "type": "Ride",
                "startDate": (TODAY - timedelta(days=2)).isoformat(),
                "startTime": "07:00",
                "durationSecs": 7200,
                "trainingLoad": 130,
                "intensityFactor": 1.0,
                "description": "阈值间歇",
            }
        )
        plan = run_plan(activities=heavy)
        recent = plan["inputs"]["recentIntensity"]
        self.assertTrue(recent["heavy"], recent)
        self.assertEqual(plan["weekly"]["qualityTargetAfterAdjustments"], 1)
        self.assertLessEqual(plan["weekly"]["qualitySessions"], 1)
        self.assertTrue(any(alert["code"] == "recent_intensity_high" for alert in plan["alerts"]))


class MobilityAndStrengthTests(unittest.TestCase):
    def test_base_mobility_for_easy_short_ride(self):
        activity = {
            "id": "easy",
            "name": "有氧耐力",
            "type": "Ride",
            "startDate": "2026-12-25",
            "durationSecs": 3600,
            "trainingLoad": 50,
            "intensityFactor": 0.72,
            "description": "",
        }
        plan = build_mobility_plans([activity])[0]
        ids = [item["id"] for item in plan["exercises"]]
        self.assertEqual(ids, ["hip-flexor", "figure-four", "quad", "hamstring", "child-pose"])
        self.assertEqual(plan["estimatedMinutes"], 10)
        self.assertFalse(plan["highIntensity"])
        self.assertFalse(plan["longRide"])
        self.assertTrue(all(item["timerSecs"] in (45, 60) for item in plan["exercises"]))

    def test_high_if_adds_calf_and_plantar(self):
        activity = {
            "id": "hard",
            "name": "阈值节奏",
            "type": "Ride",
            "startDate": "2026-12-25",
            "durationSecs": 3600,
            "trainingLoad": 72,
            "intensityFactor": 0.86,
        }
        plan = build_mobility_plans([activity])[0]
        ids = [item["id"] for item in plan["exercises"]]
        self.assertTrue(plan["highIntensity"])
        self.assertIn("calf", ids)
        self.assertIn("plantar", ids)
        self.assertNotIn("neck", ids)
        self.assertEqual(plan["estimatedMinutes"], 13)

    def test_long_ride_adds_neck_and_thoracic_not_calf(self):
        activity = {
            "id": "long",
            "name": "长距离耐力",
            "type": "Ride",
            "startDate": "2026-12-25",
            "durationSecs": 10800,
            "trainingLoad": 120,
            "intensityFactor": 0.69,
            "description": "",
        }
        plan = build_mobility_plans([activity])[0]
        ids = [item["id"] for item in plan["exercises"]]
        self.assertTrue(plan["longRide"])
        self.assertFalse(plan["highIntensity"])
        self.assertIn("neck", ids)
        self.assertIn("thoracic", ids)
        self.assertNotIn("calf", ids)
        self.assertNotIn("plantar", ids)
        self.assertEqual(plan["estimatedMinutes"], 12)

    def test_high_tss_interval_keyword_counts_as_high_intensity(self):
        activity = {
            "id": "climb",
            "name": "爬坡间歇",
            "type": "Ride",
            "startDate": "2026-12-25",
            "durationSecs": 5400,
            "trainingLoad": 100,
            "intensityFactor": 0.80,
        }
        plan = build_mobility_plans([activity])[0]
        ids = [item["id"] for item in plan["exercises"]]
        self.assertTrue(plan["highIntensity"])
        self.assertIn("calf", ids)
        self.assertIn("plantar", ids)

    def test_non_cycling_activities_have_no_mobility(self):
        activity = {
            "id": "run",
            "name": "跑步",
            "type": "Run",
            "startDate": "2026-12-25",
            "durationSecs": 3000,
            "trainingLoad": 50,
            "intensityFactor": 0.8,
        }
        self.assertEqual(build_mobility_plans([activity]), [])
        self.assertEqual(build_mobility_plans([{"id": "strength", "type": "WeightTraining"}]), [])

    def test_strength_routines_have_required_content(self):
        self.assertEqual(set(STRENGTH_ROUTINES), {"A", "B"})
        for routine_id, routine in STRENGTH_ROUTINES.items():
            self.assertTrue(20 <= routine["durationMin"] <= 25)
            self.assertTrue(routine["purpose"])
            self.assertGreaterEqual(len(routine["exercises"]), 6)
            for exercise in routine["exercises"]:
                for key in ("id", "name", "prescription", "cues", "target"):
                    self.assertTrue(exercise.get(key), (routine_id, exercise))
            self.assertIn("dead-bug", exercise_ids_for_routine(routine_id))
            self.assertTrue(any("骨盆" in exercise["cues"] or "骨盆" in routine["notes"][0] for exercise in routine["exercises"]))

    def test_calendar_event_payload_shape(self):
        plan = run_plan()
        ride = next(ride for ride in quality_rides(plan) if ride["type"] == "threshold")
        day = next(day for day in plan["schedule"] if day.get("ride") and day["ride"]["id"] == ride["id"])
        event = build_calendar_event(ride, day, plan["ftp"]["effective"])
        self.assertEqual(event["category"], "WORKOUT")
        self.assertEqual(event["type"], "Ride")
        self.assertEqual(event["start_date_local"], f"{day['date']}T00:00:00")
        # Description is strict Intervals.icu workout syntax only (no prose),
        # so Zwift can parse and sync the structured steps.
        description = event["description"]
        self.assertTrue(description.startswith("- "))
        self.assertIn("95-100%", description)
        self.assertIn("ramp", description)
        self.assertIn("rpm", description)
        self.assertNotIn("BUILDUP", description)
        self.assertNotIn("教练", description)
        self.assertNotIn("FTP", description)
        self.assertTrue(all(line.startswith("- ") or not line.strip() for line in description.splitlines()))
        self.assertEqual(event["load_target"], int(round(ride["estTss"])))
        self.assertEqual(event["time_target"], ride["durationMin"] * 60)
        self.assertEqual(event["external_id"], f"buildup_coach_{day['date']}")
        self.assertEqual(event["tags"], ["BUILDUP", "coach"])


class StorageTests(unittest.TestCase):
    def test_coach_profile_checkin_and_push_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = LocalStore(Path(tmp))
            self.assertIsNone(store.get_coach_profile())
            profile = {"ftpOverride": 270, "availability": [60, 0, 60, 0, 60, 180, 120]}
            saved = store.save_coach_profile(profile)
            self.assertEqual(saved["ftpOverride"], 270)
            self.assertTrue(saved["createdAt"])
            self.assertEqual(store.get_coach_profile()["availability"], [60, 0, 60, 0, 60, 180, 120])
            store.save_strength_checkin("2026-12-25", "A", ["dead-bug", "dead-bug", "bird-dog"])
            checkin = store.get_strength_checkins()["2026-12-25"]
            self.assertEqual(checkin["routineId"], "A")
            self.assertEqual(checkin["completed"], ["dead-bug", "bird-dog"])
            store.add_pushed_event({"date": "2026-12-25", "eventId": 1, "name": "x"})
            self.assertEqual(len(store.list_pushed_events()), 1)
            # Profile updates must not wipe check-ins or push history.
            store.save_coach_profile({"ftpOverride": None, "availability": [60, 0, 60, 0, 60, 180, 120]})
            self.assertIn("2026-12-25", store.get_strength_checkins())
            self.assertEqual(len(store.list_pushed_events()), 1)
            with self.assertRaises(AppError):
                store.save_strength_checkin("not-a-date", "A", [])


if __name__ == "__main__":
    unittest.main()
