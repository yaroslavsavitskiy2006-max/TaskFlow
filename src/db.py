import json
import logging
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from src.config import Settings


class PoolLog(logging.Formatter):
    """Emit diagnostics without including connection strings or server messages."""

    def format(self, record):
        return json.dumps(
            dict(
                event="database_pool",
                level=record.levelname,
                method=None,
                path=None,
                status=None,
                duration_ms=None,
                request_id=None,
                user_id=None,
            )
        )


def make_pool(settings: Settings):
    log = logging.getLogger("psycopg.pool")
    handler = logging.StreamHandler()
    handler.setFormatter(PoolLog())
    log.handlers[:] = [handler]
    log.propagate = False
    return ConnectionPool(
        settings.dsn,
        min_size=1,
        max_size=settings.pool_size,
        timeout=3,
        open=False,
        kwargs={"autocommit": True, "row_factory": dict_row, "connect_timeout": 3},
        configure=configure,
    )


def configure(conn: Connection):
    conn.execute("SET TIME ZONE 'UTC'")


def connection(request: Request) -> Iterator[Connection]:
    with request.app.state.pool.connection() as conn:
        yield conn


DB = Annotated[Connection, Depends(connection, scope="function")]
