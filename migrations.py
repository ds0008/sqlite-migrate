"""Versioned SQLite schema migration runner with checksum verification."""

from __future__ import annotations

import hashlib
import sqlite3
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
            applied_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """)


def pending_migrations(conn, migrations):
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
    ).fetchone()
    existing = (
        dict(conn.execute("SELECT version, checksum FROM schema_migrations")) if exists else {}
    )
    pending = []
    seen = set()
    for migration in migrations:
        version = migration.version
        if version in seen:
            raise ValueError(f"Duplicate migration {version}")
        seen.add(version)
        if version not in existing:
            pending.append(migration)
        elif existing[version] != migration.checksum:
            raise RuntimeError(f"Checksum mismatch for migration {version}")
    return pending


def apply_migrations(conn: sqlite3.Connection, migrations: Sequence[Migration]) -> list[str]:
    """Use a dedicated connection and trusted SQL scripts without transaction commands."""
    if conn.in_transaction:
        raise ValueError("An idle connection is required")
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
        ensure_migrations_table(conn)
        applied = []
        for migration in pending_migrations(conn, migrations):
            # executescript commits a pre-existing transaction, so begin inside the script.
            conn.executescript("BEGIN;\n" + migration.sql)
            conn.execute(
                "INSERT INTO schema_migrations (version, description, checksum) VALUES (?, ?, ?)",
                (migration.version, migration.description, migration.checksum),
            )
            conn.execute("COMMIT")
            applied.append(migration.version)
        return applied
    finally:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        conn.execute("DELETE FROM migration_lock WHERE owner = ?", (owner,))
        conn.commit()
