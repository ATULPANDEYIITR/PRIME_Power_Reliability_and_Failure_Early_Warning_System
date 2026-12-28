# SQLite backup and recovery

## Create a verified backup

PRIME uses SQLite's online backup API so the database snapshot is consistent while the application is running. The helper verifies the copied database with `PRAGMA integrity_check` before publishing the destination file.

From the repository root:

```bash
python scripts/backup_database.py --destination backups/prime-$(date -u +%Y%m%dT%H%M%SZ).db
```

On Windows PowerShell:

```powershell
$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
python scripts/backup_database.py --destination "backups/prime-$stamp.db"
```

The source defaults to `PRIME_DATABASE_PATH`, or `data/prime.db` when the variable is unset. Use `--source` to select another database. Existing destinations are never overwritten unless `--overwrite` is explicitly supplied.

The command prints a JSON verification summary including schema version, asset/telemetry/alert/audit counts, file size, and integrity result. Store the backup in an access-controlled location and encrypt it at rest according to the organisation's data-handling policy.

## Restore procedure

1. Stop the PRIME service or use an isolated recovery environment.
2. Preserve the current database file before replacing anything.
3. Verify the backup by running `python scripts/backup_database.py --source <backup-file> --destination <verification-copy>`.
4. Confirm the output reports `"integrity": "ok"` and the expected schema version and record counts.
5. Restore the verified database to the configured `PRIME_DATABASE_PATH`.
6. Start PRIME and verify `/api/v1/health`, `/api/v1/ready`, and the fleet overview.
7. Record the restore event in the organisation's incident/change process.

Do not restore over an active database. Test backups and recovery on a schedule; a successful backup command does not replace a documented recovery-time and recovery-point objective.
