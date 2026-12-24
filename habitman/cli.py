'''
    Handle the display and screens
    involved in the CLI app...

    TODO: if we encounter an error on a screen -> do 'oops' and go back to previous...
'''

# IMPORTING STUFF
import sqlite3
import questionary # type: ignore[reportMissingImports]
from rich.console import Console # type: ignore[reportMissingImports]
from rich.rule import Rule # type: ignore[reportMissingImports]
import datetime
from importlib.metadata import version, PackageNotFoundError

from habitman.models import Habit, Metric, HabitTree, Instance, InstanceValue
from habitman.repository import (
    list_metrics, 
    get_metric_series,
    list_instances,
    list_instance_values
)
from habitman.utils import (
    habit_path_error, 
    resolve_habit_path, 
    habit_name_error,
    metric_name_precheck,
    metric_unit_error,
    metric_input_error,
    instance_note_error,
    _short,
    _format_value,
    _to_local
)
from habitman.services import (
    create_habit, 
    log_habit, 
    load_habit_tree,
    add_single_metric,
    modify_metric_name,
    modify_habit_name,
    remove_metric,
    remove_habit,
    remove_instance
)
from habitman.visualise import (
    metric_quick_plot,
    habit_quick_plot,
    xy_quick_plot
)
from habitman import limits
from habitman.analysis import (
    PAIRINGS,
    COMBINES,
    RANGES,
    first_log_time,
    habit_path,
    plottable_variables,
    variable_label,
    window_bounds,
    xy_pairs
)
from habitman.agent import (
    agent_menu,
    agent_setup_info
)
from habitman.ui import (
    CONSOLE,
    screen,
    screen_habit_header
)

# GENERAL CONFIG VARIABLES
try:
    VERSION = version("habitman")
except PackageNotFoundError:
    VERSION = "dev"
# CONSOLE = Console()
LOG_TABLE_STYLE = questionary.Style([("separator", "bold"), ("dim", "fg:ansibrightblack")])
NOTE_WIDTH = 30
HINT_SELECT = "(Use arrows to move, Enter to choose, Ctrl+C to go back)"
HINT_TEXT = "(Enter to confirm, Ctrl+C to go back)"
HINT_CONFIRM = "(Ctrl+C to go back, Y/n to confirm)"

# FUNCTIONS
# def screen(*header: str) -> None:
#     ''' 
#     Clear terminal and display where we are... 
#     joins strings via a '>'
#     '''
#     CONSOLE.clear()
#     CONSOLE.print(Rule(" > ".join(header)), style="magenta")
#     # todo: maybe make reminder for CTRL+C to exit explicit here...
#     # todo: add header here?
#     return None

# def screen_habit_header(habit_path: list[str]) -> None:
#     CONSOLE.print(Rule(" > ".join(habit_path)), style="cyan")
#     return None

