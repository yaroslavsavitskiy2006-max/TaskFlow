import time
from uuid import uuid4

import jwt
import pytest

from src.migrate import migrate
from src.security import HASHER, digest


def test_auth_10_usr_09_10_11_admin(api, owner, admin):
    listing = api.call("GET", "/admin/users", admin)
    assert listing["total"] >= 2 and listing["page_size"] == 20
    path = "/admin/users/" + owner.id
    api.call("PATCH", path, admin, {"is_active": False})
    api.call("GET", "/users/me", owner, expect=401)
    api.call("POST", "/auth/login", body=owner.credentials(), expect=403, code="account_disabled")
    api.call("PATCH", path, admin, {"is_active": True})
    api.call("GET", "/users/me", owner, expect=401)
    api.call("POST", "/auth/refresh", body={"refresh_token": owner.refresh}, expect=401)
    api.call("POST", "/auth/login", body=owner.credentials())


def test_auth_13_expiry(local, api, owner):
    now = int(time.time())
    token = jwt.encode(
        dict(
            sub=owner.id,
            kind="access",
            epoch=0,
            iss="taskflow",
            jti=str(uuid4()),
            iat=now - 1200,
            exp=now - 300,
        ),
        local.config.secret,
        algorithm="HS256",
    )
    api.call(
        "GET",
        "/users/me",
        headers={"Authorization": "Bearer " + token},
        expect=401,
        code="token_expired",
    )


def test_auth_17_storage(db, owner):
    ph, th = db.execute(
        """SELECT password_hash,token_hash FROM users JOIN refresh_tokens r
             ON users.id=r.user_id WHERE users.id=%s""",
        (owner.id,),
    ).fetchone()
    assert ph.startswith("$argon2id$") and HASHER.verify(ph, owner.password)
    assert digest(owner.refresh) == th


def test_nfr_06_idempotent_migrations(local, db, tmp_path):
    before = db.execute("SELECT * FROM schema_migrations ORDER BY name").fetchall()
    assert len(before) >= 3 and migrate(local.dsn) == []
    assert db.execute("SELECT * FROM schema_migrations ORDER BY name").fetchall() == before
    with pytest.raises(RuntimeError):
        migrate(local.dsn, directory=tmp_path)
