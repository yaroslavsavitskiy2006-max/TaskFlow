def test_cmt_01_02_03_04_12_comments(api, task, member, viewer):
    path = task + "/comments"
    api.call("POST", path, viewer, {"body": "abc"}, 403)
    for value in ["", "a" * 2001, "   "]:
        api.call("POST", path, member, {"body": value}, 422)
    body = "<script>alert(1)</script>"
    first = api.call("POST", path, member, {"body": body}, 201)
    assert first["author_id"] == member.id and first["body"] == body
    for i in range(24):
        api.call("POST", path, member, {"body": f"Сообщение {i}"}, 201)
    page = api.call("GET", path + "?page_size=10", viewer)
    assert page["total"] == 25 and len(page["items"]) == 10 and page["items"][0] == first
    assert page["items"] == sorted(page["items"], key=lambda x: x["created_at"])


def test_cmt_05_to_10_moderation(api, owner, member, project, task):
    other = api.account()
    api.invite(owner, project, other)

    def post():
        return api.call("POST", task + "/comments", member, {"body": "Отчёт"}, 201)

    initial = post()
    path = "/comments/" + initial["id"]
    for person in (other, owner):
        api.call("PATCH", path, person, {"body": "Изменено"}, 403)
    api.call("DELETE", path, other, expect=403)
    edited = api.call("PATCH", path, member, {"body": "Последняя версия"})
    assert edited["updated_at"] != initial["updated_at"] and edited["body"] == "Последняя версия"
    assert api.call("GET", path, owner) == edited
    api.call("DELETE", path, member, expect=204)
    api.call("DELETE", "/comments/" + post()["id"], owner, expect=204)
    cid = post()["id"]
    api.call("DELETE", task, owner, expect=204)
    api.call("POST", task + "/comments", member, {"body": "Обсуждение"}, 404)
    api.call("GET", "/comments/" + cid, owner, expect=404)
