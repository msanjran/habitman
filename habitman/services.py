'''
    Scripts that handle the sort of 'user' side
    or, "non-SQL" side, of the database queries, additions, and whatnot...
'''

import sqlite3
from dataclasses import fields
from datetime import datetime, timezone

from habitman import limits
from habitman.models import Habit, Metric, HabitTree
from habitman.repository import (
    add_habit, 
    add_metric, 
    add_instance,
    add_instance_value,
    list_habits,
    list_metrics,
    list_instances,
    list_instance_values,
    list_instance_values_by_metric,
    modify_habit_parent,
    delete_instance_value,
    delete_instance,
    delete_metric,
    delete_habit,
    change_habit_name,
    change_metric_name
)
from habitman.utils import (
    habit_name_error, 
    metric_name_precheck,
    to_db_time,
    _to_local,
    LOCAL_TZ
)

def load_habit_tree(conn: sqlite3.Connection) -> HabitTree:
    return HabitTree(list_habits(conn))

def _depth(tree: HabitTree, habit_id: int | None) -> int:
    ''' Level of a habit (top level = 1); 0 for "no habit" (the root). '''
    return len(tree.get_ancestry(habit_id))

def _height(tree: HabitTree, habit_id: int) -> int:
    ''' Levels in a habit's subtree, counting itself (a habit with no children = 1). '''
    return 1 + max((_height(tree, child.habit_id) for child in tree.children.get(habit_id, [])), default=0)

def _check_metric_dict(metric: dict) -> dict:
    ''' One metric from a 'create habit' form or the assistant: checked and cleaned. '''
    name = limits.clean(metric.get("name"))
    unit = limits.clean(metric.get("unit")) or None
    limits.check(limits.metric_name_error(name))
    limits.check(limits.metric_type_error(metric.get("type")))
    limits.check(limits.unit_error(unit))
    return {"name": name, "type": metric["type"], "unit": unit}

def _logs_today(conn: sqlite3.Connection, habit_id: int) -> int:
    today = datetime.now(LOCAL_TZ).date()
    return sum(1 for i in list_instances(conn, habit_id) if _to_local(i.occurred_at).date() == today)

def create_habit(
        conn: sqlite3.Connection, 
        name: str,
        parent_id: int | None,
        metrics: list[dict]
        ) -> Habit:
    ''' Make a habit from 'prompt_habit_creation' '''
    tree = load_habit_tree(conn)
    name = limits.clean(name)
    if parent_id is not None and parent_id not in tree.by_id:
        raise ValueError(f"parent habit {parent_id} doesn't exist")
    limits.check(habit_name_error(tree, parent_id, name))
    limits.check(limits.depth_error(_depth(tree, parent_id) + 1))
    limits.check(limits.metric_count_error(0, adding=len(metrics)))
    metrics = [_check_metric_dict(m) for m in metrics]
    limits.check(limits.duplicate_names_error([m["name"] for m in metrics]))
    with conn:
        # check whether the habits don't overlap
        habit = add_habit(conn, name, parent_id)
        # add default metric...
        # metric_dt = add_metric(conn, habit, "datetime", "text", unit=None)
        for metric_dict in metrics: 
            add_metric(
                conn, 
                habit, 
                metric_dict['name'], 
                metric_dict['type'],
                metric_dict['unit']
            )
    return habit

def log_habit(
        conn: sqlite3.Connection,
        habit: Habit,
        metrics: list[Metric],
        user_metrics: list,
        note: str | None
        # occurred_at: datetime, # todo: ask user for it earlier?
) -> None:
    '''
        add instance of a habit and the corresponding values into the table...
    '''
    if len(metrics) != len(user_metrics):
        raise ValueError(f"mismatch in metrics while logging habit {habit.name}")
    note = limits.clean(note) or None
    limits.check(limits.note_error(note))
    limits.check(limits.logs_today_error(_logs_today(conn, habit.habit_id)))

    log_metrics = {}
    for metric, user_metric in zip(metrics, user_metrics):
        if isinstance(user_metric, str):
            user_metric = limits.clean(user_metric) or None   # empty text counts as "not filled in"
        if user_metric is None:
            continue
        if error := limits.metric_value_error(metric.type, user_metric):
            raise ValueError(f"{metric.name}: {error}")
        if metric.type == "number":
            log_metrics[metric.metric_id] = (float(user_metric), "value_num")
        elif metric.type == "bool":
            log_metrics[metric.metric_id] = (int(user_metric), "value_num")
        else:
            log_metrics[metric.metric_id] = (user_metric, "value_text")

    occurred_at = datetime.now(timezone.utc) # time of logging and whatnot...
    with conn:
        instance = add_instance(
            conn,
            habit.habit_id,
            to_db_time(occurred_at),
            note
        )
        for metric_id, metric_value in log_metrics.items():
            instance_value = add_instance_value(
                conn,
                instance.instance_id,
                metric_id,
                metric_value[0] if metric_value[1] == "value_num" else None,
                metric_value[0] if metric_value[1] == "value_text" else None,
            )
    return None

def add_single_metric(
        conn: sqlite3.Connection,
        habit: Habit,
        name: str,
        mtype: str,
        unit: str | None,
        existing: list[Metric]
        ) -> Metric:
    ''' test metric before adding '''  
    checked = _check_metric_dict({"name": name, "type": mtype, "unit": unit})
    name, unit = checked["name"], checked["unit"]
    existing = list_metrics(conn, habit.habit_id)   # the database, not the caller's possibly stale list
    limits.check(limits.metric_count_error(len(existing)))
    limits.check(metric_name_precheck([metric_.name for metric_ in existing] + [name]))
    with conn:
        metric = add_metric(
            conn,
            habit,
            name,
            mtype,
            unit
        )
    return metric