def old_man_menu(conn: sqlite3.Connection, habit_id: int | None = None) -> None:
    '''
        like making habit, logging instance...
        select a habit -> then a metric to plot...

        having habit_id here makes it equivalent to 'fix_path' in 'log_menu'
    '''
    while True:
        screen("main", "visualiser", "old man")
        tree = load_habit_tree(conn)
        if habit_id is None:
            habit_path = questionary.text(
                f"habit path (delimited by '->'): ",
                validate=lambda text: habit_path_error(tree, text, allow_empty=False) or True,
                validate_while_typing=False,
                instruction=f"(Ctrl+C to go back)"
                # instruction=HINT_TEXT
            ).ask()
            if habit_path is None:
                break
            ancestors = resolve_habit_path(tree, habit_path, raise_error=True)
            if ancestors is None or (ancestors is not None and len(ancestors) == 0):
                continue
            habit = ancestors[-1]
        else:
            ancestors = tree.get_ancestry(habit_id)[::-1]
            habit_path = '->'.join([habit.name for habit in ancestors[::-1]])
            # CONSOLE.print(f"habit path (delimited by '->'): \n"
            #               f"{habit_path}")
            confirm_habit = questionary.confirm(
                f"habit path (delimited by '->'): \n"
                f"{habit_path}\n",
                instruction=f"(Ctrl+C to go back, Y/n to confirm)"
                # f"[CTRL+C to exit]"
            ).ask() # this is quite annoying... todo: improve
            if confirm_habit in (None, False):
                break
            habit = tree.by_id[habit_id]
        metrics = list_metrics(conn, habit.habit_id)
        CONSOLE.print(f"{habit.name}: {len(list_instances(conn, habit.habit_id))} metrics")
        # questionary.press_any_key_to_continue().ask() # this is also quite annoying

        while True:
            names = [
                questionary.Choice(
                    title=f"metric: '{metric.name}'",
                    value=metric) for metric in metrics
            ]
            choose_metric = questionary.select(
                f"select metric to plot...",
                choices=["go back", "n. habit logs"] + names,
                instruction=HINT_SELECT
            ).ask()
            if isinstance(choose_metric, Metric):
                plot = metric_quick_plot(
                    get_metric_series(conn, habit.habit_id, choose_metric.metric_id, choose_metric.type),
                    choose_metric, habit
                )
                if plot is not None:
                    CONSOLE.print(plot)
            elif choose_metric in ["n. habit logs"]:
                plot = habit_quick_plot(
                    list_instances(conn, habit.habit_id),
                    habit
                )
                if plot is not None:
                    CONSOLE.print(plot)
            else:
                break
    return None


def xy_menu(conn: sqlite3.Connection) -> None:
    '''
        Plot anything against anything: each axis is a number/bool metric or a
        habit's log count, from any habit. Pairing/combining lives in analysis.py.
    '''
    while True:
        screen("main", "visualiser", "x vs y")
        tree = load_habit_tree(conn)
        variables = plottable_variables(conn, tree)
        if not variables:
            CONSOLE.print("no habits yet...")
            questionary.press_any_key_to_continue().ask()
            return None

        choices = [questionary.Choice(title=label, value=(habit, metric)) for label, habit, metric in variables]
        x = questionary.select("x axis?", choices=choices, instruction=HINT_SELECT).ask()
        if x is None:
            break
        y = questionary.select("y axis?", choices=choices, instruction=HINT_SELECT).ask()
        if y is None:
            continue

        how = questionary.select(
            "pair values from...",
            choices=list(PAIRINGS),
            default="same log" if x[0].habit_id == y[0].habit_id else "same day",
            instruction=HINT_SELECT
        ).ask()
        if how is None:
            continue
        combine = "mean"
        if how != "same log" and (x[1] is not None or y[1] is not None):
            combine = questionary.select(
                "several values in one period?",
                choices=list(COMBINES),
                instruction=HINT_SELECT
            ).ask()
            if combine is None:
                continue
        time_range = questionary.select(
            "time range?", choices=list(RANGES), default="all", instruction=HINT_SELECT
        ).ask()
        if time_range is None:
            continue

        start, end = window_bounds(time_range, first_log_time(conn, [x[0].habit_id, y[0].habit_id]))
        try:
            pairs = xy_pairs(conn, x, y, how, combine, start, end)
        except ValueError as e:
            CONSOLE.print(str(e))
            questionary.press_any_key_to_continue().ask()
            continue
        if not pairs:
            CONSOLE.print("no overlapping values in this time range...")
            questionary.press_any_key_to_continue().ask()
            continue

        same_habit = x[0].habit_id == y[0].habit_id
        x_title = variable_label(*x, with_habit=not same_habit)
        y_title = variable_label(*y, with_habit=not same_habit)
        n = len(pairs)
        caption = f"{n} point{'' if n == 1 else 's'}  ·  {start:%a %d %b %Y} -> {end:%a %d %b %Y}"
        if same_habit:
            caption = f"{habit_path(tree, x[0].habit_id, sep='->')}  ·  " + caption
        CONSOLE.print(caption)
        plot = xy_quick_plot(pairs, x_title, y_title, caption)
        if plot is not None:
            CONSOLE.print(plot)

        again = questionary.confirm("plot something else?").ask()
        if not again:
            break
    return None


