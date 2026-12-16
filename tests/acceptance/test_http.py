from uuid import UUID


def test_err_01_to_04_envelope(api):
    api.call("GET", "/missing", expect=404, code="not_found")
    api.call("DELETE", "/auth/login", expect=405)
    api.call(
        "POST",
        "/auth/register",
        content=b"{",
        headers={"Content-Type": "application/json"},
        expect=400,
        code="bad_request",
    )


def test_sec_01_02_private_resources(api, owner, project, task):
    person = api.account()
    comment = api.call("POST", task + "/comments", owner, {"body": "Заметка"}, 201)
    for path, patch in [
        (project, {"name": "Новая версия"}),
        (task, {"version": 1, "title": "Новое название"}),
        ("/comments/" + comment["id"], {"body": "Изменение"}),
        (project + "/members/" + owner.id, {"role": "viewer"}),
    ]:
        for method in ["GET", "PATCH", "DELETE"]:
            api.call(method, path, person, patch if method == "PATCH" else None, 404, "not_found")


def test_sec_03_limit(api):
    api.call("POST", "/auth/login", content=b" " * 1048577, expect=413)
    api.call("POST", "/auth/login", content=iter([b" " * 600000, b" " * 500000]), expect=413)


def test_sec_04_05_nfr_01_02_03_headers(api):
    r = api.raw(
        "GET", "/health", headers={"Origin": "https://unknown.invalid", "X-Request-ID": "abc-123"}
    )
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    assert r.headers["X-Request-ID"] == "abc-123" and "Access-Control-Allow-Origin" not in r.headers
    assert (
        r.headers["X-Content-Type-Options"] == "nosniff" and r.headers["X-Frame-Options"] == "DENY"
    )
    ready = api.raw("GET", "/health/ready")
    assert ready.status_code == 200 and UUID(ready.headers["X-Request-ID"])


def test_swagger(api):
    assert "SwaggerUIBundle" in api.raw("GET", "/docs").text
    for asset in ["swagger-ui.css", "swagger-ui-bundle.js"]:
        response = api.client.get(api.root + "/static-offline-docs/" + asset)
        assert response.status_code == 200 and len(response.content) > 10000
    schema = api.raw("GET", "/openapi.json")
    assert (
        schema.status_code == 200
        and "password_hash" not in schema.text
        and "token_hash" not in schema.text
    )
    paths = schema.json()["paths"]
    assert sum(map(len, paths.values())) >= 29
    assert paths["/api/v1/tasks/{id}"]["patch"]["security"]
