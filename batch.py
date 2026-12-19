"""Bulk import into an existing table using a caller-supplied INSERT."""

import sqlite3
from uuid import uuid4


def import_rows(conn, insert_sql, rows, validate, *, dry_run=False):
    """validate(row) returns bind parameters or raises ValueError. Never commit an outer transaction."""
    errors = []
    total = 0
    batch = "batch_" + uuid4().hex
    conn.execute(f"SAVEPOINT {batch}")
    try:
        for total, row in enumerate(rows, 1):
            conn.execute("SAVEPOINT current_row")
            try:
                conn.execute(insert_sql, validate(row))
            except (ValueError, sqlite3.IntegrityError, sqlite3.DataError) as exc:
                conn.execute("ROLLBACK TO current_row")
                errors.append({"row": total, "error": str(exc)})
            finally:
                conn.execute("RELEASE current_row")
        if dry_run:
            conn.execute(f"ROLLBACK TO {batch}")
    except BaseException:
        conn.execute(f"ROLLBACK TO {batch}")
        raise
    finally:
        conn.execute(f"RELEASE {batch}")
    return {
        "total": total,
        "succeeded": total - len(errors),
        "failed": len(errors),
        "errors": errors,
    }