def visualise_menu(conn: sqlite3.Connection) -> None:
    '''
        Visualisation menu...
    '''
    screen("main","visualise")
    while True:
        select = questionary.select(
            f"Select...",
            choices=[
                "go back",
                "old man plotter",
                "x vs y plotter"
            ],
            instruction=HINT_SELECT
        ).ask()
        if select in [None, "go back"]:
            break
        elif select in ["old man plotter"]:
            old_man_menu(conn, None)
        elif select in ["x vs y plotter"]:
            xy_menu(conn)
        else:
            break
    return None

def help_menu(conn: sqlite3.Connection) -> None:
    '''
        Help (information) menu...
        todo: actually write this and make proper docs here..
    '''
    while True:
        screen("main","help")
        select = questionary.select(
            # f"Haven't written this yet...",
            "This app is somewhat self-explanatory, but here are some useful docs:",
            choices=[
                "go back",
                "setup for assistant"
            ],
            instruction=HINT_SELECT
        ).ask()
        if select in [None, "go back"]:
            break
        elif select in ["setup for assistant"]:
            CONSOLE.print(agent_setup_info())
            questionary.press_any_key_to_continue().ask()
    return None

def make_habit_menu(
        conn: sqlite3.Connection,
        parent_id: int | None,
        fix_path: bool
    ) -> None:
    '''
        Fill out the 'form' necessary to make a 'habit'
        todo: make the actual terminal output pretty...
    '''
    screen("main", "habit")

    if fix_path == False and parent_id is not None:
        raise ValueError(
            f"Paths should ALWAYS be fixed unless in 'quick_make'")
    
    tree = load_habit_tree(conn) 
    if fix_path:
        ancestors = tree.get_ancestry(parent_id) # get full path of the habit...
    else:
        ancestors_input = questionary.text(
            # f"[ENTER for root, CTRL+C to exit]: "
            f"Ancestry? (delimit by '->'; habit1->habit2->habit3; be exact): ",
            validate=lambda text: habit_path_error(tree, text, allow_empty=True) or True,
            validate_while_typing=False,
            instruction=f"(Enter for root, Ctrl+C to exit)"
            # instruction=HINT_TEXT
            
        ).ask()
        if ancestors_input is None:
            return None
        # todo (maybe): allow for creating a whole cascade of habits from single path if novel ... 
        ancestors = resolve_habit_path(tree, ancestors_input, raise_error=True) # todo: fix inefficiency of repeating code
    
    screen_habit_header([habit.name for habit in ancestors] if ancestors is not None else ["root"])

    # get habit name
    name = questionary.text(
        f"habit name: ",
        validate = lambda text: habit_name_error(tree, parent_id, text) or True,
        instruction=f"(Ctrl+C to exit)"
    ).ask()
    if name is None:
        return None

    # metrics = [{"name":"datetime", "type":"text", "unit":None}]
    metrics = []
    # todo: make these indentations standardised...
    while True:
        metric_name = questionary.text(
            " - add metric: ",
            validate = lambda text: metric_name_precheck(metrics+[{"name":text}]) or True,
            instruction=f"(optional, Ctrl+C/Enter to skip)"
        ).ask()
        if metric_name is None or metric_name.strip() == "":
            break
        metric_name = metric_name.strip() # put this cleaning elsewhere?
        metric_type = questionary.select(
            " - - type: ", choices=["number","text","bool"],
            instruction=HINT_SELECT
        ).ask() # todo: should sync with the DB options 
        if metric_type is None:
            break
        metric_unit = questionary.text(
            " - - unit: ", 
            instruction=f"(optional, Ctrl+C/Enter to skip)",
            validate=lambda text: metric_unit_error(text) or True
        ).ask() # todo: should make a big possible selection instead of willynilly...
        if metric_unit is None:
            break
        if metric_unit.strip() in [""]:
            metric_unit = None
        confirm = questionary.confirm(
            " - - all good?"
            # instruction=
        ).ask()
        if confirm:
            metrics.append({"name":metric_name, "type":metric_type, "unit":metric_unit})
        else:
            continue

    # insert the habit into the database...
    confirm = questionary.select(
        "Select...",
        choices=[
            "confirm habit",
            "go back"
        ],
        instruction=HINT_SELECT
    ).ask()
    if confirm in (None, "go back"):
        return None
    elif confirm in ("confirm habit",):
        habit = create_habit(conn, name, parent_id, metrics)
    else:
        # idk, just to be safe ig
        return None

    finish = questionary.select(
        f"Select...",
        choices=[
            "create (sub)-habit",
            "go back"
        ],
        instruction=HINT_SELECT
    ).ask()
    if finish in (None, "go back"):
        return None
    elif finish in ("create (sub)-habit",):
        make_habit_menu(
            conn,
            habit.habit_id,
            fix_path=True
        )
    else:
        # idk, just to be safe ig
        return None

