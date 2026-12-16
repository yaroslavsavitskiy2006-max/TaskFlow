from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from tests.helpers import email


def test_prj_01_04_05_09_15_16(api, owner):
    p = api.call("POST", "/projects", owner, dict(name="Новое приложение", description="План"), 201)
    path = "/projects/" + p["id"]
    assert p["owner_id"] == owner.id and not p["is_archived"]
    assert api.call("GET", path + "/members", owner)[0]["role"] == "owner"
    assert api.call("GET", "/projects", owner)["items"] == [p]
    other = api.account()
    assert not api.call("GET", "/projects", other)["items"]
    api.call("GET", path, other, expect=404)
    api.call("GET", "/projects/" + str(uuid4()), owner, expect=404)
    api.call("GET", "/projects/abc", owner, expect=422)
    edited = api.call("PATCH", path, owner, dict(name="Пилот", description=None))
    assert edited["description"] is None and edited["name"] == "Пилот"


def test_prj_02_03_sizes(api, owner):
    for body in [{"name": "ab"}, {"name": "x" * 101}, {"name": "abc", "description": "д" * 2001}]:
        api.call("POST", "/projects", owner, body, 422)


def test_prj_06_07_08_pages(api, owner):
    for i in range(25):
        api.call("POST", "/projects", owner, {"name": f"Alpha {i}" if i < 4 else f"Beta {i}"}, 201)
    page = api.call("GET", "/projects?page=3&page_size=10", owner)
    assert page["page"] == 3 and len(page["items"]) == 5 and page["total"] == 25
    assert api.call("GET", "/projects?q=alpha", owner)["total"] == 4
    api.call("GET", "/projects?page_size=101", owner, expect=422)


def test_prj_10_14_mem_05_11(api, project, member, viewer):
    for user in [member, viewer]:
        api.call("PATCH", project, user, {"name": "Новый"}, 403)
        api.call("POST", project + "/archive", user, expect=403)
        api.call("POST", project + "/members", user, dict(email=email(), role="member"), 403)
        api.call("DELETE", project, user, expect=403)
    assert len(api.call("GET", project + "/members", viewer)) == 3


def test_prj_11_12_tsk_25_cmt_11_archive(api, owner, project, task):
    comment = api.call("POST", task + "/comments", owner, {"body": "Правка"}, 201)
    assert api.call("POST", project + "/archive", owner)["is_archived"]
    assert api.call("GET", project, owner)["is_archived"]
    assert api.call("GET", "/projects?archived=true", owner)["total"] == 1
    assert not api.call("GET", "/projects?archived=false", owner)["total"]
    api.call("GET", task, owner)
    assert api.call("GET", task + "/comments", owner)["items"] == [comment]
    for method, path, data in [
        ("POST", project + "/tasks", {"title": "В работу"}),
        ("PATCH", project, {"name": "Выпуск"}),
        ("POST", project + "/members", {"email": email(), "role": "viewer"}),
        ("DELETE", project, None),
        ("PATCH", task, {"version": 1, "title": "Правка"}),
        ("DELETE", task, None),
        ("POST", task + "/comments", {"body": "Обновление"}),
        ("PATCH", "/comments/" + comment["id"], {"body": "Итог"}),
        ("DELETE", "/comments/" + comment["id"], None),
    ]:
        api.call(method, path, owner, data, 409, "project_archived")


def test_prj_13_cascade(api, owner, project, task):
    c = api.call("POST", task + "/comments", owner, {"body": "Запись"}, 201)
    api.call("DELETE", project, owner, expect=204)
    for path in [project, task, "/comments/" + c["id"]]:
        api.call("GET", path, owner, expect=404)


def test_mem_01_02_03_04_06_10(api, owner, project, member):
    path = project + "/members"
    person = path + "/" + member.id
    assert api.call("GET", "/projects", member)["items"][0]["id"] == project.split("/")[-1]
    assert api.call("GET", person, member)["role"] == "member"
    for address, role, status in [
        (email(), "viewer", 404),
        (member.email, "member", 409),
        (email(), "superuser", 422),
    ]:
        api.call("POST", path, owner, dict(email=address, role=role), status)
    assert api.call("PATCH", person, owner, {"role": "viewer"})["role"] == "viewer"
    api.call("POST", project + "/tasks", member, {"title": "Черновик"}, 403)
    api.call("DELETE", person, owner, expect=204)
    api.call("GET", project, member, expect=404)


def test_mem_07_08_09_owner(api, owner, project, member):
    path = project + "/members/"
    api.call("PATCH", path + owner.id, owner, {"role": "member"}, 409, "last_owner")
    api.call("DELETE", path + owner.id, owner, expect=409, code="last_owner")
    api.call("PATCH", path + member.id, owner, {"role": "owner"})
    api.call("PATCH", path + owner.id, owner, {"role": "member"})
    assert api.call("GET", project, member)["owner_id"] == member.id


def test_mem_12_unassign(api, owner, project, member):
    t = api.task(owner, project, assignee_id=member.id)
    api.call("DELETE", project + "/members/" + member.id, owner, expect=204)
    after = api.call("GET", "/tasks/" + t["id"], owner)
    assert after["assignee_id"] is None and after["version"] == 2


def test_simultaneous_owner_removal(api, owner, project, member):
    path = project + "/members/"
    api.call("PATCH", path + member.id, owner, {"role": "owner"})

    def remove(person):
        return api.raw("DELETE", path + person.id, person).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(remove, [owner, member])) == [204, 409]
