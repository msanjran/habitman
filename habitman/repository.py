'''
    Scripts that handle the sort of 'database' side
    or, "SQL" side, of the database queries, additions, and whatnot...
'''

import sqlite3
from dataclasses import fields
from typing import Literal
from datetime import datetime

from habitman.models import Habit, Metric, Instance, InstanceValue

# tables named here in case we change db structure later...
HABIT_TABLE = "habit" 
METRIC_TABLE = "metric"
INSTANCE_TABLE = "instance"
INSTANCE_VALUE_TABLE = "instance_value"
HABIT_COLUMNS = [field.name for field in fields(Habit)]
METRIC_COLUMNS = [field.name for field in fields(Metric)]
INSTANCE_COLUMNS = [field.name for field in fields(Instance)]
INSTANCE_VALUE_COLUMNS = [field.name for field in fields(InstanceValue)]
# VALUE_TYPE = Literal["number","text","bool"] # i dont really get this..
VALUE_TYPE = ["number","text","bool"]

def get_habit(conn: sqlite3.Connection, habit_id: int) -> Habit | None:
    '''
        Get habit row given the habit_id
    '''
    row = conn.execute(
        f"SELECT {', '.join(HABIT_COLUMNS)} FROM {HABIT_TABLE} WHERE habit_id = ?",
        (habit_id,),
    ).fetchone()
    if not row:
        return None
    return Habit(**row)

def list_habits(conn: sqlite3.Connection) -> list[Habit]:
    '''
        A sort of browsing, get all the habits & convert to habits
    '''
    rows = conn.execute(
            f"SELECT {', '.join(HABIT_COLUMNS)} FROM {HABIT_TABLE} ORDER BY name"
        ).fetchall()
    ret = [ Habit(**row) for row in rows ]
    return ret

def list_metrics(conn: sqlite3.Connection, habit_id: int) -> list[Metric]:
    '''
        Get metrics associated with particular habit..
    '''
    rows = conn.execute(
        f"SELECT {', '.join(METRIC_COLUMNS)} FROM {METRIC_TABLE} WHERE habit_id = ? ORDER BY name",
        (habit_id,),
    ).fetchall()
    ret = [ Metric(**row) for row in rows ]
    return ret

def list_instances(conn: sqlite3.Connection, habit_id: int) -> list[Instance]:
    '''
        Get instances associated with particular habit..
    '''
    rows = conn.execute(
        f"SELECT {', '.join(INSTANCE_COLUMNS)} FROM {INSTANCE_TABLE} WHERE habit_id = ? ORDER BY occurred_at",
        (habit_id,),
    ).fetchall()
    ret = [ Instance(**row) for row in rows ]
    return ret

def list_instance_values(conn: sqlite3.Connection, instance_id: int) -> list[InstanceValue]:
    '''
        Get instance values associated with particular instance..
    '''
    rows = conn.execute(
        f"SELECT {', '.join(INSTANCE_VALUE_COLUMNS)} FROM {INSTANCE_VALUE_TABLE} WHERE instance_id = ? ORDER BY metric_id",
        (instance_id,),
    ).fetchall()
    ret = [ InstanceValue(**row) for row in rows ]
    return ret

def list_instance_values_by_metric(conn: sqlite3.Connection, metric_id: int) -> list[InstanceValue]:
    '''
        Get instance values associated with particular metric..
    '''
    rows = conn.execute(
        f"SELECT {', '.join(INSTANCE_VALUE_COLUMNS)} FROM {INSTANCE_VALUE_TABLE} WHERE metric_id = ? ORDER BY instance_id",
        (metric_id,),
    ).fetchall()
    ret = [ InstanceValue(**row) for row in rows ]
    return ret

def list_habit_instance_values(conn: sqlite3.Connection, habit_id: int) -> list[InstanceValue]:
    '''
        All recorded values for every instance of one habit

        Faster version than running 
        values = [iv for log in logs for iv in list_instance_values(conn, log.instance_id)]

        But don't want bloated code...
    '''
    rows = conn.execute(
        f"SELECT {', '.join('v.' + c for c in INSTANCE_VALUE_COLUMNS)} "
        f"FROM {INSTANCE_VALUE_TABLE} AS v "
        f"JOIN {INSTANCE_TABLE} AS i ON i.instance_id = v.instance_id "
        f"WHERE i.habit_id = ?",
        (habit_id,),
    ).fetchall()
    return [InstanceValue(**row) for row in rows]

def add_habit(conn: sqlite3.Connection, name: str, parent_id: int | None) -> Habit:
    '''
        Insert a habit given a parent id (None if top-level) & return it
    '''
    new = conn.execute(
        f"INSERT INTO {HABIT_TABLE} (parent_id, name) VALUES (?, ?) RETURNING {', '.join(HABIT_COLUMNS)}",
        (parent_id, name)
    ).fetchone()
    return Habit(**new)

