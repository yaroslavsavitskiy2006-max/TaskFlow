from uuid import UUID

import pytest

from tests.helpers import email, password


def test_auth_01_02_03_07_register(api):
    body = dict(email=email().upper(), password=password(), full_name="Анна", role="admin")
    result = api.call("POST", "/auth/register", body=body, expect=201)
    assert UUID(result["id"]) and result["email"] == body["email"].lower()
    assert result["role"] == "user" and result["full_name"] == "Анна"
    body["email"] = body["email"].lower()
    api.call("POST", "/auth/register", body=body, expect=409, code="email_taken")


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("email", "invalid"),
        ("password", "a1"),
        ("password", "a" * 10),
        ("password", "1" * 10),
        ("full_name", "  "),
    ],
)
def test_auth_04_05_validation(api, field, bad):
    body = dict(email=email(), password=password(), full_name="Анна")
    body[field] = bad
    error = api.call("POST", "/auth/register", body=body, expect=422, code="validation_error")
    assert error["error"]["details"][0]["field"] == field


@pytest.mark.parametrize("body", [{}, None])
def test_auth_06_required(api, body):
    data = api.call("POST", "/auth/register", body=body, expect=422)
    assert {d["field"] for d in data["error"]["details"]} == {"email", "full_name", "password"}


def test_auth_08_09_login(api, owner):
    pair = api.call("POST", "/auth/login", body=owner.credentials())
    assert pair["access_token"] and pair["refresh_token"] and pair["token_type"] == "bearer"
    assert pair["expires_in"] == 900
    responses = [
        api.call(
            "POST",
            "/auth/login",
            body=dict(email=addr, password=password()),
            expect=401,
            code="invalid_credentials",
        )
        for addr in [owner.email, email()]
    ]
    assert responses[0] == responses[1]


def test_auth_11_12_bearer_required(api, owner):
    api.call("GET", "/users/me", expect=401)
    for token in ("invalid", owner.token + ".", owner.refresh):
        api.call("GET", "/users/me", expect=401, headers={"Authorization": "Bearer " + token})


def test_auth_14_15_rotate_family(api, owner):
    old = {"refresh_token": owner.refresh}
    other = api.call("POST", "/auth/login", body=owner.credentials())
    pair = api.call("POST", "/auth/refresh", body=old)
    assert pair["access_token"] != owner.token and pair["refresh_token"] != owner.refresh
    api.call("POST", "/auth/refresh", body=old, expect=401)
    api.call("POST", "/auth/refresh", body={"refresh_token": pair["refresh_token"]}, expect=401)
    api.call("POST", "/auth/refresh", body={"refresh_token": other["refresh_token"]})


def test_auth_16_logout(api, owner):
    body = {"refresh_token": owner.refresh}
    api.call("POST", "/auth/logout", owner, body, 204)
    api.call("POST", "/auth/refresh", body=body, expect=401)


def test_auth_18_limit(api):
    body = {"email": email(), "password": password()}
    for _ in range(5):
        api.call("POST", "/auth/login", body=body, expect=401)
    r = api.raw("POST", "/auth/login", json=body)
    assert r.status_code == 429 and r.json()["error"]["code"] == "rate_limited"
    assert 1 <= int(r.headers["Retry-After"]) <= 60


def test_usr_01_02_03_07_08_profile(api, owner):
    before = api.call("GET", "/users/me", owner)
    assert before["id"] == owner.id
    after = api.call("PATCH", "/users/me", owner, {"full_name": "Иван Петров"})
    assert after["updated_at"] != before["updated_at"] and after["full_name"] == "Иван Петров"
    for body in ({"full_name": "a" * 101}, {"role": "admin", "email": email()}):
        api.call("PATCH", "/users/me", owner, body, 422)
    assert api.call("GET", "/users/me", owner) == after
    api.call("GET", "/admin/users", owner, expect=403)


def test_usr_04_05_06_password(api, owner):
    new = password()
    api.call("PATCH", "/users/me", owner, dict(current_password=password(), new_password=new), 422)
    api.call("PATCH", "/users/me", owner, dict(current_password=owner.password, new_password=new))
    api.call("POST", "/auth/refresh", body={"refresh_token": owner.refresh}, expect=401)
    api.call("POST", "/auth/login", body=owner.credentials(), expect=401)
    api.call("POST", "/auth/login", body={"email": owner.email, "password": new})
