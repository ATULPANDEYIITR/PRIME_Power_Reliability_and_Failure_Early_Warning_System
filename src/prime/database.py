"""SQLite persistence for assets, telemetry, and actionable alerts."""

from __future__ import annotations

import hashlib
import json
import math
import random
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator


DEMO_ASSETS: tuple[dict[str, Any], ...] = (
    {"asset_id": "GEN-01", "name": "North turbine generator", "site": "North generation block", "asset_type": "Generator", "rated_capacity_mw": 180.0, "rated_voltage_kv": 15.75},
    {"asset_id": "TRF-04", "name": "Main step-up transformer", "site": "North substation", "asset_type": "Transformer", "rated_capacity_mw": 250.0, "rated_voltage_kv": 220.0},
    {"asset_id": "INV-12", "name": "Solar inverter bank 12", "site": "Solar field east", "asset_type": "Inverter", "rated_capacity_mw": 75.0, "rated_voltage_kv": 33.0},
    {"asset_id": "FDR-22", "name": "Industrial feeder 22", "site": "East distribution yard", "asset_type": "Feeder", "rated_capacity_mw": 45.0, "rated_voltage_kv": 33.0},
    {"asset_id": "TUR-02", "name": "Steam turbine train 2", "site": "Central thermal block", "asset_type": "Turbine", "rated_capacity_mw": 120.0, "rated_voltage_kv": 13.8},
    {"asset_id": "SWG-08", "name": "Bus coupler switchgear 8", "site": "West switchyard", "asset_type": "Switchgear", "rated_capacity_mw": 60.0, "rated_voltage_kv": 132.0},
)


