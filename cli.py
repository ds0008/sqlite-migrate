"""Run python cli.py status DATABASE MIGRATIONS_DIR or apply ... [--dry-run]."""

import argparse
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from migrations import Migration, apply_migrations, pending_migrations


def verify(conn, scripts):
    checksums = {s.version: s.checksum for s in scripts}
    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
    ).fetchone():
        return []
    errors = []
    for version, digest in conn.execute(
        "SELECT version, checksum FROM schema_migrations ORDER BY version"
    ):
        if version not in checksums:
            errors.append(f"Missing migration {version}")
        elif checksums[version] != digest:
            errors.append(f"Checksum mismatch for migration {version}")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["status", "apply", "verify"])
    parser.add_argument("database", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--backup-dir", type=Path, help="snapshot before applying pending SQL")
    args = parser.parse_args()
    if not args.directory.is_dir():
        parser.error("expected a migrations directory")
    try:
        scripts = [
            Migration(p.stem, p.name, p.read_text(encoding="utf-8"))
            for p in sorted(args.directory.glob("*.sql"))
        ]
        apply = args.command == "apply" and not args.dry_run
        target = args.database if apply or args.database.exists() else ":memory:"
        with closing(sqlite3.connect(target, timeout=0)) as conn:
            if args.command == "verify":
                errors = verify(conn, scripts)
                for error in errors:
                    print(error, file=sys.stderr)
                if errors:
                    return 1
                print("All applied checksums match")
                return 0
            if apply:
                applied = apply_migrations(conn, scripts, backup_dir=args.backup_dir)
                print("Applied:", ", ".join(applied) or "none")
            else:
                pending = pending_migrations(conn, scripts)
                for script in scripts:
                    print(script.version, "pending" if script in pending else "applied")
                    if args.dry_run and script in pending:
                        print(script.sql)
                print(f"{len(pending)} pending")
        return 0
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
