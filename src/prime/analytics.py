"""Transparent, deterministic condition scoring for power assets.

The score is a rule-based risk index, not a calibrated failure probability.
Thresholds are intentionally explicit so operators can audit and tune them.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any


@dataclass(frozen=True, slots=True)
class AssetEnvelope:
    rated_capacity_mw: float
    rated_voltage_kv: float


@dataclass(frozen=True, slots=True)
class RiskAssessment:
    risk_index: int
    risk_level: str
    components: dict[str, float]
    factors: list[dict[str, Any]]
    recommendation: str


def _clamp(value: float, lower: float = 0.0, upper: float = 100.0) -> float:
    return max(lower, min(upper, value))


def assess_condition(
    *,
    temperature_c: float,
    vibration_mm_s: float,
    voltage_kv: float,
    load_mw: float,
    envelope: AssetEnvelope,
) -> RiskAssessment:
    """Calculate a 0-100 risk index from four operational indicators."""
    values = (
        temperature_c, vibration_mm_s, voltage_kv, load_mw,
        envelope.rated_capacity_mw, envelope.rated_voltage_kv,
    )
    if not all(math.isfinite(value) for value in values):
        raise ValueError("Telemetry values and asset ratings must be finite numbers")
    if envelope.rated_capacity_mw <= 0 or envelope.rated_voltage_kv <= 0:
        raise ValueError("Asset ratings must be positive")
    if min(temperature_c, vibration_mm_s, voltage_kv, load_mw) < 0:
        raise ValueError("Telemetry values cannot be negative")

    # The component curves deliberately saturate at 100 rather than extrapolating.
    components = {
        "temperature": _clamp((temperature_c - 60.0) / 40.0 * 100.0),
        "vibration": _clamp(vibration_mm_s / 10.0 * 100.0),
        "voltage_deviation": _clamp(
            abs(voltage_kv - envelope.rated_voltage_kv)
            / envelope.rated_voltage_kv
            / 0.12
            * 100.0
        ),
        "load": _clamp((load_mw / envelope.rated_capacity_mw - 0.75) / 0.45 * 100.0),
    }
    weights = {
        "temperature": 0.30,
        "vibration": 0.30,
        "voltage_deviation": 0.20,
        "load": 0.20,
    }
    risk_index = round(sum(components[key] * weights[key] for key in weights))
    if risk_index >= 75:
        risk_level = "CRITICAL"
        recommendation = "Dispatch an inspection team and assess controlled load reduction."
    elif risk_index >= 50:
        risk_level = "HIGH"
        recommendation = "Prioritise maintenance review and increase monitoring frequency."
    elif risk_index >= 25:
        risk_level = "WATCH"
        recommendation = "Review operating conditions and monitor for deterioration."
    else:
        risk_level = "NORMAL"
        recommendation = "Continue routine monitoring."

    labels = {
        "temperature": ("Elevated temperature", f"{temperature_c:.1f} °C measured"),
        "vibration": ("Elevated vibration", f"{vibration_mm_s:.2f} mm/s measured"),
        "voltage_deviation": (
            "Voltage deviation",
            f"{abs(voltage_kv - envelope.rated_voltage_kv) / envelope.rated_voltage_kv * 100:.1f}% from rated voltage",
        ),
        "load": ("High operating load", f"{load_mw / envelope.rated_capacity_mw * 100:.1f}% of rated capacity"),
    }
    factors = [
        {
            "key": key,
            "label": labels[key][0],
            "evidence": labels[key][1],
            "component_score": round(components[key]),
            "weight": weights[key],
        }
        for key in weights
        if components[key] >= 25
    ]
    factors.sort(key=lambda item: item["component_score"], reverse=True)
    return RiskAssessment(
        risk_index=risk_index,
        risk_level=risk_level,
        components={key: round(value, 1) for key, value in components.items()},
        factors=factors,
        recommendation=recommendation,
    )
