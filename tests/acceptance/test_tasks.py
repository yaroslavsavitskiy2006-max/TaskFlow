from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest


def test_tsk_01_02_03_09_10(api, project, member, viewer):
    row = api.task(member, project)
    path = "/tasks/" + row["id"]
    assert row["creator_id"] == member.id and row["assignee_id"] is None
    assert (row["status"], row["priority"], row["version"]) == ("todo", "medium", 1)
    assert api.call("GET", path, member) == api.call("GET", path, viewer) == row
    stranger = api.account()
    for person, code in [(stranger, 404), (viewer, 403)]:
        api.call("POST", project + "/tasks", person, {"title": "Задача"}, code)
        api.call("PATCH", path, person, {"version": 1, "title": "Обновление"}, code)
        api.call("DELETE", path, person, expect=code)
    api.call("GET", path, stranger, expect=404)


def test_tsk_04_05_06_08_validation(api, owner, project):
    other = api.account()
    for data in [
        {"title": ""},
        {"title": "x" * 201},
        {"priority": "urgent"},
        {"status": "finished"},
        {"assignee_id": other.id},
        {"due_date": "01.12.2026"},
    ]:
        api.call("POST", project + "/tasks", owner, {"title": "Первая", **data}, 422)


def test_tsk_07_19_20_assign(api, owner, project, member):
    t = api.task(owner, project, assignee_id=member.id)
    path = "/tasks/" + t["id"]
    assert t["assignee_id"] == member.id
    api.call("PATCH", path, owner, {"version": 1, "assignee_id": str(uuid4())}, 422)
    for name in ("id", "project_id", "creator_id"):
        api.call("PATCH", path, owner, {"version": 1, name: str(uuid4())}, 422)
    assert api.call("GET", path, member) == t
    assert (
        api.call("PATCH", path, member, {"version": 1, "assignee_id": None})["assignee_id"] is None
    )


def test_tsk_11_12_13_version(api, member, task):
    before = api.call("GET", task, member)
    api.call("PATCH", task, member, {"title": "Новая"}, 422)
    changed = api.call("PATCH", task, member, {"title": "Готово", "version": 1})
    assert changed["version"] == 2 and changed["updated_at"] != before["updated_at"]
    api.call("PATCH", task, member, {"title": "Старая", "version": 1}, 409, "version_conflict")
    assert api.call("GET", task, member) == changed


def test_tsk_14_race(api, owner, task):
    gate = Barrier(2)

    def edit(title):
        gate.wait(5)
        return api.raw("PATCH", task, owner, json={"title": title, "version": 1})

    with ThreadPoolExecutor(max_workers=2) as pool:
        ok, conflict = sorted(pool.map(edit, ["Первый", "Второй"]), key=lambda r: r.status_code)
    assert (ok.status_code, conflict.status_code) == (200, 409)
    assert conflict.json()["error"]["code"] == "version_conflict"
    assert api.call("GET", task, owner) == ok.json() and ok.json()["version"] == 2


@pytest.mark.parametrize(
    "steps",
    [
        ["in_progress", "done", "in_progress", "todo"],
        ["cancelled", "todo"],
        ["in_progress", "cancelled"],
    ],
)
def test_tsk_15_17_transitions(api, owner, task, steps):
    for version, status in enumerate(steps, 1):
        changed = api.call("PATCH", task, owner, dict(version=version, status=status))
        assert changed["status"] == status and changed["version"] == version + 1


@pytest.mark.parametrize(("start", "end"), [("todo", "done"), ("done", "cancelled")])
def test_tsk_16_18_bad_transition(api, owner, project, start, end):
    t = api.task(owner, project, status=start)
    path = "/tasks/" + t["id"]
    api.call("PATCH", path, owner, dict(version=1, status=end), 409, "invalid_status_transition")
    assert api.call("GET", path, owner) == t


def test_tsk_21_22_23_delete(api, owner, member, project, task):
    api.call("DELETE", task, member, expect=403)
    for actor in [member, owner]:
        path = "/tasks/" + api.task(member, project)["id"]
        assert api.call("GET", project + "/tasks", actor)["total"] == 2
        api.call("DELETE", path, actor, expect=204)
        api.call("GET", path, actor, expect=404)
        rows = api.call("GET", project + "/tasks", actor)
        assert rows["total"] == 1 and rows["items"][0]["id"] == task.split("/")[-1]
