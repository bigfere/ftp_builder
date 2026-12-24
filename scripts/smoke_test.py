"""End-to-end smoke test for a running BUILDUP instance.

Usage:
    python scripts/smoke_test.py --base-url http://127.0.0.1:8000

The script is safe to run against your real local instance: it uses a far-future
review date and removes every review/goal it creates. It checks the unconfigured
path when no API key is set, and the full connected path when credentials exist.
"""

from __future__ import annotations

import argparse
import sys
import uuid
from datetime import date, timedelta

import httpx

TEST_REVIEW_DATE = "2099-12-31"
ATHLETE_KEYS = {
    "id",
    "name",
    "timezone",
    "sex",
    "weight",
    "restingHR",
    "ftp",
    "indoorFtp",
    "lthr",
    "maxHr",
    "thresholdPaceSecs",
    "powerZones",
    "powerZoneNames",
    "hrZones",
    "hrZoneNames",
    "cyclingTypes",
    "runningTypes",
}


class Checker:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.client = httpx.Client(base_url=self.base_url, timeout=35.0)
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

    def get(self, path: str, **kwargs):
        return self.client.get(path, **kwargs)

    def put(self, path: str, **kwargs):
        return self.client.put(path, **kwargs)

    def post(self, path: str, **kwargs):
        return self.client.post(path, **kwargs)

    def delete(self, path: str, **kwargs):
        return self.client.delete(path, **kwargs)

    def error_code(self, response) -> str:
        try:
            return response.json()["error"]["code"]
        except Exception:
            return ""


