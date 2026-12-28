# PRIME — Power Reliability & Failure Early-Warning System

PRIME is a power-asset condition-monitoring application for operations teams. It combines a persistent asset register, telemetry ingestion, an explainable condition-risk index, and an alert queue in a responsive command-centre dashboard.

> **Operational boundary:** the included six-asset dataset is synthetic demonstration data. The risk index is a transparent screening heuristic, not a trained predictive model, calibrated probability of failure, protection function, or engineering limit. Validate thresholds against site-specific engineering standards and historical failure/maintenance outcomes before operational use.

## Capabilities

- **Asset register:** register transformers, generators, turbines, inverters, feeders, and switchgear with rated capacity and voltage.
- **Telemetry ingestion:** accept timestamped temperature, vibration, voltage, and load readings through a versioned JSON API.
- **Condition scoring:** calculate a 0–100 rule-based risk index from weighted operating indicators and expose the contributing signals.
- **Early-warning alerts:** create one active alert per asset while it remains in a high/critical band; update its severity and last-activity timestamp as readings change; resolve it when a later reading returns below that band.
- **Fleet intelligence:** dashboard KPIs, risk trajectory, condition distribution, a ranked watchlist, recent alert activity, a site-performance report, and an asset inspector.
- **Operational reporting:** site and asset-class risk aggregation, telemetry-window volume, fleet exposure, and top-risk assets.
- **Persistence:** SQLite storage with foreign keys, transaction boundaries, busy timeout, WAL journaling, schema version migrations, and a 24-hour telemetry idempotency window.
- **Auditability:** append-only, transactionally written asset/telemetry audit events with request correlation IDs.
- **Operations and security:** optional HTTP Basic authentication, response security headers, input bounds, timestamp ordering, non-root Docker image, persistent container volume, health checks, and GitHub Actions CI.
- **No front-end build chain:** the dashboard uses local HTML, CSS, and JavaScript. No third-party browser scripts, fonts, analytics, or chart service are required.

## Technology

- Python 3.11 or newer
- FastAPI and Pydantic v2
- Uvicorn
- SQLite
- Vanilla HTML, CSS, and JavaScript
- pytest and HTTPX for automated tests

## Quick start

### 1. Create an environment

```bash
python -m venv .venv
```

Activate it:

**Windows PowerShell**