def make_metric_menu(
        conn: sqlite3.Connection,
        metrics: list[Metric],
        habit: Habit
    ) -> Metric | None:
    ''' 
    one at a time addition of a metric to existing habit
    todo: reconcile this with 'make_habit_menu' somehow otherwise repeated code
    '''
    metric_name = questionary.text(
        "name: ",
        validate = lambda text: metric_name_precheck(
            [metric.name for metric in metrics] + [text]
        ) or True,
        instruction="(Ctrl+C to go back)"
    ).ask()
    if metric_name is None or metric_name.strip() == "":
        return None
    metric_name = metric_name.strip()
    metric_type = questionary.select(
        "type: ", choices=["number","text","bool"],
        instruction=HINT_SELECT
    ).ask() # todo: should sync with db options
    if metric_type is None:
        return None
    metric_unit = questionary.text(
        "unit: ",
        validate = lambda text: metric_unit_error(text) or True,
        instruction="(Enter to skip, Ctrl+C to go back)"
    ).ask()
    if metric_unit is None:
        return None
    metric_unit = metric_unit.strip()
    confirm = questionary.confirm("confirm?").ask()

    if confirm:
        new = add_single_metric(conn, habit, metric_name, metric_type, metric_unit, metrics)
        return new
    return None

def metrics_menu(
        conn: sqlite3.Connection,
        metrics: list[Metric], 
        habit: Habit
    ) -> None:
    ''' when looking at a habit's metrics... '''
    while True:

        # names = [f"metric: '{metric.name}'" for metric in metrics]
        names = [
            questionary.Choice(
                title=f"metric: '{metric.name}'", 
                value=metric) for metric in metrics]
        if len(names) == 0:
            CONSOLE.print(f"No metrics for '{habit.name}'")
        select = questionary.select(
            "Select...",
            choices=names+["add metric", "go back"],
            instruction=HINT_SELECT
        ).ask()
        if select in (None, "go back"):
            break
        elif select in ["add metric"]:
            new = make_metric_menu(conn, metrics, habit)
            if new is not None:
                metrics += [new]
        elif select in metrics:
            # what to do with a metric? visualise/modify/remove?
            # metric? 
            # metric_name = select.replace("metric: ","").strip("'")
            # metric_name = metric.name
            # metric_obj = metrics[ [metric.name for metric in metrics].index(metric_name) ]
            metric_obj = select
            metric_option = questionary.select(
                f"{metric_obj.name} -> what now?",
                choices=[
                    "plot",
                    "modify",
                    "remove",
                    "go back"
                ],
                instruction=HINT_SELECT
            ).ask()
            if metric_option in (None, "go back"):
                continue
            elif metric_option == "plot":
                plot = metric_quick_plot(
                    get_metric_series(conn, habit.habit_id, metric_obj.metric_id, metric_obj.type),
                    metric_obj, habit
                )
                if plot is not None:
                    CONSOLE.print(plot)
            elif metric_option == "modify":
                new_name = questionary.text(
                    f"[ACHTUNG] Can only modify the name."
                    f"\nNew name for '{metric_obj.name}': ",
                    validate = lambda text: metric_name_precheck(
                        [metric.name for metric in metrics if metric.metric_id != metric_obj.metric_id] + [text]
                    ) or True,
                    intruction="(Ctrl+C/Enter to go back)"
                ).ask()
                if new_name is not None and new_name.strip() != "":
                    new_name = new_name.strip()
                    modify_metric_name(conn, metric_obj, new_name)
                    metric_obj.name = new_name
                    metrics = list_metrics(conn, habit.habit_id) # update metrics
                else:
                    CONSOLE.print("No new name given, skipping...")
                    continue
            elif metric_option == "remove":
                confirm = questionary.confirm(
                    f"[WARNING] This will remove all associated instance values for this metric."
                    f"\nAre you sure you want to remove '{metric_obj.name}'?"
                ).ask()
                if confirm:
                    remove_metric(conn, metric_obj)
                    metrics = list_metrics(conn, habit.habit_id) # update metrics
                else:
                    CONSOLE.print(f"Not removing '{metric_obj.name}'...")
                    continue
            # elif metric_option in ("modify","remove"):
            #     CONSOLE.print("not implemented yet...")
            #     continue
            else:
                continue
    return None

