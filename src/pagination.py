from typing import Annotated

from fastapi import Depends, Query
from psycopg import Connection, sql

from src.errors import invalid


class Paging:
    def __init__(
        self,
        page: Annotated[int, Query(ge=1, le=2147483647)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    ):
        self.page = page
        self.size = page_size

    def fetch(
        self,
        db: Connection,
        query: sql.Composable,
        params: dict,
        order: sql.Composable,
        *,
        expand: sql.Composable | None = None,
    ):
        # The count and rows share a snapshot. The scalar count survives an empty page.
        # Optional joins run on the chosen page, not on all rows matching the filters.
        rows = expand if expand is not None else sql.SQL("SELECT * FROM page_rows")
        stmt = sql.SQL("""
            WITH filtered AS NOT MATERIALIZED ({}),
            page_rows AS (SELECT * FROM filtered ORDER BY {} LIMIT %(limit)s OFFSET %(offset)s),
            expanded AS ({})
            SELECT (SELECT count(*) FROM filtered) AS total,
                   COALESCE((SELECT jsonb_agg(expanded ORDER BY {}) FROM expanded), '[]'::jsonb) AS items
        """).format(query, order, rows, order)
        row = db.execute(
            stmt, {**params, "limit": self.size, "offset": (self.page - 1) * self.size}
        ).fetchone()
        return dict(**row, page=self.page, page_size=self.size)


Pages = Annotated[Paging, Depends()]


def search(value: str):
    if "\0" in value:
        invalid("q")
    return "%" + value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
