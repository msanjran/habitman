'''
    Scripts that handle the sort of 'user' side
    or, "non-SQL" side, of the database queries, additions, and whatnot...
'''

import sqlite3
from dataclasses import fields
from datetime import datetime, timezone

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
    metric_unit_error,
    to_db_time
)

def load_habit_tree(conn: sqlite3.Connection) -> HabitTree:
    return HabitTree(list_habits(conn))

def create_habit(
        conn: sqlite3.Connection, 
        name: str,
        parent_id: int | None,
        metrics: list[dict]
        ) -> Habit:
    ''' Make a habit from 'prompt_habit_creation' '''
    # todo: check if habits overlap
    tree = load_habit_tree(conn)
    if error := habit_name_error(tree, parent_id, name):
        raise ValueError(
            f"{error}"
            f" -> whilst creating habit {name}")
    if error := metric_name_precheck(metrics):
        raise ValueError(
            f"{error}"
            f" -> whilst creating habit {name}")
    for metric in metrics:
        if error := metric_unit_error(metric["unit"]):
            raise ValueError(
                f"{error}",
                f" -> whilst creating habit {name}")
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
    log_metrics = {}
    for metric, user_metric in zip(metrics, user_metrics):
        if user_metric is None:
            continue
        # hardcoded or what?
        if metric.type in ("number") and isinstance(user_metric, (float,int)):
            log_metrics[metric.metric_id] = (float(user_metric),"value_num")
        elif metric.type in ("bool") and isinstance(user_metric, bool):
            log_metrics[metric.metric_id] = (int(user_metric),"value_num")
        elif metric.type in ("text") and isinstance(user_metric, str):
            log_metrics[metric.metric_id] = (user_metric, "value_text")
        else:
            raise ValueError(f"mismatch in metric {metric.name} type and user input {user_metric}")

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
    names = [metric_.name for metric_ in existing] + [name]
    if error := metric_name_precheck(names):
        raise ValueError(
            f"{error}"
            f" -> whilst creating habit {name}")
    if error := metric_unit_error(unit):
        raise ValueError(
            f"{error}",
            f" -> whilst adding single metric {name}"
        )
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
    if error := habit_name_error(tree, habit.parent_id, new_name):
        raise ValueError(
            f"{error}"
            f" -> whilst changing habit {habit.name} to {new_name}")
    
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
    metrics = list_metrics(conn, metric.habit_id)
    names = [m.name for m in metrics if m.metric_id != metric.metric_id] + [new_name]
    if error := metric_name_precheck(names):
        raise ValueError(
            f"{error}"
            f" -> whilst changing metric {metric.name} to {new_name}")
    
    with conn:
        change_metric_name(conn, metric.metric_id, new_name)
    return None
