#!/usr/bin/env python3
"""Export a self-contained BUILDUP.html snapshot that opens with a double-click.

The generated file embeds all frontend assets and a range of API responses, so
viewing works without the local service. Reviews, goals and strength check-ins
are saved in this browser's localStorage; live sync, coach re-planning and
calendar push intentionally require the local service.

Usage (with BUILDUP running locally, normally on port 8000):
    .\\.venv\\Scripts\\python.exe scripts\\export_standalone.py
    .\\.venv\\Scripts\\python.exe scripts\\export_standalone.py --days-back 60 --days-forward 21

Output: BUILDUP.html in the repository root (ignored by git; it contains the
configured account's data when exported from a connected instance).
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DEFAULT = ROOT / "BUILDUP.html"


def fetch_json(base_url: str, path: str, timeout: int = 60) -> dict | list:
    url = base_url.rstrip("/") + path
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:300]
        raise RuntimeError(f"GET {path} failed ({exc.code}): {body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"GET {path} failed: {exc.reason}. Start BUILDUP locally first "
            "(.\\.venv\\Scripts\\python.exe run.py --port 8000)."
        ) from exc


def fetch_optional(base_url: str, path: str) -> dict | None:
    try:
        value = fetch_json(base_url, path)
        return value if isinstance(value, dict) else None
    except RuntimeError:
        return None


def build_js_bundle() -> str:
    """Bundle static/js/app.js (with its modules) into one classic script."""
    # Use a relative output inside ROOT: esbuild on Windows handles this
    # reliably even when the project path contains spaces.
    outfile = ROOT / f".tmp_export_bundle_{os.getpid()}.js"
    npx = shutil.which("npx") or shutil.which("npx.cmd")
    if not npx:
        raise RuntimeError("npx not found. Install Node.js to rebuild the JS bundle once.")
    try:
        if os.name == "nt":
            cmdline = (
                "npx --yes esbuild static/js/app.js --bundle --format=iife "
                f"--target=es2020 --minify --outfile={outfile.name}"
            )
            args = ["cmd", "/c", cmdline]
        else:
            args = [
                npx,
                "--yes",
                "esbuild",
                str(ROOT / "static" / "js" / "app.js"),
                "--bundle",
                "--format=iife",
                "--target=es2020",
                "--minify",
                f"--outfile={outfile}",
            ]
        result = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if result.returncode != 0 or not outfile.exists():
            raise RuntimeError(
                "esbuild failed:\n" + (result.stderr or result.stdout or "unknown error")[:2000]
            )
        return outfile.read_text(encoding="utf-8")
    finally:
        outfile.unlink(missing_ok=True)


def inline_css() -> str:
    css = (ROOT / "static" / "css" / "styles.css").read_text(encoding="utf-8")
    for font in sorted((ROOT / "static" / "fonts").glob("*.woff2")):
        encoded = base64.b64encode(font.read_bytes()).decode("ascii")
        css = css.replace(
            f'url("/static/fonts/{font.name}")',
            f'url("data:font/woff2;base64,{encoded}")',
        )
    if "/static/fonts/" in css:
        raise RuntimeError("A font URL was not inlined; check static/css/styles.css.")
    css += """

