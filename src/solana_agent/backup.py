from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

# provider_health was added after the first paper database schema; older ledgers
# remain valid and are migrated automatically when the new Journal is opened.
REQUIRED_TABLES = {
    "decisions", "trades", "account_state", "market_observations",
    "quote_observations", "account_snapshots",
}


def inspect_database(path: Path) -> dict[str, Any]:
    """Validate SQLite integrity and the agent's core schema without modifying it."""
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"database file does not exist: {source}")
    uri = source.as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True, timeout=10)
    try:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()
        if integrity is None or integrity[0] != "ok":
            raise RuntimeError(f"SQLite integrity check failed: {integrity}")
        tables = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        missing = REQUIRED_TABLES - tables
        if missing:
            raise RuntimeError("database schema is incomplete: " + ", ".join(sorted(missing)))
        row = connection.execute(
            "SELECT version,payload FROM account_state WHERE id=1"
        ).fetchone()
        if row is not None:
            version, payload = row
            if version != 1:
                raise RuntimeError(f"unsupported account-state version: {version}")
            value = json.loads(payload)
            if not isinstance(value, dict):
                raise RuntimeError("account-state payload is not a JSON object")
        counts = {}
        for table in ("trades", "decisions", "market_observations", "quote_observations"):
            counts[table] = int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
        return {"path": str(source), "integrity": "ok", "tables": len(tables),
                "account_state_present": row is not None, "row_counts": counts}
    except (sqlite3.DatabaseError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"database verification failed: {type(exc).__name__}") from exc
    finally:
        connection.close()


def _copy_database(source: Path, destination: Path) -> None:
    source_uri = source.resolve().as_uri() + "?mode=ro"
    source_db = sqlite3.connect(source_uri, uri=True, timeout=30)
    target_db = sqlite3.connect(destination, timeout=30)
    try:
        source_db.backup(target_db)
        target_db.execute("PRAGMA journal_mode=DELETE")
        target_db.commit()
    finally:
        target_db.close()
        source_db.close()


def create_backup(source: Path, destination: Path) -> dict[str, Any]:
    """Create a consistent online SQLite backup, including committed WAL contents."""
    source = Path(source).expanduser().resolve()
    destination = Path(destination).expanduser().resolve()
    if source == destination:
        raise ValueError("backup destination must differ from the live database")
    if destination.exists():
        raise FileExistsError(destination)
    inspect_database(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".tmp")
    if temporary.exists():
        temporary.unlink()
    try:
        _copy_database(source, temporary)
        result = inspect_database(temporary)
        os.replace(temporary, destination)
        result["path"] = str(destination)
        result["backup_created"] = True
        return result
    finally:
        if temporary.exists():
            temporary.unlink()


def restore_backup(backup: Path, destination: Path, *, replace: bool = False) -> dict[str, Any]:
    """Restore a verified backup atomically; caller must stop the agent first."""
    backup = Path(backup).expanduser().resolve()
    destination = Path(destination).expanduser().resolve()
    if backup == destination:
        raise ValueError("restore source and destination must differ")
    if destination.exists() and not replace:
        raise FileExistsError(f"destination exists; pass --replace to replace it: {destination}")
    if Path(str(destination) + "-wal").exists() or Path(str(destination) + "-shm").exists():
        raise RuntimeError("database sidecar files exist; stop the agent and close SQLite first")
    inspect_database(backup)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".restore.tmp")
    if temporary.exists():
        temporary.unlink()
    try:
        _copy_database(backup, temporary)
        result = inspect_database(temporary)
        os.replace(temporary, destination)
        result["path"] = str(destination)
        result["restored"] = True
        return result
    finally:
        if temporary.exists():
            temporary.unlink()