def add_metric(
        conn: sqlite3.Connection, 
        habit: Habit,
        name: str, 
        type: str, 
        unit: str | None
        ) -> Metric:
    new = conn.execute(
        f"INSERT INTO {METRIC_TABLE} (habit_id, name, type, unit) VALUES (?, ?, ?, ?) "
        f"RETURNING {', '.join(METRIC_COLUMNS)}",
        (habit.habit_id, name, type, unit),
    ).fetchone()
    return Metric(**new)

def add_instance(
        conn: sqlite3.Connection,
        habit_id: int,
        occurred_at: str,
        note: str | None
) -> Instance:

    new = conn.execute(
        f"INSERT INTO {INSTANCE_TABLE} (habit_id, occurred_at, note) VALUES (?, ?, ?) "
        f"RETURNING {', '.join(INSTANCE_COLUMNS)}",
        (habit_id, occurred_at, note),
    ).fetchone()
    return Instance(**new)

def add_instance_value(
        conn: sqlite3.Connection,
        instance_id: int,
        metric_id: int,
        value_num: float | None,
        value_text: str | None
) -> InstanceValue:

    new = conn.execute(
        f"INSERT INTO {INSTANCE_VALUE_TABLE} (instance_id, metric_id, value_num, value_text) VALUES (?, ?, ?, ?) "
        f"RETURNING {', '.join(INSTANCE_VALUE_COLUMNS)}",
        (instance_id, metric_id, value_num, value_text),
    ).fetchone()
    return InstanceValue(**new)

def get_metric_series(
        conn: sqlite3.Connection,
        habit_id: int,
        metric_id: int,
        value_type: str # VALUE_TYPE
) -> list[tuple]:
    '''
        1. get all instances of a habit from instance
        2. get all values of the metric from instance_value
    '''
    if value_type not in VALUE_TYPE:
        raise ValueError(f"'value_type' given ({value_type}) not in {VALUE_TYPE}")
    instances = conn.execute(
        "SELECT instance_id, logged_at, occurred_at FROM instance WHERE habit_id = ?",
        (habit_id,),
    ).fetchall()

    values = conn.execute(
        "SELECT instance_id, value_num, value_text FROM instance_value WHERE metric_id = ?",
        (metric_id,)
    ).fetchall()

    time_of = {row["instance_id"]: row["occurred_at"] for row in instances}
    points = []
    for i, row in enumerate(values):
        value = row["value_num"] if value_type in ["number","bool"] else row["value_text"]
        if value is None:
            raise ValueError(f"Instance value not appropriate type.. Expected {value_type}")
        points.append((time_of[row["instance_id"]], value))

    points.sort() # by date order...
    return points

def modify_habit_parent(
        conn: sqlite3.Connection,
        habit_id: int,
        new_parent_id: int | None
):
    '''
        change the parent of a habit to a new parent...
    '''
    conn.execute(
        f"UPDATE {HABIT_TABLE} SET parent_id = ? WHERE habit_id = ?",
        (new_parent_id, habit_id)
    )
    return None

def delete_instance_value(
        conn: sqlite3.Connection,
        instance_id: int,
        metric_id: int
):
    '''
        delete a particular instance value given the instance & metric id
    '''
    conn.execute(
        f"DELETE FROM {INSTANCE_VALUE_TABLE} WHERE instance_id = ? AND metric_id = ?",
        (instance_id, metric_id)
    )
    return None

def delete_instance(
        conn: sqlite3.Connection,
        instance_id: int
):
    '''
        delete a particular instance given the instance id
    '''
    conn.execute(
        f"DELETE FROM {INSTANCE_TABLE} WHERE instance_id = ?",
        (instance_id,)
    )
    return None

def delete_metric(
        conn: sqlite3.Connection,
        metric_id: int
):
    '''
        delete a particular metric given the metric id
    '''
    conn.execute(
        f"DELETE FROM {METRIC_TABLE} WHERE metric_id = ?",
        (metric_id,)
    )
    return None

def delete_habit(
        conn: sqlite3.Connection,
        habit_id: int
):
    '''
        delete a particular habit given the habit id
    '''
    conn.execute(
        f"DELETE FROM {HABIT_TABLE} WHERE habit_id = ?",
        (habit_id,)
    )
    return None

def change_habit_name(
        conn: sqlite3.Connection,
        habit_id: int,
        new_name: str
):
    '''
        change the name of a habit to a new name...
    '''
    conn.execute(
        f"UPDATE {HABIT_TABLE} SET name = ? WHERE habit_id = ?",
        (new_name, habit_id)
    )
    return None

def change_metric_name(
        conn: sqlite3.Connection,
        metric_id: int,
        new_name: str
):
    '''
        change the name of a metric to a new name...
    '''
    conn.execute(
        f"UPDATE {METRIC_TABLE} SET name = ? WHERE metric_id = ?",
        (new_name, metric_id)
    )
    return None



# ------------------------------------------------------
# can't remember what this stuff was, but keeping it for sake of it

# from datetime import datetime, timezone
# from zoneinfo import ZoneInfo

# local = datetime.strptime("2026-11-14 18:00", "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo("Europe/London"))
# occurred_at = local.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")