from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from app.analytics import (
    build_alerts,
    build_planning,
    build_weekly,
    find_latest_data_date,
    summarize_day,
    tsb_zone,
)
from app.errors import AppError
from app.normalize import (
    normalize_activity,
    normalize_athlete,
    normalize_event,
    normalize_wellness,
    plain_text,
)
from app.storage import LocalStore


class NormalizeTests(unittest.TestCase):
    def test_athlete_whitelist_strips_private_fields(self):
        raw = {
            "id": "i12345",
            "name": "林澈",
            "email": "private@example.com",
            "icu_api_key": "must-not-leak",
            "icu_weight": 68.4,
            "icu_resting_hr": 48,
            "timezone": "Asia/Shanghai",
            "sportSettings": [
                {
                    "types": ["Ride"],
                    "ftp": 248,
                    "lthr": 168,
                    "max_hr": 190,
                    "power_zones": [55, 75, 90, 105, 120, 150, 999],
                    "power_zone_names": ["Z1", "Z2", "Z3", "Z4", "Z5", "Z6", "Z7"],
                },
                {"types": ["Run"], "threshold_pace": 3.66, "lthr": 170, "max_hr": 190},
            ],
        }
        athlete = normalize_athlete(raw)
        self.assertEqual(athlete["name"], "林澈")
        self.assertEqual(athlete["ftp"], 248)
        self.assertEqual(athlete["lthr"], 168)
        self.assertEqual(athlete["thresholdPaceSecs"], 273)
        self.assertEqual(athlete["weight"], 68.4)
        self.assertEqual(len(athlete["powerZones"]), 7)
        serialized = json.dumps(athlete, ensure_ascii=False)
        for secret in ("private@example.com", "must-not-leak", "icu_api_key", "email"):
            self.assertNotIn(secret, serialized)

    def test_athlete_handles_missing_fields(self):
        athlete = normalize_athlete({})
        self.assertEqual(athlete["name"], "运动员")
        self.assertIsNone(athlete["ftp"])
        self.assertIsNone(athlete["thresholdPaceSecs"])
        self.assertEqual(athlete["powerZones"], [])

    def test_activity_fallbacks_and_units(self):
        raw = {
            "id": "a1",
            "name": "阈值骑行",
            "type": "Ride",
            "start_date_local": "2026-12-24T07:20:00",
            "moving_time": 4320,
            "elapsed_time": 4700,
            "distance": 38600,
            "icu_training_load": 68,
            "icu_intensity": 86.0,
            "icu_weighted_avg_watts": 213,
            "average_heartrate": 152,
            "icu_rpe": 7,
            "compliance": 0.976,
            "paired_event_id": 202612241,
            "description": "<p>完成 <strong>3</strong> 组阈值。</p><p>体感可控。</p>",
        }
        activity = normalize_activity(raw)
        self.assertEqual(activity["startDate"], "2026-12-24")
        self.assertEqual(activity["startTime"], "07:20")
        self.assertEqual(activity["durationSecs"], 4320)
        self.assertEqual(activity["trainingLoad"], 68.0)
        self.assertAlmostEqual(activity["intensityFactor"], 0.86)
        self.assertEqual(activity["normalizedPower"], 213)
        self.assertAlmostEqual(activity["compliancePct"], 97.6)
        self.assertEqual(activity["description"], "完成 3 组阈值。\n体感可控。")

    def test_strength_activity_nulls_do_not_break(self):
        raw = {
            "id": "a2",
            "name": "核心",
            "type": "WeightTraining",
            "start_date_local": "2026-12-24T19:30:00",
            "moving_time": 1200,
            "distance": None,
            "icu_intensity": None,
            "icu_weighted_avg_watts": None,
            "icu_training_load": 14,
        }
        activity = normalize_activity(raw)
        self.assertIsNone(activity["distanceMeters"])
        self.assertIsNone(activity["intensityFactor"])
        self.assertIsNone(activity["normalizedPower"])
        self.assertIsNone(activity["averageHeartRate"])
        self.assertEqual(activity["trainingLoad"], 14.0)

    def test_activity_empty_object(self):
        activity = normalize_activity({})
        self.assertEqual(activity["name"], "未命名训练")
        self.assertIsNone(activity["durationSecs"])
        self.assertIsNone(activity["trainingLoad"])

    def test_wellness_tsb_fallback_and_missing(self):
        wellness = normalize_wellness(
            {
                "id": "2026-12-24",
                "ctl": 62.47,
                "atl": 74.16,
                "restingHR": 50,
                "hrv": 55.7,
                "sleepSecs": 24952,
            }
        )
        self.assertIsNotNone(wellness)
        self.assertAlmostEqual(wellness["tsb"], -11.69)
        self.assertEqual(wellness["restingHR"], 50)
        self.assertEqual(wellness["sleepSecs"], 24952)
        self.assertIsNone(normalize_wellness({}))
        sparse = normalize_wellness({"id": "2026-12-24"})
        self.assertIsNone(sparse["ctl"])
        self.assertIsNone(sparse["tsb"])

    def test_event_categories_priority_and_goal_flag(self):
        race = normalize_event(
            {
                "id": 1,
                "category": "RACE_A",
                "name": "A 级赛",
                "start_date_local": "2027-01-31T08:00:00",
                "end_date_local": "2027-02-01T00:00:00",
                "description": "<p><strong>Distance:</strong> 128 km</p>",
            }
        )
        self.assertEqual(race["priority"], "A")
        self.assertTrue(race["isRace"])
        self.assertTrue(race["isGoal"])
        self.assertEqual(race["description"], "Distance: 128 km")

        target = normalize_event({"id": 2, "category": "TARGET", "name": "FTP 280", "start_date_local": "2027-06-01"})
        self.assertTrue(target["isGoal"])
        self.assertFalse(target["isRace"])
        self.assertIsNone(target["priority"])

        note = normalize_event({"id": 3, "category": "NOTE", "name": "睡眠", "start_date_local": "2026-12-24"})
        self.assertFalse(note["isGoal"])

    def test_event_planned_load_falls_back_to_icu_load(self):
        event = normalize_event(
            {
                "id": 4,
                "category": "WORKOUT",
                "name": "阈值",
                "start_date_local": "2026-12-24",
                "icu_training_load": 84,
                "time_target": 4500,
                "distance_target": 40000,
            }
        )
        self.assertEqual(event["plannedLoad"], 84.0)
        self.assertEqual(event["targetTimeSecs"], 4500)
        self.assertEqual(event["targetDistanceMeters"], 40000.0)

    def test_plain_text(self):
        self.assertEqual(plain_text("<p>Hello</p><p>World</p>"), "Hello\nWorld")
        self.assertEqual(plain_text(""), "")
        self.assertIn("…", plain_text("x" * 100, limit=10))