```powershell
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux**

```bash
source .venv/bin/activate
```

### 2. Install and run

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -e .
python main.py
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The API health check is available at `/api/v1/health` and interactive API documentation at `/api/docs`.

On first start, PRIME creates `data/prime.db` and seeds six synthetic assets with seven days of sample readings when demonstration mode is enabled and the asset register is empty. The database is retained across restarts.

### Run with Uvicorn directly

```bash
uvicorn prime.api:app --host 127.0.0.1 --port 8000
```

### Windows PowerShell environment example

```powershell
$env:PRIME_DATABASE_PATH = "data/prime.db"
$env:PRIME_DEMO_MODE = "true"
python main.py
```

## Configuration

Copy `.env.example` to `.env` when using a deployment tool that loads environment files. PRIME reads process environment variables directly; it does not load `.env` itself.

| Variable | Default | Purpose |
|---|---|---|
| `PRIME_HOST` | `127.0.0.1` | Uvicorn bind address. Keep loopback for a local-only deployment. |
| `PRIME_PORT` | `8000` | HTTP listen port. |
| `PRIME_RELOAD` | `false` | Enable auto-reload for local development only. |
| `PRIME_DATABASE_PATH` | `data/prime.db` | SQLite database file path. Use a persistent volume in containers. |
| `PRIME_DEMO_MODE` | `true` | Seed synthetic sample data on first start if no assets exist. Set `false` for a clean register. |
| `PRIME_STALE_AFTER_MINUTES` | `60` | Telemetry freshness threshold used by the operational metrics endpoint (1–43,200 minutes). |
| `PRIME_AUTH_USERNAME` | empty | Optional Basic-auth username. |
| `PRIME_AUTH_PASSWORD` | empty | Optional Basic-auth password. |

Set both authentication variables or leave both empty. When enabled, Basic authentication protects the dashboard, static assets, business API endpoints, and API documentation; the health endpoint remains public for container and orchestrator probes. Use it only over HTTPS or behind a trusted TLS-terminating reverse proxy. The browser may show its native Basic-auth sign-in prompt.

**Network security:** the default application bind is loopback. Do not expose an unauthenticated PRIME instance directly to the public internet. For remote deployments, enable authentication and place the service behind HTTPS, network access controls, and an organisation-approved identity-aware reverse proxy. The Docker Compose port is bound to `127.0.0.1` on the host by default.

## Dashboard guide

- **Overview:** fleet totals, number of high/critical assets, mean risk index, active alerts, recent risk trajectory, condition distribution, priority watchlist, and active alert feed.
- **Asset fleet:** search by asset ID, name, or site; filter by condition; select an asset to inspect its measurements and contributing signals.
- **Alert centre:** review active alerts or switch to the complete active/resolved event history.
- **Ingest telemetry:** select a registered asset and submit a reading. PRIME validates the input, computes its assessment, persists it, and updates the alert state.

All sample values are labelled as illustrative. Dashboard values should not be interpreted as a live connection to an electrical asset unless a telemetry producer has been configured to send real measurements.

## Risk index

PRIME currently uses a deterministic weighted screening model. The component curves are bounded to 0–100 and then combined:

| Component | Weight | Screening curve |
|---|---:|---|
| Temperature | 30% | `(temperature °C − 60) / 40 × 100`, bounded to 0–100 |
| Vibration | 30% | `vibration mm/s / 10 × 100`, bounded to 0–100 |
| Voltage deviation | 20% | `absolute deviation from rated voltage / rated voltage / 0.12 × 100`, bounded to 0–100 |
| Load | 20% | `(load / rated capacity − 0.75) / 0.45 × 100`, bounded to 0–100 |

The weighted sum is rounded to an integer. The resulting bands are:

| Risk index | Condition | Operator guidance |
|---:|---|---|
| 0–24 | Normal | Continue routine monitoring. |
| 25–49 | Watch | Review operating conditions and monitor for deterioration. |
| 50–74 | High | Prioritise maintenance review and increase monitoring frequency. |
| 75–100 | Critical | Dispatch an inspection team and assess controlled load reduction. |

These are application screening thresholds, not relay settings, asset-specific limits, or validated failure probabilities. Component formulas and weights are documented in [docs/risk-scoring.md](docs/risk-scoring.md).

## API reference

All endpoints return JSON except the dashboard/static assets.

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/v1/health` | Process liveness and service version. |
| `GET` | `/api/v1/ready` | Database readiness check. |
| `GET` | `/api/v1/metrics` | Fleet condition distribution, telemetry freshness, and operational counts. |
| `GET` | `/api/v1/reports/fleet` | Time-window telemetry volume and current site/asset-class condition report. |
| `GET` | `/api/v1/audit/events` | Bounded, filterable append-only change history. |
| `GET` | `/api/v1/overview` | Fleet KPIs and top-risk assets. |
| `GET` | `/api/v1/assets` | Asset list; optional `status=NORMAL\|WATCH\|HIGH\|CRITICAL`. |
| `POST` | `/api/v1/assets` | Register an asset. |
| `GET` | `/api/v1/assets/{asset_id}` | Look up an asset. |
| `GET` | `/api/v1/assets/{asset_id}/history` | Asset telemetry history; `hours` 1–720, `limit` 1–1000. |
| `GET` | `/api/v1/telemetry` | Fleet telemetry history; `hours` 1–720, `limit` 1–1000. |
| `POST` | `/api/v1/telemetry` | Ingest a reading and receive its condition assessment. |
| `GET` | `/api/v1/alerts` | List alerts; supports `active_only` and `limit`. |

### Register an asset

```bash
curl -X POST http://127.0.0.1:8000/api/v1/assets \
  -H "Content-Type: application/json" \
  -d '{"asset_id":"TRF-NEW","name":"New step-up transformer","site":"South substation","asset_type":"Transformer","rated_capacity_mw":150,"rated_voltage_kv":220}'
```

### Ingest telemetry

```bash
curl -X POST http://127.0.0.1:8000/api/v1/telemetry \
  -H "Content-Type: application/json" \
  -d '{"asset_id":"TRF-NEW","temperature_c":82.5,"vibration_mm_s":3.2,"voltage_kv":217.8,"load_mw":108,"timestamp":"2026-12-24T08:00:00+05:30"}'
```

