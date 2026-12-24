'''
    The limits, enforced through services against a real (temporary) database.
    Run from the repo root: pytest tests/test_services_limits.py
'''
import pytest

from habitman import limits as L
from habitman.db import connect, make_databases
from habitman.repository import list_instances, list_metrics
from habitman import services as S


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "test.db")
    make_databases(c)
    yield c
    c.close()


def test_habit_name_rules(conn):
    S.create_habit(conn, "  running  ", None, [])
    tree = S.load_habit_tree(conn)
    assert [h.name for h in tree.habits] == ["running"]          # stored trimmed
    for bad in ["", "a" * (L.MAX_HABIT_NAME + 1), "fit->ness", "tab\there", "Running"]:
        with pytest.raises(ValueError):
            S.create_habit(conn, bad, None, [])


def test_rename_to_different_case_is_allowed(conn):
    h = S.create_habit(conn, "running", None, [])
    S.modify_habit_name(conn, h, "Running")
    assert S.load_habit_tree(conn).by_id[h.habit_id].name == "Running"


def test_depth_limit(conn):
    parent = None
    for level in range(L.MAX_DEPTH):
        parent = S.create_habit(conn, f"level {level + 1}", parent.habit_id if parent else None, [])
    with pytest.raises(ValueError, match="levels deep"):
        S.create_habit(conn, "too deep", parent.habit_id, [])


def test_moving_a_subtree_respects_depth(conn):
    chain = None
    for level in range(L.MAX_DEPTH - 1):
        chain = S.create_habit(conn, f"c{level}", chain.habit_id if chain else None, [])
    a = S.create_habit(conn, "a", None, [])
    S.create_habit(conn, "b", a.habit_id, [])                     # a has 2 levels
    with pytest.raises(ValueError, match="levels deep"):
        S.change_habit_parent(conn, a, chain.habit_id)


def test_metric_rules(conn):
    m = lambda name, t="number", u=None: {"name": name, "type": t, "unit": u}
    with pytest.raises(ValueError):
        S.create_habit(conn, "x", None, [m("distance"), m("Distance")])     # duplicate, any case
    with pytest.raises(ValueError):
        S.create_habit(conn, "x", None, [m("colour", t="colour")])
    with pytest.raises(ValueError):
        S.create_habit(conn, "x", None, [m(f"m{i}") for i in range(L.MAX_METRICS_PER_HABIT + 1)])
    h = S.create_habit(conn, "gym", None, [m(f"m{i}") for i in range(L.MAX_METRICS_PER_HABIT)])
    with pytest.raises(ValueError, match="at most"):
        S.add_single_metric(conn, h, "one more", "number", "", [])
    h2 = S.create_habit(conn, "run", None, [])
    metric = S.add_single_metric(conn, h2, " distance ", "number", "  ", [])
    assert (metric.name, metric.unit) == ("distance", None)        # trimmed, empty unit -> NULL


def test_log_values_and_note(conn):
    h = S.create_habit(conn, "run", None, [
        {"name": "distance", "type": "number", "unit": "km"},
        {"name": "outside", "type": "bool", "unit": None},
        {"name": "route", "type": "text", "unit": None},
    ])
    ms = list_metrics(conn, h.habit_id)                            # ordered by name: distance, outside, route
    S.log_habit(conn, h, ms, [5.2, True, "  park  "], "  nice  ")
    S.log_habit(conn, h, ms, [None, None, ""], None)               # empty is fine
    bad_rows = [
        [float("nan"), True, "x"],
        [float("inf"), True, "x"],
        [True, True, "x"],                                         # bool where a number goes
        [5, 1, "x"],                                               # 1 where yes/no goes
        [5, True, "x" * (L.MAX_TEXT_VALUE + 1)],
    ]
    for row in bad_rows:
        with pytest.raises(ValueError):
            S.log_habit(conn, h, ms, row, None)
    with pytest.raises(ValueError):
        S.log_habit(conn, h, ms, [1, True, "x"], "n" * (L.MAX_NOTE + 1))
    logs = list_instances(conn, h.habit_id)
    assert len(logs) == 2 and logs[0].note == "nice"


def test_logs_per_day_cap(conn):
    h = S.create_habit(conn, "tap", None, [])
    for _ in range(L.MAX_LOGS_PER_HABIT_PER_DAY):
        S.log_habit(conn, h, [], [], None)
    with pytest.raises(ValueError, match="logs today"):
        S.log_habit(conn, h, [], [], None)


def test_remove_metric_takes_the_metric(conn):
    h = S.create_habit(conn, "run", None, [{"name": "distance", "type": "number", "unit": None}])
    (metric,) = list_metrics(conn, h.habit_id)
    S.remove_metric(conn, metric)
    assert list_metrics(conn, h.habit_id) == []