class AnalyticsTests(unittest.TestCase):
    def test_tsb_zones_and_alerts(self):
        self.assertEqual(tsb_zone(None)["zone"], "unknown")
        self.assertEqual(tsb_zone(-35)["zone"], "deep_fatigue")
        self.assertEqual(tsb_zone(-15)["zone"], "fatigued")
        self.assertEqual(tsb_zone(0)["zone"], "balanced")
        self.assertEqual(tsb_zone(15)["zone"], "fresh")
        self.assertEqual(tsb_zone(30)["zone"], "detrained")
        alerts = build_alerts(-15, 9)
        self.assertEqual(alerts[0]["level"], "danger")
        self.assertEqual(alerts[0]["code"], "ramp_high")
        self.assertTrue(any(a["code"] == "tsb_fatigued" for a in alerts))
        self.assertEqual(build_alerts(None, None), [])

    def test_summarize_day_totals_and_empty(self):
        activities = [
            {"startDate": "2026-12-24", "startTime": "07:20", "name": "A", "trainingLoad": 68, "durationSecs": 4320, "distanceMeters": 38600},
            {"startDate": "2026-12-24", "startTime": "19:30", "name": "B", "trainingLoad": 14, "durationSecs": 1200, "distanceMeters": None},
        ]
        events = [
            {"category": "WORKOUT", "name": "阈值", "plannedLoad": 84, "startTime": None},
            {"category": "NOTE", "name": "睡眠", "plannedLoad": None, "startTime": None},
        ]
        summary = summarize_day(activities, events, None)
        self.assertEqual(summary["totals"]["load"], 82.0)
        self.assertEqual(summary["totals"]["plannedLoad"], 84.0)
        self.assertAlmostEqual(summary["totals"]["completionPct"], 97.6)
        self.assertEqual(summary["totals"]["activityCount"], 2)
        self.assertEqual(summary["totals"]["durationSecs"], 5520.0)
        self.assertEqual(summary["totals"]["distanceMeters"], 38600.0)
        self.assertEqual(summary["form"]["zone"], "unknown")
        self.assertEqual([a["name"] for a in summary["activities"]], ["A", "B"])

        empty = summarize_day([], [], None)
        self.assertIsNone(empty["totals"]["load"])
        self.assertIsNone(empty["totals"]["completionPct"])
        self.assertIsNone(empty["totals"]["durationSecs"])

    def test_find_latest_data_date(self):
        today = date(2026, 12, 24)
        # Today has a wellness record -> today.
        self.assertEqual(
            find_latest_data_date(
                today,
                [],
                [],
                [{"date": "2026-12-24"}],
            ),
            "2026-12-24",
        )
        # No today signal -> latest prior day with data.
        self.assertEqual(
            find_latest_data_date(
                today,
                [],
                [{"startDate": "2026-12-22"}],
                [{"date": "2026-12-23"}],
            ),
            "2026-12-23",
        )
        # A multi-day plan that overlaps today counts as today's signal.
        event = {"startDate": "2026-12-20", "endDate": "2026-12-25"}
        self.assertEqual(
            find_latest_data_date(today, [event], [{"startDate": "2026-12-23"}], []),
            "2026-12-24",
        )
        # Nothing at all -> today.
        self.assertEqual(find_latest_data_date(today, [], [], []), "2026-12-24")
        # Data older than the lookback window is ignored.
        self.assertEqual(
            find_latest_data_date(
                today,
                [],
                [{"startDate": "2026-10-01"}],
                [],
                lookback_days=30,
            ),
            "2026-12-24",
        )

    def test_weekly_stats(self):
        today = date(2026, 12, 24)  # Thursday
        activities = [
            {"startDate": "2026-12-21", "trainingLoad": 42, "durationSecs": 3600, "distanceMeters": 25000},
            {"startDate": "2026-12-23", "trainingLoad": 100, "durationSecs": 4000, "distanceMeters": 30000},
            {"startDate": "2026-12-15", "trainingLoad": 50, "durationSecs": 3000, "distanceMeters": 20000},
        ]
        weekly = build_weekly(today, activities)
        self.assertEqual(weekly["current"]["start"], "2026-12-21")
        self.assertEqual(weekly["current"]["end"], "2026-12-24")
        self.assertEqual(weekly["current"]["load"], 142.0)
        self.assertEqual(weekly["previous"]["load"], 50.0)
        self.assertEqual(weekly["previousSamePeriod"]["load"], 50.0)
        self.assertEqual(weekly["changePct"]["load"], 184.0)
        self.assertEqual(weekly["daysElapsed"], 4)

    def test_planning_without_wellness_is_safe(self):
        today = date(2026, 12, 24)
        planning = build_planning(
            today,
            30,
            {"name": "运动员", "ftp": 248},
            [],
            [],
            [],
        )
        self.assertEqual(len(planning["series"]), 30)
        self.assertIsNone(planning["current"]["ctl"])
        self.assertEqual(planning["alerts"], [])
        self.assertEqual(planning["goalEvents"], [])
        self.assertEqual(planning["form"]["zone"], "unknown")


