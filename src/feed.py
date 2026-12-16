from typing import get_args
from uuid import UUID

from fastapi import APIRouter, Query
from psycopg import sql

from src.access import project_for
from src.db import DB
from src.errors import invalid
from src.pagination import Pages, search
from src.schemas import Due, Page, Priority, Status, TaskItem
from src.security import Actor

router = APIRouter(tags=["Задачи"])
FIELDS = {name: sql.Identifier(name) for name in ("created_at", "updated_at", "due_date", "title")}
FIELDS["priority"] = sql.SQL("""CASE priority WHEN 'critical' THEN 4 WHEN 'high' THEN 3
    WHEN 'medium' THEN 2 ELSE 1 END""")


def ordering(spec: str):
    parts = []
    for raw in spec.split(","):
        key = raw.removeprefix("-")
        if key not in FIELDS:
            invalid("sort", "unknown_field")
        direction = (
            sql.SQL(" DESC NULLS LAST") if raw.startswith("-") else sql.SQL(" ASC NULLS LAST")
        )
        parts.append(FIELDS[key] + direction)
    parts.append(sql.Identifier("id"))
    return sql.SQL(", ").join(parts)


@router.get(
    "/projects/{id}/tasks",
    response_model=Page[TaskItem],
    summary="Найти, отсортировать и разбить задачи на страницы",
)
def list_tasks(
    id: UUID,
    actor: Actor,
    db: DB,
    paging: Pages,
    status: str | None = Query(
        None, description="Статусы через запятую, например todo,in_progress"
    ),
    priority: Priority | None = None,
    assignee_id: UUID | None = None,
    due_before: Due | None = None,
    due_after: Due | None = None,
    q: str = "",
    sort: str = Query(
        "-created_at",
        description="created_at, updated_at, due_date, priority, title. Пример -priority,created_at",
        max_length=150,
    ),
):
    project_for(db, id, actor.id)
    filters = [sql.SQL("t.project_id=%(project)s"), sql.SQL("t.deleted_at IS NULL")]
    params = {"project": id}
    if status is not None:
        statuses = [s.strip() for s in status.split(",")]
        if not set(statuses).issubset(get_args(Status)):
            invalid("status", "unknown_status")
        filters.append(sql.SQL("t.status=ANY(%(statuses)s)"))
        params["statuses"] = statuses
    for value, name, condition in (
        (priority, "priority", sql.SQL("t.priority=%(priority)s")),
        (assignee_id, "uid", sql.SQL("t.assignee_id=%(uid)s")),
        (due_before, "before", sql.SQL("t.due_date<=%(before)s")),
        (due_after, "after", sql.SQL("t.due_date>=%(after)s")),
        (search(q) if q else None, "q", sql.SQL("t.title ILIKE %(q)s")),
    ):
        if value is not None:
            params[name] = value
            filters.append(condition)
    query = sql.SQL("SELECT t.* FROM tasks t WHERE {}").format(sql.SQL(" AND ").join(filters))
    expand = sql.SQL("""SELECT p.*, CASE WHEN u.id IS NOT NULL THEN
        jsonb_build_object('id',u.id,'full_name',u.full_name) END AS assignee
        FROM page_rows p LEFT JOIN users u ON u.id=p.assignee_id""")
    return paging.fetch(db, query, params, ordering(sort), expand=expand)
