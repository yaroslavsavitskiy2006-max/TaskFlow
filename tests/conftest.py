import os
import secrets
import socket
import threading
import time
from types import SimpleNamespace
from uuid import uuid4

import httpx
import psycopg
import pytest
import uvicorn
from psycopg import sql
from psycopg.conninfo import make_conninfo

from tests.helpers import Api


@pytest.fixture(scope="session")
def local():
    # A unique schema per run. Never truncate a developer's application tables.
    from src.config import Settings
    from src.main import create_app

    dsn = os.getenv("DATABASE_URL", "")
    name = "test_" + uuid4().hex
    test_dsn = make_conninfo(dsn, options=f"-c search_path={name}")
    config = Settings(test_dsn, secrets.token_urlsafe(40), ("https://client.test",))
    app = create_app(config)
    server = uvicorn.Server(
        uvicorn.Config(
            app, log_level="error", access_log=False, lifespan="on", ws="none", proxy_headers=False
        )
    )
    with psycopg.connect(dsn, autocommit=True) as db, socket.socket() as sock:
        db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(name)))
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}/api/v1"
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(600):
                if server.started:
                    break
                if not thread.is_alive():
                    pytest.fail("Uvicorn stopped on startup")
                time.sleep(0.05)
            assert server.started
            yield SimpleNamespace(dsn=test_dsn, app=app, url=url, config=config)
        finally:
            server.should_exit = True
            thread.join(10)
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(name)))


@pytest.fixture(scope="session")
def api(request):
    if os.getenv("TASKFLOW_TEST_LOCAL") == "1":
        base = request.getfixturevalue("local").url
    else:
        base = os.getenv("BASE_URL", "http://localhost:8000/api/v1")
    with httpx.Client(timeout=10, trust_env=False) as client:
        yield Api(client, base)


@pytest.fixture
def owner(api):
    return api.account()


@pytest.fixture
def project(api, owner):
    row = api.call("POST", "/projects", owner, {"name": "Новая версия"}, 201)
    return "/projects/" + row["id"]


@pytest.fixture
def member(api, owner, project):
    person = api.account()
    api.invite(owner, project, person)
    return person


@pytest.fixture
def viewer(api, owner, project):
    person = api.account()
    api.invite(owner, project, person, "viewer")
    return person


@pytest.fixture
def task(api, owner, project):
    return "/tasks/" + api.task(owner, project)["id"]


@pytest.fixture
def db(local):
    with psycopg.connect(local.dsn, autocommit=True) as conn:
        yield conn


@pytest.fixture
def admin(api, local):
    from src.admin import promote

    user = api.account()
    assert promote(local.dsn, user.email)
    return user


def pytest_terminal_summary(terminalreporter, config):
    if hasattr(config, "taskflow_queries"):
        terminalreporter.write_line(
            f"LST-15 | SQL calls per 20 tasks with assignees: {config.taskflow_queries}"
        )
    if hasattr(config, "taskflow_bench"):
        med, p95, peak = config.taskflow_bench
        terminalreporter.write_line(
            f"LST-16 | 10000 tasks, 200 HTTP GETs | median={med:.2f} ms | p95={p95:.2f} ms | max={peak:.2f} ms"
        )
