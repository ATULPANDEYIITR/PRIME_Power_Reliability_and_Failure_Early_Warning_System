from __future__ import annotations

from datetime import datetime, timedelta, timezone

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
