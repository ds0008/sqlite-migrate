# ds-project-4

DS Project 4 - Public repository with tracked engineering issues.

## Schema Migrations

`migrations.py` applies versioned SQLite migrations idempotently and verifies SHA-256 checksums against `schema_migrations`.

## Rollback / Forward-Fix Policy

- Never edit an already-applied migration; checksum verification will fail loudly.
- Prefer forward-fix migrations for destructive changes in production.

## Run Tests

```bash
python -m unittest -v
```

## Command line

Place trusted SQL scripts in a directory with zero-padded version filenames
such as 001.sql and 002.sql. Do not include transaction control statements.
The runner sorts filenames lexically and checks the recorded checksums.

    python cli.py status app.db migrations
    python cli.py apply app.db migrations --dry-run
    python cli.py apply app.db migrations

Dry runs list pending versions without executing the SQL. Each applied script
commits with its history row. Use a dedicated idle connection. After a crash,
inspect migration_lock and confirm the owner is no longer running before
manually clearing a stale lock.

## Batch imports

Pass import_rows in batch.py a connection, parameterized INSERT statement,
iterable of rows and a validator returning bind parameters. Raise ValueError
for bad input. Row numbers start at one. Set dry_run=True to exercise database
constraints and roll back the batch. Use normal SQLite conflict handling.
