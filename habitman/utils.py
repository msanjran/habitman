'''
    miscellaneous functions that happen to just be user input checks
'''

import questionary
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from tzlocal import get_localzone

from habitman.models import HabitTree, Habit, Metric

LOCAL_TZ = get_localzone() # ZoneInfo('Europe/London')
HABIT_CHAR_LIMIT = 50
UNIT_CHAR_LIMIT = 10
LOG_TEXT_LIMIT = 20
LOG_NOTE_LIMIT = 20
DB_TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ" # put this elsewhere?

def habit_name_error(
        tree: HabitTree,
        parent_id: int | None,
        name: str
        ) -> str | None:
    ''' 
    Check whether habit name is valid 
    -> does it exist?
    '''
    name = name.strip()
    if not name:
        return "Habit name can't be empty."
    if "->" in name:
        return "Can't have '->' in the name"
    if len(name) > HABIT_CHAR_LIMIT:
        return f"Habit name too long, must be ≤ {HABIT_CHAR_LIMIT}"
    if any(sibling.name.casefold() == name.casefold() for sibling in tree.children.get(parent_id, [])):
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
        name_check = [ metric["name"].strip().casefold() for metric in metrics ]
    elif isinstance(metrics[0], str):
        name_check = [ name.strip().casefold() for name in metrics ]
    else:
        # todo: check if this is OK?
        return "Couldn't find a 'name' item in a metrics pre-check dictionary"
    if len(name_check) != len(set(name_check)):
        return "Duplicate names in given metrics list"
    return None

def metric_unit_error(unit: str | None) -> str | None:
    '''
        Check a given metric unit's validity

    '''
    if unit is None:
        return None
    if unit.strip() == "":
        return None
    if len(unit.strip()) > UNIT_CHAR_LIMIT:
        # todo: better way of doing this check?
        return f"Too long, keep it ≤ {UNIT_CHAR_LIMIT}"
    
    return None

def metric_input_error(metric: Metric, user_in: str) -> str | None:
    '''
        test whether the user input for a metric makes sense...
        todo: generalise and let people put in a date?
        todo: some sort of limit on text length?
    '''
    if metric.type == "number":
        try:
            float(user_in)
        except:
            return "not a number"
    elif metric.type == "text":
        if len(user_in.strip()) > LOG_TEXT_LIMIT:
            return "character too long..."
    return None

def instance_note_error(note: str | None) -> str | None:
    ''' tests validity of instance note '''
    if note is None:
        return None
    if note.strip() == "":
        return None
    if len(note.strip()) > LOG_NOTE_LIMIT:
        return f"too long (> {LOG_NOTE_LIMIT})"
    return None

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





    



