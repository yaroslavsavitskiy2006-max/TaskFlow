from uuid import UUID

from fastapi import APIRouter
from psycopg import Connection

from src.access import project_for, task_for
from src.db import DB
from src.errors import Problem, invalid, required
from src.schemas import Task, TaskIn, TaskPatch
from src.security import Actor

router = APIRouter(tags=["Задачи"])

TRANSITIONS = {
    "todo": {"in_progress", "cancelled"},
    "in_progress": {"todo", "done", "cancelled"},
    "done": {"in_progress"},
    "cancelled": {"todo"},
}


def validate_transition(old: str, new: str):
    if new not in TRANSITIONS[old]:
        raise Problem(409, "invalid_status_transition", "Недопустимый переход между статусами")


def assignee(db: Connection, pid: UUID, uid: UUID | None):
    if (
        uid is not None
        and not db.execute(
            """SELECT 1 FROM project_members
        WHERE project_id=%s AND user_id=%s""",
            (pid, uid),
        ).fetchone()
    ):
        invalid("assignee_id", "not_project_member")


@router.post("/projects/{id}/tasks", status_code=201, response_model=Task, summary="Создать задачу")
def create_task(id: UUID, data: TaskIn, actor: Actor, db: DB):
    with db.transaction():
        project_for(db, id, actor.id, "write")
        assignee(db, id, data.assignee_id)
        return db.execute(
            """INSERT INTO tasks(project_id,title,description,status,priority,
                           assignee_id,creator_id,due_date)
             VALUES (%(pid)s,%(title)s,%(description)s,%(status)s,%(priority)s,
                     %(assignee_id)s,%(creator)s,%(due_date)s) RETURNING *""",
            {**data.model_dump(), "pid": id, "creator": actor.id},
        ).fetchone()


@router.get("/tasks/{id}", response_model=Task, summary="Получить задачу")
def get_task(id: UUID, actor: Actor, db: DB):
    return task_for(db, id, actor.id)


def version_conflict():
    return Problem(
        409, "version_conflict", "Задача уже изменена. Обновите данные и повторите запрос"
    )


@router.patch("/tasks/{id}", response_model=Task, summary="Изменить задачу с проверкой версии")
def edit_task(id: UUID, data: TaskPatch, actor: Actor, db: DB):
    with db.transaction():
        row = task_for(db, id, actor.id, write=True)
        if data.version != row["version"]:
            raise version_conflict()
        if data.status is not None:
            validate_transition(row["status"], data.status)
        if data.assignee_id is not None:
            assignee(db, row["project_id"], data.assignee_id)
        row.update(data.model_dump(exclude_unset=True))
        changed = db.execute(
            """UPDATE tasks SET title=%(title)s,description=%(description)s,
            status=%(status)s,priority=%(priority)s,assignee_id=%(assignee_id)s,
            due_date=%(due_date)s,version=version+1,updated_at=clock_timestamp()
            WHERE id=%(id)s AND version=%(version)s AND deleted_at IS NULL RETURNING *""",
            row,
        ).fetchone()
        if not changed:
            required(
                db.execute(
                    "SELECT id FROM tasks WHERE id=%s AND deleted_at IS NULL", (id,)
                ).fetchone()
            )
            raise version_conflict()
        return changed


@router.delete("/tasks/{id}", status_code=204, summary="Пометить задачу удалённой")
def remove_task(id: UUID, actor: Actor, db: DB):
    with db.transaction():
        task = task_for(db, id, actor.id, write=True)
        if task["role"] != "owner" and task["creator_id"] != actor.id:
            raise Problem(403)
        required(
            db.execute(
                """UPDATE tasks SET deleted_at=clock_timestamp(),updated_at=clock_timestamp(),
            version=version+1 WHERE id=%s AND deleted_at IS NULL RETURNING id""",
                (id,),
            ).fetchone()
        )
