from datetime import date
from itertools import product
from typing import get_args

import pytest
from pydantic import ValidationError

from src.config import Settings
from src.errors import Problem
from src.feed import ordering
from src.pagination import search
from src.schemas import Register, Status, TaskPatch, read_date
from src.tasks import validate_transition
from tests.helpers import password


@pytest.mark.parametrize(("old", "new"), list(product(get_args(Status), repeat=2)))
def test_transition_matrix(old, new):
    permitted = {
        "todo": ["in_progress", "cancelled"],
        "in_progress": ["todo", "done", "cancelled"],
        "done": ["in_progress"],
        "cancelled": ["todo"],
    }
    if new in permitted[old]:
        validate_transition(old, new)
    else:
        with pytest.raises(Problem) as e:
            validate_transition(old, new)
        assert e.value.error.code == "invalid_status_transition"


def test_literal_search_and_order():
    assert search(r"100%_") == r"%100\%\_%"
    with pytest.raises(Problem):
        ordering("-missing")
    assert "DESC" in ordering("-priority,title").as_string()


@pytest.mark.parametrize(
    "value", ["a@localhost", "a..b@test.local", "x@-a.local", "X", "@test.local"]
)
def test_email(value):
    with pytest.raises(ValidationError):
        Register(email=value, password=password(), full_name="Тест")


def test_due_dates():
    assert read_date("2026-03-01T01:00:00+03:00") == date(2026, 2, 28)
    assert read_date(date(2026, 2, 3)) == date(2026, 2, 3)
    with pytest.raises(ValueError):
        read_date("2026-02-30")


@pytest.mark.parametrize(
    "patch", [{}, {"version": 1}, {"version": True, "title": "ok"}, {"version": 1, "title": None}]
)
def test_patch_requires_actual_change_and_integer_version(patch):
    with pytest.raises(ValidationError):
        TaskPatch(**patch)


def test_settings(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", password() + password())
    monkeypatch.setenv("CORS_ORIGINS", "https://a.test, https://b.test")
    assert len(Settings.load().origins) == 2
    monkeypatch.setenv("CORS_ORIGINS", "*")
    with pytest.raises(ValueError):
        Settings.load()
    monkeypatch.setenv("JWT_SECRET", "")
    with pytest.raises(ValueError):
        Settings.load()


def test_pool_diagnostic_omits_raw_text():
    import json
    import logging

    from src.db import PoolLog

    log = logging.LogRecord("psycopg.pool", logging.WARNING, "", 0, "private details", (), None)
    output = PoolLog().format(log)
    assert "private" not in output and json.loads(output)["level"] == "WARNING"
