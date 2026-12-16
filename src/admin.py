"""Promote a registered account using console access to the deployment."""

import argparse
import os

import psycopg


def promote(dsn: str, email: str) -> bool:
    with psycopg.connect(dsn) as db:
        return bool(
            db.execute(
                """UPDATE users SET role='admin',updated_at=clock_timestamp()
            WHERE lower(email)=%s RETURNING id""",
                (email.strip().lower(),),
            ).fetchone()
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("email")
    if not promote(os.getenv("DATABASE_URL", ""), parser.parse_args().email):
        raise SystemExit("Пользователь не найден")
    print("Роль admin назначена")