/* ---- Standalone snapshot notice ------------------------------------------ */
.static-snapshot-bar {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  margin: 0 0 20px;
  padding: 11px 14px;
  border: 1px solid rgba(56, 189, 248, 0.35);
  border-radius: 13px;
  background: linear-gradient(100deg, rgba(56, 189, 248, 0.11), rgba(56, 189, 248, 0.035));
  color: var(--text-soft);
  font-size: 0.68rem;
  line-height: 1.7;
}
.static-snapshot-bar > .icon {
  width: 16px;
  height: 16px;
  flex: none;
  margin-top: 2px;
  color: var(--volt);
}
.static-snapshot-bar strong {
  color: var(--volt-strong);
  font-weight: 700;
}
.static-snapshot-bar code {
  padding: 1px 5px;
  border: 1px solid var(--line);
  border-radius: 5px;
  color: var(--text-soft);
  font-family: var(--font-mono);
  font-size: 0.92em;
  overflow-wrap: anywhere;
}
@media (max-width: 640px) {
  .static-snapshot-bar {
    margin-bottom: 16px;
    padding: 10px 11px;
    font-size: 0.64rem;
  }
}
"""
    return css


def build_notice(snapshot: dict) -> str:
    exported = str(snapshot.get("exportedAt") or "")[:16].replace("T", " ")
    return (
        '<div class="static-snapshot-bar" role="note">'
        '<svg class="icon" aria-hidden="true"><use href="#i-info"></use></svg>'
        "<div><strong>离线快照</strong> · 数据截至 "
        f"{snapshot.get('snapshotDate', '')}（导出于 {exported} UTC）。"
        "复盘、长线目标与力量打卡只保存在当前浏览器；修改画像重新排课、实时同步与日历推送需要启动本地服务。"
        "重建快照：<code>python scripts/export_standalone.py</code>（需本地 BUILDUP 运行）。"
        "</div></div>"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Export BUILDUP as a self-contained HTML snapshot")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="Running BUILDUP base URL")
    parser.add_argument("--out", default=str(OUT_DEFAULT), help="Output HTML path")
    parser.add_argument("--days-back", type=int, default=45, help="Days before snapshot date to embed")
    parser.add_argument("--days-forward", type=int, default=21, help="Days after snapshot date to embed")
    args = parser.parse_args()

    base_url = args.base_url.rstrip("/")
    print(f"Reading snapshot from {base_url} ...")
    healthy = fetch_optional(base_url, "/api/health")
    if not healthy:
        print("BUILDUP service is not reachable. Start it first:", file=sys.stderr)
        print("  .\\.venv\\Scripts\\python.exe run.py --port 8000", file=sys.stderr)
        return 1

    default_day = fetch_json(base_url, "/api/day")
    if not isinstance(default_day, dict) or not default_day.get("date"):
        raise RuntimeError("Unexpected /api/day response; cannot determine snapshot date.")
    anchor = date.fromisoformat(default_day["date"])
    start = anchor - timedelta(days=max(0, args.days_back))
    end = anchor + timedelta(days=max(0, args.days_forward))
    print(f"Snapshot date {anchor.isoformat()}; embedding {start.isoformat()} .. {end.isoformat()} ...")

    days: dict[str, dict] = {}
    reviews: dict[str, dict] = {}
    current = start
    while current <= end:
        iso = current.isoformat()
        if current == anchor:
            day = default_day
        else:
            day = fetch_json(
                base_url,
                f"/api/day?date={iso}&today={anchor.isoformat()}",
            )
        days[iso] = day
        review = fetch_optional(base_url, f"/api/reviews/{iso}")
        if review:
            reviews[iso] = review
        current += timedelta(days=1)

    goals_response = fetch_json(base_url, "/api/goals")
    goals = goals_response.get("goals", []) if isinstance(goals_response, dict) else []
    planning = {}
    for days_count in (30, 90, 180):
        planning[str(days_count)] = fetch_json(
            base_url, f"/api/planning?days={days_count}&today={anchor.isoformat()}"
        )
    coach = fetch_json(base_url, f"/api/coach?today={anchor.isoformat()}")
    status = fetch_json(base_url, "/api/status")
    if not isinstance(status, dict):
        status = {}
    # Never embed the real API key or its suffix in the exported file.
    status.update(
        {
            "configured": True,
            "apiKeySet": True,
            "apiKeyMasked": "静态快照",
            "configError": None,
        }
    )

    snapshot = {
        "snapshotDate": anchor.isoformat(),
        "rangeStart": start.isoformat(),
        "rangeEnd": end.isoformat(),
        "exportedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": status,
        "defaultDay": default_day,
        "days": days,
        "reviews": reviews,
        "goals": goals,
        "planning": planning,
        "coach": coach,
        "modelDoc": (ROOT / "COACH_MODEL.md").read_text(encoding="utf-8"),
    }

    print("Bundling frontend ...")
    bundle = build_js_bundle()
    css = inline_css()
    shim = (ROOT / "static" / "js" / "standalone-shim.js").read_text(encoding="utf-8")
    chart = (ROOT / "static" / "vendor" / "chart.umd.min.js").read_text(encoding="utf-8")
    favicon = base64.b64encode((ROOT / "static" / "favicon.svg").read_bytes()).decode("ascii")

    html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    html = re.sub(r'\s*<link rel="preload"[^>]*>', "", html)
    html = re.sub(r'\s*<link rel="icon"[^>]*>', "", html)
    html = re.sub(r'\s*<link rel="stylesheet" href="/static/css/styles.css">', "", html)
    html = re.sub(r'\s*<script src="/static/vendor/chart.umd.min.js" defer></script>', "", html)
    html = re.sub(r'\s*<script type="module" src="/static/js/app.js"></script>', "", html)
    head_payload = (
        f'<link rel="icon" href="data:image/svg+xml;base64,{favicon}">\n'
        f"<style>\n{css}\n</style>\n"
    )
    html = html.replace("</head>", head_payload + "</head>", 1)
    html = html.replace("<main class=\"content\">", "<main class=\"content\">\n" + build_notice(snapshot), 1)

    def js_safe(value: str) -> str:
        return value.replace("</script", "<\\/script")

    snapshot_json = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    scripts = (
        f"<script>window.__BUILDUP_STATIC__ = {snapshot_json};</script>\n"
        f"<script>{js_safe(chart)}</script>\n"
        f"<script>{js_safe(shim)}</script>\n"
        f"<script>{js_safe(bundle)}</script>\n"
    )
    html = html.replace("</body>", scripts + "</body>", 1)

    out_path = Path(args.out)
    if not out_path.is_absolute():
        out_path = ROOT / out_path
    out_path.write_text(html, encoding="utf-8")
    print(f"Wrote {out_path} ({out_path.stat().st_size / 1024 / 1024:.2f} MiB)")
    print(f"Embedded {len(days)} days and {len(reviews)} reviews; open this file directly in a browser.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"Export failed: {exc}", file=sys.stderr)
        sys.exit(1)
