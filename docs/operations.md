# Operations runbook

## Local operation

Install the application from the repository root, then run `python main.py`. The default bind is `127.0.0.1:8000`. Check `GET /api/v1/health` before using the dashboard.

## Container operation

Build and start with `docker compose up -d --build`. Check `docker compose ps` and `docker compose logs --tail=100 prime`. The named volume `prime-power-reliability-data` holds `/app/data/prime.db`.

The Compose port maps to host loopback (`127.0.0.1:8000`). To make the dashboard available to a remote network, do not simply change the port binding to all interfaces. Put PRIME behind a TLS reverse proxy with identity-aware access control, enforce firewall/network restrictions, configure Basic authentication or upstream identity as required, and forward the `Authorization` header when Basic auth is enabled.

## Configuration and secrets

Set both `PRIME_AUTH_USERNAME` and `PRIME_AUTH_PASSWORD`, or leave both unset. Do not store real credentials in `.env.example`, the Dockerfile, compose file, or Git. Supply production values through the deployment platform's secret mechanism. Basic authentication must be protected by HTTPS.

Set `PRIME_DEMO_MODE=false` before first start to keep the asset register empty. Demo seeding only occurs when enabled and the asset table is empty. It is not a recurring data reset.

## Database backup

For SQLite consistency, stop the service before copying the database file, or use SQLite's online backup API. A stopped Compose deployment can be backed up with:

```bash
docker compose stop
# Back up the mounted volume using your platform's approved volume-backup procedure.
docker compose start
```

Do not remove the named volume when stopping the service. Test restore procedures before relying on the database for operational records.

## Alert behaviour

- First HIGH/CRITICAL assessment for an asset opens an alert.
- Further high/critical readings update the existing active alert's severity, risk index, title, and operator guidance rather than opening duplicate active records.
- A chronologically later reading below the HIGH threshold resolves the active alert.
- Older timestamps are rejected with `409`; a producer should synchronise its clock and send records in chronological order.
- Alerts are screening events and require operator verification.

## Troubleshooting

1. If the process does not start, inspect Python dependency installation and the configured database path.
2. If health is down, inspect application logs and container health state.
3. If SQLite is locked or read-only, check process concurrency, disk health, and write permission on the data volume.
4. If a dashboard value appears stale, check telemetry producer time, asset ID, timestamp offset, and the API ingestion response.
5. If Basic auth loops, confirm both credentials are set and the reverse proxy forwards the `Authorization` header.

## Recovery boundaries

Do not delete the SQLite volume or edit production telemetry directly to clear an alert. Use the normal telemetry path to update condition state, and preserve database backups and audit records according to the organisation's retention policy. PRIME does not send control commands to field devices.
