import json
import os
import signal
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from psycopg import OperationalError


def test_err_05_nfr_02_recovery(api, local, monkeypatch):
    def offline():
        raise OperationalError("private connection details")

    def fault():
        raise RuntimeError("private SQL details")

    with monkeypatch.context() as patch:
        patch.setattr(local.app.state.pool, "connection", offline)
        api.call("GET", "/health/ready", expect=503, code="unavailable")
        assert api.call("GET", "/health") == {"status": "ok"}
        patch.setattr(local.app.state.pool, "connection", fault)
        error = api.call("GET", "/health/ready", expect=500, code="internal_error")
        assert "private" not in str(error) and "SQL" not in str(error)
    api.call("GET", "/health/ready")


def test_nfr_04_logs_and_cors(api, owner, capfd):
    capfd.readouterr()
    r = api.raw(
        "GET",
        "/users/me",
        owner,
        headers={"Origin": "https://client.test", "X-Request-ID": "log-test"},
    )
    assert r.headers["Access-Control-Allow-Origin"] == "https://client.test"
    output = ""
    for _ in range(100):
        output += capfd.readouterr().out
        if "log-test" in output:
            break
        time.sleep(0.01)
    record = next(x for x in map(json.loads, output.splitlines()) if x["request_id"] == "log-test")
    assert record["path"] == "/api/v1/users/me" and record["method"] == "GET"
    assert record["duration_ms"] >= 0 and record["user_id"] == owner.id and record["status"] == 200
    assert owner.token not in output and owner.password not in output


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signal test")
def test_nfr_07_graceful_shutdown(local, tmp_path):
    # Add a slow endpoint only in a disposable child process. The service image does not include it.
    marker = tmp_path / "started"
    script = """
import asyncio, os, uvicorn
from pathlib import Path
from src.main import create_app
app=create_app()
@app.get("/slow")
async def slow():
    Path(os.environ["MARKER"]).touch()
    await asyncio.sleep(.6)
    return {"finished":True}
uvicorn.run(app,fd=int(os.environ["SOCKET_FD"]),access_log=False,log_level="error",ws="none")
"""
    with socket.socket() as sock, ThreadPoolExecutor(max_workers=1) as pool:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        fd = sock.fileno()
        env = dict(
            os.environ,
            DATABASE_URL=local.dsn,
            JWT_SECRET=local.config.secret,
            SOCKET_FD=str(fd),
            MARKER=str(marker),
        )
        proc = subprocess.Popen([sys.executable, "-c", script], env=env, pass_fds=(fd,))
        try:
            url = f"http://127.0.0.1:{sock.getsockname()[1]}/slow"
            response = pool.submit(httpx.get, url, timeout=12, trust_env=False)
            for _ in range(500):
                if marker.exists() or proc.poll() is not None:
                    break
                time.sleep(0.02)
            assert marker.exists()
            proc.send_signal(signal.SIGTERM)
            assert response.result(timeout=5).json() == {"finished": True}
            assert proc.wait(5) in (0, -signal.SIGTERM)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def test_demo(local, monkeypatch, capsys):
    from src import demo

    monkeypatch.setattr(demo, "BASE", local.url)
    demo.run()
    out = capsys.readouterr().out
    assert "version_conflict" in out and "project_archived" in out and "версия 3" in out
