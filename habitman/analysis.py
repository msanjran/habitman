'''
    Plot data shared by the CLI and the GUI.

    Pure data: no questionary, Rich, Flet or matplotlib in here, so cli.py, gui.py
    (and later the phone app) can all use it.
'''

from __future__ import annotations

import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from habitman.models import Habit, HabitTree, Metric
from habitman.repository import list_instance_values, list_instances, list_metrics
from habitman.utils import _to_local

Row = tuple[int, datetime, float]  # (instance_id, local time, value)

PAIRINGS = ("same log", "same day", "same week")
COMBINES = ("mean", "sum")
RANGES: dict[str, timedelta | None] = {
    "all": None,
    "year": timedelta(days=365),
    "3 months": timedelta(days=91),
    "month": timedelta(days=30),
    "week": timedelta(days=7),
    "day": timedelta(days=1),
}


# ---------------------------------------------------------------- reading values


def series(conn: sqlite3.Connection, habit_id: int, metric: Metric | None) -> list[Row]:
    '''
        (instance_id, local time, value) for each log of a habit, oldest first.
        metric=None means 'n. habit logs': every log counts as 1.
        Only for number/bool metrics (text values can't be turned into numbers).
    '''
    rows: list[Row] = []
    for inst in list_instances(conn, habit_id):
        when = _to_local(inst.occurred_at)
        if metric is None:
            rows.append((inst.instance_id, when, 1.0))
            continue
        for iv in list_instance_values(conn, inst.instance_id):
            if iv.metric_id == metric.metric_id and iv.value is not None:
                rows.append((inst.instance_id, when, float(iv.value)))
    return sorted(rows, key=lambda r: r[1])


def first_log_time(conn: sqlite3.Connection, habit_ids: list[int]) -> datetime | None:
    times = [_to_local(i.occurred_at) for h in habit_ids for i in list_instances(conn, h)]
    return min(times) if times else None


def window_bounds(range_name: str, first: datetime | None, steps_back: int = 0) -> tuple[datetime, datetime]:
    '''
        Start and end of a time range.
        'all' = first log -> now; otherwise the range ends now, moved back `steps_back` ranges.
    '''
    now = datetime.now(first.tzinfo if first else None)
    length = RANGES[range_name]
    if length is None:
        return (first or now - timedelta(days=1)), now
    end = now - length * steps_back
    return end - length, end


# ---------------------------------------------------------------- naming


def habit_path(tree: HabitTree, habit_id: int, sep: str = " › ") -> str:
    ''' For display. get_ancestry includes the habit itself; this makes sure it reads top-down. '''
    chain = list(tree.get_ancestry(habit_id))
    if len(chain) > 1 and chain[0].habit_id == habit_id:
        chain.reverse()
    return sep.join(h.name for h in chain)


def variable_label(habit: Habit, metric: Metric | None, *, with_habit: bool = True, unit: bool = True) -> str:
    ''' 'running: distance (km)', or 'distance (km)' with with_habit=False. '''
    label = metric.name if metric else "n. logs"
    if unit and metric and metric.unit:
        label += f" ({metric.unit})"
    return f"{habit.name}: {label}" if with_habit else label


def plottable_variables(conn: sqlite3.Connection, tree: HabitTree) -> list[tuple[str, Habit, Metric | None]]:
    '''
        Everything that can go on a plot axis: each habit's log count, and each
        number/bool metric. Returned as (display label, habit, metric or None), sorted by path.
    '''
    out: list[tuple[str, Habit, Metric | None]] = []
    for habit in sorted(tree.by_id.values(), key=lambda h: habit_path(tree, h.habit_id)):
        path = habit_path(tree, habit.habit_id)
        out.append((f"{path}: n. logs", habit, None))
        for m in list_metrics(conn, habit.habit_id):
            if m.type in ("number", "bool"):
                out.append((f"{path}: {m.name}", habit, m))
    return out


# ---------------------------------------------------------------- x vs y


def pair_up(x_rows: list[Row], y_rows: list[Row], how: str, combine: str,
            x_is_count: bool, y_is_count: bool) -> list[tuple[float, float]]:
    '''
        Match x values with y values.
        'same log': both values were recorded in one log (two metrics of one habit).
        'same day' / 'same week': values grouped per period; several in one period are
        combined (mean or sum), and log counts are counted. A period where a counted
        habit wasn't logged counts as 0.
    '''
    if how == "same log":
        y_by_log = {i: v for i, _, v in y_rows}
        return [(v, y_by_log[i]) for i, _, v in x_rows if i in y_by_log]

    def period(t: datetime) -> Any:
        return t.date() if how == "same day" else tuple(t.isocalendar())[:2]

    def grouped(rows: list[Row], is_count: bool) -> dict[Any, float]:
        groups: dict[Any, list[float]] = defaultdict(list)
        for _, t, v in rows:
            groups[period(t)].append(v)
        if is_count:
            return {k: float(len(v)) for k, v in groups.items()}
        return {k: sum(v) if combine == "sum" else sum(v) / len(v) for k, v in groups.items()}

    gx, gy = grouped(x_rows, x_is_count), grouped(y_rows, y_is_count)
    keys = set(gx) & set(gy)
    if x_is_count:
        keys |= set(gy)
    if y_is_count:
        keys |= set(gx)
    return [(gx.get(k, 0.0), gy.get(k, 0.0)) for k in sorted(keys)]


def xy_pairs(
    conn: sqlite3.Connection,
    x: tuple[Habit, Metric | None],
    y: tuple[Habit, Metric | None],
    how: str,
    combine: str,
    start: datetime,
    end: datetime,
) -> list[tuple[float, float]]:
    ''' The (x, y) points for an x vs y plot. Raises ValueError if the choice can't work. '''
    (hx, mx), (hy, my) = x, y
    if how == "same log" and hx.habit_id != hy.habit_id:
        raise ValueError("'same log' needs both from the same habit. Try same day or same week.")
    x_rows = [r for r in series(conn, hx.habit_id, mx) if start <= r[1] <= end]
    y_rows = [r for r in series(conn, hy.habit_id, my) if start <= r[1] <= end]
    return pair_up(x_rows, y_rows, how, combine, x_is_count=mx is None, y_is_count=my is None)