class Store:
    """Small connection-per-operation SQLite repository with WAL enabled."""

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 15000")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self) -> None:
        with self.connection() as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS assets (
                    asset_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    site TEXT NOT NULL,
                    asset_type TEXT NOT NULL,
                    rated_capacity_mw REAL NOT NULL CHECK (rated_capacity_mw > 0),
                    rated_voltage_kv REAL NOT NULL CHECK (rated_voltage_kv > 0),
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS telemetry (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE RESTRICT,
                    timestamp TEXT NOT NULL,
                    temperature_c REAL NOT NULL CHECK (temperature_c >= 0),
                    vibration_mm_s REAL NOT NULL CHECK (vibration_mm_s >= 0),
                    voltage_kv REAL NOT NULL CHECK (voltage_kv >= 0),
                    load_mw REAL NOT NULL CHECK (load_mw >= 0),
                    risk_index INTEGER NOT NULL CHECK (risk_index BETWEEN 0 AND 100),
                    risk_level TEXT NOT NULL,
                    components_json TEXT NOT NULL,
                    factors_json TEXT NOT NULL,
                    recommendation TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_telemetry_asset_time ON telemetry(asset_id, timestamp DESC);
                CREATE INDEX IF NOT EXISTS idx_telemetry_time ON telemetry(timestamp DESC);
                CREATE TABLE IF NOT EXISTS alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE RESTRICT,
                    created_at TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    risk_index INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'ACTIVE',
                    resolved_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_alert_status_time ON alerts(status, created_at DESC);
                """
            )
            self._apply_migrations(db)

    @staticmethod
    def _apply_migrations(db: sqlite3.Connection) -> None:
        db.execute(
            """CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                description TEXT NOT NULL,
                applied_at TEXT NOT NULL
            )"""
        )
        current_version = int(db.execute("PRAGMA user_version").fetchone()[0])
        if current_version < 1:
            db.execute(
                "INSERT OR IGNORE INTO schema_migrations(version,description,applied_at) VALUES(?,?,?)",
                (1, "Register schema version tracking", datetime.now(timezone.utc).isoformat()),
            )
            db.execute("PRAGMA user_version = 1")
            current_version = 1
        if current_version < 2:
            db.execute(
                """CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    occurred_at TEXT NOT NULL,
                    request_id TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    action TEXT NOT NULL,
                    entity_type TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    details_json TEXT NOT NULL DEFAULT '{}'
                )"""
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS idx_audit_entity_time ON audit_events(entity_type,entity_id,occurred_at DESC)"
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS idx_audit_time ON audit_events(occurred_at DESC)"
            )
            db.execute(
                """CREATE TRIGGER IF NOT EXISTS audit_events_no_update
                BEFORE UPDATE ON audit_events
                BEGIN SELECT RAISE(ABORT, 'audit_events is append-only'); END"""
            )
            db.execute(
                """CREATE TRIGGER IF NOT EXISTS audit_events_no_delete
                BEFORE DELETE ON audit_events
                BEGIN SELECT RAISE(ABORT, 'audit_events is append-only'); END"""
            )
            db.execute(
                "INSERT OR IGNORE INTO schema_migrations(version,description,applied_at) VALUES(?,?,?)",
                (2, "Add immutable audit event history", datetime.now(timezone.utc).isoformat()),
            )
            db.execute("PRAGMA user_version = 2")
            current_version = 2
        if current_version < 3:
            db.execute(
                """CREATE TABLE IF NOT EXISTS idempotency_keys (
                    idempotency_key TEXT PRIMARY KEY,
                    request_hash TEXT NOT NULL,
                    telemetry_id INTEGER NOT NULL REFERENCES telemetry(id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                )"""
            )
            db.execute("CREATE INDEX IF NOT EXISTS idx_idempotency_expiry ON idempotency_keys(expires_at)")
            db.execute(
                "INSERT OR IGNORE INTO schema_migrations(version,description,applied_at) VALUES(?,?,?)",
                (3, "Add expiring telemetry idempotency keys", datetime.now(timezone.utc).isoformat()),
            )
            db.execute("PRAGMA user_version = 3")
            current_version = 3
        if current_version < 4:
            alert_columns = {row["name"] for row in db.execute("PRAGMA table_info(alerts)")}
            if "updated_at" not in alert_columns:
                db.execute("ALTER TABLE alerts ADD COLUMN updated_at TEXT NOT NULL DEFAULT ''")
            db.execute("UPDATE alerts SET updated_at=created_at WHERE updated_at=''")
            db.execute(
                "INSERT OR IGNORE INTO schema_migrations(version,description,applied_at) VALUES(?,?,?)",
                (4, "Track alert last-update timestamps", datetime.now(timezone.utc).isoformat()),
            )
            db.execute("PRAGMA user_version = 4")

    def seed_demo(self) -> None:
        with self.connection() as db:
            if db.execute("SELECT COUNT(*) FROM assets").fetchone()[0] > 0:
                return
            now = datetime.now(timezone.utc)
            for asset in DEMO_ASSETS:
                db.execute(
                    """INSERT INTO assets(asset_id,name,site,asset_type,rated_capacity_mw,rated_voltage_kv,created_at)
                    VALUES(?,?,?,?,?,?,?)""",
                    (*asset.values(), now.isoformat()),
                )
            rng = random.Random(20261224)
            for asset in DEMO_ASSETS:
                for step in range(56, -1, -1):
                    timestamp = now - timedelta(hours=step * 3)
                    hour_wave = (timestamp.hour / 24.0) * 6.28318
                    temperature = 58 + 4 * (1 + math.sin(hour_wave)) + rng.uniform(-2, 2)
                    vibration = 1.0 + rng.uniform(0, 1.0)
                    voltage = asset["rated_voltage_kv"] * (1 + rng.uniform(-0.012, 0.012))
                    load = asset["rated_capacity_mw"] * rng.uniform(0.48, 0.82)
                    # The seeded operational scenario contains two visible warning conditions.
                    if asset["asset_id"] == "TRF-04":
                        temperature += 30 + (56 - step) * 0.12
                        vibration += 5.4
                        load = max(load * 0.90, asset["rated_capacity_mw"] * 1.0)
                    if asset["asset_id"] == "GEN-01":
                        vibration += 4.8 + (56 - step) * 0.025
                    if asset["asset_id"] == "INV-12" and step < 12:
                        voltage *= 0.89
                    self._insert_demo_reading(db, asset, timestamp, temperature, vibration, voltage, load)

    @staticmethod
    def _insert_demo_reading(
        db: sqlite3.Connection,
        asset: dict[str, Any],
        timestamp: datetime,
        temperature: float,
        vibration: float,
        voltage: float,
        load: float,
    ) -> None:
        from .analytics import AssetEnvelope, assess_condition

        assessment = assess_condition(
            temperature_c=temperature,
            vibration_mm_s=vibration,
            voltage_kv=voltage,
            load_mw=load,
            envelope=AssetEnvelope(asset["rated_capacity_mw"], asset["rated_voltage_kv"]),
        )
        db.execute(
            """INSERT INTO telemetry(asset_id,timestamp,temperature_c,vibration_mm_s,voltage_kv,load_mw,
            risk_index,risk_level,components_json,factors_json,recommendation)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (
                asset["asset_id"], timestamp.isoformat(), temperature, vibration, voltage, load,
                assessment.risk_index, assessment.risk_level,
                json.dumps(assessment.components), json.dumps(assessment.factors), assessment.recommendation,
            ),
        )
        if assessment.risk_level in ("HIGH", "CRITICAL"):
            existing = db.execute(
                "SELECT id FROM alerts WHERE asset_id = ? AND status = 'ACTIVE' LIMIT 1",
                (asset["asset_id"],),
            ).fetchone()
            if existing:
                db.execute(
                    "UPDATE alerts SET created_at=?,severity=?,risk_index=?,description=? WHERE id=?",
                    (timestamp.isoformat(), assessment.risk_level, assessment.risk_index,
                     assessment.recommendation, existing["id"]),
                )
            else:
                db.execute(
                    """INSERT INTO alerts(asset_id,created_at,updated_at,severity,risk_index,title,description)
                    VALUES(?,?,?,?,?,?,?)""",
                    (asset["asset_id"], timestamp.isoformat(), timestamp.isoformat(),
                     assessment.risk_level, assessment.risk_index,
                     f"{assessment.risk_level.title()} condition detected", assessment.recommendation),
                )

    @staticmethod
    def _append_audit_event(
        db: sqlite3.Connection,
        *,
        occurred_at: str,
        request_id: str,
        actor: str,
        action: str,
        entity_type: str,
        entity_id: str,
        details: dict[str, Any],
    ) -> None:
        db.execute(
            """INSERT INTO audit_events(
                occurred_at,request_id,actor,action,entity_type,entity_id,details_json
            ) VALUES(?,?,?,?,?,?,?)""",
            (
                occurred_at,
                request_id or "system",
                actor or "anonymous",
                action,
                entity_type,
                entity_id,
                json.dumps(details, sort_keys=True, separators=(",", ":")),
            ),
        )

    def create_asset(
        self,
        asset: dict[str, Any],
        *,
        actor: str = "anonymous",
        request_id: str = "system",
    ) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        with self.connection() as db:
            db.execute(
                """INSERT INTO assets(asset_id,name,site,asset_type,rated_capacity_mw,rated_voltage_kv,created_at)
                VALUES(?,?,?,?,?,?,?)""",
                (asset["asset_id"], asset["name"], asset["site"], asset["asset_type"],
                 asset["rated_capacity_mw"], asset["rated_voltage_kv"], now),
            )
            self._append_audit_event(
                db,
                occurred_at=now,
                request_id=request_id,
                actor=actor,
                action="asset.created",
                entity_type="asset",
                entity_id=asset["asset_id"],
                details={"asset_type": asset["asset_type"], "site": asset["site"]},
            )
        return self.get_asset(asset["asset_id"])

    def get_asset(self, asset_id: str) -> dict[str, Any] | None:
        with self.connection() as db:
            row = db.execute("SELECT * FROM assets WHERE asset_id = ?", (asset_id,)).fetchone()
        return dict(row) if row else None

    def list_assets(self) -> list[dict[str, Any]]:
        with self.connection() as db:
            rows = db.execute(
                """SELECT a.*, t.timestamp AS last_seen, t.temperature_c, t.vibration_mm_s,
                t.voltage_kv, t.load_mw, t.risk_index, t.risk_level, t.factors_json, t.recommendation
                FROM assets a LEFT JOIN telemetry t ON t.id = (
                    SELECT t2.id FROM telemetry t2 WHERE t2.asset_id = a.asset_id
                    ORDER BY t2.timestamp DESC, t2.id DESC LIMIT 1
                ) ORDER BY COALESCE(t.risk_index, 0) DESC, a.asset_id"""
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["factors"] = json.loads(item.pop("factors_json") or "[]")
            result.append(item)
        return result

    def add_telemetry(
        self,
        asset_id: str,
        reading: dict[str, Any],
        assessment: Any,
        *,
        actor: str = "anonymous",
        request_id: str = "system",
        idempotency_key: str | None = None,
    ) -> int:
        timestamp = reading["timestamp"].astimezone(timezone.utc).isoformat()
        fingerprint_payload = dict(reading)
        fingerprint_payload["timestamp"] = timestamp
        request_hash = hashlib.sha256(
            json.dumps(fingerprint_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        now = datetime.now(timezone.utc)
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if idempotency_key:
                prior = db.execute(
                    "SELECT request_hash, telemetry_id, expires_at FROM idempotency_keys WHERE idempotency_key=?",
                    (idempotency_key,),
                ).fetchone()
                if prior and prior["expires_at"] > now.isoformat():
                    if prior["request_hash"] != request_hash:
                        raise ValueError("Idempotency-Key was already used with a different payload")
                    return int(prior["telemetry_id"])
                if prior:
                    db.execute("DELETE FROM idempotency_keys WHERE idempotency_key=?", (idempotency_key,))
            latest = db.execute(
                "SELECT timestamp FROM telemetry WHERE asset_id=? ORDER BY timestamp DESC, id DESC LIMIT 1",
                (asset_id,),
            ).fetchone()
            if latest and timestamp < latest["timestamp"]:
                raise ValueError("Telemetry timestamp is older than the latest stored reading for this asset")
            cursor = db.execute(
                """INSERT INTO telemetry(asset_id,timestamp,temperature_c,vibration_mm_s,voltage_kv,load_mw,
                risk_index,risk_level,components_json,factors_json,recommendation)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    asset_id, timestamp, reading["temperature_c"], reading["vibration_mm_s"],
                    reading["voltage_kv"], reading["load_mw"], assessment.risk_index,
                    assessment.risk_level, json.dumps(assessment.components),
                    json.dumps(assessment.factors), assessment.recommendation,
                ),
            )
            audit_action = "telemetry.recorded"
            if assessment.risk_level in ("HIGH", "CRITICAL"):
                active = db.execute(
                    "SELECT id FROM alerts WHERE asset_id = ? AND status = 'ACTIVE' LIMIT 1", (asset_id,)
                ).fetchone()
                if not active:
                    db.execute(
                        """INSERT INTO alerts(asset_id,created_at,updated_at,severity,risk_index,title,description)
                        VALUES(?,?,?,?,?,?,?)""",
                        (asset_id, timestamp, timestamp, assessment.risk_level, assessment.risk_index,
                         f"{assessment.risk_level.title()} condition detected", assessment.recommendation),
                    )
                    audit_action = "alert.opened"
                else:
                    db.execute(
                        """UPDATE alerts
                        SET updated_at=?, severity=?, risk_index=?, title=?, description=?
                        WHERE id=? AND status='ACTIVE'""",
                        (
                            timestamp,
                            assessment.risk_level,
                            assessment.risk_index,
                            f"{assessment.risk_level.title()} condition detected",
                            assessment.recommendation,
                            active["id"],
                        ),
                    )
                    audit_action = "alert.updated"
            else:
                resolved = db.execute(
                    "UPDATE alerts SET status='RESOLVED', updated_at=?, resolved_at=? WHERE asset_id=? AND status='ACTIVE'",
                    (timestamp, timestamp, asset_id),
                ).rowcount
                if resolved:
                    audit_action = "alert.resolved"
            self._append_audit_event(
                db,
                occurred_at=timestamp,
                request_id=request_id,
                actor=actor,
                action=audit_action,
                entity_type="telemetry",
                entity_id=str(cursor.lastrowid),
                details={"asset_id": asset_id, "risk_index": assessment.risk_index,
                         "risk_level": assessment.risk_level},
            )
            if idempotency_key:
                db.execute(
                    """INSERT INTO idempotency_keys(
                        idempotency_key,request_hash,telemetry_id,created_at,expires_at
                    ) VALUES(?,?,?,?,?)""",
                    (
                        idempotency_key,
                        request_hash,
                        int(cursor.lastrowid),
                        now.isoformat(),
                        (now + timedelta(hours=24)).isoformat(),
                    ),
                )
            return int(cursor.lastrowid)

    def list_alerts(self, active_only: bool = False, limit: int = 100) -> list[dict[str, Any]]:
        with self.connection() as db:
            query = "SELECT al.*, a.name AS asset_name, a.site FROM alerts al JOIN assets a USING(asset_id)"
            params: list[Any] = []
            if active_only:
                query += " WHERE al.status = 'ACTIVE'"
            query += " ORDER BY al.created_at DESC LIMIT ?"
            params.append(limit)
            rows = db.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def history(self, asset_id: str | None = None, hours: int = 168, limit: int = 500) -> list[dict[str, Any]]:
        since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
        with self.connection() as db:
            query = "SELECT * FROM telemetry WHERE timestamp >= ?"
            params: list[Any] = [since]
            if asset_id:
                query += " AND asset_id = ?"
                params.append(asset_id)
            query += " ORDER BY timestamp DESC LIMIT ?"
            params.append(limit)
            rows = db.execute(query, params).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["components"] = json.loads(item.pop("components_json"))
            item["factors"] = json.loads(item.pop("factors_json"))
            result.append(item)
        return result

    def telemetry_count(self) -> int:
        with self.connection() as db:
            return int(db.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0])

    def telemetry_count_since(self, hours: int) -> int:
        since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
        with self.connection() as db:
            return int(
                db.execute("SELECT COUNT(*) FROM telemetry WHERE timestamp >= ?", (since,)).fetchone()[0]
            )

    def check_database(self) -> bool:
        with self.connection() as db:
            return db.execute("SELECT 1").fetchone()[0] == 1

    def list_audit_events(
        self,
        *,
        limit: int = 100,
        entity_type: str | None = None,
        entity_id: str | None = None,
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM audit_events"
        clauses: list[str] = []
        params: list[Any] = []
        if entity_type:
            clauses.append("entity_type = ?")
            params.append(entity_type)
        if entity_id:
            clauses.append("entity_id = ?")
            params.append(entity_id)
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY occurred_at DESC, id DESC LIMIT ?"
        params.append(limit)
        with self.connection() as db:
            rows = db.execute(query, params).fetchall()
        events = []
        for row in rows:
            event = dict(row)
            event["details"] = json.loads(event.pop("details_json"))
            events.append(event)
        return events

    def audit_event_count(self) -> int:
        with self.connection() as db:
            return int(db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0])
