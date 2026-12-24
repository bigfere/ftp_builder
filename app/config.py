"""Configuration loading and safe local updates.

Precedence: process environment variables > project .env > defaults.
The Settings dialog writes to .env and also updates the current process env so
changes take effect immediately. Secrets are never returned to the browser.
"""

from __future__ import annotations

import os
import re
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from dotenv import dotenv_values

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
ENV_PATH = Path(os.environ.get("BUILDUP_ENV_FILE", str(BASE_DIR / ".env")))
DATA_DIR = Path(os.environ.get("BUILDUP_DATA_DIR", str(BASE_DIR / "data")))

DEFAULT_API_BASE = "https://intervals.icu/api/v1"
DEFAULT_ATHLETE_ID = "0"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000

ATHLETE_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_ENV_LINE_RE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")
_env_lock = threading.Lock()


@dataclass(frozen=True)
class Settings:
    api_key: str
    athlete_id: str
    api_base: str
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT


def _read_env_file() -> dict[str, str]:
    if not ENV_PATH.exists():
        return {}
    try:
        values = dotenv_values(str(ENV_PATH), encoding="utf-8-sig")
    except OSError:
        return {}
    return {k: v for k, v in values.items() if v is not None}


def _pick(name: str, file_values: dict[str, str], default: str = "") -> str:
    if name in os.environ:
        return os.environ[name]
    if name in file_values:
        return file_values[name]
    return default


def is_valid_athlete_id(value: str) -> bool:
    return bool(ATHLETE_ID_RE.fullmatch(value or ""))


def is_valid_api_base(value: str) -> bool:
    try:
        parsed = urlparse(value)
    except ValueError:
        return False
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def is_valid_api_key(value: str) -> bool:
    if not value or len(value) > 512:
        return False
    return not any(ord(ch) < 32 for ch in value)


def get_settings() -> Settings:
    file_values = _read_env_file()
    api_key = _pick("INTERVALS_API_KEY", file_values, "").strip()
    athlete_id = _pick("INTERVALS_ATHLETE_ID", file_values, DEFAULT_ATHLETE_ID).strip() or DEFAULT_ATHLETE_ID
    api_base = (
        _pick("INTERVALS_API_BASE", file_values, DEFAULT_API_BASE).strip() or DEFAULT_API_BASE
    ).rstrip("/")
    host = _pick("APP_HOST", file_values, DEFAULT_HOST).strip() or DEFAULT_HOST
    raw_port = _pick("APP_PORT", file_values, str(DEFAULT_PORT)).strip()
    try:
        port = int(raw_port)
        if not (1 <= port <= 65535):
            port = DEFAULT_PORT
    except ValueError:
        port = DEFAULT_PORT
    return Settings(api_key=api_key, athlete_id=athlete_id, api_base=api_base, host=host, port=port)


def mask_secret(secret: str) -> str:
    if not secret:
        return ""
    if len(secret) <= 4:
        return "••••"
    return "••••••••" + secret[-4:]


def public_status(settings: Settings | None = None) -> dict:
    settings = settings or get_settings()
    key_valid = is_valid_api_key(settings.api_key)
    athlete_valid = is_valid_athlete_id(settings.athlete_id)
    base_valid = is_valid_api_base(settings.api_base)
    config_error = None
    if settings.api_key and not key_valid:
        config_error = "API Key 格式不正确，请重新填写。"
    elif settings.api_key and not athlete_valid:
        config_error = "Athlete ID 格式不正确，请填写 0 或类似 i12345 的 ID。"
    elif settings.api_key and not base_valid:
        config_error = "API Base 地址格式不正确，请使用 http(s):// 开头的地址。"
    return {
        "configured": bool(settings.api_key) and key_valid and athlete_valid and base_valid,
        "apiKeySet": bool(settings.api_key),
        "apiKeyMasked": mask_secret(settings.api_key),
        "apiKeyValid": key_valid,
        "athleteId": settings.athlete_id,
        "athleteIdValid": athlete_valid,
        "apiBase": settings.api_base,
        "apiBaseValid": base_valid,
        "configError": config_error,
    }


def _format_env_value(value: str) -> str:
    if value == "":
        return ""
    if not re.search(r'[\s#"\']', value):
        return value
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def update_env_file(updates: dict[str, str]) -> None:
    """Persist updates in .env, preserving comments and unrelated keys."""
    if not updates:
        return
    with _env_lock:
        lines = ENV_PATH.read_text(encoding="utf-8-sig").splitlines() if ENV_PATH.exists() else []
        if not lines:
            lines = [
                "# BUILDUP local settings",
                "# Prefer editing through the in-app Settings dialog.",
                "",
            ]
        remaining = dict(updates)
        for index, line in enumerate(lines):
            match = _ENV_LINE_RE.match(line)
            if match and match.group(1) in remaining:
                key = match.group(1)
                lines[index] = f"{key}={_format_env_value(remaining.pop(key))}"
        if remaining:
            if lines and lines[-1].strip() != "":
                lines.append("")
            for key, value in remaining.items():
                lines.append(f"{key}={_format_env_value(value)}")
        ENV_PATH.parent.mkdir(parents=True, exist_ok=True)
        temp_path = ENV_PATH.with_name(f".{ENV_PATH.name}.{uuid.uuid4().hex[:8]}.tmp")
        temp_path.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")
        os.replace(temp_path, ENV_PATH)
        # Make the change effective for this process immediately.
        for key, value in updates.items():
            os.environ[key] = value
