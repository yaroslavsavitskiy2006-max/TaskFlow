from uuid import UUID

from fastapi import APIRouter
from psycopg import Connection, sql

from src.access import task_for
from src.db import DB
from src.errors import Problem, required
from src.pagination import Pages
from src.schemas import Comment, CommentIn, Page
from src.security import Actor

router = APIRouter(tags=["Комментарии"])


def visible(db: Connection, cid: UUID, uid: UUID):
    return required(
        db.execute(
            """SELECT c.* FROM comments c JOIN tasks t ON c.task_id=t.id
        JOIN project_members m ON m.project_id=t.project_id
        WHERE c.id=%s AND m.user_id=%s AND t.deleted_at IS NULL""",
            (cid, uid),
        ).fetchone()
    )


def check_author(db: Connection, cid: UUID, uid: UUID, *, deleting=False):
    comment = visible(db, cid, uid)
    task = task_for(db, comment["task_id"], uid, write=True, lock_parent=True)
    if comment["author_id"] != uid and not (deleting and task["role"] == "owner"):
        raise Problem(403)


@router.post(
    "/tasks/{id}/comments", status_code=201, response_model=Comment, summary="Добавить комментарий"
)
def create_comment(id: UUID, data: CommentIn, actor: Actor, db: DB):
    with db.transaction():
        task_for(db, id, actor.id, write=True, lock_parent=True)
        return db.execute(
            """INSERT INTO comments(task_id,author_id,body) VALUES (%s,%s,%s)
           RETURNING *""",
            (id, actor.id, data.body),
        ).fetchone()


@router.get(
    "/tasks/{id}/comments", response_model=Page[Comment], summary="Показать обсуждение с начала"
)
def list_comments(id: UUID, actor: Actor, db: DB, paging: Pages):
    task_for(db, id, actor.id)
    return paging.fetch(
        db,
        sql.SQL("SELECT * FROM comments WHERE task_id=%(id)s"),
        {"id": id},
        sql.SQL("created_at,id"),
    )


@router.get("/comments/{id}", response_model=Comment, summary="Показать комментарий")
def get_comment(id: UUID, actor: Actor, db: DB):
    return visible(db, id, actor.id)


@router.patch("/comments/{id}", response_model=Comment, summary="Изменить свой комментарий")
def edit_comment(id: UUID, data: CommentIn, actor: Actor, db: DB):
    with db.transaction():
        check_author(db, id, actor.id)
        return required(
            db.execute(
                """UPDATE comments SET body=%s,updated_at=clock_timestamp()
            WHERE id=%s RETURNING *""",
                (data.body, id),
            ).fetchone()
        )


@router.delete(
    "/comments/{id}", status_code=204, summary="Удалить комментарий как автор или владелец"
)
def delete_comment(id: UUID, actor: Actor, db: DB):
    with db.transaction():
        check_author(db, id, actor.id, deleting=True)
        required(db.execute("DELETE FROM comments WHERE id=%s RETURNING id", (id,)).fetchone())