def fill_in_metrics(metrics: list[Metric]) -> list:
    '''
        Fill in metrics...
    '''
    filled_in = []
    for metric in metrics:
        value = None
        while True:
            if metric.type in ("number", "text"):
                value = questionary.text(
                    f"{metric.name}?",
                    validate = lambda text: metric_input_error(metric, text) or True,
                    instruction="(Ctrl+C to go back)"
                ).ask()
                if isinstance(value, str):
                    value = limits.clean(value) or None
                    if value is not None and metric.type == "number":
                        value = limits.parse_number(value)
            elif metric.type in ("bool",):
                value = questionary.confirm(
                    f"{metric.name}?"
                ).ask()
                value = bool(value) if value is not None else None
            if value is None:
                confirm = questionary.confirm(
                    f"nothing given, retry?"
                ).ask()
                if confirm: 
                    continue
            filled_in.append(value)
            break
    return filled_in

def logs_choices(instances: list[Instance], metrics: list[Metric],
                     instance_values: list[InstanceValue]) -> list:
    '''
    Instances as aligned table rows (newest first); each row returns its Instance.
    -> made claude write this because i can't be arsed with the technicalities
    '''
    # CONSOLE.print(instance_values, [(i.instance_id, m.metric_id) for i in instances for m in metrics])
    values = {(iv.instance_id, iv.metric_id): iv.value for iv in instance_values}

    headers = ["when"] + [m.name for m in metrics] + ["note"]
    rows = []
    for instance in sorted(instances, key=lambda i: i.occurred_at, reverse=True):
        when = _to_local(instance.occurred_at).strftime("%a %d %b %Y %H:%M")
        cells = [_format_value(metric, values.get((instance.instance_id, metric.metric_id))) for metric in metrics]
        rows.append((instance, [when, *cells, _short(instance.note, NOTE_WIDTH)]))

    # each column as wide as its widest entry, header included
    widths = [max(len(r[i]) for r in [headers, *(cells for _, cells in rows)])
              for i in range(len(headers))]

    def line(cells: list[str]) -> str:
        return "  ".join(cell.ljust(w) for cell, w in zip(cells, widths))

    choices = [
        questionary.Separator(" " + line(headers)),
        questionary.Separator(" " + "─" * (sum(widths) + 2 * (len(widths) - 1))),
    ]
    choices += [questionary.Choice(title=line(cells), value=inst) for inst, cells in rows]
    return choices


