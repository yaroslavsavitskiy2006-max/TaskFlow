from uuid import UUID

from fastapi import APIRouter
from psycopg import sql

from src.db import DB
from src.errors import invalid, required
from src.pagination import Pages
from src.schemas import Active, Page, ProfilePatch, User
from src.security import HASHER, Actor, Admin, matches, revoke_all

router = APIRouter(tags=["Пользователи"])


@router.get("/users/me", response_model=User, summary="Мой профиль")
def profile(actor: Actor):
    return actor


@router.patch("/users/me", response_model=User, summary="Изменить имя или пароль")
def edit_profile(data: ProfilePatch, actor: Actor, db: DB):
    with db.transaction():
        if data.new_password:
            row = db.execute(
                "SELECT password_hash FROM users WHERE id=%s FOR UPDATE", (actor.id,)
            ).fetchone()
            if not data.current_password or not matches(
                row["password_hash"], data.current_password
            ):
                invalid("current_password", "incorrect")
            db.execute(
                "UPDATE users SET password_hash=%s,token_epoch=token_epoch+1 WHERE id=%s",
                (HASHER.hash(data.new_password), actor.id),
            )
            revoke_all(db, actor.id)
        return db.execute(
            """UPDATE users SET full_name=coalesce(%s,full_name),updated_at=clock_timestamp()
            WHERE id=%s RETURNING id,email,full_name,role,is_active,created_at,updated_at""",
            (data.full_name, actor.id),
        ).fetchone()


@router.get("/admin/users", response_model=Page[User], summary="Все пользователи · admin")
def all_users(actor: Admin, db: DB, paging: Pages):
    return paging.fetch(
        db,
        sql.SQL("SELECT id,email,full_name,role,is_active,created_at,updated_at FROM users"),
        {},
        sql.SQL("created_at DESC,id"),
    )


@router.patch(
    "/admin/users/{id}", response_model=User, summary="Заблокировать или разблокировать · admin"
)
def set_active(id: UUID, data: Active, actor: Admin, db: DB):
    with db.transaction():
        user = required(
            db.execute(
                """UPDATE users SET is_active=%s,
            token_epoch=token_epoch+CASE WHEN %s THEN 0 ELSE 1 END,updated_at=clock_timestamp()
            WHERE id=%s RETURNING id,email,full_name,role,is_active,created_at,updated_at""",
                (data.is_active, data.is_active, id),
            ).fetchone()
        )
        if not data.is_active:
            revoke_all(db, id)
        return user
