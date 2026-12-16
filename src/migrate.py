"""Run ordered, immutable SQL migrations as one PostgreSQL transaction."""

import hashlib
import os
import time
from pathlib import Path

import psycopg

MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"


def migrate(dsn: str, *, wait: int = 40, directory: Path = MIGRATIONS) -> list[str]:
    deadline = time.monotonic() + wait
    while True:
        try:
            conn = psycopg.connect(dsn, connect_timeout=3)
            break
        except psycopg.OperationalError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(1)
    applied = []
    with conn:
        conn.execute("SELECT pg_advisory_xact_lock(91702854)")
        conn.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
            name text PRIMARY KEY, checksum text NOT NULL,
            applied_at timestamptz NOT NULL DEFAULT now())""")
        known = dict(conn.execute("SELECT name,checksum FROM schema_migrations"))
        files = sorted(directory.glob("[0-9]*.sql"))
        if not files or sorted(known) != [f.name for f in files[: len(known)]]:
            raise RuntimeError("Missing or out-of-order migrations")
        for file in files:
            sql = file.read_text(encoding="utf-8")
            digest = hashlib.sha256(sql.encode()).hexdigest()
            if file.name in known:
                if known[file.name] != digest:
                    raise RuntimeError(f"Applied migration changed: {file.name}")
                continue
            conn.execute(sql)
            conn.execute(
                "INSERT INTO schema_migrations(name, checksum) VALUES (%s, %s)", (file.name, digest)
            )
            applied.append(file.name)
    return applied


if __name__ == "__main__":
    print(migrate(os.getenv("DATABASE_URL", "")))
