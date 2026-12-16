"""Small HTTP client for the contract suite. No application or database imports."""

import secrets
from dataclasses import dataclass
from uuid import uuid4

import httpx


def password():
    return secrets.token_urlsafe(15) + "9q"


def email():
    return f"user_{uuid4()}@test.local"


def check_keys(data):
    if isinstance(data, dict):
        assert not {"token_hash", "password_hash", "password"} & data.keys()
        for value in data.values():
            check_keys(value)
    if isinstance(data, list):
        for value in data:
            check_keys(value)


@dataclass
class Account:
    id: str
    email: str
    password: str
    token: str
    refresh: str

    def credentials(self):
        return {"email": self.email, "password": self.password}


class Api:
    def __init__(self, client: httpx.Client, base: str):
        self.client, self.base = client, base.rstrip("/")
        self.root = self.base.removesuffix("/api/v1")

    def raw(self, method, path, who=None, **kwargs):
        headers = kwargs.pop("headers", {}).copy()
        if who is not None:
            headers["Authorization"] = "Bearer " + who.token
        url = (
            self.root + path
            if path.startswith(("/health", "/docs", "/openapi"))
            else self.base + path
        )
        return self.client.request(method, url, headers=headers, **kwargs)

    def call(self, method, path, who=None, body=None, expect=200, code=None, **kw):
        if body is not None:
            kw["json"] = body
        r = self.raw(method, path, who, **kw)
        assert r.status_code == expect, (
            method,
            path,
            r.status_code,
            expect,
            r.text[:150] if r.is_error else "",
        )
        assert r.headers["X-Request-ID"]
        if expect == 204:
            assert r.content == b""
            return None
        assert r.headers["Content-Type"].startswith("application/json")
        data = r.json()
        check_keys(data)
        if expect >= 400:
            error = data["error"]
            assert error["code"] and error["message"]
            if code:
                assert error["code"] == code
        return data

    def account(self):
        auth = {"email": email(), "password": password()}
        user = self.call(
            "POST", "/auth/register", body={**auth, "full_name": "Участник"}, expect=201
        )
        pair = self.call("POST", "/auth/login", body=auth)
        return Account(
            user["id"], **auth, token=pair["access_token"], refresh=pair["refresh_token"]
        )

    def invite(self, owner, path, person, role="member"):
        return self.call(
            "POST", path + "/members", owner, {"email": person.email, "role": role}, 201
        )

    def task(self, owner, path, **kw):
        return self.call("POST", path + "/tasks", owner, {"title": "Разобрать заявку", **kw}, 201)