def log_menu(
        conn: sqlite3.Connection, 
        habit_id: int, 
        fix_path: bool,
    ) -> None:
    '''
        Fill in form to create an instance...
        <name>
        <fill in metrics>...
    '''
    tree = load_habit_tree(conn)

    if not fix_path:
        # when we go straight to logging in main menu...
        habit_path = questionary.text(
            f"habit path (delimited by '->'): ",
            validate=lambda text: habit_path_error(tree, text, allow_empty=False) or True,
            validate_while_typing=False,
            instruction="(Ctrl+C to go back)"
        ).ask()
        if habit_path is None:
            return None
        ancestors = resolve_habit_path(tree, habit_path, raise_error=True) # fix inefficiency
        if ancestors is None or (ancestors is not None and len(ancestors) == 0):
            return None
        habit_id = ancestors[-1].habit_id
    else:
        # when within walking habit...
        ancestors = tree.get_ancestry(habit_id)[::-1]
        habit_path = '->'.join([habit.name for habit in ancestors[::-1]])
        confirm_habit = questionary.confirm(
            f"habit path (delimited by '->'): \n"
            f"{habit_path}\n"
        ).ask()
        if confirm_habit in (None, False):
            return None
        
    habit = tree.by_id[habit_id]
    while True:
        metrics = list_metrics(conn, habit_id)
        filled_metrics = fill_in_metrics(metrics)
        note = questionary.text(
            "note:",
            validate = lambda text: instance_note_error(text) or True,
            instruction="(Ctrl+C to go back)"
        ).ask()
        if isinstance(note, str):
            note = note.strip()
            note = note if note != "" else None
        # occurred_at = datetime.now(timezone.utc).strftime(DB_TIME_FORMAT) # todo: implement..
        confirm = questionary.confirm("finish?", instruction= "(y: log, n: retry)").ask()
        if confirm:
            log_habit(conn, habit, metrics, filled_metrics, note)
            break
        elif confirm is None:
            break
    return None

# def list_logs(conn: sqlite3.Connection, habit_id: int) -> None:
#     '''
#         basically list it as a table
#     '''

def log_actions(conn: sqlite3.Connection, instance: Instance) -> None:
    '''
        what can we do with this...
    '''
    while True:
        select = questionary.select(
            f"actions...",
            choices=[
                "go back",
                "remove",
                "modify"
            ],
            instruction=HINT_SELECT
        ).ask()
        if select is None or select in ["go back"]:
            break
        elif select in ["modify"]:
            CONSOLE.print(f"not implemented yet...")
            questionary.press_any_key_to_continue().ask()
            continue
        elif select in ["remove"]:
            confirm = questionary.confirm(
                "are you sure...?"
            ).ask()
            if confirm:
                remove_instance(conn, instance.instance_id)
                break
            else:
                CONSOLE.print(f"ok...")
                questionary.press_any_key_to_continue().ask()
        else:
            break

    return None

def list_logs_menu(conn: sqlite3.Connection) -> None:
    '''
        basically list it as a table...
    '''
    while True:
        tree = load_habit_tree(conn)
        habit_path = questionary.text(
            f"habit path (delimited by '->'): ",
            validate=lambda text: habit_path_error(tree, text, allow_empty=False) or True,
            validate_while_typing=False,
            instruction="(Ctrl+C to go back)"
        ).ask()
        if habit_path is None:
            break
        ancestors = resolve_habit_path(tree, habit_path, raise_error=True)
        if ancestors is None or (ancestors is not None and len(ancestors) == 0):
            continue
        habit = ancestors[-1]
        CONSOLE.print(f"{habit.name}: {len(list_instances(conn, habit.habit_id))} instances")
        questionary.press_any_key_to_continue().ask()

        while True:
            screen("main", "log", "list", f"{habit.name}")
            logs = list_instances(conn, habit.habit_id)
            if not logs:
                CONSOLE.print(f"no logs for '{habit.name}' yet...")
                questionary.press_any_key_to_continue().ask()
                break
            metrics = list_metrics(conn, habit.habit_id)
            # values = list_instance_values(conn, habit.habit_id)
            values = [iv for log in logs for iv in list_instance_values(conn, log.instance_id)]
            select = questionary.select(
                f"{habit.name}: {len(logs)} logs",
                choices=[questionary.Separator(), questionary.Choice("go back", value=None)] + logs_choices(logs, metrics, values),
                style=LOG_TABLE_STYLE,
                instruction=HINT_SELECT
            ).ask()
            if select is None:
                break
            elif isinstance(select, Instance):
                log_actions(conn, select)
            else:
                break
    
    return None

