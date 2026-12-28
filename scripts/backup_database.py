"""Create and verify a consistent SQLite database backup."""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import tempfile
from pathlib import Path
from typing import Any


def backup_database(
    source: str | Path,
    destination: str | Path,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Use SQLite's online backup API and verify the resulting database."""
    source_path = Path(source).expanduser().resolve()
    destination_path = Path(destination).expanduser().resolve()
    if not source_path.is_file():
        raise FileNotFoundError(f"Source database does not exist: {source_path}")
    if source_path == destination_path:
        raise ValueError("Backup destination must differ from the source database")
    if destination_path.exists() and not overwrite:
        raise FileExistsError(f"Backup destination already exists: {destination_path}")

    destination_path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination_path.name}.",
        suffix=".tmp",
        dir=destination_path.parent,
    )
    os.close(descriptor)
    temporary_path = Path(temporary_name)
    source_connection: sqlite3.Connection | None = None
    destination_connection: sqlite3.Connection | None = None
    try:
        source_uri = source_path.as_uri() + "?mode=ro"
        source_connection = sqlite3.connect(source_uri, uri=True, timeout=15)
        destination_connection = sqlite3.connect(temporary_path, timeout=15)
        source_connection.backup(destination_connection, pages=256, sleep=0.05)

        integrity = destination_connection.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise RuntimeError(f"Backup integrity check failed: {integrity}")

        tables = {
            row[0]
            for row in destination_connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        }

        def count_rows(table: str) -> int | None:
            if table not in tables:
                return None
            return int(destination_connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])

        summary = {
            "integrity": integrity,
            "schema_version": int(destination_connection.execute("PRAGMA user_version").fetchone()[0]),
            "table_count": len(tables),
            "asset_count": count_rows("assets"),
            "telemetry_count": count_rows("telemetry"),
            "alert_count": count_rows("alerts"),
            "audit_event_count": count_rows("audit_events"),
        }
        destination_connection.close()
        destination_connection = None
        source_connection.close()
        source_connection = None

        if destination_path.exists() and not overwrite:
            raise FileExistsError(f"Backup destination already exists: {destination_path}")
        os.replace(temporary_path, destination_path)
        summary["destination"] = str(destination_path)
        summary["size_bytes"] = destination_path.stat().st_size
        return summary
    finally:
        if destination_connection is not None:
            destination_connection.close()
        if source_connection is not None:
            source_connection.close()
        temporary_path.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a verified SQLite backup of PRIME.")
    parser.add_argument(
        "--source",
        default=os.getenv("PRIME_DATABASE_PATH", "data/prime.db"),
        help="Path to the source SQLite database (defaults to PRIME_DATABASE_PATH).",
    )
    parser.add_argument("--destination", required=True, help="Destination path for the backup database.")
    parser.add_argument("--overwrite", action="store_true", help="Replace an existing destination file.")
    args = parser.parse_args()
    try:
        result = backup_database(args.source, args.destination, overwrite=args.overwrite)
    except (OSError, ValueError, sqlite3.Error, RuntimeError) as exc:
        parser.exit(1, f"Backup failed: {exc}\n")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
