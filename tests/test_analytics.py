from __future__ import annotations

import pytest

from prime.analytics import AssetEnvelope, assess_condition


ENVELOPE = AssetEnvelope(rated_capacity_mw=100.0, rated_voltage_kv=220.0)


def assess(**overrides):
    values = {
        "temperature_c": 55.0,
        "vibration_mm_s": 1.0,
        "voltage_kv": 220.0,
        "load_mw": 50.0,
        "envelope": ENVELOPE,
    }
    values.update(overrides)
    return assess_condition(**values)


def test_healthy_operating_point_is_normal() -> None:
    result = assess()
    assert result.risk_index <= 5
    assert result.risk_level == "NORMAL"
    assert result.factors == []


def test_risk_index_is_bounded_and_increases_with_degradation() -> None:
    healthy = assess()
    degraded = assess(temperature_c=95, vibration_mm_s=7.5, voltage_kv=198, load_mw=110)
    extreme = assess(temperature_c=200, vibration_mm_s=40, voltage_kv=0, load_mw=500)
    assert healthy.risk_index < degraded.risk_index <= extreme.risk_index
    assert 0 <= extreme.risk_index <= 100
    assert degraded.risk_level in {"HIGH", "CRITICAL"}


def test_assessment_exposes_explainable_contributing_factors() -> None:
    result = assess(temperature_c=90, vibration_mm_s=8)
    keys = {factor["key"] for factor in result.factors}
    assert "temperature" in keys
    assert "vibration" in keys
    assert all("evidence" in factor and "component_score" in factor for factor in result.factors)


@pytest.mark.parametrize(
    "overrides",
    [
        {"temperature_c": -1},
        {"vibration_mm_s": -0.1},
        {"voltage_kv": -1},
        {"load_mw": -1},
    ],
)
def test_negative_measurements_are_rejected(overrides) -> None:
    with pytest.raises(ValueError):
        assess(**overrides)


def test_invalid_asset_envelope_is_rejected() -> None:
    with pytest.raises(ValueError, match="ratings must be positive"):
        assess_condition(
            temperature_c=70,
            vibration_mm_s=1,
            voltage_kv=220,
            load_mw=50,
            envelope=AssetEnvelope(0, 220),
        )


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_measurements_are_rejected(value: float) -> None:
    with pytest.raises(ValueError, match="finite numbers"):
        assess(temperature_c=value)