def log_main_menu(conn: sqlite3.Connection) -> None:
    '''
        Log a habit (quickly) from main menu...
    '''
    screen("main", "log")
    while True:
        select = questionary.select(
            f"Select...",
            choices=[
                "log habit",
                "list logs",
                "go back"
            ],
            instruction=HINT_SELECT
        ).ask()
        if select in [None, "go back"]:
            break
        elif select in ["log habit"]:
            log_menu(conn, habit_id=None, fix_path=False)
        elif select in ["list logs"]:
            list_logs_menu(conn)
        else:
            break
    return None

def walk_through_menu(conn: sqlite3.Connection, habit_id: int | None) -> None:
    '''
        Recursively walk through the habit tree
    '''
    tree = load_habit_tree(conn)
    ancestors = tree.get_ancestry(habit_id)
    habit_header = [habit.name for habit in ancestors] # [::-1]
    while True:
        # very inefficient...
        screen("main", "habit", "walkman")
        screen_habit_header(habit_header)

        available = tree.children.get(habit_id, [])
        choices = [
            "go back",
            # "exit", # how to exit back to menu?
            "create habit"
        ]
        if len(available) > 0:
            choices += ["select habit"]
        if habit_id is not None:
            # means we're 'on' a habit 
            choices += [
                "list habit metrics",
                "visualise habit",
                "log habit",
                "modify habit",
                "remove habit"
            ]
        select = questionary.select(
            "Select...",
            choices=choices,
            instruction=HINT_SELECT
        ).ask()
        if select in (None, "go back"):
            break
        elif select in ("create habit",):
            make_habit_menu(conn, habit_id, fix_path=True)
        elif select in ("select habit",):
            walker = questionary.select(
                "Select...",
                choices=[h.name for h in available],
                instruction=HINT_SELECT
            ).ask()
            if walker is None:
                continue
            else:
                idx = [h.name for h in available].index(walker)
                # returning none from here will release a cascade of functions
                # so no worries about too many nested functions...
                walk_through_menu(conn, available[idx].habit_id)

        elif select in ("modify habit",) and habit_id is not None:
            # second condition is obvious but did it so code doesn't have squiggly red lines...
            new_name = questionary.text(
                f"[ACHTUNG] Can only modify the name."
                f"\nNew name for '{tree.by_id[habit_id].name}': ",
                validate = lambda text: habit_name_error(
                    tree, tree.by_id[habit_id].parent_id, text, exclude_id=habit_id) or True,
                instruction="(Ctrl+C to go back)"
            ).ask()
            if new_name is not None and new_name.strip() != "":
                new_name = new_name.strip()
                modify_habit_name(conn, tree.by_id[habit_id], new_name)
                tree.by_id[habit_id].name = new_name
            else:
                CONSOLE.print("No new name given, skipping...")
                continue

        elif select in ("remove habit",) and habit_id is not None:
            confirm = questionary.confirm(
                f"[WARNING] This will remove all associated metrics and instance values for this habit."
                f"\nAre you sure you want to remove '{tree.by_id[habit_id].name}'?"
            ).ask()
            if confirm:
                fate_of_children = questionary.select(
                    f"[WARNING] This may remove sub-habits."
                    f"\nWhat do you want to do with the sub-habits?",
                    choices=[
                        "remove all sub-habits",
                        "keep all sub-habits",
                        "go back"
                    ],
                    instruction=HINT_SELECT
                ).ask()
                if fate_of_children in ("remove all sub-habits",):
                    remove_habit(conn, tree.by_id[habit_id], remove_children=True, warning=False)
                    return None # habit gone, gotta return to previous menu
                elif fate_of_children in ("keep all sub-habits",):
                    remove_habit(conn, tree.by_id[habit_id], remove_children=False, warning=False)
                    return None
                elif fate_of_children in ("go back",):
                    continue
                else:
                    CONSOLE.print(f"Not removing '{tree.by_id[habit_id].name}'...")
                    continue
            else:
                CONSOLE.print(f"Not removing '{tree.by_id[habit_id].name}'...")
                continue

        elif select in ("list habit metrics",):
            metrics = list_metrics(conn, habit_id)
            metrics_menu(conn, metrics, tree.by_id[habit_id])

        elif select in ("visualise habit",):
            # todo: habit dashboard of plotting any metric...
            # CONSOLE.print("Not implemented yet...")
            old_man_menu(conn, habit_id)

        elif select in ("log habit",):
            log_menu(conn, habit_id, fix_path = True)

        tree = load_habit_tree(conn) # update
        
    return None

