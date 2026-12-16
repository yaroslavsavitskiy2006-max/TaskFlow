from uuid import UUID

from fastapi import APIRouter
from psycopg import Connection

from src.access import project_for
from src.db import DB
from src.errors import Problem, required
from src.schemas import Invite, Member, RoleIn
from src.security import Actor

router = APIRouter(prefix="/projects/{id}/members", tags=["Участники"])


def member(db: Connection, pid: UUID, uid: UUID):
    return required(
        db.execute(
            """SELECT m.*,u.email,u.full_name FROM project_members m
           JOIN users u ON u.id=m.user_id WHERE m.project_id=%s AND m.user_id=%s""",
            (pid, uid),
        ).fetchone()
    )


@router.get("", response_model=list[Member], summary="Показать участников")
def list_members(id: UUID, actor: Actor, db: DB):
    project_for(db, id, actor.id)
    return db.execute(
        """SELECT m.*,u.email,u.full_name FROM project_members m
                        JOIN users u ON u.id=m.user_id WHERE m.project_id=%s
                        ORDER BY m.joined_at,m.user_id""",
        (id,),
    ).fetchall()


@router.get("/{user_id}", response_model=Member, summary="Получить участника")
def get_member(id: UUID, user_id: UUID, actor: Actor, db: DB):
    project_for(db, id, actor.id)
    return member(db, id, user_id)


@router.post("", status_code=201, response_model=Member, summary="Добавить участника по email")
def invite(id: UUID, data: Invite, actor: Actor, db: DB):
    with db.transaction():
        project_for(db, id, actor.id, "manage")
        uid = required(
            db.execute("SELECT id FROM users WHERE lower(email)=%s", (data.email,)).fetchone()
        )["id"]
        inserted = db.execute(
            """INSERT INTO project_members(project_id,user_id,role)
              VALUES (%s,%s,%s) ON CONFLICT DO NOTHING""",
            (id, uid, data.role),
        )
        if not inserted.rowcount:
            raise Problem(409, "already_member", "Пользователь уже состоит в проекте")
        return member(db, id, uid)


def transfer_if_needed(db: Connection, project: dict, uid: UUID):
    pid = project["id"]
    if member(db, pid, uid)["role"] != "owner":
        return
    other = db.execute(
        """SELECT user_id FROM project_members WHERE project_id=%s AND user_id<>%s
                     AND role='owner' ORDER BY joined_at,user_id LIMIT 1""",
        (pid, uid),
    ).fetchone()
    if not other:
        raise Problem(409, "last_owner", "В проекте должен остаться владелец")
    if uid == project["owner_id"]:
        db.execute(
            "UPDATE projects SET owner_id=%s, updated_at=clock_timestamp() WHERE id=%s",
            (other["user_id"], pid),
        )


@router.patch("/{user_id}", response_model=Member, summary="Сменить роль")
def change_role(id: UUID, user_id: UUID, data: RoleIn, actor: Actor, db: DB):
    with db.transaction():
        project = project_for(db, id, actor.id, "manage")
        if data.role != "owner":
            transfer_if_needed(db, project, user_id)
        db.execute(
            "UPDATE project_members SET role=%s WHERE project_id=%s AND user_id=%s",
            (data.role, id, user_id),
        )
        return member(db, id, user_id)


@router.delete("/{user_id}", status_code=204, summary="Убрать участника и снять назначения")
def remove_member(id: UUID, user_id: UUID, actor: Actor, db: DB):
    with db.transaction():
        project = project_for(db, id, actor.id, "manage")
        transfer_if_needed(db, project, user_id)
        db.execute(
            """UPDATE tasks SET assignee_id=NULL,version=version+1,updated_at=clock_timestamp()
                   WHERE project_id=%s AND assignee_id=%s""",
            (id, user_id),
        )
        db.execute("DELETE FROM project_members WHERE project_id=%s AND user_id=%s", (id, user_id))
