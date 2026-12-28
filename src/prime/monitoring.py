"""Operational metrics and telemetry freshness calculations."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from .database import Store


def build_operational_metrics(store: Store, *, stale_after_minutes: int = 60) -> dict[str, Any]:
    """Return a bounded fleet snapshot and identify stale or never-seen assets."""
    now = datetime.now(timezone.utc)
    stale_before = now - timedelta(minutes=stale_after_minutes)
    assets = store.list_assets()
    active_alerts = store.list_alerts(active_only=True, limit=10_000)

    distribution = {
        "NORMAL": 0,
        "WATCH": 0,
        "HIGH": 0,
        "CRITICAL": 0,
        "NO_DATA": 0,
    }
    stale_assets: list[str] = []
    never_seen_assets: list[str] = []
    latest_seen: list[str] = []

    for asset in assets:
        level = asset.get("risk_level") or "NO_DATA"
        distribution[level if level in distribution else "NO_DATA"] += 1
        last_seen = asset.get("last_seen")
        if not last_seen:
            never_seen_assets.append(asset["asset_id"])
            continue
        latest_seen.append(last_seen)
        try:
            observed_at = datetime.fromisoformat(last_seen)
        except ValueError:
            stale_assets.append(asset["asset_id"])
            continue
        if observed_at.tzinfo is None or observed_at < stale_before:
            stale_assets.append(asset["asset_id"])

    return {
        "status": "degraded" if stale_assets or never_seen_assets else "healthy",
        "checked_at": now.isoformat(),
        "freshness_window_minutes": stale_after_minutes,
        "asset_count": len(assets),
        "telemetry_count": store.telemetry_count(),
        "telemetry_received_last_24h": store.telemetry_count_since(24),
        "active_alert_count": len(active_alerts),
        "condition_distribution": distribution,
        "stale_asset_count": len(stale_assets),
        "stale_asset_ids": stale_assets,
        "never_seen_asset_count": len(never_seen_assets),
        "never_seen_asset_ids": never_seen_assets,
        "last_telemetry_at": max(latest_seen, default=None),
    }