The timestamp must include a timezone offset. PRIME normalises timestamps to UTC and rejects out-of-order telemetry for an asset with HTTP `409`; malformed or out-of-range inputs return `422`; unknown assets return `404`; duplicate asset IDs return `409`. For safe producer retries, send an optional `Idempotency-Key` header (8–128 allowed characters). The same key and payload within 24 hours returns the original telemetry record; using the key with a different payload returns `409`.

For authenticated instances, include a Basic-auth header with the credentials configured by the operator. Avoid putting passwords directly in shell history; use a secure secret manager or interactive credential prompt.

## Tests and quality checks

Install the optional test dependencies and run:

```bash
python -m pip install -e ".[test]"
python -m pip check
python -m compileall -q src tests main.py scripts
python -m pytest -q
ruff check src tests main.py scripts
pip-audit
```

The test suite covers analytics boundaries, explanatory factors, invalid measurements, API health/readiness and headers, asset registration, duplicate IDs, telemetry acceptance and rejection, alert creation/update/resolution, out-of-order timestamps, finite-number validation, history, filters, audit immutability, migration versioning, freshness metrics, optional authentication, and dashboard assets.

## Container deployment

Docker Engine and the Docker Compose plugin are required.

```bash
docker compose build
docker compose up -d
docker compose ps
```

The dashboard is reachable locally at `http://127.0.0.1:8000`. The database is stored in the named volume `prime-power-reliability-data` and survives container replacement. For a verified online SQLite backup and restore checks, see [docs/backup-restore.md](docs/backup-restore.md). To stop the service without deleting data:

```bash
docker compose down
```

Do not use `docker compose down -v` unless intentionally deleting the persistent PRIME data volume. Configure `PRIME_AUTH_USERNAME` and `PRIME_AUTH_PASSWORD` in the deployment environment before allowing access beyond a trusted local host. A production reverse proxy should terminate TLS and enforce the organisation's access policy.

## Architecture

```text
Browser dashboard (HTML / CSS / JavaScript)
                  │ same-origin JSON
                  ▼
          FastAPI application
        ┌─────────┼──────────┐
        ▼         ▼          ▼
     Assets   Telemetry   Alerts
        └─────────┼──────────┘
                  ▼
       Explainable risk engine
                  ▼
          SQLite persistence
```

The main implementation is in `src/prime/`. See [docs/architecture.md](docs/architecture.md) for the service boundaries, data model, and request lifecycle.

## Troubleshooting

| Symptom | Check |
|---|---|
| `ModuleNotFoundError: prime` | Activate the intended virtual environment and run `python -m pip install -e .` from the repository root. |
| Address already in use | Stop the existing process or set `PRIME_PORT` to an unused local port. |
| Dashboard shows API unavailable | Check the server terminal, `/api/v1/health`, database file permissions, and configured database path. |
| SQLite is read-only | Ensure the process user can write to the directory containing `PRIME_DATABASE_PATH`; in Docker, use the named volume. |
| Basic-auth prompt repeats | Verify both credential variables are set correctly and that a reverse proxy forwards the `Authorization` header. |
| Telemetry returns `409` | The timestamp is older than the last stored reading for that asset; synchronise the producer clock or send readings in chronological order. |
| No assets appear | Enable `PRIME_DEMO_MODE=true` for sample data, or register assets using `POST /api/v1/assets`. |

## Project status and limitations

PRIME is a working, tested reference application with synthetic sample data and a deterministic heuristic. It does not currently include SCADA/EMS/IoT protocol adapters, a trained prognostic model, a model registry, identity-provider integration, role-based approvals, multi-tenant isolation, or validation against a real utility's operating data. Those must be engineered and independently validated before safety-critical or production control-room deployment. PRIME does not issue control commands to field equipment.

See [PLAN.md](PLAN.md), [PROGRESS.md](PROGRESS.md), and [CHANGELOG.md](CHANGELOG.md) for project status. CI runs the Python test matrix, Ruff static analysis, a dependency vulnerability audit, JavaScript syntax validation, and a production Docker build.
