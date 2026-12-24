# Risk scoring methodology

## Intended meaning

The PRIME condition-risk index is an explainable operational screening score from 0 to 100. It ranks the current reading against a simple set of configurable reference curves. It is **not** a statistical probability of failure, a remaining-useful-life estimate, a prognostic model, or a substitute for relay protection, condition standards, or engineering judgment.

## Input signals

Each submitted reading contains:

- Temperature in degrees Celsius.
- Vibration velocity in mm/s.
- Measured voltage in kV.
- Operating load in MW.

Each registered asset supplies its rated voltage and capacity. Inputs must be finite, non-negative, and within API validation limits.

## Component normalisation

Each component is clipped to the closed interval 0–100:

```text
T = clip((temperature_c - 60) / 40 * 100, 0, 100)
V = clip(vibration_mm_s / 10 * 100, 0, 100)
D = clip(abs(voltage_kv - rated_voltage_kv) / rated_voltage_kv / 0.12 * 100, 0, 100)
L = clip((load_mw / rated_capacity_mw - 0.75) / 0.45 * 100, 0, 100)
```

The final index is:

```text
risk_index = round(0.30*T + 0.30*V + 0.20*D + 0.20*L)
```

All four weights sum to 1.0. The implementation returns the component scores and a list of factors whose individual component score is at least 25. Factor evidence includes measured values or deviations.

## Severity bands

| Index | Band | Application guidance |
|---:|---|---|
| 0–24 | NORMAL | Continue routine monitoring. |
| 25–49 | WATCH | Review operating conditions and monitor for deterioration. |
| 50–74 | HIGH | Prioritise maintenance review and increase monitoring frequency. |
| 75–100 | CRITICAL | Dispatch an inspection team and assess controlled load reduction. |

An active alert is generated when an assessment enters HIGH or CRITICAL. At most one active alert is maintained per asset. A subsequent chronologically later reading below 50 resolves that active alert. A subsequent high/critical reading updates the existing alert severity, score, timestamp, and description.

## Engineering assumptions and limitations

1. Curves and weights are illustrative initial defaults, not accepted standards for all equipment classes.
2. Temperature thresholds vary by insulation class, loading, cooling mode, ambient conditions, and manufacturer.
3. Vibration limits vary by machine type, speed, sensor location, mounting, and measurement convention.
4. Voltage deviation should ultimately be assessed against site- and equipment-specific operating limits, nominal voltage, and phase-level measurements.
5. Load alone does not represent thermal aging, overload duration, ambient derating, cooling failures, or duty cycle.
6. The initial score has no labelled fault outcomes, calibration, precision/recall validation, lead-time evaluation, uncertainty estimates, or drift monitoring.
7. There is no model training or ML inference in this version. The score must not be described as an AI-predicted failure probability.

## Calibration path before operational deployment

- Collect historian data with asset class, sensor metadata, quality flags, maintenance actions, failure events, and repair outcomes.
- Confirm each threshold with equipment OEM guidance, applicable standards, and the site's electrical/mechanical engineering authority.
- Split evaluation by asset and time to avoid leakage from repeated readings of the same equipment.
- Evaluate detection lead time, precision-recall, missed-event cost, false alarms per asset-month, and calibration separately for asset classes.
- Set operating thresholds with accountable engineering owners and retain an auditable version history.
- Add sensor-fault, missing-data, stale-data, and out-of-distribution handling before using the score to prioritise real maintenance.

## Code location

`src/prime/analytics.py` contains the pure scoring function. Automated tests verify bounds, monotonic degradation behaviour, explainability, and invalid input rejection.
