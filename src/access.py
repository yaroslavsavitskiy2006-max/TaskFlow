"""Always resolve resources through the requesting user's membership."""

from typing import Literal
from uuid import UUID

from psycopg import Connection, sql

from src.errors import Problem, required

Mode = Literal["read", "write", "manage"]


def project_for(db: Connection, project_id: UUID, uid: UUID, mode: Mode = "read") -> dict:
    if mode != "read":
        # Lock parent before reading the current membership in a fresh snapshot.
        lock = sql.SQL("FOR UPDATE") if mode == "manage" else sql.SQL("FOR SHARE")
        required(
            db.execute(
                sql.SQL("""SELECT id FROM projects p WHERE id=%s AND EXISTS
            (SELECT 1 FROM project_members WHERE project_id=p.id AND user_id=%s) {}""").format(
                    lock
                ),
                (project_id, uid),
            ).fetchone()
        )
    row = required(
        db.execute(
            """SELECT p.*,m.role FROM projects p
        JOIN project_members m ON m.project_id=p.id WHERE p.id=%s AND m.user_id=%s""",
            (project_id, uid),
        ).fetchone()
    )
    if mode != "read":
        if row["is_archived"]:
            raise Problem(409, "project_archived", "Проект доступен только для чтения")
        if row["role"] == "viewer" or (mode == "manage" and row["role"] != "owner"):
            raise Problem(403)
    return row


def task_for(db: Connection, task_id: UUID, uid: UUID, *, write=False, lock_parent=False):
    row = required(
        db.execute(
            """SELECT t.*,m.role FROM tasks t JOIN project_members m
        ON t.project_id=m.project_id WHERE t.id=%s AND m.user_id=%s AND t.deleted_at IS NULL""",
            (task_id, uid),
        ).fetchone()
    )
    if write:
        project = project_for(db, row["project_id"], uid, "write")
        row["role"] = project["role"]
        if lock_parent:
            required(
                db.execute(
                    "SELECT id FROM tasks WHERE id=%s AND deleted_at IS NULL FOR SHARE", (task_id,)
                ).fetchone()
            )
    return row
