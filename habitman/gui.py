"""
habitman GUI (draft 2): the cli.py menus, screen for screen, in Flet.

Run from the repo root, with your venv active:
    habitman gui                       the app (finds its own assets folder)
    habitman gui --dev                 same, reloading when you save
    python -m habitman.gui             without installing the command
    (Plain `flet run habitman/gui.py` ignores the app's assets folder: flet run uses its own
     --assets option instead, so icons and fonts go missing. `--dev` handles that for you.)
    python -m habitman.gui             without reload (or for the debugger)

How the CLI maps across
    while-loop menus      → screens ("views"); each menu option is a row you tap
    "go back" / Ctrl+C    → the Back arrow (each screen sits on top of the one it came from)
    questionary prompts   → dialogs (forms); validation errors show on the field
    CONSOLE.print(plot)   → a flet_charts chart in the window (pip package: flet-charts)

Screens (routes)
    /                               main menu: habit, log, visualise, assistant, settings
    /habit                          display all, walk through, quick make
    /habit/all                      the whole tree; tap a habit to walk into it
    /habit/walk[/<id>]              walk through: create, select, metrics, visualise, log, modify, remove
    /habit/walk/<id>/metrics        a habit's metrics: plot, modify, remove, add
    /habit/walk/<id>/plot           old man plotter for that habit
    /log                            log habit, list logs
    /log/list[/<id>]                pick a habit, then its logs as a table
    /visualise                      old man plotter, x vs y plotter
    /visualise/oldman[/<id>]        pick a habit, then plot a metric or its log count over time
    /visualise/xy                   any metric / log count against any other (not in the CLI)
    /assistant                      chat with the local model (needs the [ai] extra + Ollama)
    /settings                       style (terminal / demure) and its colour schemes (not in the CLI)

Needs: db.connect(check_same_thread: bool = True), "flet-charts" in pyproject dependencies,
and the font files in habitman/assets/fonts/ (JetBrainsMono.ttf, Fraunces.ttf).
Not in this draft yet: modifying a log (the CLI doesn't have it either), backdating logs.
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

import flet as ft
import flet_charts as fch

from habitman.analysis import (
    COMBINES,
    PAIRINGS,
    RANGES,
    Row,
    first_log_time,
    plottable_variables,
    series,
    variable_label,
    window_bounds,
    xy_pairs,
)
from habitman import limits as L
from habitman import updates
from habitman.db import connect, make_databases
from habitman.models import Habit, Instance, Metric
from habitman.repository import list_instance_values, list_instances, list_metrics
from habitman.services import (
    add_single_metric,
    create_habit,
    load_habit_tree,
    log_habit,
    modify_habit_name,
    modify_metric_name,
    remove_habit,
    remove_instance,
    remove_metric,
)
from habitman.utils import (
    _format_value,
    _short,
    _to_local,
    habit_name_error,
    habit_path_error,
    instance_note_error,
    metric_input_error,
    metric_name_precheck,
    metric_unit_error,
    resolve_habit_path,
)

# Where this copy came from decides what "update" means:
#   installed with uv/pip → package metadata has the version → update with `uv tool upgrade habitman`
#   the desktop app       → not "installed"; scripts/stage_desktop_app.py writes a VERSION file → download
#   run from source       → "dev": never offer updates
try:
    VERSION = version("habitman")
    DESKTOP_APP = False
except PackageNotFoundError:
    _version_file = Path(__file__).with_name("VERSION")
    DESKTOP_APP = _version_file.is_file()
    VERSION = _version_file.read_text(encoding="utf-8").strip() if DESKTOP_APP else "dev"

METRIC_TYPES = ("number", "text", "bool")
NOTE_WIDTH = 30
TIME_FORMAT = "%a %d %b %Y %H:%M"
PATH_LABEL = "habit path (delimited by '->')"
PATH_HINT = "e.g. fitness->running"


# ====================================================================== styles
#
# A style = fonts + shape + a set of colour schemes. Users pick both under main > settings.
# Fonts live in habitman/assets/fonts/ (see FONTS); a missing file just falls back to Flet's default.

# The desktop app keeps assets next to main.py, and Flet tells us where in FLET_ASSETS_DIR.
ASSETS_DIR = Path(os.environ.get("FLET_ASSETS_DIR") or Path(__file__).parent / "assets")
SETTINGS_PATH = Path.home() / ".habitman" / "gui_settings.json"

FONTS = {
    "JetBrains Mono": "fonts/JetBrainsMono.ttf",
    "Fraunces": "fonts/Fraunces.ttf",
}


@dataclass(frozen=True)
class Scheme:
    dark: bool
    bg: str        # page background
    surface: str   # cards, dialogs, chat bubbles
    ink: str       # main text
    muted: str     # secondary text, outlines
    accent: str    # buttons, highlights, breadcrumbs
    accent2: str   # numbers, second highlight
    error: str = "#E06C75"


@dataclass(frozen=True)
class Style:
    description: str
    head_font: str
    body_font: str
    radius: int              # corner radius for our own boxes
    margin_line: bool        # the notebook's red line down the left
    schemes: dict[str, Scheme]


STYLES: dict[str, Style] = {
    "terminal": Style(
        description="the CLI grown into a window: monospace, square, dark",
        head_font="JetBrains Mono",
        body_font="JetBrains Mono",
        radius=0,
        margin_line=False,
        schemes={
            "one dark": Scheme(True, "#0E0F12", "#16181D", "#D8DEE9", "#6B7280", "#C678DD", "#56B6C2"),
            "phosphor": Scheme(True, "#050A05", "#0B140B", "#9CFF9C", "#4C7A4C", "#39FF14", "#B7FFB7"),
            "amber": Scheme(True, "#120C02", "#1C1405", "#FFCF7A", "#8A6A2E", "#FFB000", "#FFDDA0"),
            "paper": Scheme(False, "#F7F7F2", "#EDEDE6", "#1B1B1B", "#7A7A72", "#B4237A", "#0E7C86", "#C0392B"),
        },
    ),
    "demure": Style(
        description="a field notebook: paper, ink, a serif, a margin line",
        head_font="Fraunces",
        body_font="Fraunces",
        radius=2,
        margin_line=True,
        schemes={
            "cream": Scheme(False, "#F4EFE4", "#EFE8DA", "#1F2A44", "#8A8475", "#C8553D", "#1F2A44", "#B0413E"),
            "sage": Scheme(False, "#EEF0E8", "#E4E8DC", "#2D3A2E", "#7F8A7A", "#6B8F71", "#3E5641", "#B0413E"),
            "blush": Scheme(False, "#F7EEEA", "#F0E2DC", "#3B2A2F", "#9A8580", "#B5546A", "#3B2A2F", "#B0413E"),
            "night ink": Scheme(True, "#1A1D24", "#232731", "#EDE6D6", "#8C8A84", "#E07A5F", "#EDE6D6"),
        },
    ),
}
DEFAULT_STYLE, DEFAULT_SCHEME = "terminal", "one dark"


def load_settings() -> dict:
    try:
        return json.loads(SETTINGS_PATH.read_text())
    except (OSError, ValueError):
        return {}


def save_settings(settings: dict) -> None:
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps(settings, indent=2))


# ====================================================================== charts


def nice_ticks(lo: float, hi: float, count: int = 5, whole: bool = False) -> list[float]:
    """About `count` round-numbered ticks (1, 2, 2.5 or 5 × 10^n apart) covering lo..hi.
    whole=True keeps steps to whole numbers (for counts)."""
    if hi <= lo:
        hi = lo + 1
    raw = (hi - lo) / (count - 1)
    if whole:
        raw = max(raw, 1)
    power = 10 ** math.floor(math.log10(raw))
    step = next(m * power for m in (1, 2, 2.5, 5, 10) if m * power >= raw and (not whole or (m * power) % 1 == 0))
    first = math.floor(lo / step) * step
    ticks = []
    t = first
    while t < hi + step * 0.999:
        ticks.append(round(t, 10))
        t += step
    return ticks


def axis_label(value: str, font: str | None, color: str | None) -> ft.Text:
    return ft.Text(value, size=10, font_family=font, color=color)


def value_ticks(
    values: list[float],
    *,
    floor: float | None = None,
    whole: bool = False,
    labels: dict[float, str] | None = None,
) -> tuple[dict[float, str], float, float, float]:
    """Axis labels for a value axis, plus the range (lo, hi) and the gap between labels.
    The range gets a little padding so dots never sit on the edge; `floor` (e.g. 0 for counts)
    stops it going below a sensible minimum."""
    if labels:
        return dict(labels), min(labels) - 0.25, max(labels) + 0.25, 1.0
    lo, hi = min(values), max(values)
    pad = (hi - lo) * 0.08 if hi > lo else max(abs(lo) * 0.1, 1.0 if whole else 0.5)
    lo, hi = lo - pad, hi + pad
    if floor is not None:
        lo = max(lo, floor)
    ticks = nice_ticks(lo, hi, whole=whole)
    step = ticks[1] - ticks[0] if len(ticks) > 1 else 1.0
    return {t: f"{t:g}" for t in ticks}, ticks[0], ticks[-1], step


def time_ticks(start: datetime, end: datetime) -> dict[float, str]:
    """5 labels from start to end (x = days since start). Short ranges show the time AND the day."""
    span = (end - start).total_seconds() / 86400
    fmt = "%H:%M\n%d %b" if span <= 2 else "%d %b" if span <= 400 else "%b %Y"
    return {span * i / 4: (start + timedelta(days=span * i / 4)).strftime(fmt) for i in range(5)}


def chart_box(chart: ft.Control, caption: str, font: str | None, color: str | None) -> ft.Control:
    return ft.Column(
        [
            ft.Container(chart, height=280, padding=ft.Padding(top=12, right=20, bottom=4, left=4)),
            ft.Text(caption, size=11, font_family=font, color=color),
        ],
        tight=True,
        spacing=4,
    )


def hidden_axis() -> fch.ChartAxis:
    return fch.ChartAxis(show_labels=False)


def time_chart(
    points: list[tuple[datetime, float]],
    start: datetime,
    end: datetime,
    *,
    font: str | None = None,
    label_color: str | None = None,
    y_labels: dict[float, str] | None = None,
    y_unit: str | None = None,
    min_y: float | None = None,
    whole: bool = False,
    line: bool = True,
) -> ft.Control:
    """Values over time, drawn from `start` to `end` (points outside are left out).
    x is "days since start", so gaps between logs show as real gaps."""
    shown = [(t, y) for t, y in points if start <= t <= end]
    if not shown:
        return ft.Text("nothing logged in this time range", font_family=font, color=label_color)

    span = max((end - start).total_seconds() / 86400, 1e-6)
    xs = [(t - start).total_seconds() / 86400 for t, _ in shown]
    ys = [y for _, y in shown]
    y_ticks, lo, hi, y_step = value_ticks(ys, floor=min_y, whole=whole, labels=y_labels)
    pad_x = span * 0.02

    chart = fch.LineChart(
        data_series=[
            fch.LineChartData(
                points=[fch.LineChartDataPoint(x, y, point=True) for x, y in zip(xs, ys)],
                color=ft.Colors.PRIMARY,
                stroke_width=2 if line else 0,
                curved=False,
            )
        ],
        min_x=-pad_x,
        max_x=span + pad_x,
        min_y=lo,
        max_y=hi,
        left_axis=fch.ChartAxis(
            labels=[fch.ChartAxisLabel(value=v, label=axis_label(t, font, label_color)) for v, t in y_ticks.items()],
            label_size=40,
            label_spacing=y_step,
            title=axis_label(y_unit, font, label_color) if y_unit else None,
        ),
        bottom_axis=fch.ChartAxis(
            labels=[fch.ChartAxisLabel(value=v, label=axis_label(t, font, label_color))
                    for v, t in time_ticks(start, end).items()],
            label_size=34,
            label_spacing=span / 4,
        ),
        right_axis=hidden_axis(),
        top_axis=hidden_axis(),
        border=ft.Border(bottom=ft.BorderSide(1, ft.Colors.OUTLINE), left=ft.BorderSide(1, ft.Colors.OUTLINE)),
        expand=True,
    )
    caption = f"{start:%a %d %b %Y %H:%M}  →  {end:%a %d %b %Y %H:%M}"
    return chart_box(chart, caption, font, label_color)


def scatter_chart(
    pairs: list[tuple[float, float]],
    *,
    x_title: str,
    y_title: str,
    caption: str,
    x_whole: bool = False,
    y_whole: bool = False,
    font: str | None = None,
    label_color: str | None = None,
) -> ft.Control:
    """One dot per (x, y) pair."""
    xs, ys = [p[0] for p in pairs], [p[1] for p in pairs]
    x_ticks, x_lo, x_hi, x_step = value_ticks(xs, floor=0 if x_whole else None, whole=x_whole)
    y_ticks, y_lo, y_hi, y_step = value_ticks(ys, floor=0 if y_whole else None, whole=y_whole)
    chart = fch.ScatterChart(
        spots=[fch.ScatterChartSpot(x=x, y=y, radius=5, color=ft.Colors.PRIMARY) for x, y in pairs],
        min_x=x_lo,
        max_x=x_hi,
        min_y=y_lo,
        max_y=y_hi,
        left_axis=fch.ChartAxis(
            labels=[fch.ChartAxisLabel(value=v, label=axis_label(t, font, label_color)) for v, t in y_ticks.items()],
            label_size=40,
            label_spacing=y_step,
            title=axis_label(y_title, font, label_color),
        ),
        bottom_axis=fch.ChartAxis(
            labels=[fch.ChartAxisLabel(value=v, label=axis_label(t, font, label_color)) for v, t in x_ticks.items()],
            label_size=24,
            label_spacing=x_step,
            title=axis_label(x_title, font, label_color),
        ),
        right_axis=hidden_axis(),
        top_axis=hidden_axis(),
        expand=True,
    )
    return chart_box(chart, caption, font, label_color)


class TimeWindow:
    """The time range a chart shows, with its buttons.
    'all' = first log → now. Other ranges end now, and ‹ › step back and forward by one range."""

    def __init__(self, first: datetime | None, on_change: Callable[[], None]) -> None:
        self.first = first
        self.on_change = on_change
        self.range = "all"
        self.steps_back = 0
        self.control = ft.Row(wrap=True, spacing=4, vertical_alignment=ft.CrossAxisAlignment.CENTER)
        self.rebuild()

    def bounds(self) -> tuple[datetime, datetime]:
        return window_bounds(self.range, self.first, self.steps_back)

    def change(self, new_range: str | None = None, step: int = 0) -> None:
        if new_range is not None:
            self.range, self.steps_back = new_range, 0
        self.steps_back = max(0, self.steps_back + step)
        self.rebuild()
        self.on_change()

    def rebuild(self) -> None:
        fixed = RANGES[self.range] is not None
        buttons = [
            (ft.Button if name == self.range else ft.TextButton)(name, on_click=lambda e, n=name: self.change(n))
            for name in RANGES
        ]
        self.control.controls = [
            *buttons,
            ft.IconButton(ft.Icons.CHEVRON_LEFT, tooltip="earlier", disabled=not fixed,
                          on_click=lambda e: self.change(step=1)),
            ft.IconButton(ft.Icons.CHEVRON_RIGHT, tooltip="later", disabled=not fixed or self.steps_back == 0,
                          on_click=lambda e: self.change(step=-1)),
        ]


# ====================================================================== the app


class HabitmanApp:
    """One per session (one window, or one browser tab in --web mode)."""

    def __init__(self, page: ft.Page) -> None:
        self.page = page
        self.conn: sqlite3.Connection = connect(check_same_thread=False)
        make_databases(self.conn)
        self.tree = load_habit_tree(self.conn)
        self.assistant: AssistantChat | None = None  # created on first visit, kept after
        self.dialog: ft.AlertDialog | None = None    # the one dialog on screen (see open_dialog)
        self.newer_version: str | None = None       # set by check_for_update
        # Our own pop-up and toast layer. Not page.show_dialog(): in Flet, toasts and dialogs share
        # one list and pop_dialog() closes the newest one still marked open, which is often a toast
        # that has already faded, so 'go back' closed nothing. Showing/hiding our own boxes can't miss.
        self.modal_card = ft.Container()
        self.modal = ft.Container(
            content=self.modal_card,
            alignment=ft.Alignment.CENTER,
            bgcolor=ft.Colors.with_opacity(0.55, ft.Colors.BLACK),
            left=0, top=0, right=0, bottom=0,
            on_click=lambda e: None,   # swallow clicks so the screen underneath can't be used
            visible=False,
        )
        self.toast_text = ft.Text("", text_align=ft.TextAlign.CENTER)
        self.toast_box = ft.Container(content=self.toast_text, padding=ft.Padding.all(12),
                                      left=16, right=16, bottom=16, visible=False)
        self.toast_count = 0
        page.overlay.extend([self.modal, self.toast_box])
        page.on_keyboard_event = self.key_pressed

        page.title = "habitman"
        page.fonts = FONTS
        settings = load_settings()
        self.style_name = settings.get("style", DEFAULT_STYLE)
        self.scheme_name = settings.get("scheme", DEFAULT_SCHEME)
        self.check_updates = settings.get("check_updates", True)
        self.apply_style()
        page.on_route_change = self.route_change
        page.on_view_pop = self.view_pop
        self.route_change()
        if self.check_updates and VERSION != "dev":
            page.run_task(self.check_for_update)

    async def check_for_update(self) -> None:
        """Ask GitHub for the latest version number (nothing else is sent). Quietly gives up offline."""
        latest = await asyncio.to_thread(updates.latest_release)
        if updates.is_newer(latest, VERSION):
            self.newer_version = latest
            if self.page.route in ("", "/"):
                self.refresh()

    # ------------------------------------------------------------------ style

    @property
    def style(self) -> Style:
        return STYLES[self.style_name]

    @property
    def scheme(self) -> Scheme:
        return self.style.schemes[self.scheme_name]

    def apply_style(self) -> None:
        """Turn the chosen style + scheme into Flet's theme, so every standard control
        (buttons, fields, dialogs, tables, charts) picks up the colours and body font."""
        if self.style_name not in STYLES:
            self.style_name = DEFAULT_STYLE
        if self.scheme_name not in self.style.schemes:
            self.scheme_name = next(iter(self.style.schemes))
        s = self.scheme
        theme = ft.Theme(
            font_family=self.style.body_font,
            color_scheme=ft.ColorScheme(
                primary=s.accent,
                on_primary=s.bg,
                primary_container=s.surface,
                on_primary_container=s.ink,
                secondary=s.accent2,
                on_secondary=s.bg,
                surface=s.bg,
                on_surface=s.ink,
                on_surface_variant=s.muted,
                outline=s.muted,
                error=s.error,
            ),
        )
        self.page.theme = theme
        self.page.dark_theme = theme
        self.page.theme_mode = ft.ThemeMode.DARK if s.dark else ft.ThemeMode.LIGHT
        self.page.bgcolor = s.bg

    def set_style(self, style_name: str, scheme_name: str | None = None) -> None:
        self.style_name = style_name
        self.scheme_name = scheme_name or next(iter(STYLES[style_name].schemes))
        save_settings({**load_settings(), "style": self.style_name, "scheme": self.scheme_name})
        self.apply_style()
        self.refresh()

    def heading(self, value: str, size: int = 20) -> ft.Text:
        return ft.Text(value, size=size, font_family=self.style.head_font, weight=ft.FontWeight.BOLD)

    # ------------------------------------------------------------------ routing

    def route_change(self, e: Any = None) -> None:
        """Rebuild the stack of screens for the current route.
        e.g. /habit/walk/5 → [main, habit, walk (top), …ancestors of 5…, 5]."""
        self.tree = load_habit_tree(self.conn)
        views = [self.main_menu_view()]
        parts = [p for p in self.page.route.strip("/").split("/") if p]
        try:
            self.add_views_for(parts, views)
        except (KeyError, ValueError):
            pass  # stale or unknown address (e.g. a habit that was just removed): keep what was built
        self.page.views.clear()
        self.page.views.extend(views)
        self.page.update()

    def add_views_for(self, parts: list[str], views: list[ft.View]) -> None:
        if not parts:
            return
        head, rest = parts[0], parts[1:]

        if head == "habit":
            views.append(self.habit_menu_view())
            if rest[:1] == ["all"]:
                views.append(self.display_all_view())
            elif rest[:1] == ["walk"]:
                views.append(self.walk_view(None))
                if len(rest) >= 2:
                    habit_id = int(rest[1])
                    for h in self.ancestry(habit_id):
                        views.append(self.walk_view(h.habit_id))
                    if rest[2:3] == ["metrics"]:
                        views.append(self.metrics_view(habit_id))
                    elif rest[2:3] == ["plot"]:
                        views.append(self.plot_view(habit_id, f"/habit/walk/{habit_id}/plot"))

        elif head == "log":
            views.append(self.log_menu_view())
            if rest[:1] == ["list"]:
                views.append(self.pick_habit_view("/log/list", ["main", "log", "list"], "Show logs"))
                if len(rest) >= 2:
                    views.append(self.logs_view(int(rest[1])))

        elif head == "visualise":
            views.append(self.visualise_menu_view())
            if rest[:1] == ["oldman"]:
                views.append(self.pick_habit_view("/visualise/oldman", ["main", "visualiser", "old man"], "Plot"))
                if len(rest) >= 2:
                    habit_id = int(rest[1])
                    views.append(self.plot_view(habit_id, f"/visualise/oldman/{habit_id}"))
            elif rest[:1] == ["xy"]:
                views.append(self.xy_view())

        elif head == "assistant":
            views.append(self.assistant_view())


        elif head == "settings":
            views.append(self.settings_view())

    async def view_pop(self, e: Any) -> None:
        self.close_dialog()
        if e.view is not None:
            self.page.views.remove(e.view)
            await self.page.push_route(self.page.views[-1].route)

    def go(self, route: str) -> None:
        self.close_dialog()   # e.g. a dialog's "plot" button moves to the chart screen
        if route == self.page.route:
            self.refresh()
        else:
            self.page.navigate(route)

    def refresh(self) -> None:
        self.route_change()

    # ------------------------------------------------------------------ small helpers

    def toast(self, message: str) -> None:
        """A short message at the bottom that disappears by itself after 3 seconds."""
        self.toast_count += 1
        mine = self.toast_count
        self.toast_text.value = message
        self.toast_text.color = self.scheme.bg
        self.toast_text.font_family = self.style.body_font
        self.toast_box.bgcolor = self.scheme.ink
        self.toast_box.border_radius = ft.BorderRadius.all(self.style.radius)
        self.toast_box.visible = True
        self.page.update()

        async def hide() -> None:
            await asyncio.sleep(3)
            if self.toast_count == mine:   # a newer toast resets the clock
                self.toast_box.visible = False
                self.page.update()

        self.page.run_task(hide)

    def open_dialog(self, dialog: ft.AlertDialog) -> None:
        """Show a dialog's title, content and buttons in our own pop-up (see __init__ for why).
        Opening one while another is showing replaces it: there is only ever one."""
        self.dialog = dialog
        s = self.scheme
        title = dialog.title
        if isinstance(title, ft.Text):
            title.size = 20
            title.font_family = self.style.head_font
            title.color = s.ink
        content = dialog.content
        if content is not None:
            content.expand = True        # may shrink to fit the screen, and scrolls if it's long
            content.expand_loose = True
        width = getattr(content, "width", None) or 420
        if self.page.width:
            width = min(width, self.page.width - 80)
        self.modal_card.content = ft.Column(
            [c for c in (title, content) if c is not None]
            + [ft.Row(list(dialog.actions or []), alignment=ft.MainAxisAlignment.END, wrap=True)],
            tight=True,
            spacing=16,
        )
        self.modal_card.width = width + 48
        self.modal_card.padding = ft.Padding.all(24)
        self.modal_card.margin = ft.Margin.all(16)
        self.modal_card.bgcolor = s.surface
        self.modal_card.border = ft.Border.all(1, s.muted)
        self.modal_card.border_radius = ft.BorderRadius.all(self.style.radius)
        self.modal_card.on_click = lambda e: None   # clicks on the card's background do nothing
        self.modal.visible = True
        self.page.update()

    def close_dialog(self, e: Any = None) -> None:
        if self.dialog is None and not self.modal.visible:
            return
        self.dialog = None
        self.modal.visible = False
        self.modal_card.content = None
        self.page.update()

    def key_pressed(self, e: ft.KeyboardEvent) -> None:
        if e.key == "Escape":
            self.close_dialog()

    def attempt(self, action: Callable[[], Any], error: ft.Text | None = None) -> tuple[bool, Any]:
        """Call a service. Its ValueError (a user mistake) is shown, not raised:
        in the dialog's error line if given, otherwise as a snack bar."""
        try:
            return True, action()
        except ValueError as err:
            if error is not None:
                error.value, error.visible = str(err), True
            else:
                self.toast(str(err))
            return False, None

    @staticmethod
    def error_line() -> ft.Text:
        return ft.Text("", color=ft.Colors.ERROR, visible=False)

    def section(self, title: str) -> ft.Control:
        return ft.Container(self.heading(title, 16), padding=ft.Padding.only(top=16, bottom=4))

    @staticmethod
    def menu_tile(icon: Any, title: str, on_click: Callable[[Any], None], subtitle: str | None = None) -> ft.Control:
        return ft.ListTile(
            leading=ft.Icon(icon),
            title=ft.Text(title),
            subtitle=ft.Text(subtitle) if subtitle else None,
            trailing=ft.Icon(ft.Icons.CHEVRON_RIGHT),
            on_click=on_click,
        )

    def view(
        self,
        route: str,
        crumbs: list[str],
        controls: list[ft.Control],
        *,
        title: str | None = None,
        actions: list[ft.Control] | None = None,
        fab: ft.Control | None = None,
        scroll: bool = True,
    ) -> ft.View:
        """A screen: app bar, the CLI-style 'main > habit > …' line, then the content."""
        s = self.scheme
        header = ft.Text(" > ".join(crumbs), color=s.accent, size=12)
        body: ft.Control
        if scroll:
            body = ft.ListView(controls=[header, *controls], expand=True, padding=16, spacing=12)
        else:
            body = ft.Container(ft.Column([header, *controls], expand=True, spacing=12), expand=True, padding=16)
        if self.style.margin_line:
            body = ft.Row([ft.Container(width=2, bgcolor=s.accent), body], spacing=0, expand=True,
                          vertical_alignment=ft.CrossAxisAlignment.STRETCH)
        return ft.View(
            route=route,
            bgcolor=s.bg,
            appbar=ft.AppBar(
                title=ft.Text(title or crumbs[-1], font_family=self.style.head_font, color=s.ink),
                bgcolor=s.bg,
                actions=actions or [],
            ),
            floating_action_button=fab,
            controls=[body],
        )

    def ancestry(self, habit_id: int) -> list[Habit]:
        """Habits from the top level down to habit_id (raises KeyError if it's gone)."""
        if habit_id not in self.tree.by_id:
            raise KeyError(habit_id)
        chain = list(self.tree.get_ancestry(habit_id))
        if len(chain) > 1 and chain[0].habit_id == habit_id:
            chain.reverse()
        return chain

    def path_of(self, habit_id: int) -> str:
        """For display only (typed paths still use '->')."""
        return " › ".join(h.name for h in self.ancestry(habit_id))

    def resolve_path(self, field: ft.TextField, allow_empty: bool = False) -> Habit | None:
        """cli: habit_path_error + resolve_habit_path. Sets field.error on a bad path."""
        text = (field.value or "").strip()
        field.error = habit_path_error(self.tree, text, allow_empty=allow_empty)
        if field.error:
            return None
        if not text:
            return None
        try:
            ancestors = resolve_habit_path(self.tree, text, raise_error=True)
        except ValueError as err:
            field.error = str(err)
            return None
        if not ancestors:
            field.error = "No habit at that path"
            return None
        return ancestors[-1]

    def confirm(self, title: str, message: str, label: str, on_confirm: Callable[[], None]) -> None:
        def do(e: Any) -> None:
            self.close_dialog()
            on_confirm()

        self.open_dialog(
            ft.AlertDialog(
                title=ft.Text(title),
                content=ft.Text(message),
                actions=[ft.TextButton("Cancel", on_click=self.close_dialog), ft.TextButton(label, on_click=do)],
            )
        )

    # ================================================================== screens: main

    def main_menu_view(self) -> ft.View:
        """cli: main_menu."""
        return self.view(
            "/",
            ["main"],
            [
                self.heading(f"Welcome to habitman ({VERSION})", 24),
                *self.update_note(),
                self.menu_tile(ft.Icons.ACCOUNT_TREE_OUTLINED, "habit", lambda e: self.go("/habit"),
                               "display all, walk through, quick make"),
                self.menu_tile(ft.Icons.EDIT_NOTE, "log", lambda e: self.go("/log"), "log habit, list logs"),
                self.menu_tile(ft.Icons.SHOW_CHART, "visualise", lambda e: self.go("/visualise"), "old man plotter, xy plotter"),
                self.menu_tile(ft.Icons.SMART_TOY_OUTLINED, "assistant", lambda e: self.go("/assistant"),
                               "ask in plain language (local model)"),
                self.menu_tile(ft.Icons.TUNE, "settings", lambda e: self.go("/settings"), "style and colours"),
            ],
            title="habitman",
        )

    def update_note(self) -> list[ft.Control]:
        """A line under the welcome when check_for_update found a newer release."""
        if not self.newer_version:
            return []
        s = self.scheme
        if DESKTOP_APP:
            how: ft.Control = ft.TextButton("download", url=updates.RELEASES_PAGE)
            after = "then replace the app; your habits stay"
        else:
            how = ft.Text("uv tool upgrade habitman", selectable=True, font_family="JetBrains Mono", color=s.accent2)
            after = "run that in a terminal"
        return [
            ft.Container(
                content=ft.Row(
                    [ft.Icon(ft.Icons.NEW_RELEASES_OUTLINED, color=s.accent),
                     ft.Text(f"{self.newer_version} is out:", color=s.ink), how,
                     ft.Text(after, color=s.muted)],
                    wrap=True, spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                padding=ft.Padding.all(10),
                border=ft.Border.all(1, s.accent),
                border_radius=ft.BorderRadius.all(self.style.radius),
            )
        ]

    # ================================================================== screens: habit

    def habit_menu_view(self) -> ft.View:
        """cli: habit_menu."""
        return self.view(
            "/habit",
            ["main", "habit"],
            [
                self.menu_tile(ft.Icons.ACCOUNT_TREE_OUTLINED, "display all", lambda e: self.go("/habit/all")),
                self.menu_tile(ft.Icons.DIRECTIONS_WALK, "walk through", lambda e: self.go("/habit/walk")),
                self.menu_tile(ft.Icons.BOLT, "quick make", lambda e: self.open_new_habit_dialog(None, ask_path=True)),
            ],
        )

    def tree_rows(self, parent_id: int | None, depth: int) -> list[ft.Control]:
        """cli: display_all_menu.tree_choices."""
        rows: list[ft.Control] = []
        for habit in self.tree.children.get(parent_id, []):
            rows.append(
                ft.Container(
                    padding=ft.Padding.only(left=24 * depth),
                    content=ft.ListTile(
                        title=ft.Text(habit.name),
                        leading=ft.Icon(ft.Icons.SUBDIRECTORY_ARROW_RIGHT if depth else ft.Icons.CIRCLE_OUTLINED),
                        trailing=ft.Icon(ft.Icons.CHEVRON_RIGHT),
                        on_click=lambda e, h=habit: self.go(f"/habit/walk/{h.habit_id}"),
                    ),
                )
            )
            rows += self.tree_rows(habit.habit_id, depth + 1)
        return rows

    def display_all_view(self) -> ft.View:
        rows = self.tree_rows(None, 0) or [ft.Text("No habits yet.")]
        return self.view("/habit/all", ["main", "habit", "all"], [ft.Text("Select a habit"), *rows])

    def walk_view(self, habit_id: int | None) -> ft.View:
        """cli: walk_through_menu, for the top level (None) or one habit."""
        route = "/habit/walk" if habit_id is None else f"/habit/walk/{habit_id}"
        crumbs = ["main", "habit", "walkman"]
        if habit_id is not None:
            crumbs += [h.name for h in self.ancestry(habit_id)]
        children = self.tree.children.get(habit_id, [])

        controls: list[ft.Control] = [
            self.menu_tile(ft.Icons.ADD, "create habit", lambda e: self.open_new_habit_dialog(habit_id)),
        ]
        if children:
            controls.append(self.section("select habit"))
            controls += [
                ft.ListTile(
                    leading=ft.Icon(ft.Icons.SUBDIRECTORY_ARROW_RIGHT),
                    title=ft.Text(child.name),
                    trailing=ft.Icon(ft.Icons.CHEVRON_RIGHT),
                    on_click=lambda e, c=child: self.go(f"/habit/walk/{c.habit_id}"),
                )
                for child in children
            ]
        if habit_id is not None:
            habit = self.tree.by_id[habit_id]
            controls.append(self.section(habit.name))
            controls += [
                self.menu_tile(ft.Icons.LIST, "list habit metrics", lambda e: self.go(f"{route}/metrics")),
                self.menu_tile(ft.Icons.SHOW_CHART, "visualise habit", lambda e: self.go(f"{route}/plot")),
                self.menu_tile(ft.Icons.ADD_TASK, "log habit", lambda e: self.open_log_dialog(habit)),
                self.menu_tile(ft.Icons.EDIT_OUTLINED, "modify habit", lambda e: self.open_rename_habit_dialog(habit)),
                self.menu_tile(ft.Icons.DELETE_OUTLINE, "remove habit", lambda e: self.open_remove_habit_dialog(habit)),
            ]
        title = "walk through" if habit_id is None else self.tree.by_id[habit_id].name
        return self.view(route, crumbs, controls, title=title)

    def metrics_view(self, habit_id: int) -> ft.View:
        """cli: metrics_menu."""
        habit = self.tree.by_id[habit_id]
        metrics = list_metrics(self.conn, habit_id)
        controls: list[ft.Control] = []
        if not metrics:
            controls.append(ft.Text(f"No metrics for '{habit.name}'"))
        for m in metrics:
            unit = f" ({m.unit})" if m.unit else ""
            controls.append(
                ft.ListTile(
                    leading=ft.Icon(ft.Icons.STRAIGHTEN),
                    title=ft.Text(f"metric: '{m.name}'{unit}"),
                    subtitle=ft.Text(m.type),
                    trailing=ft.Icon(ft.Icons.CHEVRON_RIGHT),
                    on_click=lambda e, m=m: self.open_metric_actions(habit, m, metrics),
                )
            )
        controls.append(self.menu_tile(ft.Icons.ADD, "add metric", lambda e: self.open_add_metric_dialog(habit, metrics)))
        crumbs = ["main", "habit", "walkman", *[h.name for h in self.ancestry(habit_id)], "metrics"]
        return self.view(f"/habit/walk/{habit_id}/metrics", crumbs, controls, title=f"{habit.name}: metrics")

    # ================================================================== screens: log

    def log_menu_view(self) -> ft.View:
        """cli: log_main_menu."""
        return self.view(
            "/log",
            ["main", "log"],
            [
                self.menu_tile(ft.Icons.ADD_TASK, "log habit", lambda e: self.open_path_dialog(
                    "log habit", self.open_log_dialog)),
                self.menu_tile(ft.Icons.TABLE_ROWS_OUTLINED, "list logs", lambda e: self.go("/log/list")),
            ],
        )

    def pick_habit_view(self, route: str, crumbs: list[str], button: str) -> ft.View:
        """cli: the 'habit path (delimited by '->')' prompt, as a screen.
        A valid path opens <route>/<habit id>."""
        field = ft.TextField(label=PATH_LABEL, hint_text=PATH_HINT, autofocus=True)

        def submit(e: Any = None) -> None:
            habit = self.resolve_path(field)
            if habit is not None:
                self.go(f"{route}/{habit.habit_id}")

        field.on_submit = submit
        return self.view(route, crumbs, [field, ft.Row([ft.Button(button, on_click=submit)])])

    def logs_view(self, habit_id: int) -> ft.View:
        """cli: list_logs_menu's table; each row's ⋮ opens cli: log_actions."""
        habit = self.tree.by_id[habit_id]
        instances = list_instances(self.conn, habit_id)
        metrics = list_metrics(self.conn, habit_id)
        crumbs = ["main", "log", "list", habit.name]
        if not instances:
            return self.view(f"/log/list/{habit_id}", crumbs, [ft.Text(f"no logs for '{habit.name}' yet...")])

        values = {
            (iv.instance_id, iv.metric_id): iv.value
            for inst in instances
            for iv in list_instance_values(self.conn, inst.instance_id)
        }
        columns = (
            [ft.DataColumn(label=ft.Text("when"))]
            + [ft.DataColumn(label=ft.Text(m.name)) for m in metrics]
            + [ft.DataColumn(label=ft.Text("note")), ft.DataColumn(label=ft.Text(""))]
        )
        rows = []
        for inst in sorted(instances, key=lambda i: i.occurred_at, reverse=True):
            cells = [ft.DataCell(ft.Text(_to_local(inst.occurred_at).strftime(TIME_FORMAT)))]
            cells += [ft.DataCell(ft.Text(_format_value(m, values.get((inst.instance_id, m.metric_id))))) for m in metrics]
            cells += [
                ft.DataCell(ft.Text(_short(inst.note, NOTE_WIDTH))),
                ft.DataCell(ft.IconButton(ft.Icons.MORE_VERT, tooltip="actions...",
                                          on_click=lambda e, i=inst: self.open_log_actions(i))),
            ]
            rows.append(ft.DataRow(cells=cells))

        return self.view(
            f"/log/list/{habit_id}",
            crumbs,
            [
                ft.Text(f"{habit.name}: {len(instances)} logs"),
                ft.Row([ft.DataTable(columns=columns, rows=rows)], scroll=ft.ScrollMode.AUTO),
            ],
        )

    # ================================================================== screens: visualise

    def visualise_menu_view(self) -> ft.View:
        """cli: visualise_menu."""
        return self.view(
            "/visualise",
            ["main", "visualise"],
            [
                self.menu_tile(ft.Icons.SHOW_CHART, "old man plotter", lambda e: self.go("/visualise/oldman"),
                               "one habit's metric or log count over time"),
                self.menu_tile(ft.Icons.SCATTER_PLOT, "x vs y plotter", lambda e: self.go("/visualise/xy"),
                               "any metric or log count against any other"),
            ],
        )

    def series(self, habit_id: int, metric: Metric | None) -> list[Row]:
        return series(self.conn, habit_id, metric)

    def first_log_time(self, habit_ids: list[int]) -> datetime | None:
        return first_log_time(self.conn, habit_ids)

    def chart_style(self) -> dict[str, str]:
        return {"font": self.style.body_font, "label_color": self.scheme.muted}

    def plot_view(self, habit_id: int, route: str) -> ft.View:
        """cli: old_man_menu once a habit is chosen: pick a metric (or the log count) to plot."""
        habit = self.tree.by_id[habit_id]
        metrics = list_metrics(self.conn, habit_id)
        n_logs = len(list_instances(self.conn, habit_id))
        chart = ft.Container()
        state: dict[str, Any] = {"kind": "logs", "metric": None}

        def redraw() -> None:
            chart.content = self.render_chart(habit, state["kind"], state["metric"], window)

        def show(kind: str, metric: Metric | None = None) -> None:
            state.update(kind=kind, metric=metric)
            redraw()

        window = TimeWindow(self.first_log_time([habit_id]), redraw)
        redraw()  # start with the log count, first log → now

        choices: list[ft.Control] = [
            self.menu_tile(ft.Icons.NUMBERS, "n. habit logs", lambda e: show("logs")),
            *[
                self.menu_tile(ft.Icons.SHOW_CHART, f"metric: '{m.name}'", lambda e, m=m: show("metric", m), m.type)
                for m in metrics
            ],
        ]
        crumbs = ["main", "visualiser", "old man", self.path_of(habit_id)]
        return self.view(
            route,
            crumbs,
            [
                ft.Text(f"{habit.name}: {n_logs} logs, {len(metrics)} metrics"),
                ft.Text("select metric to plot..."),
                *choices,
                window.control,
                chart,
            ],
            title=f"{habit.name}: plot",
        )

    def render_chart(self, habit: Habit, kind: str, metric: Metric | None, window: TimeWindow) -> ft.Control:
        """cli: metric_quick_plot / habit_quick_plot, as a chart (or text saying why there isn't one)."""
        start, end = window.bounds()

        if kind == "logs":
            rows = self.series(habit.habit_id, None)
            if not rows:
                return ft.Text(f"no logs for '{habit.name}' yet...")
            running_total = [(when, float(n)) for n, (_, when, _) in enumerate(rows, start=1)]
            return ft.Column(
                [
                    self.heading(f"{habit.name}: cumulative logs", 14),
                    time_chart(running_total, start, end, min_y=0, whole=True, **self.chart_style()),
                ],
                tight=True,
            )

        assert metric is not None
        if metric.type == "text":
            return ft.Text(
                f"'{metric.name}' is a text metric, so there's nothing to plot. See its values under log > list logs."
            )
        points = [(when, v) for _, when, v in self.series(habit.habit_id, metric)]
        if not points:
            return ft.Text(f"no values recorded for '{metric.name}' yet...")
        if metric.type == "bool":
            chart = time_chart(points, start, end, y_labels={0: "no", 1: "yes"}, line=False, **self.chart_style())
        else:
            chart = time_chart(points, start, end, y_unit=metric.unit, **self.chart_style())
        return ft.Column([self.heading(f"{habit.name}: {metric.name}", 14), chart], tight=True)

    def open_chart_dialog(self, habit: Habit, metric: Metric) -> None:
        """cli: metrics_menu > plot."""
        chart = ft.Container()

        def redraw() -> None:
            chart.content = self.render_chart(habit, "metric", metric, window)

        window = TimeWindow(self.first_log_time([habit.habit_id]), redraw)
        redraw()
        self.open_dialog(
            ft.AlertDialog(
                content=ft.Container(ft.Column([window.control, chart], tight=True), width=680),
                actions=[ft.TextButton("Close", on_click=self.close_dialog)],
            )
        )

    def xy_view(self) -> ft.View:
        """New (not in the CLI): plot any number against any other.
        Each axis is a number/bool metric or a habit's log count, from any habit."""
        variables: dict[str, tuple[Habit, Metric | None]] = {}
        labels: dict[str, str] = {}
        for label, habit, metric in plottable_variables(self.conn, self.tree):
            key = f"{habit.habit_id}:{metric.metric_id if metric else 'logs'}"
            variables[key], labels[key] = (habit, metric), label

        def short(key: str, with_habit: bool) -> str:
            return variable_label(*variables[key], with_habit=with_habit)

        def picker(label: str, options: list[tuple[str, str]], value: str | None = None) -> ft.Dropdown:
            return ft.Dropdown(
                label=label,
                value=value,
                expand=True,
                options=[ft.DropdownOption(key=k, text=t) for k, t in options],
                on_select=lambda e: redraw(),
            )

        var_options = list(labels.items())
        x = picker("x", var_options)
        y = picker("y", var_options)
        pairing = picker("pair values from", [(v, v) for v in PAIRINGS], "same day")
        combine = picker("several in one period", [(v, v) for v in COMBINES], "mean")
        chart = ft.Container()

        def redraw() -> None:
            if not x.value or not y.value:
                chart.content = ft.Text("pick an x and a y...")
                return
            (hx, mx), (hy, my) = variables[x.value], variables[y.value]
            start, end = window.bounds()
            try:
                pairs = xy_pairs(self.conn, (hx, mx), (hy, my), pairing.value or "same day",
                                 combine.value or "mean", start, end)
            except ValueError as err:
                chart.content = ft.Text(str(err))
                return
            if not pairs:
                chart.content = ft.Text("no overlapping values in this time range")
                return
            same_habit = hx.habit_id == hy.habit_id
            x_title, y_title = short(x.value, not same_habit), short(y.value, not same_habit)
            n = len(pairs)
            caption = f"{n} point{'' if n == 1 else 's'}  ·  {start:%a %d %b %Y} → {end:%a %d %b %Y}"
            if n < 3:
                caption += "  ·  too few points to show a pattern yet"
            chart.content = ft.Column(
                [
                    self.heading(f"{y_title} vs {x_title}", 14),
                    ft.Text(self.path_of(hx.habit_id), size=11, color=self.scheme.muted) if same_habit else ft.Container(),
                    scatter_chart(
                        pairs,
                        x_title=x_title,
                        y_title=y_title,
                        caption=caption,
                        x_whole=mx is None,
                        y_whole=my is None,
                        **self.chart_style(),
                    ),
                ],
                tight=True,
                spacing=2,
            )

        window = TimeWindow(self.first_log_time(list(self.tree.by_id)), redraw)
        redraw()
        return self.view(
            "/visualise/xy",
            ["main", "visualiser", "x vs y"],
            [ft.Row([x, y]), ft.Row([pairing, combine]), window.control, chart],
            title="x vs y",
        )

    # ================================================================== screens: assistant, settings

    def assistant_view(self) -> ft.View:
        if self.assistant is None:
            self.assistant = AssistantChat(self)
        return self.view("/assistant", ["main", "assistant"], self.assistant.controls(), scroll=False)

    def settings_view(self) -> ft.View:
        """New (not in the CLI): pick a style, then one of its colour schemes. Saved to ~/.habitman/gui_settings.json."""

        def radio(selected: bool) -> ft.Icon:
            return ft.Icon(ft.Icons.RADIO_BUTTON_CHECKED if selected else ft.Icons.RADIO_BUTTON_UNCHECKED)

        def swatches(scheme: Scheme) -> ft.Row:
            return ft.Row(
                [
                    ft.Container(width=18, height=18, bgcolor=c, border=ft.Border.all(1, scheme.muted),
                                 border_radius=ft.BorderRadius.all(self.style.radius))
                    for c in (scheme.bg, scheme.surface, scheme.ink, scheme.accent, scheme.accent2)
                ],
                spacing=4,
                tight=True,
            )

        style_tiles = [
            ft.ListTile(
                leading=radio(name == self.style_name),
                title=ft.Text(name, font_family=style.head_font),
                subtitle=ft.Text(style.description),
                on_click=lambda e, n=name: self.set_style(n),
            )
            for name, style in STYLES.items()
        ]
        scheme_tiles = [
            ft.ListTile(
                leading=radio(name == self.scheme_name),
                title=ft.Text(name),
                subtitle=ft.Text("dark" if scheme.dark else "light"),
                trailing=swatches(scheme),
                on_click=lambda e, n=name: self.set_style(self.style_name, n),
            )
            for name, scheme in self.style.schemes.items()
        ]
        def toggle_updates(e: Any) -> None:
            self.check_updates = bool(e.control.value)
            save_settings({**load_settings(), "check_updates": self.check_updates})
            if not self.check_updates:
                self.newer_version = None

        update_tile = ft.ListTile(
            title=ft.Text("check for updates when habitman opens"),
            subtitle=ft.Text("asks GitHub for the latest version number; sends nothing else"),
            trailing=ft.Switch(value=self.check_updates, on_change=toggle_updates),
        )
        return self.view(
            "/settings",
            ["main", "settings"],
            [self.section("style"), *style_tiles, self.section(f"colours ({self.style_name})"), *scheme_tiles,
             self.section(f"updates (you have {VERSION})"), update_tile],
        )

    # ================================================================== dialogs

    def open_path_dialog(self, title: str, on_habit: Callable[[Habit], None]) -> None:
        """cli: the path prompt in log_menu (fix_path=False)."""
        field = ft.TextField(label=PATH_LABEL, hint_text=PATH_HINT, autofocus=True)

        def submit(e: Any = None) -> None:
            habit = self.resolve_path(field)
            if habit is not None:
                on_habit(habit)   # the next step replaces this one in the same dialog

        field.on_submit = submit
        self.open_dialog(
            ft.AlertDialog(
                title=ft.Text(title),
                content=ft.Column([field], tight=True, width=420),
                actions=[ft.TextButton("go back", on_click=self.close_dialog), ft.TextButton("next", on_click=submit)],
            )
        )

    def open_new_habit_dialog(self, parent_id: int | None, ask_path: bool = False) -> None:
        """cli: make_habit_menu. ask_path=True is 'quick make' (type the ancestry)."""
        ancestry_field = ft.TextField(
            label="Ancestry? (delimit by '->'; empty for the top level)", hint_text=PATH_HINT, visible=ask_path
        )
        where = ft.Text(
            "top level" if parent_id is None else f"under {self.path_of(parent_id)}",
            color=ft.Colors.ON_SURFACE_VARIANT,
            visible=not ask_path,
        )
        name = ft.TextField(label="habit name", autofocus=not ask_path, max_length=L.MAX_HABIT_NAME)
        metric_rows = ft.Column(tight=True)
        error = self.error_line()

        def add_metric_row(e: Any = None) -> None:
            if len(metric_rows.controls) >= L.MAX_METRICS_PER_HABIT:
                error.value, error.visible = L.metric_count_error(len(metric_rows.controls)), True
                return
            row = ft.Row(
                [
                    ft.TextField(label="metric", expand=2, max_length=L.MAX_METRIC_NAME),
                    ft.Dropdown(value="number", width=120,
                                options=[ft.DropdownOption(key=t, text=t) for t in METRIC_TYPES]),
                    ft.TextField(label="unit", expand=1, max_length=L.MAX_UNIT),
                ],
                vertical_alignment=ft.CrossAxisAlignment.START,
            )
            row.controls.append(ft.IconButton(ft.Icons.CLOSE, tooltip="Remove metric",
                                              on_click=lambda e: metric_rows.controls.remove(row)))
            metric_rows.controls.append(row)

        def create(e: Any = None) -> None:
            error.visible = False
            parent = parent_id
            if ask_path:
                found = self.resolve_path(ancestry_field, allow_empty=True)
                if ancestry_field.error:
                    return
                parent = found.habit_id if found else None

            habit_name = L.clean(name.value)
            name.error = habit_name_error(self.tree, parent, habit_name)
            if name.error:
                return

            metrics: list[dict] = []
            for row in metric_rows.controls:
                f_name, f_type, f_unit = row.controls[:3]
                m_name = (f_name.value or "").strip()
                if not m_name:
                    continue
                unit = (f_unit.value or "").strip()
                f_unit.error = metric_unit_error(unit) if unit else None
                if f_unit.error:
                    return
                metrics.append({"name": m_name, "type": f_type.value, "unit": unit or None})

            names_error = metric_name_precheck(metrics)  # same call as cli.make_habit_menu
            if names_error:
                error.value, error.visible = names_error, True
                return

            ok, _ = self.attempt(lambda: create_habit(self.conn, habit_name, parent, metrics), error)
            if ok:
                self.close_dialog()
                self.refresh()
                self.toast(f"Created '{habit_name}'")

        name.on_submit = create
        self.open_dialog(
            ft.AlertDialog(
                title=ft.Text("quick make" if ask_path else "create habit"),
                content=ft.Column(
                    [
                        ancestry_field,
                        where,
                        name,
                        ft.Text("metrics (optional)", weight=ft.FontWeight.BOLD),
                        metric_rows,
                        ft.TextButton("add metric", icon=ft.Icons.ADD, on_click=add_metric_row),
                        error,
                    ],
                    tight=True,
                    scroll=ft.ScrollMode.AUTO,
                    width=520,
                ),
                actions=[ft.TextButton("go back", on_click=self.close_dialog),
                         ft.TextButton("confirm habit", on_click=create)],
            )
        )

    def open_log_dialog(self, habit: Habit) -> None:
        """cli: log_menu + fill_in_metrics."""
        metrics = list_metrics(self.conn, habit.habit_id)
        inputs: list[ft.Control] = []
        for m in metrics:
            label = f"{m.name}? ({m.unit})" if m.unit else f"{m.name}?"
            if m.type == "bool":
                inputs.append(ft.Checkbox(label=label, value=False))
            else:
                keyboard = ft.KeyboardType.NUMBER if m.type == "number" else ft.KeyboardType.TEXT
                inputs.append(ft.TextField(label=label, keyboard_type=keyboard,
                                           max_length=L.MAX_TEXT_VALUE if m.type == "text" else None))
        note = ft.TextField(label="note:", multiline=True, max_length=L.MAX_NOTE)
        error = self.error_line()

        status = ft.Text("", color=self.scheme.accent2, visible=False)
        added = {"count": 0}

        def save(close: bool) -> None:
            """finish (close=True): log and close.  add (close=False): log, empty the form, stay open."""
            error.visible = False
            values: list[Any] = []
            for m, field in zip(metrics, inputs):
                if m.type == "bool":
                    values.append(bool(field.value))
                    continue
                text = L.clean(field.value)
                if not text:
                    field.error = None
                    values.append(None)
                    continue
                if m.type == "number":
                    try:
                        values.append(L.parse_number(text))   # also accepts 5,2 and rejects nan/inf
                        field.error = None
                    except ValueError as err:
                        field.error = str(err)
                        return
                    continue
                field.error = L.text_value_error(text) or metric_input_error(m, text)
                if field.error:
                    return
                values.append(text)

            note_text = L.clean(note.value)
            note.error = (L.note_error(note_text) or instance_note_error(note_text)) if note_text else None
            if note.error:
                return

            ok, _ = self.attempt(lambda: log_habit(self.conn, habit, metrics, values, note_text or None), error)
            if not ok:
                return
            added["count"] += 1
            if close:
                finish_up()
                return
            for field in inputs:                      # ready for the next one
                field.value = False if isinstance(field, ft.Checkbox) else ""
            note.value = ""
            status.value = f"logged ✓  ({added['count']} so far)"
            status.visible = True
            self.page.update()

        def finish_up() -> None:
            self.close_dialog()
            if added["count"]:
                times = "" if added["count"] == 1 else f" ×{added['count']}"
                self.toast(f"Logged '{habit.name}'{times}")
                self.refresh()

        intro = ft.Text(self.path_of(habit.habit_id), color=ft.Colors.ON_SURFACE_VARIANT)
        self.open_dialog(
            ft.AlertDialog(
                title=ft.Text("log habit"),
                content=ft.Column([intro, *inputs, note, error, status], tight=True, scroll=ft.ScrollMode.AUTO, width=420),
                actions=[
                    ft.TextButton("go back", on_click=lambda e: finish_up()),   # closes; keeps anything already added
                    ft.TextButton("add", on_click=lambda e: save(close=False)),
                    ft.TextButton("finish", on_click=lambda e: save(close=True)),
                ],
            )
        )

    def open_log_actions(self, instance: Instance) -> None:
        """cli: log_actions."""
        when = _to_local(instance.occurred_at).strftime(TIME_FORMAT)

        def remove(e: Any) -> None:
            def do() -> None:
                ok, _ = self.attempt(lambda: remove_instance(self.conn, instance.instance_id))
                if ok:
                    self.toast("Log removed")
                    self.refresh()

            self.confirm("are you sure...?", f"Remove the log from {when}?", "remove", do)

        def modify(e: Any) -> None:
            self.close_dialog()
            self.toast("not implemented yet...")

        self.open_dialog(
            ft.AlertDialog(
                title=ft.Text("actions..."),
                content=ft.Text(when),
                actions=[
                    ft.TextButton("go back", on_click=self.close_dialog),
                    ft.TextButton("modify", on_click=modify),
                    ft.TextButton("remove", on_click=remove),
                ],
            )
        )

    def open_rename_habit_dialog(self, habit: Habit) -> None:
        """cli: walk_through_menu > modify habit (name only)."""
        field = ft.TextField(label=f"New name for '{habit.name}'", value=habit.name, autofocus=True,
                             max_length=L.MAX_HABIT_NAME)
        error = self.error_line()

        def save(e: Any = None) -> None:
            new_name = (field.value or "").strip()
            if not new_name or new_name == habit.name:
                self.close_dialog()
                return
            field.error = habit_name_error(self.tree, habit.parent_id, new_name, exclude_id=habit.habit_id)
            if field.error:
                return
            ok, _ = self.attempt(lambda: modify_habit_name(self.conn, habit, new_name), error)
            if ok:
                self.close_dialog()
                self.toast("Renamed")
                self.refresh()

        field.on_submit = save
        self.open_dialog(
            ft.AlertDialog(
                title=ft.Text("modify habit"),
                content=ft.Column([ft.Text("Can only modify the name."), field, error], tight=True, width=420),
                actions=[ft.TextButton("go back", on_click=self.close_dialog), ft.TextButton("save", on_click=save)],
            )
        )

    def open_remove_habit_dialog(self, habit: Habit) -> None:
        """cli: walk_through_menu > remove habit (with the 'fate of children' choice)."""
        has_children = bool(self.tree.children.get(habit.habit_id))

        def remove(children_too: bool) -> None:
            self.close_dialog()
            ok, _ = self.attempt(lambda: remove_habit(self.conn, habit, remove_children=children_too, warning=False))
            if ok:
                self.toast(f"Removed '{habit.name}'")
                self.go("/habit/walk" if habit.parent_id is None else f"/habit/walk/{habit.parent_id}")

        actions: list[ft.Control] = [ft.TextButton("go back", on_click=self.close_dialog)]
        message = "This will remove all associated metrics and instance values for this habit."
        if has_children:
            message += "\nThis may remove sub-habits. What do you want to do with them?"
            actions += [
                ft.TextButton("keep all sub-habits", on_click=lambda e: remove(False)),
                ft.TextButton("remove all sub-habits", on_click=lambda e: remove(True)),
            ]
        else:
            actions.append(ft.TextButton("remove", on_click=lambda e: remove(True)))

        self.open_dialog(
            ft.AlertDialog(title=ft.Text(f"Remove '{habit.name}'?"), content=ft.Text(message), actions=actions)
        )

    def open_metric_actions(self, habit: Habit, metric: Metric, metrics: list[Metric]) -> None:
        """cli: metrics_menu > '<metric> -> what now?'."""

        def then(action: Callable[[], None]) -> Callable[[Any], None]:
            def handler(e: Any) -> None:
                action()   # opens the next step (plot / rename / confirm) in this same dialog

            return handler

        self.open_dialog(
            ft.AlertDialog(
                title=ft.Text(f"{metric.name} -> what now?"),
                actions=[
                    ft.TextButton("go back", on_click=self.close_dialog),
                    ft.TextButton("plot", on_click=then(lambda: self.open_chart_dialog(habit, metric))),
                    ft.TextButton("modify", on_click=then(lambda: self.open_rename_metric_dialog(metric, metrics))),
                    ft.TextButton("remove", on_click=then(lambda: self.confirm_remove_metric(metric))),
                ],
            )
        )

    def open_add_metric_dialog(self, habit: Habit, metrics: list[Metric]) -> None:
        """cli: make_metric_menu."""
        name = ft.TextField(label="name", autofocus=True, max_length=L.MAX_METRIC_NAME)
        kind = ft.Dropdown(label="type", value="number",
                           options=[ft.DropdownOption(key=t, text=t) for t in METRIC_TYPES])
        unit = ft.TextField(label="unit (optional)", max_length=L.MAX_UNIT)
        error = self.error_line()

        def save(e: Any = None) -> None:
            m_name = (name.value or "").strip()
            name.error = (L.metric_name_error(m_name) or L.metric_count_error(len(metrics))
                          or metric_name_precheck([m.name for m in metrics] + [m_name]))
            if name.error:
                return
            m_unit = (unit.value or "").strip()
            unit.error = metric_unit_error(m_unit) if m_unit else None
            if unit.error:
                return
            ok, _ = self.attempt(lambda: add_single_metric(self.conn, habit, m_name, kind.value, m_unit, metrics), error)
            if ok:
                self.close_dialog()
                self.toast(f"Added metric '{m_name}'")
                self.refresh()

        self.open_dialog(
            ft.AlertDialog(
                title=ft.Text(f"add metric to '{habit.name}'"),
                content=ft.Column([name, kind, unit, error], tight=True, width=420),
                actions=[ft.TextButton("go back", on_click=self.close_dialog), ft.TextButton("confirm", on_click=save)],
            )
        )

    def open_rename_metric_dialog(self, metric: Metric, metrics: list[Metric]) -> None:
        """cli: metrics_menu > modify (name only)."""
        field = ft.TextField(label=f"New name for '{metric.name}'", value=metric.name, autofocus=True,
                             max_length=L.MAX_METRIC_NAME)
        error = self.error_line()

        def save(e: Any = None) -> None:
            new_name = (field.value or "").strip()
            if not new_name or new_name == metric.name:
                self.close_dialog()
                return
            others = [m.name for m in metrics if m.metric_id != metric.metric_id]
            field.error = L.metric_name_error(new_name) or metric_name_precheck(others + [new_name])
            if field.error:
                return
            ok, _ = self.attempt(lambda: modify_metric_name(self.conn, metric, new_name), error)
            if ok:
                self.close_dialog()
                self.toast("Renamed")
                self.refresh()

        field.on_submit = save
        self.open_dialog(
            ft.AlertDialog(
                title=ft.Text("modify metric"),
                content=ft.Column([ft.Text("Can only modify the name."), field, error], tight=True, width=420),
                actions=[ft.TextButton("go back", on_click=self.close_dialog), ft.TextButton("save", on_click=save)],
            )
        )

    def confirm_remove_metric(self, metric: Metric) -> None:
        def do() -> None:
            ok, _ = self.attempt(lambda: remove_metric(self.conn, metric))
            if ok:
                self.toast(f"Removed metric '{metric.name}'")
                self.refresh()

        self.confirm(
            f"Remove '{metric.name}'?",
            "This will remove all associated instance values for this metric.",
            "remove",
            do,
        )


# ====================================================================== assistant


AGENT_ICON = "assistant/agent-icon.png"  # in habitman/assets/ (folder name as saved; rename here if you fix the spelling)
USER_ICON = "assistant/user-icon.png"
AVATAR = 64  # chat icon size

ASSISTANT_SETUP = """The assistant runs a model on your computer with Ollama; nothing is sent to the cloud.
1. Install Ollama: https://ollama.com/download
2. Open the Ollama app (or run `ollama serve` in a terminal and leave it open)
3. Download the model once: `ollama pull qwen3.5:4b`
4. Install habitman with the AI extra: pip install -e '.[ai]'"""


class StopRequest(Exception):
    """The user cancelled the whole request (same role as agent.StopRequest)."""


class AssistantChat:
    """cli: agent.agent_menu, as a chat screen.

    Reuses agent.py as-is: AgentTools(conn).all(), READ_ONLY, MAX_STEPS, MODEL, system_prompt_().
    Only agent.run_tool's questionary prompts are replaced, by a dialog (ask_permission).
    """

    def __init__(self, app: HabitmanApp) -> None:
        self.app = app
        self.history = ft.ListView(expand=True, spacing=8, auto_scroll=True)
        self.input = ft.TextField(hint_text="e.g. I ran 5 km today, log it", expand=True, on_submit=self.send,
                                  max_length=L.MAX_NOTE)
        self.status = ft.Row(
            [ft.Image(src=AGENT_ICON, width=36, height=36),
             ft.Text("habitman is thinking…", italic=True, size=12, color=ft.Colors.ON_SURFACE_VARIANT)],
            spacing=6,
            visible=False,
        )
        self.problem: str | None = None
        self.busy = False

        try:
            from habitman import agent  # imports ollama at the top, so this fails without the [ai] extra
        except ImportError as err:
            self.problem = f"Assistant needs the 'ollama' package: pip install -e \".[ai]\"\n({err})"
            return

        self.model = agent.MODEL
        self.read_only = set(agent.READ_ONLY)
        self.max_steps = agent.MAX_STEPS
        self.tools: dict[str, Callable[..., Any]] = agent.AgentTools(app.conn).all()
        self.messages: list[Any] = [{"role": "system", "content": agent.system_prompt_()}]
        self.history.controls.append(self.intro())
        self.bubble("habitman", "Hello, I am Habitman himself. What do you need?", update=False)

    def controls(self) -> list[ft.Control]:
        if self.problem:
            return [ft.Text(self.problem, color=ft.Colors.ERROR), ft.Text(ASSISTANT_SETUP, selectable=True)]
        return [self.history, self.status, ft.Row([self.input, ft.IconButton(ft.Icons.SEND, on_click=self.send)])]

    # ------------------------------------------------------------------ chat

    def intro(self) -> ft.Control:
        """Top of an empty chat: the duck, big."""
        s = self.app.scheme
        return ft.Container(
            ft.Column(
                [
                    ft.Image(src=AGENT_ICON, width=180, height=180),
                    self.app.heading("habitman himself", 22),
                    ft.Text("log things, rename things, look things up.\nI'll always ask before changing anything.",
                            size=12, color=s.muted, text_align=ft.TextAlign.CENTER),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=4,
                tight=True,
            ),
            padding=ft.Padding(top=8, bottom=16, left=0, right=0),
            alignment=ft.Alignment.CENTER,
        )

    def bubble(self, who: str, text: str, update: bool = True) -> None:
        """Speech bubbles with a pointy corner towards whoever's talking, and a hard 'sticker' shadow.
        you: accent colour, right. habitman: card colour + the duck, left. tool calls: small pills."""
        s = self.app.scheme
        r = 18 if self.app.style.radius > 0 else 0  # terminal stays blocky
        pop = ft.BoxShadow(blur_radius=0, offset=ft.Offset(3, 3), color=s.ink)

        if who == "you":
            row = ft.Row(
                [
                    ft.Container(
                        ft.Text(text, color=s.bg, selectable=True),
                        bgcolor=s.accent,
                        padding=ft.Padding(left=14, right=14, top=10, bottom=10),
                        border=ft.Border.all(2, s.ink),
                        border_radius=ft.BorderRadius.only(top_left=r, top_right=0, bottom_left=r, bottom_right=r),
                        shadow=pop,
                        margin=ft.Margin.only(left=80),
                        expand=True,  # lets long messages wrap instead of running off the edge
                    ),
                    ft.Image(src=USER_ICON, width=AVATAR, height=AVATAR),
                ],
                alignment=ft.MainAxisAlignment.END,
                vertical_alignment=ft.CrossAxisAlignment.START,
                spacing=8,
            )
        elif who == "habitman":
            row = ft.Row(
                [
                    ft.Image(src=AGENT_ICON, width=AVATAR, height=AVATAR),
                    ft.Container(
                        ft.Column(
                            [ft.Text("habitman", size=11, color=s.accent2, weight=ft.FontWeight.BOLD),
                             ft.Text(text, color=s.ink, selectable=True)],
                            spacing=2,
                            tight=True,
                        ),
                        bgcolor=s.surface,
                        padding=ft.Padding(left=14, right=14, top=10, bottom=10),
                        border=ft.Border.all(2, s.ink),
                        border_radius=ft.BorderRadius.only(top_left=0, top_right=r, bottom_left=r, bottom_right=r),
                        shadow=pop,
                        expand=True,
                        margin=ft.Margin.only(right=80),
                    ),
                ],
                vertical_alignment=ft.CrossAxisAlignment.START,
                spacing=8,
            )
        else:  # tool results, notes: small pills, out of the way
            row = ft.Row(
                [
                    ft.Container(
                        ft.Text(text, size=11, color=s.muted, selectable=True),
                        padding=ft.Padding(left=10, right=10, top=4, bottom=4),
                        border=ft.Border.all(1, s.muted),
                        border_radius=ft.BorderRadius.all(r),
                        margin=ft.Margin.only(left=AVATAR + 8, right=80),
                    )
                ],
                wrap=True,
            )
        self.history.controls.append(row)
        if update:
            self.app.page.update()

    async def send(self, e: Any = None) -> None:
        text = (self.input.value or "").strip()
        if not text or self.busy:
            return
        self.input.value = ""
        self.bubble("you", text)
        self.messages.append({"role": "user", "content": text})
        self.busy = True
        self.status.visible = True
        self.app.page.update()
        try:
            await self.run_steps()
        except StopRequest:
            # cli: agent_menu's 'except StopRequest'
            self.bubble("note", "Operation aborted.")
            self.messages.append({"role": "user", "content": "I cancelled that request. Don't continue it."})
        except Exception as err:  # e.g. Ollama not running: show it, don't kill the app
            self.bubble("note", f"Couldn't reach the model ({err}).\n\n{ASSISTANT_SETUP}")
        finally:
            self.busy = False
            self.status.visible = False
            self.app.tree = load_habit_tree(self.app.conn)
            self.app.page.update()

    async def run_steps(self) -> None:
        import ollama

        for _ in range(self.max_steps):
            # ollama.chat blocks for seconds: run it off the UI loop so the window stays responsive
            response = await asyncio.to_thread(
                ollama.chat,
                model=self.model,
                messages=self.messages,
                tools=list(self.tools.values()),
                think=True,
            )
            message = response.message
            self.messages.append(message)

            if not message.tool_calls:
                self.bubble("habitman", message.content or "(no reply)")
                return

            for call in message.tool_calls:
                name = call.function.name
                result = await self.run_tool(name, dict(call.function.arguments or {}))
                mark = "x" if result.startswith("Error") else "✓"
                self.bubble("tool", f"{mark} {name} : {result}")
                self.messages.append({"role": "tool", "tool_name": name, "content": result})

        self.bubble("habitman", f"I couldn't finish that in {self.max_steps} steps. Could you retry?")

    async def run_tool(self, name: str, args: dict) -> str:
        """cli: agent.run_tool, with the questionary prompts swapped for a dialog."""
        fn = self.tools.get(name)
        if fn is None:
            return f"Error: unknown tool '{name}'"
        if name not in self.read_only:
            choice, feedback = await self.ask_permission(name, args)
            if choice == "cancel" or (choice == "change" and not feedback):
                raise StopRequest
            if choice == "change":
                return (
                    f"NOT RUN. The user wants a change before this run: {feedback}.\n"
                    f"Call {name} again with the change, and nothing else"
                )
        try:
            return str(fn(**args))
        except Exception as err:
            return f"Error: {err}"

    async def ask_permission(self, name: str, args: dict) -> tuple[str, str]:
        """cli: run_tool's 'Run <tool>?' yes / change something / cancel, as a dialog."""
        page = self.app.page
        answer: asyncio.Future[tuple[str, str]] = asyncio.get_running_loop().create_future()
        feedback = ft.TextField(label="what should change?", visible=False, multiline=True)

        def choose(choice: str) -> None:
            if choice == "change" and not feedback.visible:
                feedback.visible = True  # first click shows the box, second click sends it
                return
            self.app.close_dialog()
            if not answer.done():
                answer.set_result((choice, (feedback.value or "").strip()))

        details = "\n".join(f"{k}: {v}" for k, v in args.items()) or "(no arguments)"
        self.app.open_dialog(
            ft.AlertDialog(
                modal=True,
                title=ft.Text(f"run '{name}'?"),
                content=ft.Column([ft.Text(details), feedback], tight=True, width=420),
                actions=[
                    ft.TextButton("cancel", on_click=lambda e: choose("cancel")),
                    ft.TextButton("change something", on_click=lambda e: choose("change")),
                    ft.TextButton("yes", on_click=lambda e: choose("yes")),
                ],
            )
        )
        page.update()
        return await answer


# ====================================================================== entry point


def check_assets() -> None:
    """Say in the terminal which asset files are missing (Flet just shows nothing for them)."""
    wanted = [AGENT_ICON, USER_ICON, *FONTS.values()]
    missing = [w for w in wanted if not (ASSETS_DIR / w).is_file()]
    if missing:
        print(f"habitman: assets folder is {ASSETS_DIR}")
        for m in missing:
            print(f"habitman: missing asset: {ASSETS_DIR / m}")


def main(page: ft.Page) -> None:
    check_assets()
    HabitmanApp(page)


def run(dev: bool = False) -> None:
    """Entry point for `habitman gui` (call this from __main__.py).

    dev=True (`habitman gui --dev`) reloads on save. That goes through `flet run`, which by design
    replaces the app's own assets_dir with its --assets option (default: "assets" in the folder you
    run it from), so we pass the real folder to it here instead of making you type it."""
    if dev:
        import shutil
        import subprocess
        import sys

        flet_cli = Path(sys.executable).with_name("flet")
        cli = str(flet_cli) if flet_cli.exists() else (shutil.which("flet") or "flet")
        raise SystemExit(subprocess.call([cli, "run", "--assets", str(ASSETS_DIR), str(Path(__file__))]))
    ft.run(main, assets_dir=str(ASSETS_DIR))


if __name__ == "__main__":
    import sys

    run(dev="--dev" in sys.argv[1:])  # `flet run` starts this file without --dev, so no loop