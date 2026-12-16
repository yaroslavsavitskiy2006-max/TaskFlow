from datetime import date, timedelta

import pytest


def test_lst_01_to_09_11_12_filters_and_order(api, owner, project, member):
    path = project + "/tasks"
    statuses = ["todo", "in_progress", "done", "cancelled"]
    priorities = ["low", "medium", "high", "critical"]
    tasks = []
    for i in range(30):
        tasks.append(
            api.task(
                owner,
                project,
                title=f"{'БаГ' if i % 2 else 'Тест'} {i}",
                status=statuses[i % 4],
                priority=priorities[(i // 2) % 4],
                assignee_id=member.id if i % 3 else owner.id,
                due_date=str(date(2026, 11, 20) + timedelta(days=i * 2)),
            )
        )

    page = api.call("GET", path, owner)
    assert (page["page"], page["page_size"], page["total"], len(page["items"])) == (1, 20, 30, 20)

    def get(**filters):
        return api.call("GET", path, member, params={"page_size": 100, **filters})

    expected = [t for t in tasks if t["status"] == "todo"]
    for filters, subset in [
        ({"status": "todo"}, expected),
        ({"status": "todo,in_progress"}, [t for t in tasks if t["status"] in statuses[:2]]),
        ({"priority": "high"}, [t for t in tasks if t["priority"] == "high"]),
        ({"assignee_id": member.id}, [t for t in tasks if t["assignee_id"] == member.id]),
        (
            {"due_after": "2026-12-01", "due_before": "2026-12-31"},
            [t for t in tasks if "2026-12-01" <= t["due_date"] <= "2026-12-31"],
        ),
    ]:
        result = get(**filters)
        assert result["total"] == len(subset)
        assert {t["id"] for t in result["items"]} == {t["id"] for t in subset}
    assert get(q="баг") == get(q="БАГ") and get(q="баг")["total"] == 15
    newest = get(sort="-created_at")["items"]
    assert [r["id"] for r in newest] == [t["id"] for t in reversed(tasks)]
    ranked = get(sort="-priority,created_at")["items"]
    assert [r["id"] for r in ranked] == [
        t["id"]
        for t in sorted(tasks, key=lambda t: (-priorities.index(t["priority"]), t["created_at"]))
    ]
    later = get(status="todo", page=2, page_size=5)
    assert later["total"] == len(expected) and len(later["items"]) == len(expected) - 5
    assert get(page=999)["items"] == [] and get(page=999)["total"] == 30


@pytest.mark.parametrize(
    "query", ["sort=password", "page=0", "page_size=-1", "status=unknown", "due_after=abc"]
)
def test_lst_10_13_bad_query(api, project, owner, query):
    api.call("GET", project + "/tasks?" + query, owner, expect=422)


def test_lst_14_search_is_literal(api, project, owner):
    title = "100%_готово, O'Reilly"
    api.task(owner, project, title=title)
    path = project + "/tasks"
    for text, count in [("' ; --", 0), ("100%_", 1), ("100_X", 0), ("O'Reilly", 1)]:
        assert api.call("GET", path, owner, params={"q": text})["total"] == count
    assert api.call("GET", path, owner)["total"] == 1
