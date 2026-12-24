"""Async intervals.icu API client with Basic Auth and friendly errors."""

from __future__ import annotations

import hashlib
import logging
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import quote

import httpx

from .config import (
    Settings,
    get_settings,
    is_valid_api_base,
    is_valid_api_key,
    is_valid_athlete_id,
)
from .errors import AppError

logger = logging.getLogger("buildup.intervals")

USER_AGENT = "BUILDUP/1.0 (local intervals.icu training review)"
ATHLETE_CACHE_TTL_SECONDS = 180


class IntervalsClient:
    def __init__(
        self,
        http: httpx.AsyncClient,
        settings_provider: Callable[[], Settings] = get_settings,
    ) -> None:
        self._http = http
        self._settings_provider = settings_provider
        self._athlete_cache: dict[tuple[str, str, str], tuple[float, Any]] = {}

    def clear_cache(self) -> None:
        self._athlete_cache.clear()

    def _resolve_settings(self, settings: Settings | None = None) -> Settings:
        current = settings or self._settings_provider()
        if not current.api_key:
            raise AppError(
                503,
                "not_configured",
                "尚未配置 intervals.icu API Key，请点击右上角「设置」完成连接。",
            )
        if not is_valid_api_key(current.api_key):
            raise AppError(
                503,
                "invalid_config",
                "API Key 格式不正确，请打开「设置」重新填写。",
            )
        if not is_valid_athlete_id(current.athlete_id):
            raise AppError(
                503,
                "invalid_config",
                "Athlete ID 格式不正确，请填写 0 或类似 i12345 的 ID。",
            )
        if not is_valid_api_base(current.api_base):
            raise AppError(
                503,
                "invalid_config",
                "API Base 地址格式不正确，请检查「设置」中的高级选项。",
            )
        return current

    def _cache_key(self, settings: Settings) -> tuple[str, str, str]:
        key_digest = hashlib.sha256(settings.api_key.encode("utf-8")).hexdigest()[:16]
        return (settings.api_base, settings.athlete_id, key_digest)

    async def _request(
        self,
        method: str,
        path: str,
        params: dict[str, str] | None = None,
        *,
        json_body: Any | None = None,
        settings: Settings | None = None,
    ) -> Any:
        active = self._resolve_settings(settings)
        url = f"{active.api_base.rstrip('/')}{path}"
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        try:
            response = await self._http.request(
                method,
                url,
                params=params,
                json=json_body,
                auth=httpx.BasicAuth("API_KEY", active.api_key),
                headers=headers,
                timeout=httpx.Timeout(22.0, connect=8.0),
            )
        except httpx.TimeoutException as exc:
            raise AppError(
                504,
                "upstream_timeout",
                "连接 intervals.icu 超时，请检查网络或稍后重试。",
            ) from exc
        except httpx.HTTPError as exc:
            logger.warning("intervals.icu transport error: %s", type(exc).__name__)
            raise AppError(
                502,
                "upstream_unreachable",
                "无法连接 intervals.icu，请检查网络连接或稍后重试。",
            ) from exc

        status = response.status_code
        if status in (401, 403):
            logger.warning("intervals.icu auth failure: status=%s path=%s", status, path)
            raise AppError(
                401,
                "upstream_auth",
                "intervals.icu 拒绝了请求：请检查 API Key 是否有效，以及 Athlete ID 是否有访问权限。",
            )
        if status == 404:
            logger.warning("intervals.icu not found: path=%s", path)
            raise AppError(
                404,
                "upstream_not_found",
                "未找到对应数据，请检查 Athlete ID（默认 0 表示当前 API Key 所属运动员）。",
            )
        if status == 429:
            logger.warning("intervals.icu rate limited: path=%s", path)
            raise AppError(
                429,
                "rate_limited",
                "intervals.icu 请求过于频繁，请稍等片刻再试。",
            )
        if status >= 500:
            logger.warning("intervals.icu server error: status=%s path=%s", status, path)
            raise AppError(
                502,
                "upstream_error",
                f"intervals.icu 服务暂时不可用（HTTP {status}），请稍后重试。",
            )
        if status == 422:
            detail = self._upstream_message(response)
            raise AppError(
                502,
                "upstream_rejected",
                "intervals.icu 无法处理本次请求，请检查日期范围或 Athlete ID。"
                + (f"（{detail}）" if detail else ""),
            )
        if status >= 400:
            logger.warning("intervals.icu client error: status=%s path=%s", status, path)
            detail = self._upstream_message(response)
            raise AppError(
                502,
                "upstream_error",
                f"intervals.icu 返回错误（HTTP {status}），请稍后重试。"
                + (f"（{detail}）" if detail else ""),
            )
        try:
            return response.json()
        except ValueError as exc:
            logger.warning("intervals.icu returned non-JSON: path=%s", path)
            raise AppError(
                502,
                "upstream_invalid_response",
                "intervals.icu 返回了无法解析的内容，请稍后重试。",
            ) from exc

    @staticmethod
    def _upstream_message(response: httpx.Response) -> str:
        """Best-effort upstream error detail for local diagnostics (never secrets)."""
        try:
            data = response.json()
        except ValueError:
            return ""
        if not isinstance(data, dict):
            return ""
        for key in ("message", "detail", "error"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()[:180]
        return ""

    async def _get(
        self,
        path: str,
        params: dict[str, str] | None = None,
        *,
        settings: Settings | None = None,
    ) -> Any:
        return await self._request("GET", path, params, settings=settings)

    async def fetch_athlete(
        self,
        *,
        force: bool = False,
        settings: Settings | None = None,
    ) -> Any:
        if settings is not None:
            active = self._resolve_settings(settings)
            return await self._get(
                f"/athlete/{quote(active.athlete_id, safe='')}",
                settings=active,
            )
        active = self._resolve_settings()
        cache_key = self._cache_key(active)
        if not force:
            cached = self._athlete_cache.get(cache_key)
            if cached and time.monotonic() - cached[0] < ATHLETE_CACHE_TTL_SECONDS:
                return cached[1]
        raw = await self._get(f"/athlete/{quote(active.athlete_id, safe='')}", settings=active)
        self._athlete_cache[cache_key] = (time.monotonic(), raw)
        return raw

    async def _list(
        self,
        path: str,
        oldest: str,
        newest: str,
    ) -> list[dict]:
        active = self._resolve_settings()
        data = await self._get(
            f"/athlete/{quote(active.athlete_id, safe='')}/{path}",
            {"oldest": oldest, "newest": newest},
            settings=active,
        )
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
        if isinstance(data, dict) and isinstance(data.get("data"), list):
            return [item for item in data["data"] if isinstance(item, dict)]
        return []

    async def fetch_activities(self, oldest: str, newest: str) -> list[dict]:
        return await self._list("activities", oldest, newest)

    async def fetch_wellness(self, oldest: str, newest: str) -> list[dict]:
        return await self._list("wellness", oldest, newest)

    async def fetch_events(self, oldest: str, newest: str) -> list[dict]:
        return await self._list("events", oldest, newest)

    async def create_event(self, event: dict[str, Any]) -> dict[str, Any]:
        """Create a planned calendar event in intervals.icu."""
        active = self._resolve_settings()
        data = await self._request(
            "POST",
            f"/athlete/{quote(active.athlete_id, safe='')}/events",
            {"upsertOnUid": "false"},
            json_body=event,
            settings=active,
        )
        if not isinstance(data, dict):
            raise AppError(
                502,
                "upstream_invalid_response",
                "intervals.icu 返回了无法解析的日程响应，请稍后重试。",
            )
        return data

    async def bulk_create_events(
        self,
        events: list[dict[str, Any]],
        *,
        upsert: bool = True,
    ) -> list[dict[str, Any]]:
        """Bulk create/update planned events using external_id upsert.

        Per intervals.icu's OpenAPI, `upsert` updates events with a matching
        external_id; `upsertOnUid` and `updatePlanApplied` are required query
        parameters but ignored for the external_id upsert path.
        """
        active = self._resolve_settings()
        data = await self._request(
            "POST",
            f"/athlete/{quote(active.athlete_id, safe='')}/events/bulk",
            {
                "upsert": "true" if upsert else "false",
                "upsertOnUid": "false",
                "updatePlanApplied": "false",
            },
            json_body=events,
            settings=active,
        )
        if not isinstance(data, list):
            raise AppError(
                502,
                "upstream_invalid_response",
                "intervals.icu 返回了无法解析的批量日程响应，请稍后重试。",
            )
        return [item for item in data if isinstance(item, dict)]

    async def test_connection(self, settings: Settings) -> tuple[dict, int]:
        started = time.perf_counter()
        raw = await self.fetch_athlete(settings=settings)
        elapsed_ms = max(0, int(round((time.perf_counter() - started) * 1000)))
        return raw if isinstance(raw, dict) else {}, elapsed_ms
