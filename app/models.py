"""Request payload models with validation."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    api_key: str | None = Field(default=None, max_length=512)
    athlete_id: str | None = Field(default=None, max_length=64)
    api_base: str | None = Field(default=None, max_length=300)
    clear_api_key: bool = False


class ConnectionTestPayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    api_key: str | None = Field(default=None, max_length=512)
    athlete_id: str | None = Field(default=None, max_length=64)
    api_base: str | None = Field(default=None, max_length=300)


class ReviewRatings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    rpe: int | None = Field(default=None, ge=1, le=5)
    fatigue: int | None = Field(default=None, ge=1, le=5)
    mood: int | None = Field(default=None, ge=1, le=5)


class ReviewPayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    ratings: ReviewRatings = Field(default_factory=ReviewRatings)
    highlights: str = Field(default="", max_length=4000)
    issues: str = Field(default="", max_length=4000)
    adjustments: str = Field(default="", max_length=4000)


class GoalPayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    name: str = Field(min_length=1, max_length=80)
    eventDate: str
    priority: Literal["A", "B", "C"] = "B"
    targetFtp: float | None = Field(default=None, ge=50, le=1000)
    targetPaceSecs: int | None = Field(default=None, ge=120, le=1200)
    targetCtl: float | None = Field(default=None, ge=0, le=200)
    weeklyHours: float | None = Field(default=None, ge=0.5, le=80)
    weeklyLoad: float | None = Field(default=None, ge=10, le=10000)
    notes: str = Field(default="", max_length=800)

    @field_validator("eventDate")
    @classmethod
    def _valid_event_date(cls, value: str) -> str:
        try:
            date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("目标日期格式应为 YYYY-MM-DD") from exc
        return value


class CoachProfilePayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    ftpOverride: float | None = Field(default=None, ge=100, le=600)
    targetFtp: float | None = Field(default=None, ge=100, le=600)
    targetEventDate: str | None = None
    targetEventName: str = Field(default="", max_length=80)
    phaseMode: Literal["auto", "manual"] = "auto"
    manualPhase: Literal["base", "build", "peak", "recovery"] | None = None
    availability: list[int] = Field(min_length=7, max_length=7)
    cycleAnchorDate: str | None = None

    @field_validator("targetEventDate", "cycleAnchorDate")
    @classmethod
    def _valid_optional_date(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        try:
            date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("日期格式应为 YYYY-MM-DD") from exc
        return value

    @field_validator("availability")
    @classmethod
    def _valid_availability(cls, value: list[int]) -> list[int]:
        for minutes in value:
            if minutes == 0:
                continue
            if minutes < 20 or minutes > 360:
                raise ValueError("每天可支配分钟数必须为 0，或在 20–360 分钟之间")
        if sum(value) < 20:
            raise ValueError("每周至少需要一天可支配骑行时间（≥20 分钟）")
        return value

    @model_validator(mode="after")
    def _manual_phase_required(self):
        if self.phaseMode == "manual" and self.manualPhase is None:
            raise ValueError("手动阶段模式需要选择 Base / Build / Peak / Recovery")
        return self


class StrengthCheckinPayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    routineId: Literal["A", "B"]
    completed: list[str] = Field(default_factory=list, max_length=20)


class CoachPushPayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    scope: Literal["today", "week"] = "today"
    today: str | None = None
    confirmed: bool = False

    @field_validator("today")
    @classmethod
    def _valid_today(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        try:
            date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("today 格式应为 YYYY-MM-DD") from exc
        return value
