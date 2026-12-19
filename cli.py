"""Run python cli.py status DATABASE MIGRATIONS_DIR or apply ... [--dry-run]."""

import argparse
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from migrations import Migration, apply_migrations, pending_migrations


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["status", "apply"])
    parser.add_argument("database", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--dry-run", action="store_true")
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
            if apply:
                print("Applied:", ", ".join(apply_migrations(conn, scripts)) or "none")
            else:
                pending = pending_migrations(conn, scripts)
                for script in scripts:
                    print(script.version, "pending" if script in pending else "applied")
                print(f"{len(pending)} pending")
        return 0
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
