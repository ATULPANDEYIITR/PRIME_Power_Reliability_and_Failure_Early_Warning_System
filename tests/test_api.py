from __future__ import annotations

from datetime import datetime, timedelta, timezone
import sqlite3

import pytest
from fastapi.testclient import TestClient

from prime.api import create_app
from prime.database import Store


@pytest.fixture()
def client(tmp_path):
    store = Store(tmp_path / "test-prime.db")
    app = create_app(store, seed_demo=False)
    with TestClient(app) as test_client:
        yield test_client


def make_asset(client: TestClient, asset_id: str = "TEST-01") -> dict:
    response = client.post(
        "/api/v1/assets",
        json={
            "asset_id": asset_id,
            "name": "Test power transformer",
            "site": "Test substation",
            "asset_type": "Transformer",
            "rated_capacity_mw": 100,
            "rated_voltage_kv": 220,
        },
    )
    assert response.status_code == 201
    return response.json()


def telemetry_payload(**changes):
    payload = {
        "asset_id": "TEST-01",
        "temperature_c": 110,
        "vibration_mm_s": 12,
        "voltage_kv": 220,
        "load_mw": 120,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    payload.update(changes)
    return payload


def test_health_endpoint_and_security_headers(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert len(response.headers["x-request-id"]) == 32


def test_demo_seed_has_assets_history_and_a_visible_alert(tmp_path) -> None:
    store = Store(tmp_path / "seeded.db")
    store.seed_demo()
    assert len(store.list_assets()) == 6
    assert store.telemetry_count() == 6 * 57
    assert len(store.list_alerts(active_only=True)) >= 1


def test_asset_create_duplicate_and_lookup(client: TestClient) -> None:
    asset = make_asset(client)
    assert asset["asset_id"] == "TEST-01"
    assert client.get("/api/v1/assets/TEST-01").status_code == 200
    duplicate = client.post(
        "/api/v1/assets",
        json={
            "asset_id": "TEST-01", "name": "Duplicate asset", "site": "Test yard",
            "asset_type": "Transformer", "rated_capacity_mw": 10, "rated_voltage_kv": 33,
        },
    )
    assert duplicate.status_code == 409
    assert client.get("/api/v1/assets/MISSING").status_code == 404


def test_telemetry_creates_alert_and_later_normal_reading_resolves_it(client: TestClient) -> None:
    make_asset(client)
    response = client.post("/api/v1/telemetry", json=telemetry_payload())
    assert response.status_code == 202
    body = response.json()
    assert body["accepted"] is True
    assert body["risk_index"] >= 75
    assert body["risk_level"] == "CRITICAL"
    active = client.get("/api/v1/alerts?active_only=true").json()["items"]
    assert len(active) == 1

    normal = telemetry_payload(
        temperature_c=55, vibration_mm_s=1, voltage_kv=220, load_mw=40,
    )
    resolved_reading = client.post("/api/v1/telemetry", json=normal)
    assert resolved_reading.status_code == 202
    assert resolved_reading.json()["risk_level"] == "NORMAL"
    assert client.get("/api/v1/alerts?active_only=true").json()["total"] == 0
    resolved_alert = client.get("/api/v1/alerts?active_only=false").json()["items"][0]
    assert resolved_alert["status"] == "RESOLVED"
    assert resolved_alert["updated_at"] == resolved_alert["resolved_at"]
    history = client.get("/api/v1/assets/TEST-01/history?hours=24")
    assert history.status_code == 200
    assert history.json()["total"] == 2


def test_unknown_asset_cannot_receive_telemetry(client: TestClient) -> None:
    response = client.post("/api/v1/telemetry", json=telemetry_payload(asset_id="UNKNOWN"))
    assert response.status_code == 404


def test_invalid_measurement_and_naive_timestamp_are_rejected(client: TestClient) -> None:
    make_asset(client)
    negative = client.post("/api/v1/telemetry", json=telemetry_payload(temperature_c=-3))
    assert negative.status_code == 422
    naive = client.post("/api/v1/telemetry", json=telemetry_payload(timestamp="2026-12-24T08:00:00"))
    assert naive.status_code == 422


def test_filter_and_limit_validation(client: TestClient) -> None:
    assert client.get("/api/v1/assets?status=UNKNOWN").status_code == 422
    assert client.get("/api/v1/telemetry?hours=0").status_code == 422
    assert client.get("/api/v1/alerts?limit=10000").status_code == 422


def test_overview_returns_zero_safe_values_for_empty_store(client: TestClient) -> None:
    response = client.get("/api/v1/overview")
    assert response.status_code == 200
    assert response.json()["asset_count"] == 0
    assert response.json()["average_risk_index"] == 0


def test_dashboard_and_static_assets_are_served(client: TestClient) -> None:
    dashboard = client.get("/")
    assert dashboard.status_code == 200
    assert "PRIME" in dashboard.text
    stylesheet = client.get("/static/styles.css")
    assert stylesheet.status_code == 200
    assert "--cyan" in stylesheet.text


def test_out_of_order_telemetry_is_rejected(client: TestClient) -> None:
    make_asset(client)
    first = client.post("/api/v1/telemetry", json=telemetry_payload())
    assert first.status_code == 202
    stale = telemetry_payload(
        temperature_c=55, vibration_mm_s=1, voltage_kv=220, load_mw=40,
        timestamp="2020-01-01T00:00:00+00:00",
    )
    response = client.post("/api/v1/telemetry", json=stale)
    assert response.status_code == 409


def test_non_finite_telemetry_is_rejected(client: TestClient) -> None:
    make_asset(client)
    body = telemetry_payload()
    body["temperature_c"] = "NaN"
    response = client.post("/api/v1/telemetry", json=body)
    assert response.status_code == 422


def test_optional_basic_auth_protects_dashboard_and_api(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PRIME_AUTH_USERNAME", "operator")
    monkeypatch.setenv("PRIME_AUTH_PASSWORD", "correct-horse")
    app = create_app(Store(tmp_path / "auth.db"), seed_demo=False)
    with TestClient(app) as protected:
        # Health remains available to container/orchestrator probes.
        assert protected.get("/api/v1/health").status_code == 200
        denied = protected.get("/api/v1/overview")
        assert denied.status_code == 401
        assert "Basic" in denied.headers["www-authenticate"]
        assert denied.headers["x-content-type-options"] == "nosniff"
        assert protected.get("/", auth=("operator", "correct-horse")).status_code == 200
        assert protected.get("/api/v1/overview", auth=("operator", "correct-horse")).status_code == 200


def test_auth_configuration_requires_username_and_password(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PRIME_AUTH_USERNAME", "operator")
    monkeypatch.delenv("PRIME_AUTH_PASSWORD", raising=False)
    with pytest.raises(RuntimeError, match="Set both"):
        create_app(Store(tmp_path / "bad-auth.db"), seed_demo=False)



def test_repeated_high_risk_reading_updates_existing_alert(client: TestClient) -> None:
    make_asset(client)
    first_timestamp = datetime.now(timezone.utc)
    high = telemetry_payload(
        temperature_c=100,
        vibration_mm_s=8,
        load_mw=100,
        timestamp=first_timestamp.isoformat(),
    )
    first = client.post("/api/v1/telemetry", json=high)
    assert first.status_code == 202
    assert first.json()["risk_level"] == "HIGH"

    initial_alerts = client.get("/api/v1/alerts?active_only=true").json()["items"]
    assert len(initial_alerts) == 1
    initial_id = initial_alerts[0]["id"]

    critical = telemetry_payload(
        timestamp=(first_timestamp + timedelta(minutes=1)).isoformat(),
    )
    second = client.post("/api/v1/telemetry", json=critical)
    assert second.status_code == 202
    assert second.json()["risk_level"] == "CRITICAL"

    updated_alerts = client.get("/api/v1/alerts?active_only=true").json()["items"]
    assert len(updated_alerts) == 1
    assert updated_alerts[0]["id"] == initial_id
    assert updated_alerts[0]["severity"] == "CRITICAL"
    assert updated_alerts[0]["risk_index"] == second.json()["risk_index"]
    assert updated_alerts[0]["updated_at"] > updated_alerts[0]["created_at"]



def test_readiness_metrics_and_schema_migration(client: TestClient) -> None:
    ready = client.get("/api/v1/ready")
    assert ready.status_code == 200
    assert ready.json()["checks"]["database"] == "ok"

    metrics = client.get("/api/v1/metrics")
    assert metrics.status_code == 200
    body = metrics.json()
    assert body["asset_count"] == 0
    assert body["condition_distribution"]["NO_DATA"] == 0
    assert body["status"] == "healthy"

    store = client.app.state.store
    with store.connection() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 4
        versions = [row[0] for row in db.execute("SELECT version FROM schema_migrations ORDER BY version")]
    assert versions == [1, 2, 3, 4]


def test_audit_trail_captures_asset_telemetry_and_request_ids(client: TestClient) -> None:
    asset_response = client.post(
        "/api/v1/assets",
        json={
            "asset_id": "AUDIT-01",
            "name": "Audit transformer",
            "site": "Audit yard",
            "asset_type": "Transformer",
            "rated_capacity_mw": 100,
            "rated_voltage_kv": 220,
        },
    )
    assert asset_response.status_code == 201
    asset_request_id = asset_response.headers["x-request-id"]

    reading = telemetry_payload(asset_id="AUDIT-01")
    telemetry_response = client.post("/api/v1/telemetry", json=reading)
    assert telemetry_response.status_code == 202

    events = client.get("/api/v1/audit/events?limit=10")
    assert events.status_code == 200
    items = events.json()["items"]
    assert len(items) == 2
    assert {item["action"] for item in items} == {"asset.created", "alert.opened"}
    assert asset_request_id in {item["request_id"] for item in items}
    assert all(item["actor"] == "anonymous" for item in items)


def test_audit_events_reject_mutation(client: TestClient) -> None:
    make_asset(client)
    store = client.app.state.store
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        with store.connection() as db:
            db.execute("UPDATE audit_events SET action='tampered' WHERE id=1")


def test_metrics_identify_never_seen_and_stale_assets(client: TestClient) -> None:
    make_asset(client)
    first = client.get("/api/v1/metrics").json()
    assert first["never_seen_asset_count"] == 1

    stale_timestamp = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
    response = client.post(
        "/api/v1/telemetry",
        json=telemetry_payload(timestamp=stale_timestamp),
    )
    assert response.status_code == 202

    metrics = client.get("/api/v1/metrics").json()
    assert metrics["never_seen_asset_count"] == 0
    assert metrics["stale_asset_count"] == 1
    assert metrics["stale_asset_ids"] == ["TEST-01"]
    assert metrics["status"] == "degraded"


def test_audit_event_query_validation(client: TestClient) -> None:
    assert client.get("/api/v1/audit/events?entity_type=unknown").status_code == 422
    assert client.get("/api/v1/audit/events?limit=999").status_code == 422



def test_telemetry_idempotency_replays_same_result_without_duplicate_writes(client: TestClient) -> None:
    make_asset(client)
    timestamp = datetime.now(timezone.utc).isoformat()
    payload = telemetry_payload(timestamp=timestamp)
    headers = {"Idempotency-Key": "prime-reading-001"}

    first = client.post("/api/v1/telemetry", json=payload, headers=headers)
    assert first.status_code == 202
    second = client.post("/api/v1/telemetry", json=payload, headers=headers)
    assert second.status_code == 202
    assert second.json()["telemetry_id"] == first.json()["telemetry_id"]

    store = client.app.state.store
    assert store.telemetry_count() == 1
    assert store.audit_event_count() == 2

    changed = dict(payload)
    changed["temperature_c"] = 95
    conflict = client.post("/api/v1/telemetry", json=changed, headers=headers)
    assert conflict.status_code == 409
    assert store.telemetry_count() == 1


def test_invalid_idempotency_key_is_rejected(client: TestClient) -> None:
    make_asset(client)
    response = client.post(
        "/api/v1/telemetry",
        json=telemetry_payload(),
        headers={"Idempotency-Key": "bad"},
    )
    assert response.status_code == 422



def test_fleet_report_aggregates_current_site_and_asset_type_state(client: TestClient) -> None:
    make_asset(client)
    other = client.post(
        "/api/v1/assets",
        json={
            "asset_id": "GEN-02",
            "name": "South generator",
            "site": "South generation block",
            "asset_type": "Generator",
            "rated_capacity_mw": 150,
            "rated_voltage_kv": 15.75,
        },
    )
    assert other.status_code == 201
    reading = client.post("/api/v1/telemetry", json=telemetry_payload())
    assert reading.status_code == 202

    response = client.get("/api/v1/reports/fleet?hours=24")
    assert response.status_code == 200
    report = response.json()
    assert report["summary"]["asset_count"] == 2
    assert report["summary"]["telemetry_count_in_window"] == 1
    assert report["summary"]["at_risk_asset_count"] == 1
    assert report["condition_distribution"]["CRITICAL"] == 1
    assert report["condition_distribution"]["NO_DATA"] == 1
    assert {group["name"] for group in report["by_site"]} == {
        "Test substation",
        "South generation block",
    }
    assert {group["name"] for group in report["by_asset_type"]} == {
        "Transformer",
        "Generator",
    }
    assert report["top_risk_assets"][0]["asset_id"] == "TEST-01"


def test_fleet_report_validates_time_window(client: TestClient) -> None:
    assert client.get("/api/v1/reports/fleet?hours=0").status_code == 422
