# Changelog

All notable changes to PRIME are documented here. This project follows a simple Keep a Changelog structure and Semantic Versioning for application releases.

## [1.0.0] - 2026-12-24

### Added

- Power-asset registry, SQLite persistence, telemetry ingestion, and telemetry history API.
- Explainable 0–100 condition-risk index using temperature, vibration, voltage deviation, and load.
- Normal, watch, high, and critical severity bands with evidence and operator guidance.
- Active alert creation, deduplication, and resolution on subsequent lower-risk readings.
- Responsive operations dashboard with fleet KPIs, trend chart, condition distribution, watchlist, asset inspector, alert centre, and telemetry submission.
- Six-asset synthetic sample dataset for local demonstration.
- API input validation, timezone-aware and chronological telemetry checks, optional HTTP Basic authentication, and response security headers.
- Automated unit/API test suite, GitHub Actions CI, Dockerfile, and Docker Compose deployment configuration.
- README, plan, progress log, architecture guide, risk-scoring guide, and operations runbook.

### Notes

- The score is an uncalibrated rule-based screening indicator, not a trained failure prediction model or probability.
- The demo dataset is synthetic and must not be used to guide real-world switching or maintenance actions.
- No third-party deployment service is assumed or provisioned.
