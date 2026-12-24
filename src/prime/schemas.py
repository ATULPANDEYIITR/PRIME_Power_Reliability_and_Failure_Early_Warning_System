"""Validated API request and response schemas."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AssetCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    asset_id: str = Field(min_length=3, max_length=48, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$")
    name: str = Field(min_length=2, max_length=100)
    site: str = Field(min_length=2, max_length=100)
    asset_type: Literal["Transformer", "Generator", "Turbine", "Inverter", "Feeder", "Switchgear"]
    rated_capacity_mw: float = Field(gt=0, le=5000, allow_inf_nan=False)
    rated_voltage_kv: float = Field(gt=0, le=1000, allow_inf_nan=False)


class TelemetryCreate(BaseModel):
    asset_id: str = Field(min_length=3, max_length=48, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$")
    temperature_c: float = Field(ge=0, le=250, allow_inf_nan=False)
    vibration_mm_s: float = Field(ge=0, le=100, allow_inf_nan=False)
    voltage_kv: float = Field(ge=0, le=1000, allow_inf_nan=False)
    load_mw: float = Field(ge=0, le=5000, allow_inf_nan=False)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @field_validator("timestamp")
    @classmethod
    def require_aware_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must include a timezone offset")
        return value.astimezone(timezone.utc)


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str


class TelemetryResponse(BaseModel):
    accepted: bool
    telemetry_id: int
    asset_id: str
    risk_index: int
    risk_level: str
    components: dict[str, float]
    factors: list[dict]
    recommendation: str