def main() -> int:
    parser = argparse.ArgumentParser(description="BUILDUP smoke test")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="running app URL")
    args = parser.parse_args()
    c = Checker(args.base_url)
    review_created = False
    goal_id: str | None = None

    print(f"\nBUILDUP smoke test → {args.base_url}\n")

    try:
        # Static shell & assets.
        print("[static]")
        r = c.get("/")
        c.check("index returns HTML", r.status_code == 200 and "BUILDUP" in r.text, r.status_code)
        for asset in (
            "/static/css/styles.css",
            "/static/js/app.js",
            "/static/js/daily.js",
            "/static/js/goals.js",
            "/static/js/coach.js",
            "/static/js/coach-ui.js",
            "/static/js/charts.js",
            "/static/vendor/chart.umd.min.js",
            "/static/fonts/manrope-400.woff2",
            "/favicon.svg",
        ):
            r = c.get(asset)
            c.check(f"asset {asset}", r.status_code == 200 and len(r.content) > 0, r.status_code)

        # Health & config status.
        print("[health & status]")
        r = c.get("/api/health")
        c.check("health", r.status_code == 200 and r.json().get("ok") is True, r.status_code)
        r = c.get("/api/status")
        status = r.json()
        c.check("status", r.status_code == 200 and "configured" in status, r.text[:200])
        c.check(
            "status does not expose raw key",
            "apiKey" not in status and "api_key" not in status,
            list(status.keys()),
        )
        c.check(
            "status has expected fields",
            all(k in status for k in ("configured", "athleteId", "apiBase", "apiKeySet")),
            list(status.keys()),
        )

        configured = bool(status.get("configured"))

        # API error envelope.
        print("[api error envelope]")
        r = c.get("/api/does-not-exist")
        c.check(
            "unknown API path is JSON 404",
            r.status_code == 404 and c.error_code(r) == "not_found",
            r.text[:200],
        )
        r = c.get("/api/day", params={"date": "not-a-date"})
        c.check(
            "invalid date is 400",
            r.status_code == 400 and c.error_code(r) == "invalid_date",
            r.text[:200],
        )

        today = date.today()
        if configured:
            print("[intervals.icu proxy / connected path]")
            r = c.get("/api/athlete")
            athlete = r.json().get("athlete", {})
            c.check("athlete", r.status_code == 200 and bool(athlete.get("name")), r.text[:200])
            c.check(
                "athlete response is whitelisted",
                set(athlete.keys()) <= ATHLETE_KEYS
                and "icu_api_key" not in r.text
                and "email" not in athlete
                and "icu_api_key" not in athlete,
                sorted(athlete.keys()),
            )

            r = c.get("/api/day", params={"today": today.isoformat()})
            day = r.json()
            c.check(
                "day auto-loads a date",
                r.status_code == 200 and bool(day.get("date")),
                r.text[:200],
            )
            c.check(
                "day payload shape",
                all(k in day for k in ("activities", "events", "totals", "form", "athlete", "planSource", "coachPlan", "mobilityPlans")),
                list(day.keys()),
            )
            c.check(
                "day does not leak secrets",
                "icu_api_key" not in r.text,
            )
            r = c.get("/api/activities", params={"oldest": (today - timedelta(days=6)).isoformat(), "newest": today.isoformat()})
            activities = r.json().get("activities", [])
            c.check("activities list", r.status_code == 200 and isinstance(activities, list), r.text[:200])
            r = c.get("/api/wellness", params={"oldest": (today - timedelta(days=6)).isoformat(), "newest": today.isoformat()})
            wellness = r.json().get("wellness", [])
            c.check("wellness list", r.status_code == 200 and isinstance(wellness, list), r.text[:200])
            r = c.get("/api/events", params={"oldest": today.isoformat(), "newest": (today + timedelta(days=30)).isoformat()})
            events = r.json().get("events", [])
            c.check("events list", r.status_code == 200 and isinstance(events, list), r.text[:200])

            r = c.get("/api/planning", params={"days": 30, "today": today.isoformat()})
            planning = r.json()
            c.check(
                "planning 30d shape",
                r.status_code == 200
                and len(planning.get("series", [])) == 30
                and all(k in planning for k in ("current", "form", "alerts", "goalEvents", "weekly")),
                list(planning.keys()),
            )
            c.check(
                "planning does not leak secrets",
                "icu_api_key" not in r.text,
            )
            r = c.get("/api/planning", params={"days": 180, "today": today.isoformat()})
            c.check(
                "planning 180d",
                r.status_code == 200 and len(r.json().get("series", [])) == 180,
                r.status_code,
            )
            r = c.get("/api/planning", params={"days": 5})
            c.check("planning validates days", r.status_code == 422, r.status_code)

            print("[local coach]")
            r = c.get("/api/coach", params={"today": today.isoformat()})
            coach = r.json()
            coach_text = r.text
            doc = c.get("/coach-model")
            c.check(
                "model document is readable",
                doc.status_code == 200 and "BUILDUP 自行车 FTP 混合周期训练模型" in doc.text,
                doc.status_code,
            )
            c.check(
                "coach payload shape",
                r.status_code == 200
                and len(coach.get("schedule", [])) == 7
                and all(k in coach for k in ("profile", "ftp", "phase", "model", "inputs", "focus", "schedule", "strengthSessions", "weekly", "push", "alerts", "dataStatus")),
                r.text[:300],
            )
            c.check(
                "coach schedule has 7 days and 2 strength sessions",
                len(coach.get("schedule", [])) == 7 and len(coach.get("strengthSessions", [])) == 2,
                (len(coach.get("schedule", [])), len(coach.get("strengthSessions", []))),
            )
            c.check(
                "coach week plan is Monday–Sunday and focus is today",
                len(coach.get("schedule", [])) == 7
                and date.fromisoformat(coach["schedule"][0]["date"]).weekday() == 0
                and date.fromisoformat(coach["schedule"][-1]["date"]).weekday() == 6
                and coach.get("weekStart") == coach["schedule"][0]["date"]
                and coach.get("focus", {}).get("date") == today.isoformat(),
                (coach.get("weekStart"), coach.get("weekEnd"), coach.get("focus", {}).get("date")),
            )
            c.check(
                "coach does not leak secrets",
                "icu_api_key" not in coach_text and "lin.che@example.com" not in coach_text,
            )
            r = c.post(
                "/api/coach/push",
                json={"scope": "today", "today": today.isoformat(), "confirmed": False},
            )
            c.check(
                "push requires confirmation before any write",
                r.status_code == 400 and c.error_code(r) == "confirmation_required",
                r.text[:200],
            )
            r = c.put(
                f"/api/coach/strength/{today.isoformat()}",
                json={"routineId": "A", "completed": ["not-a-real-exercise"]},
            )
            c.check(
                "invalid strength exercise rejected without writing",
                r.status_code == 422 and c.error_code(r) == "invalid_exercise",
                r.text[:200],
            )
        else:
            print("[unconfigured path]")
            for path in ("/api/day", "/api/planning", "/api/athlete"):
                r = c.get(path)
                c.check(
                    f"{path} returns friendly 503",
                    r.status_code == 503 and c.error_code(r) == "not_configured",
                    f"{r.status_code} {r.text[:160]}",
                )
            r = c.get("/api/day", params={"date": "not-a-date"})
            c.check("invalid date is 400", r.status_code == 400, r.status_code)
            r = c.get("/api/coach", params={"today": today.isoformat()})
            offline = r.json()
            c.check(
                "coach works offline with local profile",
                r.status_code == 200
                and len(offline.get("schedule", [])) == 7
                and offline.get("dataStatus", {}).get("configured") is False,
                r.text[:250],
            )
            c.check(
                "offline coach does not leak secrets",
                "icu_api_key" not in r.text,
            )
            r = c.post(
                "/api/coach/push",
                json={"scope": "today", "today": today.isoformat(), "confirmed": True},
            )
            c.check(
                "offline push returns friendly 503",
                r.status_code == 503 and c.error_code(r) == "not_configured",
                r.text[:200],
            )

        # Local review persistence.
        print("[local review]")
        r = c.get(f"/api/reviews/{TEST_REVIEW_DATE}")
        c.check("empty review shape", r.status_code == 200 and "ratings" in r.json(), r.text[:200])
        payload = {
            "ratings": {"rpe": 4, "fatigue": 3, "mood": 5},
            "highlights": "smoke test highlights",
            "issues": "smoke test issues",
            "adjustments": "smoke test adjustments",
        }
        r = c.put(f"/api/reviews/{TEST_REVIEW_DATE}", json=payload)
        review = r.json()
        review_created = r.status_code == 200
        c.check(
            "save review",
            r.status_code == 200
            and review.get("ratings", {}).get("rpe") == 4
            and review.get("highlights") == "smoke test highlights"
            and review.get("updatedAt"),
            r.text[:250],
        )
        r = c.get(f"/api/reviews/{TEST_REVIEW_DATE}")
        c.check("read review", r.status_code == 200 and r.json().get("issues") == "smoke test issues")
        r = c.put(f"/api/reviews/{TEST_REVIEW_DATE}", json={"ratings": {"rpe": 9}})
        c.check("review validation", r.status_code == 422, r.status_code)

        # Local goal persistence.
        print("[long-term goals]")
        name = f"smoke-{uuid.uuid4().hex[:6]}"
        goal_payload = {
            "name": name,
            "eventDate": "2099-05-01",
            "priority": "A",
            "targetFtp": 280,
            "targetPaceSecs": 270,
            "targetCtl": 75,
            "weeklyHours": 8,
            "weeklyLoad": 450,
            "notes": "smoke test",
        }
        r = c.post("/api/goals", json=goal_payload)
        goal = r.json()
        goal_id = goal.get("id")
        c.check(
            "create goal",
            r.status_code == 201 and bool(goal_id) and goal.get("name") == name,
            r.text[:250],
        )
        r = c.put(f"/api/goals/{goal_id}", json={**goal_payload, "name": name + "-updated", "priority": "B"})
        c.check(
            "update goal",
            r.status_code == 200 and r.json().get("name") == name + "-updated" and r.json().get("priority") == "B",
            r.text[:250],
        )
        r = c.get("/api/goals")
        c.check("list goals", r.status_code == 200 and any(g.get("id") == goal_id for g in r.json().get("goals", [])))
        r = c.post("/api/goals", json={**goal_payload, "name": "invalid", "targetPaceSecs": 30})
        c.check("goal validation", r.status_code == 422, r.status_code)

        # Cleanup review before finishing so failures still leave the instance tidy.
        c.delete(f"/api/reviews/{TEST_REVIEW_DATE}")
        review_created = False
    finally:
        if goal_id:
            try:
                c.client.delete(f"/api/goals/{goal_id}")
            except Exception:
                pass
        if review_created:
            try:
                c.client.delete(f"/api/reviews/{TEST_REVIEW_DATE}")
            except Exception:
                pass
        c.client.close()

    print(f"\n{c.passed} passed, {c.failed} failed\n")
    return 0 if c.failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
