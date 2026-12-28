"""Fleet-level operational reporting built from the latest asset state."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from .database import Store


def build_fleet_report(store: Store, *, hours: int = 24) -> dict[str, Any]:
    """Aggregate current fleet condition and telemetry volume for a bounded window."""
    assets = store.list_assets()
    active_alerts = store.list_alerts(active_only=True, limit=10_000)
    distribution = {"NORMAL": 0, "WATCH": 0, "HIGH": 0, "CRITICAL": 0, "NO_DATA": 0}
    site_groups: dict[str, dict[str, Any]] = {}
    type_groups: dict[str, dict[str, Any]] = {}
    ranked: list[dict[str, Any]] = []

    for asset in assets:
        level = asset.get("risk_level") or "NO_DATA"
        distribution[level if level in distribution else "NO_DATA"] += 1
        risk = asset.get("risk_index")
        for groups, key in ((site_groups, asset["site"]), (type_groups, asset["asset_type"])):
            group = groups.setdefault(key, {"name": key, "asset_count": 0, "at_risk_count": 0, "risk_total": 0, "risk_count": 0})
            group["asset_count"] += 1
            if level in {"HIGH", "CRITICAL"}:
                group["at_risk_count"] += 1
            if risk is not None:
                group["risk_total"] += int(risk)
                group["risk_count"] += 1
        if risk is not None:
            ranked.append({
                "asset_id": asset["asset_id"],
                "name": asset["name"],
                "site": asset["site"],
                "asset_type": asset["asset_type"],
                "risk_index": int(risk),
                "risk_level": level,
                "last_seen": asset.get("last_seen"),
            })

    def finish_groups(groups: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        result = []
        for group in groups.values():
            risk_count = group.pop("risk_count")
            risk_total = group.pop("risk_total")
            group["average_risk_index"] = round(risk_total / risk_count) if risk_count else None
            result.append(group)
        return sorted(
            result,
            key=lambda item: (
                item["average_risk_index"] is not None,
                item["average_risk_index"] or -1,
                item["name"].casefold(),
            ),
            reverse=True,
        )

    ranked.sort(key=lambda item: item["risk_index"], reverse=True)
    risk_values = [asset["risk_index"] for asset in ranked]
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "window_hours": hours,
        "summary": {
            "asset_count": len(assets),
            "telemetry_count_in_window": store.telemetry_count_since(hours),
            "average_latest_risk_index": round(sum(risk_values) / len(risk_values)) if risk_values else 0,
            "maximum_latest_risk_index": max(risk_values, default=0),
            "at_risk_asset_count": distribution["HIGH"] + distribution["CRITICAL"],
            "active_alert_count": len(active_alerts),
        },
        "condition_distribution": distribution,
        "by_site": finish_groups(site_groups),
        "by_asset_type": finish_groups(type_groups),
        "top_risk_assets": ranked[:10],
    }
