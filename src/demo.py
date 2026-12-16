"""A short, repeatable HTTP demonstration for a local development instance."""

import json
import os
import secrets
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

BASE = os.getenv("BASE_URL", "http://127.0.0.1:8000/api/v1").rstrip("/")


def call(method, path, body=None, token=None, expected=200):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    payload = json.dumps(body).encode() if body is not None else None
    req = Request(BASE + path, payload, headers, method=method)
    try:
        response = urlopen(req, timeout=10)
    except HTTPError as exc:
        response = exc
    with response:
        data = json.load(response)
        print(f"{response.status}  {method:5}  {path}")
        if response.status != expected:
            raise RuntimeError(data.get("error", {}).get("code", "Unexpected response"))
        return data


def account(name):
    auth = {"email": f"demo_{uuid4()}@test.local", "password": secrets.token_urlsafe(24) + "x9"}
    user = call("POST", "/auth/register", {**auth, "full_name": name}, expected=201)
    token = call("POST", "/auth/login", auth)["access_token"]
    return user, token


def run():
    _, owner = account("Владелец")
    user, member = account("Исполнитель")
    project = call("POST", "/projects", {"name": "Подготовка релиза"}, owner, 201)
    path = "/projects/" + project["id"]
    call("POST", path + "/members", {"email": user["email"], "role": "member"}, owner, 201)
    task = call(
        "POST",
        path + "/tasks",
        {"title": "Проверить сборку", "assignee_id": user["id"]},
        owner,
        201,
    )
    target = "/tasks/" + task["id"]
    updated = call("PATCH", target, {"version": 1, "status": "in_progress"}, member)
    conflict = call("PATCH", target, {"version": 1, "title": "Старая правка"}, owner, 409)
    print("Ожидаемый конфликт", conflict["error"]["code"])
    call("POST", target + "/comments", {"body": "Сборка проверена"}, member, 201)
    final = call("PATCH", target, {"version": updated["version"], "status": "done"}, member)
    print(
        f"Задача «{final['title']}» завершена. Статус {final['status']}, версия {final['version']}."
    )
    call("POST", path + "/archive", {}, owner)
    blocked = call("POST", target + "/comments", {"body": "Новая запись"}, member, 409)
    print("Ожидаемая блокировка", blocked["error"]["code"])


if __name__ == "__main__":
    run()