def display_all_menu(conn: sqlite3.Connection) -> None:
    '''
        display all habits as a beautiful tree (but all selectable...)
    '''
    def tree_choices(tree: HabitTree, parent_id: int | None, depth: int) -> list[questionary.Choice]:
        ''' recursively get all the choices for a habit tree '''
        choices = []
        prefix, indent = ": ", "--"
        kids = tree.children.get(parent_id, [])
        for i, habit in enumerate(kids):
            title = (indent*depth) + prefix + f"'{habit.name}'"
            choices.append(questionary.Choice(title=title, value=habit))
            choices += tree_choices(tree, habit.habit_id, depth+1)
        return choices

    while True:
        screen("main", "habit", "all")
        tree = load_habit_tree(conn)
        choices = tree_choices(tree, None, 0)
        select = questionary.select(
            "Select a habit",
            choices=["go back"] + choices,
            instruction=HINT_SELECT
        ).ask()
        if select in (None, "go back"):
            break
        elif isinstance(select, Habit):
            walk_through_menu(conn, select.habit_id)
    return None

def habit_menu(conn: sqlite3.Connection) -> None:
    '''
        Habit menu (display all, walk through, quick log)
    '''
    screen("main", "habit")
    while True:
        select = questionary.select(
            f"Select...",
            choices=[
                "display all",
                "walk through",
                "quick make",
                "go back"
            ],
            instruction=HINT_SELECT
        ).ask()
        if select in [None, "go back"]:
            break
        elif select in ["display all"]:
            display_all_menu(conn)
        elif select in ["walk through"]:
            walk_through_menu(conn, habit_id=None)
        elif select in ["quick make"]:
            make_habit_menu(conn, parent_id=None, fix_path=False)
        else:
            break

    return None


def main_menu(conn: sqlite3.Connection) -> None:
    '''
        Overarching logic of sifting through CLI...

        Barebones version
    '''
    screen("main")
    while True:
        select = questionary.select(
            f"Welcome to habitman ({VERSION})\n",
            # f"[CTRL+C] to exit",
            choices = [
                "habit",
                "log",
                "visualise",
                "assistant",
                # "help",
                "exit"
            ],
            instruction=HINT_SELECT
        ).ask()
        if select in [None,"exit"]:
            break
        elif select in ["habit"]:
            habit_menu(conn)
        elif select in ["log"]:
            log_main_menu(conn) 
        elif select in ["visualise"]:
            visualise_menu(conn) # todo: implement this...
        elif select in ["assistant"]:
            agent_menu(conn)
        # elif select in ["help"]:
        #     help_menu(conn) # todo: implement this...
        else:
            break
    return None