class StorageTests(unittest.TestCase):
    def test_review_and_goal_lifecycle(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = LocalStore(Path(temp_dir))
            self.assertTrue((Path(temp_dir) / "reviews.json").exists())
            self.assertTrue((Path(temp_dir) / "goals.json").exists())

            empty = store.get_review("2099-01-02")
            self.assertIsNone(empty["updatedAt"])
            saved = store.save_review(
                "2099-01-02",
                {
                    "ratings": {"rpe": 4, "fatigue": 3, "mood": 5},
                    "highlights": "亮点",
                    "issues": "问题",
                    "adjustments": "调整",
                },
            )
            self.assertEqual(saved["ratings"]["rpe"], 4)
            self.assertEqual(saved["highlights"], "亮点")
            self.assertIsNotNone(saved["updatedAt"])
            self.assertEqual(store.get_review("2099-01-02")["issues"], "问题")
            self.assertTrue(store.delete_review("2099-01-02"))
            self.assertIsNone(store.get_review("2099-01-02")["updatedAt"])

            goal = store.create_goal(
                {
                    "name": "测试目标",
                    "eventDate": "2099-05-01",
                    "priority": "A",
                    "targetFtp": 280,
                    "targetPaceSecs": 270,
                    "targetCtl": 75,
                    "weeklyHours": 8,
                    "weeklyLoad": 450,
                    "notes": "备注",
                }
            )
            self.assertTrue(goal["id"].startswith("g_"))
            updated = store.update_goal(goal["id"], {**goal, "name": "改名", "priority": "B"})
            self.assertEqual(updated["name"], "改名")
            self.assertEqual(updated["priority"], "B")
            self.assertEqual(len(store.list_goals()), 1)
            store.delete_goal(goal["id"])
            self.assertEqual(store.list_goals(), [])
            with self.assertRaises(AppError):
                store.delete_goal(goal["id"])

    def test_corrupt_data_file_is_quarantined(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "goals.json"
            path.write_text("{not valid json", encoding="utf-8")
            store = LocalStore(Path(temp_dir))
            self.assertEqual(store.list_goals(), [])
            backups = list(Path(temp_dir).glob("goals.json.corrupt-*.bak"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["goals"], [])

    def test_data_file_with_utf8_bom_is_readable(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "goals.json"
            payload = {"version": 1, "goals": [{"id": "g_1", "name": "BOM 测试"}]}
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8-sig")
            store = LocalStore(Path(temp_dir))
            goals = store.list_goals()
            self.assertEqual(len(goals), 1)
            self.assertEqual(goals[0]["name"], "BOM 测试")
            self.assertEqual(list(Path(temp_dir).glob("*.bak")), [])


if __name__ == "__main__":
    unittest.main()
