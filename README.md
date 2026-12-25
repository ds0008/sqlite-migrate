# ds-project-4

DS Project 4 - Public repository with tracked engineering issues.

## Schema Migrations

`migrations.py` applies versioned SQLite migrations idempotently and verifies SHA-256 checksums against `schema_migrations`.

Each successful migration records its SQL execution time in
`schema_migrations.duration_ms` as fractional milliseconds. The timer excludes
the history insert and commit. Applying migrations upgrades older history
tables automatically. Previous rows keep a NULL duration because their runtime
is unknown. Status and dry-run checks leave the schema unchanged.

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

## Optional backup before apply

    python cli.py apply app.db migrations --backup-dir backups

Use an existing, private directory. In Python, pass `backup_dir="backups"`
to `apply_migrations`. With pending SQL, the runner takes one SQLite backup
of the main database under the migration lock before the first script runs.
It removes its lock row from the copy so a restored database can run migrations.
Completed files use `backup-<UTC timestamp>-<unique ID>.sqlite3`.

A backup error stops the run. A later SQL failure leaves the snapshot in
place for manual recovery. Dry runs and runs with no pending scripts skip
the backup. Without this option no backup is created.

## Batch imports

Pass import_rows in batch.py a connection, parameterized INSERT statement,
iterable of rows and a validator returning bind parameters. Raise ValueError
for bad input. Row numbers start at one. Set dry_run=True to exercise database
constraints and roll back the batch. Use normal SQLite conflict handling.

Run python cli.py verify app.db migrations to report every missing or modified
historical script. The apply --dry-run command prints pending SQL without executing it.

batch.import_csv accepts an open text stream with a header. Its validator receives
a dictionary for each record. Pass on_error to stream diagnostics with one-based
data row numbers. The optional max_error_rate is checked after each chunk.
Completed chunks remain imported when the threshold is exceeded.
