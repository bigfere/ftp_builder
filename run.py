"""Start the BUILDUP local server.

Usage:
    python run.py                 # http://127.0.0.1:8000
    python run.py --reload        # development auto-reload
    python run.py --port 8010
"""

from __future__ import annotations

import argparse

import uvicorn

from app.config import get_settings


def main() -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Start the BUILDUP training review server")
    parser.add_argument("--host", default=settings.host, help="bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=settings.port, help="port (default: 8000)")
    parser.add_argument("--reload", action="store_true", help="auto-reload on Python/static changes")
    args = parser.parse_args()
    print(f"\n  BUILDUP  ·  http://{args.host}:{args.port}\n")
    if args.reload:
        uvicorn.run(
            "app.main:app",
            host=args.host,
            port=args.port,
            reload=True,
            reload_dirs=["app", "static"],
        )
    else:
        uvicorn.run("app.main:app", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
