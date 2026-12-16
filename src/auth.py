from fastapi import APIRouter, Request
from psycopg.errors import UniqueViolation

from src.db import DB
from src.errors import Problem
from src.schemas import Login, Pair, Refresh, Register, User
from src.security import DUMMY, HASHER, Actor, digest, issue, matches, rotate, throttle

router = APIRouter(prefix="/auth", tags=["Аутентификация"])


@router.post("/register", status_code=201, response_model=User, summary="Зарегистрироваться")
def register(data: Register, db: DB):
    try:
        return db.execute(
            """INSERT INTO users(email,full_name,password_hash)
                        VALUES (%s,%s,%s) RETURNING id,email,full_name,role,is_active,created_at,updated_at""",
            (data.email, data.full_name, HASHER.hash(data.password)),
        ).fetchone()
    except UniqueViolation as exc:
        raise Problem(409, "email_taken", "Адрес уже зарегистрирован") from exc


@router.post("/login", response_model=Pair, summary="Получить пару токенов")
def login(data: Login, request: Request, db: DB):
    throttle(db, request.client.host if request.client else "local", data.email)
    with db.transaction():
        account = db.execute(
            """SELECT id,password_hash,is_active,token_epoch FROM users
                           WHERE lower(email)=%s FOR UPDATE""",
            (data.email,),
        ).fetchone()
        valid = matches(account["password_hash"] if account else DUMMY, data.password)
        if not account or not valid:
            raise Problem(401, "invalid_credentials", "Неверный email или пароль")
        if not account["is_active"]:
            raise Problem(403, "account_disabled", "Аккаунт заблокирован")
        request.state.user_id = str(account["id"])
        return issue(db, request.app.state.config.secret, account)


@router.post("/refresh", response_model=Pair, summary="Обменять refresh-токен один раз")
def refresh(data: Refresh, request: Request, db: DB):
    return rotate(db, request.app.state.config.secret, data.refresh_token)


@router.post("/logout", status_code=204, summary="Отозвать refresh-токен")
def logout(data: Refresh, actor: Actor, db: DB):
    with db.transaction():
        db.execute("SELECT id FROM users WHERE id=%s FOR UPDATE", (actor.id,))
        db.execute(
            """UPDATE refresh_tokens SET revoked_at=now()
                      WHERE user_id=%s AND token_hash=%s AND revoked_at IS NULL""",
            (actor.id, digest(data.refresh_token)),
        )
