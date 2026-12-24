"""One-command local demo with realistic sample data (no intervals.icu key needed).

It starts the bundled mock intervals.icu server and the BUILDUP app together.
Demo credentials and data are isolated from your real setup:
  - config writes go to .env.demo
  - notes and goals are stored under data/demo/

Usage:
    python scripts/demo.py
    python scripts/demo.py --port 8010 --open
"""

from __future__ import annotations

import argparse
import os
import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> None:
    parser = argparse.ArgumentParser(description="Run BUILDUP in local demo mode")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000, help="app port (default: 8000)")
    parser.add_argument("--mock-port", type=int, default=8765, help="mock upstream port")
    parser.add_argument(
        "--scenario",
        default="normal",
        choices=["normal", "coach", "fatigue", "lowctl"],
        help="mock scenario: normal | coach (no events today) | fatigue (TSB=-25) | lowctl",
    )
    parser.add_argument("--open", action="store_true", help="open the browser when ready")
    args = parser.parse_args()

    # These must be set before app.config is imported.
    os.environ["BUILDUP_ENV_FILE"] = str(ROOT / ".env.demo")
    os.environ["BUILDUP_DATA_DIR"] = str(ROOT / "data" / "demo")
    os.environ["INTERVALS_API_KEY"] = "demo-key"
    os.environ["INTERVALS_ATHLETE_ID"] = "0"
    os.environ["INTERVALS_API_BASE"] = f"http://127.0.0.1:{args.mock_port}/api/v1"

    from scripts.mock_intervals import DEFAULT_KEY, make_server

    try:
        mock_server = make_server(
            "127.0.0.1",
            args.mock_port,
            DEFAULT_KEY,
            scenario=args.scenario,
        )
    except OSError as exc:
        print(f"无法启动演示数据服务（端口 {args.mock_port} 被占用）：{exc}")
        raise SystemExit(1) from exc
    mock_thread = threading.Thread(target=mock_server.serve_forever, daemon=True)
    mock_thread.start()

    url = f"http://{args.host}:{args.port}"
    print("\n  BUILDUP  ·  DEMO MODE")
    print(f"  App      {url}")
    print(f"  Mock API http://127.0.0.1:{args.mock_port}/api/v1")
    print(f"  Scenario {args.scenario}")
    print("  Demo data is stored in data/demo/ and does not touch your real data or .env.")
    print("  Press Ctrl+C to stop.\n")

    if args.open:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()

    import uvicorn

    try:
        uvicorn.run(
            "app.main:app",
            host=args.host,
            port=args.port,
            log_level="info",
            access_log=False,
        )
    except OSError as exc:
        print(f"无法启动应用（端口 {args.port} 被占用）：{exc}")
        raise SystemExit(1) from exc
    finally:
        mock_server.shutdown()
        mock_server.server_close()
        time.sleep(0.1)


if __name__ == "__main__":
    main()