def change_habit_parent(
        conn: sqlite3.Connection,
        habit: Habit,
        new_parent_id: int | None
):
    '''
        change the parent of a habit to a new parent...
    '''
    tree = load_habit_tree(conn)
    if new_parent_id is not None and new_parent_id not in tree.by_id:
        raise ValueError(f"new parent id {new_parent_id} not in habit tree")
    if new_parent_id == habit.habit_id:
        raise ValueError(f"habit {habit.name} cannot be its own parent")
    # check that the new parent is not a child of the habit being moved
    ancestry = tree.get_ancestry(new_parent_id)
    if any(ancestor.habit_id == habit.habit_id for ancestor in ancestry):
        raise ValueError(f"new parent {new_parent_id} is a child of habit {habit.habit_id}")
    # the deepest habit underneath moves too
    limits.check(limits.depth_error(_depth(tree, new_parent_id) + _height(tree, habit.habit_id)))
    with conn:
        modify_habit_parent(conn, habit.habit_id, new_parent_id)
    return None

def remove_instance_value(
        conn: sqlite3.Connection,
        instance_id: int,
        metric_id: int
):
    '''
        remove an instance value from the database...
    '''
    with conn:
        delete_instance_value(conn, instance_id, metric_id)
    return None

def remove_instance(
        conn: sqlite3.Connection,
        instance_id: int
):
    '''
        remove an instance and all its values from the database...
    '''
    instance_values = list_instance_values(conn, instance_id)
    with conn:
        for iv in instance_values:
            delete_instance_value(conn, iv.instance_id, iv.metric_id)
        delete_instance(conn, instance_id)
    return None

def remove_metric(
        conn: sqlite3.Connection,
        metric: Metric
) -> None:
    '''
        remove a metric from the database...
        will remove all its instance values
    '''
    instance_values = list_instance_values_by_metric(conn, metric.metric_id)
    with conn:
        # remove instance values
        for iv in instance_values:
            delete_instance_value(conn, iv.instance_id, metric.metric_id)
        # remove metric
        delete_metric(conn, metric.metric_id)
    return None

def remove_habit(
        conn: sqlite3.Connection,
        habit: Habit,
        remove_children: bool,
        warning: bool # todo: change this to a verbosity flag?
    ) -> None:
    '''
        remove a habit from the database...
        if remove_children is True, remove all children too
        else, raise error if children exist

        by default (would make little sense to keep)
        # todo: add a 
        -> will remove all its metrics
        -> will remove all its instances and instance values

        if warning -> will print information about what is being removed
        but will not actually remove anything
    '''
    tree = load_habit_tree(conn)

    # get metrics
    metrics = list_metrics(conn, habit.habit_id)

    # get instances
    instances = list_instances(conn, habit.habit_id)

    # get instance values
    instance_values = []
    for instance in instances:
        instance_values += list_instance_values(conn, instance.instance_id)

    parent_id = habit.parent_id # give this to the children if we are not removing them

    # we do this recursively, so that we can remove all children if remove_children is True
    # otherwise we'd ideally do a cascade delete...
    for baby in tree.children.get(habit.habit_id, []):
        if remove_children:
            remove_habit(conn, baby, remove_children=remove_children, warning=warning)
        else:
            # will change dependency of child to the parent of the habit being removed
            # of course, only affects immediate ones...
            # is this very inefficient.. (to load the tree in each time?)
            if warning:
                print(f"Changing parent of habit {baby.name} (id: {baby.habit_id}) to {parent_id}")
            change_habit_parent(conn, baby, parent_id)

    if warning:
        print(f"Removing habit {habit.name} (id: {habit.habit_id})")
        print(f"Removing metrics: {[metric.name for metric in metrics]}")
        print(f"Removing instances: {[instance.instance_id for instance in instances]}")
        print(f"Removing instance values: {[iv.instance_id for iv in instance_values]}")
    else:
        with conn:
            # todo: make a cleaner version that removes instances (and thereby, each instance's values)
            # remove instance values
            for iv in instance_values: 
                delete_instance_value(conn, iv.instance_id, iv.metric_id)
            # remove instances
            for instance in instances: 
                delete_instance(conn, instance.instance_id)
            # remove metrics
            for metric in metrics: 
                delete_metric(conn, metric.metric_id)
            # remove habit
            delete_habit(conn, habit.habit_id)
    return None

def modify_habit_name(
        conn: sqlite3.Connection,
        habit: Habit,
        new_name: str
):
    '''
        change the name of a habit to a new name...
    '''
    tree = load_habit_tree(conn)
    new_name = limits.clean(new_name)
    limits.check(habit_name_error(tree, habit.parent_id, new_name, exclude_id=habit.habit_id))
    with conn:
        change_habit_name(conn, habit.habit_id, new_name)
    return None

def modify_metric_name(
        conn: sqlite3.Connection,
        metric: Metric,
        new_name: str
):
    '''
        change the name of a metric to a new name...
    '''
    new_name = limits.clean(new_name)
    metrics = list_metrics(conn, metric.habit_id)
    names = [m.name for m in metrics if m.metric_id != metric.metric_id] + [new_name]
    limits.check(metric_name_precheck(names))
    with conn:
        change_metric_name(conn, metric.metric_id, new_name)
    return None