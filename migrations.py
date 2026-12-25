"""Versioned SQLite schema migration runner with checksum verification."""

from __future__ import annotations

import hashlib
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter_ns
from uuid import uuid4
from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class Migration:
    version: str
    description: str
    sql: str

    @property
    def checksum(self) -> str:
        return hashlib.sha256(self.sql.encode("utf-8")).hexdigest()


def ensure_migrations_table(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version TEXT PRIMARY KEY,
            description TEXT NOT NULL,
            checksum TEXT NOT NULL,
            applied_at TEXT NOT NULL DEFAULT (datetime('now')),
            duration_ms REAL
        )
        """)
    columns = {row[1].lower() for row in conn.execute("PRAGMA table_info(schema_migrations)")}
    if "duration_ms" not in columns:
        conn.execute("ALTER TABLE schema_migrations ADD COLUMN duration_ms REAL")


def _validated_migrations(migrations):
    """Check the entire input in lexical version order before touching SQLite."""
    scripts = tuple(migrations)
    seen = set()
    previous = None
    for migration in scripts:
        version = migration.version
        if version in seen:
            raise ValueError(f"Duplicate migration {version}")
        if previous is not None and version < previous:
            raise ValueError(f"Out of order migration {version} after {previous}")
        if not migration.sql.strip():
            raise ValueError(f"Empty SQL for migration {version}")
        seen.add(version)
        previous = version
    return scripts


def pending_migrations(conn, migrations):
    return _pending_migrations(conn, _validated_migrations(migrations))


def _pending_migrations(conn, migrations):
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
    ).fetchone()
    existing = (
        dict(conn.execute("SELECT version, checksum FROM schema_migrations")) if exists else {}
    )
    pending = []
    for migration in migrations:
        version = migration.version
        if version not in existing:
            pending.append(migration)
        elif existing[version] != migration.checksum:
            raise RuntimeError(f"Checksum mismatch for migration {version}")
    return pending


def _backup(conn, directory, owner):
    """Snapshot the main database without leaving the runner locked on restore."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    with NamedTemporaryFile(dir=directory, prefix=f"backup-{stamp}-", delete=False) as tmp:
        path = Path(tmp.name)
    try:
        with closing(sqlite3.connect(path)) as copy:
            conn.backup(copy)
            copy.execute("DELETE FROM migration_lock WHERE owner = ?", (owner,))
            copy.commit()
        path.rename(path.with_name(f"backup-{stamp}-{owner}.sqlite3"))
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def apply_migrations(
    conn: sqlite3.Connection, migrations: Sequence[Migration], *, backup_dir: str | Path | None = None
) -> list[str]:
    """Use a dedicated connection and trusted SQL scripts without transaction commands."""
    if conn.in_transaction:
        raise ValueError("An idle connection is required")
    scripts = _validated_migrations(migrations)
    owner = uuid4().hex
    timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]
    conn.execute("PRAGMA busy_timeout = 0")
    try:
        conn.execute("""CREATE TABLE IF NOT EXISTS migration_lock (
            id INTEGER PRIMARY KEY CHECK(id=1), owner TEXT NOT NULL,
            acquired_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
        try:
            conn.execute("INSERT INTO migration_lock(id, owner) VALUES (1, ?)", (owner,))
            conn.commit()
        except sqlite3.IntegrityError as exc:
            conn.rollback()
            raise RuntimeError("Migration runner is locked by another owner") from exc
    finally:
        conn.execute(f"PRAGMA busy_timeout = {timeout}")

    try:
        pending = _pending_migrations(conn, scripts)
        if pending and backup_dir is not None:
            _backup(conn, backup_dir, owner)
        ensure_migrations_table(conn)
        applied = []
        for migration in pending:
            # executescript commits a pre-existing transaction, so begin inside the script.
            started = perf_counter_ns()
            conn.executescript("BEGIN;\n" + migration.sql)
            duration_ms = (perf_counter_ns() - started) / 1_000_000
            conn.execute(
                "INSERT INTO schema_migrations (version, description, checksum, duration_ms) "
                "VALUES (?, ?, ?, ?)",
                (migration.version, migration.description, migration.checksum, duration_ms),
            )
            conn.execute("COMMIT")
            applied.append(migration.version)
        return applied
    finally:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        conn.execute("DELETE FROM migration_lock WHERE owner = ?", (owner,))
        conn.commit()
