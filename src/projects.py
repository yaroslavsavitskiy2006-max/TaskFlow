from uuid import UUID

from fastapi import APIRouter
from psycopg import sql

from src.access import project_for
from src.db import DB
from src.pagination import Pages, search
from src.schemas import Page, Project, ProjectIn, ProjectPatch
from src.security import Actor

router = APIRouter(prefix="/projects", tags=["Проекты"])


@router.post(
    "", status_code=201, response_model=Project, summary="Создать проект и стать владельцем"
)
def create_project(data: ProjectIn, actor: Actor, db: DB):
    with db.transaction():
        project = db.execute(
            """INSERT INTO projects(name,description,owner_id)
             VALUES (%s,%s,%s) RETURNING *""",
            (data.name, data.description, actor.id),
        ).fetchone()
        db.execute(
            "INSERT INTO project_members(project_id,user_id,role) VALUES (%s,%s,'owner')",
            (project["id"], actor.id),
        )
        return project


@router.get("", response_model=Page[Project], summary="Мои проекты")
def list_projects(actor: Actor, db: DB, paging: Pages, q: str = "", archived: bool | None = None):
    query = sql.SQL("""SELECT p.* FROM projects p JOIN project_members m ON m.project_id=p.id
        WHERE m.user_id=%(uid)s AND p.name ILIKE %(q)s
        AND (%(archived)s::boolean IS NULL OR p.is_archived=%(archived)s)""")
    return paging.fetch(
        db, query, dict(uid=actor.id, q=search(q), archived=archived), sql.SQL("created_at DESC,id")
    )


@router.get("/{id}", response_model=Project, summary="Получить проект")
def get_project(id: UUID, actor: Actor, db: DB):
    return project_for(db, id, actor.id)


@router.patch("/{id}", response_model=Project, summary="Изменить проект")
def update_project(id: UUID, data: ProjectPatch, actor: Actor, db: DB):
    with db.transaction():
        row = project_for(db, id, actor.id, "manage")
        row.update(data.model_dump(exclude_unset=True))
        return db.execute(
            """UPDATE projects SET name=%(name)s,description=%(description)s,
            updated_at=clock_timestamp() WHERE id=%(id)s RETURNING *""",
            row,
        ).fetchone()


@router.post("/{id}/archive", response_model=Project, summary="Перевести проект в режим чтения")
def archive(id: UUID, actor: Actor, db: DB):
    with db.transaction():
        project_for(db, id, actor.id, "manage")
        return db.execute(
            """UPDATE projects SET is_archived=true,updated_at=clock_timestamp()
            WHERE id=%s RETURNING *""",
            (id,),
        ).fetchone()


@router.delete("/{id}", status_code=204, summary="Удалить проект и его данные")
def delete_project(id: UUID, actor: Actor, db: DB):
    with db.transaction():
        project_for(db, id, actor.id, "manage")
        db.execute("DELETE FROM projects WHERE id=%s", (id,))
