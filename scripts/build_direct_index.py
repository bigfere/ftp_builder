#!/usr/bin/env python3
"""Build the pure-frontend, direct-API index.html.

The generated root index.html opens via file:// (double-click) and has no local
backend dependency:
- local JS/CSS/fonts/Chart.js/Python logic are inlined;
- the browser talks directly to intervals.icu with Basic auth;
- reviews/goals/coach state live in localStorage;
- the existing Python coach/analytics model runs in Pyodide (CDN, first use).

Usage:
    .\\.venv\\Scripts\\python.exe scripts\\build_direct_index.py
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "index.html"

PY_FILES = [
    "app/__init__.py",
    "app/errors.py",
    "app/normalize.py",
    "app/analytics.py",
    "app/coach.py",
    "app/storage.py",
    "app/coach_service.py",
    "app/direct_bridge.py",
]


def build_js_bundle() -> str:
    outfile = ROOT / f".tmp_direct_bundle_{os.getpid()}.js"
    npx = shutil.which("npx") or shutil.which("npx.cmd")
    if not npx:
        raise RuntimeError("npx not found. Install Node.js to build the frontend bundle.")
    try:
        if os.name == "nt":
            cmdline = (
                "npx --yes esbuild static/js/app.js --bundle --format=iife "
                f"--target=es2020 --minify --outfile={outfile.name} "
                "--alias:buildup-api=./static/js/api-direct.js"
            )
            args = ["cmd", "/c", cmdline]
        else:
            args = [
                npx,
                "--yes",
                "esbuild",
                str(ROOT / "static/js/app.js"),
                "--bundle",
                "--format=iife",
                "--target=es2020",
                "--minify",
                "--alias:buildup-api=./static/js/api-direct.js",
                f"--outfile={outfile}",
            ]
        result = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if result.returncode != 0 or not outfile.exists():
            raise RuntimeError("esbuild failed:\n" + (result.stderr or result.stdout or "unknown error")[:2000])
        return outfile.read_text(encoding="utf-8")
    finally:
        outfile.unlink(missing_ok=True)


def inline_css() -> str:
    css = (ROOT / "static/css/styles.css").read_text(encoding="utf-8")
    for font in sorted((ROOT / "static/fonts").glob("*.woff2")):
        encoded = base64.b64encode(font.read_bytes()).decode("ascii")
        css = css.replace(
            f'url("/static/fonts/{font.name}")',
            f'url("data:font/woff2;base64,{encoded}")',
        )
    if "/static/fonts/" in css:
        raise RuntimeError("A font URL was not inlined; check static/css/styles.css.")
    return css


def main() -> int:
    print("Bundling direct frontend ...")
    bundle = build_js_bundle()
    css = inline_css()
    chart = (ROOT / "static/vendor/chart.umd.min.js").read_text(encoding="utf-8")
    favicon = base64.b64encode((ROOT / "static/favicon.svg").read_bytes()).decode("ascii")
    model_doc = (ROOT / "COACH_MODEL.md").read_text(encoding="utf-8")
    py_sources = {name: (ROOT / name).read_text(encoding="utf-8") for name in PY_FILES}

    html = (ROOT / "static/index.html").read_text(encoding="utf-8")
    html = re.sub(r'\s*<link rel="preload"[^>]*>', "", html)
    html = re.sub(r'\s*<link rel="icon"[^>]*>', "", html)
    html = re.sub(r'\s*<link rel="stylesheet" href="/static/css/styles.css">', "", html)
    html = re.sub(r'\s*<script src="/static/vendor/chart.umd.min.js" defer></script>', "", html)
    html = re.sub(r'\s*<script type="importmap">.*?</script>', "", html, flags=re.S)
    html = re.sub(r'\s*<script type="module" src="/static/js/app.js"></script>', "", html)

    head_payload = (
        f'<link rel="icon" href="data:image/svg+xml;base64,{favicon}">\n'
        f"<style>\n{css}\n</style>\n"
    )
    html = html.replace("</head>", head_payload + "</head>", 1)

    def js_safe(value: str) -> str:
        return value.replace("</script", "<\\/script")

    payloads = (
        "<script>\n"
        "window.__BUILDUP_DIRECT__ = true;\n"
        f"window.__BUILDUP_MODEL_DOC__ = {js_safe(json.dumps(model_doc, ensure_ascii=False))};\n"
        f"window.__BUILDUP_PY_SOURCES__ = {js_safe(json.dumps(py_sources, ensure_ascii=False))};\n"
        "</script>\n"
    )
    scripts = (
        payloads
        + f"<script>{js_safe(chart)}</script>\n"
        + f"<script>{js_safe(bundle)}</script>\n"
    )
    html = html.replace("</body>", scripts + "</body>", 1)

    if "/static/" in html:
        raise RuntimeError("Generated index.html still references /static/ absolute paths.")

    OUT.write_text(html, encoding="utf-8")
    print(f"Wrote {OUT} ({OUT.stat().st_size / 1024 / 1024:.2f} MiB)")
    print("Direct mode: open index.html by double-click; Pyodide CDN loads the local coach engine.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"Build failed: {exc}", file=sys.stderr)
        sys.exit(1)
