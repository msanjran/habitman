'''
    miscellaneous functions that happen to just be user input checks
'''

from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from tzlocal import get_localzone

from habitman import limits
from habitman.models import HabitTree, Habit, Metric

LOCAL_TZ = get_localzone() # ZoneInfo('Europe/London')
# the limits themselves live in limits.py; these functions add the checks that need the tree/metric
DB_TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ" # put this elsewhere?

def habit_name_error(
        tree: HabitTree,
        parent_id: int | None,
        name: str,
        exclude_id: int | None = None
        ) -> str | None:
    ''' 
    Check whether habit name is valid (limits.py rules) and not taken by a sibling.
    exclude_id: the habit being renamed, so 'running' -> 'Running' doesn't clash with itself.
    '''
    if error := limits.habit_name_error(name):
        return error
    name = limits.clean(name)
    if any(
        sibling.name.casefold() == name.casefold() and sibling.habit_id != exclude_id
        for sibling in tree.children.get(parent_id, [])
    ):
        return f"There's already a habit called '{name}' here."
    return None

def metric_name_precheck(
        # metrics: list[dict] | list[str]
        metrics: list
) -> str | None:
    ''' 
    Check if given metric name is valid 
    -> does it overlap with others?
    '''
    # casefold somewhat robust
    if len(metrics) == 0:
        return None
    if isinstance(metrics[0], dict):
        names = [ metric["name"] for metric in metrics ]
    elif isinstance(metrics[0], str):
        names = list(metrics)
    else:
        # todo: check if this is OK?
        return "Couldn't find a 'name' item in a metrics pre-check dictionary"
    for name in names:
        if error := limits.metric_name_error(name):
            return error
    return limits.duplicate_names_error(names)

def metric_unit_error(unit: str | None) -> str | None:
    '''
        Check a given metric unit's validity

    '''
    return limits.unit_error(unit)

def metric_input_error(metric: Metric, user_in: str) -> str | None:
    '''
        test whether the user input for a metric makes sense...
        todo: generalise and let people put in a date?
        todo: some sort of limit on text length?
    '''
    if not limits.clean(user_in):
        return None  # left empty: allowed
    if metric.type == "number":
        try:
            limits.parse_number(user_in)   # also catches 'nan', 'inf' and huge values float() accepts
        except ValueError as e:
            return str(e)
    elif metric.type == "text":
        return limits.text_value_error(user_in)
    return None

def instance_note_error(note: str | None) -> str | None:
    ''' tests validity of instance note '''
    return limits.note_error(note)

def to_db_time(when: datetime) -> str:
    '''Any aware datetime → the UTC text stored in the database.'''
    if when.tzinfo is None:
        raise ValueError("Datetime needs a time zone (use LOCAL_TZ or timezone.utc)")
    return when.astimezone(timezone.utc).strftime(DB_TIME_FORMAT)

def resolve_habit_path(
        tree: HabitTree, 
        path: str, 
        raise_error: bool
    ) -> list[Habit] | None: 
    '''
        Assumes the path is correct and has been checked with resolve_habit_path
        Also assumes it's not empty..., hence the raise_error
        e.g., [fitness, gym, bicep curl] (parent id: [None, 1, 3])
    '''
    habits = []
    parent_id = None
    if path is None:
        # redundant check?
        return None
    if path.strip() == "":
        # repeated check necessary? yes i suppose somehow..
        return habits
    for part in path.split("->"):
        part = part.strip().casefold()
        habit = next(
            (child for child in tree.children.get(parent_id, []) if child.name.casefold() == part),
            None
        )
        if habit is None:
            if raise_error:
                raise ValueError(f"Invalid habit path given\n [{path}]")
            return None
        habits.append(habit)
        parent_id = habit.habit_id
    return habits

def habit_path_error(
        tree: HabitTree,
        path: str | None,
        allow_empty: bool
) -> str | None:
    '''
        Given string input of a habit ancestry path
        Compare it to the given tree to double check it exists..
    '''
    if path is None:
        # i.e., CTRL+C or something like that
        return None
    if path.strip() == "":
        if allow_empty:
            return None
        else:
            return "Habit path can't be empty"
    if resolve_habit_path(tree, path, raise_error=False) is None:
        return f"Invalid habit path given\n [{path}]"
    return None

def _to_local(t: str | datetime) -> datetime:
    '''
        convert UTC times to local
    '''
    if isinstance(t, str):
        t = datetime.fromisoformat(t)
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t.astimezone(LOCAL_TZ)
    
def _format_value(metric: Metric, value) -> str:
    '''12.0 → "12 kg", 1.0 → "yes", missing → "—".'''
    if value is None:
        return "—"
    if metric.type == "bool":
        return "yes" if value else "no"
    if metric.type == "number":
        number = f"{value:g}"                       # drops a trailing .0
        return f"{number} {metric.unit}" if metric.unit else number
    return str(value)


def _short(text: str | None, width: int) -> str:
    if not text:
        return "—"
    return text if len(text) <= width else text[: width - 1] + "…"