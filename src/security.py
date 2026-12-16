"""Access checks and rotation of per-login refresh token families."""

import hashlib
import math
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg import Connection

from src.db import DB
from src.errors import Problem
from src.schemas import Pair, User

ACCESS_SECONDS = 900
REFRESH_SECONDS = 7 * 86400
HASHER = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
DUMMY = HASHER.hash(secrets.token_urlsafe(32))
BEARER = HTTPBearer(auto_error=False)


def matches(encoded: str, password: str) -> bool:
    try:
        return HASHER.verify(encoded, password)
    except VerificationError:
        return False


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def throttle(db: Connection, ip: str, email: str):
    key = digest(ip + "\0" + email)
    # This transaction also commits when subsequent login checks fail.
    with db.transaction():
        db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (key,))
        db.execute("DELETE FROM login_attempts WHERE tried_at <= now() - interval '60 seconds'")
        window = db.execute(
            """SELECT count(*) AS n,
            EXTRACT(epoch FROM min(tried_at) + interval '60 seconds' - now()) AS wait
            FROM login_attempts WHERE bucket=%s""",
            (key,),
        ).fetchone()
        if window["n"] >= 5:
            raise Problem(429, headers={"Retry-After": str(max(1, math.ceil(window["wait"])))})
        db.execute("INSERT INTO login_attempts(bucket) VALUES (%s)", (key,))


def decode(token: str, key: str, kind: str) -> dict:
    try:
        data = jwt.decode(
            token,
            key,
            algorithms=["HS256"],
            issuer="taskflow",
            options={"require": ["exp", "iat", "jti", "sub", "kind", "epoch"]},
        )
        if data["kind"] != kind:
            raise Problem(401)
        data["sub"] = UUID(data["sub"])
        return data
    except jwt.ExpiredSignatureError as exc:
        raise Problem(401, "token_expired", "Срок действия токена истёк") from exc
    except (jwt.InvalidTokenError, ValueError, TypeError) as exc:
        raise Problem(401) from exc


def issue(db: Connection, key: str, account: dict, family: UUID | None = None) -> Pair:
    now = datetime.now(UTC)

    def sign(kind, ttl):
        return jwt.encode(
            {
                "iss": "taskflow",
                "sub": str(account["id"]),
                "kind": kind,
                "epoch": account["token_epoch"],
                "jti": str(uuid4()),
                "iat": now,
                "exp": now + timedelta(seconds=ttl),
            },
            key,
            algorithm="HS256",
        )

    refresh = sign("refresh", REFRESH_SECONDS)
    db.execute(
        """INSERT INTO refresh_tokens(user_id,family_id,token_hash,expires_at)
                  VALUES (%s,%s,%s,%s)""",
        (
            account["id"],
            family or uuid4(),
            digest(refresh),
            now + timedelta(seconds=REFRESH_SECONDS),
        ),
    )
    return Pair(
        access_token=sign("access", ACCESS_SECONDS),
        refresh_token=refresh,
        expires_in=ACCESS_SECONDS,
    )


def rotate(db: Connection, secret: str, refresh: str) -> Pair:
    claims = decode(refresh, secret, "refresh")
    uid = claims["sub"]
    with db.transaction():
        # All rotations and account changes acquire the account row first.
        account = db.execute(
            """SELECT id,token_epoch FROM users
            WHERE id=%s AND is_active AND token_epoch=%s FOR UPDATE""",
            (uid, claims["epoch"]),
        ).fetchone()
        if not account:
            raise Problem(401)
        token = db.execute(
            """SELECT family_id,revoked_at FROM refresh_tokens
            WHERE token_hash=%s AND user_id=%s AND expires_at>now()""",
            (digest(refresh), uid),
        ).fetchone()
        if not token:
            raise Problem(401)
        family = token["family_id"]
        db.execute(
            "UPDATE refresh_tokens SET revoked_at=now() WHERE family_id=%s AND revoked_at IS NULL",
            (family,),
        )
        if token["revoked_at"] is None:
            return issue(db, secret, account, family)
    # Commit the revocation before signaling that an old refresh was presented.
    raise Problem(401)


def revoke_all(db: Connection, uid: UUID):
    db.execute(
        "UPDATE refresh_tokens SET revoked_at=now() WHERE user_id=%s AND revoked_at IS NULL", (uid,)
    )


def current(
    request: Request,
    db: DB,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(BEARER)],
) -> User:
    if credentials is None:
        raise Problem(401)
    claims = decode(credentials.credentials, request.app.state.config.secret, "access")
    row = db.execute(
        """SELECT id,email,full_name,role,is_active,created_at,updated_at
        FROM users WHERE id=%s AND is_active AND token_epoch=%s""",
        (claims["sub"], claims["epoch"]),
    ).fetchone()
    if not row:
        raise Problem(401)
    request.state.user_id = str(row["id"])
    return User(**row)


Actor = Annotated[User, Depends(current, scope="function")]


def require_admin(actor: Actor) -> User:
    if actor.role != "admin":
        raise Problem(403)
    return actor


Admin = Annotated[User, Depends(require_admin, scope="function")]
