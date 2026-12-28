from __future__ import annotations

import sqlite3

import pytest

from prime.database import Store
from scripts.backup_database import backup_database


def test_backup_uses_consistent_snapshot_and_passes_integrity_check(tmp_path) -> None:
    source = tmp_path / "prime.db"
    store = Store(source)
    store.create_asset({
        "asset_id": "BACKUP-01",
        "name": "Backup transformer",
        "site": "Backup yard",
        "asset_type": "Transformer",
        "rated_capacity_mw": 50,
        "rated_voltage_kv": 33,
    })

    destination = tmp_path / "backups" / "prime-backup.db"
    summary = backup_database(source, destination)

    assert summary["integrity"] == "ok"
    assert summary["schema_version"] == 3
    assert summary["asset_count"] == 1
    assert summary["audit_event_count"] == 1
    assert summary["size_bytes"] > 0

    with sqlite3.connect(destination) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert db.execute("SELECT asset_id FROM assets").fetchone()[0] == "BACKUP-01"


def test_backup_refuses_to_overwrite_without_explicit_permission(tmp_path) -> None:
    source = tmp_path / "prime.db"
    Store(source)
    destination = tmp_path / "prime-backup.db"
    destination.write_text("preserve this file", encoding="utf-8")

    with pytest.raises(FileExistsError):
        backup_database(source, destination)
    assert destination.read_text(encoding="utf-8") == "preserve this file"


def test_backup_rejects_same_source_and_destination(tmp_path) -> None:
    source = tmp_path / "prime.db"
    Store(source)
    with pytest.raises(ValueError, match="differ"):
        backup_database(source, source)
