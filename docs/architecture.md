# Architecture and data flow

## Context

PRIME is a single-instance operational monitoring reference application. The browser and API are same-origin. Python owns validation, risk assessment, persistence, and alert transitions. The browser only formats the results returned by the API.

```text
┌─────────────────────────────────────────────────────┐
│ Browser: dashboard, fleet, alerts, asset inspector   │
│ HTML + CSS + JavaScript; no remote browser assets    │
└──────────────────────────┬──────────────────────────┘
                           │ JSON / HTTP
┌──────────────────────────▼──────────────────────────┐
│ FastAPI application                                 │
│ health · overview · assets · telemetry · alerts    │
└─────────────┬──────────────────────────┬─────────────┘
              │                          │
┌─────────────▼────────────┐  ┌──────────▼─────────────┐
│ Validation and analytics│  │ SQLite repository      │
│ Pydantic request models │  │ assets                 │
│ weighted condition score│  │ telemetry              │
│ severity + explanations │  │ alerts                 │
└─────────────────────────┘  └────────────────────────┘
```

## Source layout

- `main.py`: Uvicorn entry point.
- `src/prime/api.py`: application factory, middleware, routes, and response mapping.
- `src/prime/schemas.py`: Pydantic request and response models.
- `src/prime/analytics.py`: pure condition-scoring functions and immutable assessment types.
- `src/prime/database.py`: SQLite connection management, schema setup, seeding, reads, writes, and migration tracking.
- `src/prime/monitoring.py`: fleet freshness, condition distribution, and operational metrics.
- `src/prime/reports.py`: site, asset-class, and current fleet-risk aggregation.
- `web/index.html`: accessible dashboard structure and navigation.
- `web/styles.css`: responsive design system and layout rules.
- `web/app.js`: same-origin API client, state management, chart rendering, and UI interactions.
- `tests/`: unit and API behaviour tests.

## Main request lifecycle

1. A telemetry producer submits an asset ID, timezone-aware timestamp, temperature, vibration, voltage, and load.
2. Pydantic validates the schema, units' numeric ranges, finite values, and timezone.
3. The API checks the asset exists and that the timestamp is not older than its last stored reading.
4. The analytics module normalises each signal to a bounded 0–100 component score and applies documented weights.
5. SQLite stores the raw reading, score, component values, factors, and operator recommendation in one transaction.
6. A high/critical condition creates or updates one active alert for the asset. A later reading below the high-risk threshold resolves that active alert.
7. The API returns the assessment. The dashboard refreshes the KPIs, asset list, trend, alerts, and inspector.

## Persistence model

### `assets`

Stable equipment identity and rated operating envelope: asset ID, name, site, type, rated MW, rated kV, and creation time.

### `telemetry`

Append-oriented measurement history. Each row includes the original operational measurements, UTC timestamp, risk index, severity band, component score JSON, factor evidence JSON, and recommendation. Indexes support latest-by-asset and time-window queries.

### `alerts`

An event record with asset, creation timestamp, last-update timestamp, severity, risk index, title, description, active/resolved status, and resolution timestamp. The write path updates an existing active event when new high/critical readings arrive, and resolves it after a later lower-risk reading.

### `audit_events` and `schema_migrations`

Schema versions 2–4 add an append-only audit trail, telemetry idempotency storage, and explicit alert last-update timestamps. Each event includes UTC time, server-generated request ID, actor, action, entity identity, and minimal event details. SQLite triggers reject row updates and deletes. The schema migration registry and `PRAGMA user_version` make applied schema versions explicit.

SQLite uses foreign keys, WAL journaling, a busy timeout, and a connection per operation. The Compose volume persists the database independently of the container lifecycle.

## API conventions

- Base path: `/api/v1`.
- JSON request and response bodies.
- `201` for asset creation and `202` for accepted telemetry.
- `404` for unknown assets, `409` for duplicate IDs or out-of-order telemetry, and `422` for schema/range failures.
- UTC ISO-8601 is used for stored timestamps and returned timestamps.

## Security boundaries

- Local bind is loopback by default.
- Optional HTTP Basic authentication is enforced on dashboard, static assets, business API routes, and API documentation when both credential variables are configured; the health route remains public for liveness probes. Password comparisons use `hmac.compare_digest`.
- Response headers include content-type sniffing protection, framing protection, a restrictive content security policy, and a permissions policy.
- No browser code loads a remote script or font.
- Docker runs as a non-root user, uses a persistent data volume, and disables privilege escalation.
- Every response includes a server-generated `X-Request-ID`; request completion logs include the identifier, method, route, status, and duration. The audit write is committed in the same SQLite transaction as the corresponding asset/telemetry write.
- The API has no built-in role model or organisation identity provider integration. Internet-facing deployments must add HTTPS, network restrictions, and the organisation's SSO/identity-aware proxy.

## Scaling boundary

SQLite is used for a straightforward single-instance deployment. Before multi-instance or high-ingest deployment, migrate to a managed relational database, add connection pooling and retention/partition strategy, validate transaction contention, and run load tests against representative sampling rates. No such capacity is claimed by this repository.


## Fleet reporting

`GET /api/v1/reports/fleet?hours=24` provides a server-side report for a 1–720 hour telemetry window. Telemetry volume is counted within the selected window, while condition bands and risk rankings use the latest recorded reading for each registered asset. The response groups assets by site and asset type, identifies assets with no readings, and reports active alert totals. It does not infer missing values or synthesize observations.
