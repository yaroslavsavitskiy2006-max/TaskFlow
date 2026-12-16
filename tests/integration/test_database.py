import time
from statistics import median

import psycopg
import pytest


def test_tsk_24_soft_delete_and_prj_13_cascades(db, api, owner, project, task):
    cid = api.call("POST", task + "/comments", owner, {"body": "Отчёт"}, 201)["id"]
    tid = task.split("/")[-1]
    api.call("DELETE", task, owner, expect=204)
    assert db.execute("SELECT deleted_at FROM tasks WHERE id=%s", (tid,)).fetchone()[0]
    api.call("DELETE", project, owner, expect=204)
    assert not db.execute("SELECT 1 FROM tasks WHERE id=%s", (tid,)).fetchone()
    assert not db.execute("SELECT 1 FROM comments WHERE id=%s", (cid,)).fetchone()
    assert not db.execute(
        "SELECT 1 FROM project_members WHERE project_id=%s", (project.split("/")[-1],)
    ).fetchone()


def seed(db, project, uid, n):
    db.execute(
        """INSERT INTO tasks(project_id,title,creator_id,assignee_id,priority)
        SELECT %s,'Заявка '||i,%s,%s,(ARRAY['medium','high','critical','low'])[1+i%%4]
        FROM generate_series(1,%s) AS s(i)""",
        (project.split("/")[-1], uid, uid, n),
    )


def test_lst_15_count_queries(db, api, project, owner, monkeypatch, request):
    seed(db, project, owner.id, 30)
    path = project + "/tasks"
    api.call("GET", path, owner)
    calls = []
    original = psycopg.Connection.execute

    def counted(self, query, *args, **kw):
        calls.append(query)
        return original(self, query, *args, **kw)

    monkeypatch.setattr(psycopg.Connection, "execute", counted)
    page = api.call("GET", path, owner)
    assert len(page["items"]) == 20 and all(t["assignee"]["id"] == owner.id for t in page["items"])
    assert 1 <= len(calls) <= 3
    request.config.taskflow_queries = len(calls)


@pytest.mark.performance
def test_lst_16_latency(db, api, project, owner, request):
    seed(db, project, owner.id, 10000)
    path = project + "/tasks"
    samples = []
    for _ in range(200):
        start = time.perf_counter()
        response = api.raw("GET", path, owner)
        samples.append((time.perf_counter() - start) * 1000)
        assert response.status_code == 200 and response.json()["total"] == 10000
    p95 = sorted(samples)[189]
    request.config.taskflow_bench = (median(samples), p95, max(samples))
    assert p95 < 300, f"p95={p95:.2f} ms"
