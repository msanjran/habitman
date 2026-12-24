'''
    Visualisation functions...
'''

import matplotlib as mpl
# mpl.use("TkAgg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.ticker import MaxNLocator
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from tzlocal import get_localzone
from collections import Counter
import mplhep as hep
from functools import cache
import tkinter

from habitman.models import Habit, Metric, Instance
from habitman.utils import _to_local

# CONFIG THINGS
REF_FIGSIZE = (7, 5) # the size the fonts look good in
FONT_KEYS = [
    "font.size", 
    "axes.labelsize", 
    "axes.titlesize",
    "xtick.labelsize", 
    "ytick.labelsize", 
    "legend.fontsize"
]
hep.style.use("CMS")
mpl.rcParams["font.size"] = 14
COLOUR_SCHEME = plt.rcParams["axes.prop_cycle"].by_key()["color"]
LOCAL_TZ = get_localzone() # ZoneInfo('Europe/London')

@cache
def _screen_size_px() -> tuple[int, int] | None:
    '''Main screen size in pixels, or None if it can't be found.'''
    try:
        import tkinter
        root = tkinter.Tk()
        root.withdraw()
        size = root.winfo_screenwidth(), root.winfo_screenheight()
        root.destroy()
        return size
    except Exception:
        return None

def screen_figsize(width_frac: float = 0.6, height_frac: float = 0.75) -> tuple[float, float]:
    '''A figsize (inches) that's a fraction of the screen, or REF_FIGSIZE if unknown.'''
    size = _screen_size_px()
    if size is None:
        return REF_FIGSIZE
    dpi = plt.rcParams["figure.dpi"]
    return (size[0] * width_frac / dpi, size[1] * height_frac / dpi)

def scaled_fonts(figsize: tuple[float, float]) -> dict:
    '''Every numeric font size, scaled by how much smaller/larger the figure is than REF_FIGSIZE.'''
    scale = min(figsize[0] / REF_FIGSIZE[0], figsize[1] / REF_FIGSIZE[1])
    scale = max(0.6, min(1.6, scale))                      # keep it sensible on extreme screens
    return {
        key: plt.rcParams[key] * scale
        for key in FONT_KEYS
        if isinstance(plt.rcParams[key], (int, float))     # "large", "small" etc. already scale with font.size
    }

def _bins(start: datetime, end: datetime) -> list[datetime]:
    '''
        given start & time of a time span ; create bin edges..
    '''
    span = (end-start).days
    # by day, week, or month
    step = timedelta(days=1 if span <= 60 else 7 if span <= 366 else 30)
    edge = start.replace(hour=0, minute=0, second=0, microsecond=0)
    edges = [edge]
    while edge <= end:
        edge += step
        edges.append(edge)
    return edges

def _bin_label(bins: list[datetime]) -> str:
    '''
        give label so we know what the bin sizes are...
    '''
    days = (bins[1]-bins[0]).days if len(bins) > 1 else 1
    if days == 1:
        return "1-day bins"
    elif days == 7:
        return "1-week bins"
    return f"{days}-day bins"

def metric_quick_plot(
        metric_time_series: list[tuple],
        metric: Metric,
        habit: Habit
    ) -> str | None:
    '''
        given time series from get_metric_series
        -> plot a metric, sized to the screen with fonts scaled to match
    '''
    if not metric_time_series:
        return f"No values given for '{habit.name}' & '{metric.name}'"

    points = sorted((_to_local(t), v) for t, v in metric_time_series)
    times = [t for t, _ in points]
    values = [v for _, v in points]

    x = mdates.date2num(times)
    bins = _bins(times[0], times[-1])

    # figsize = screen_figsize()
    figsize = REF_FIGSIZE
    with mpl.rc_context(scaled_fonts(figsize)):     # everything is created inside this block
        fig, axes = plt.subplots(
            2, 1, sharex=True, figsize=figsize, layout="constrained",
            gridspec_kw={"height_ratios": [1, 1]}
        )
        # keep the two panels touching but add border so it doesn't look so cramped
        fig.get_layout_engine().set(hspace=0, h_pad=0, rect=(0.02, 0.02, 0.96, 0.96)) 
        top, bottom = axes

        if metric.type == "number":
            top.plot(x, values, marker="o", linewidth=1.5)
            top.set_ylabel(f"{metric.name} [{metric.unit}]" if metric.unit else metric.name)
            bottom.hist(x, bins=bins, cumulative=True, histtype="stepfilled", alpha=0.5)
        else:
            if metric.type == "bool":
                categories, labels = [0, 1], ["false", "true"]
            elif metric.type == "text":
                categories = [c for c, _ in Counter(values).most_common()][::-1]  # most common on top
                labels = categories
            else:
                raise ValueError(f"Unrecognised metric type {metric.type}")

            colours = [COLOUR_SCHEME[i % len(COLOUR_SCHEME)] for i, _ in enumerate(categories)]
            row = {c: i for i, c in enumerate(categories)}   # category -> y position
            colour = dict(zip(categories, colours))

            top.scatter(
                x, [row[v] for v in values],
                c=[colour[v] for v in values],
                s=40, zorder=3)
            top.set_yticks(range(len(categories)), labels=labels)
            top.set_ylim((-0.5, len(categories) - 0.5))

            per_category = [
                [xi for xi, v in zip(x, values) if v == c] for c in categories
            ]
            bottom.hist(per_category, bins=bins, cumulative=True, stacked=True,
                        histtype="stepfilled", color=colours, alpha=0.8, label=labels)
            bottom.legend(loc="upper left", fontsize="small", frameon=False)

        bottom.set_ylabel(f"cumulative instances\n[{_bin_label(bins)}]")
        bottom.set_xlim((bins[0], bins[-1]))

        locator = mdates.AutoDateLocator(tz=LOCAL_TZ)              # tz must match the formatter's
        bottom.xaxis.set_major_locator(locator)
        bottom.xaxis.set_major_formatter(mdates.ConciseDateFormatter(locator, tz=LOCAL_TZ))

        for ax in (top, bottom):
            ax.grid(alpha=0.3)
        fig.align_ylabels()

        # Enter or Escape inside the window closes it (q already does by default)
        fig.canvas.mpl_connect(
            "key_press_event",
            lambda event: plt.close(fig) if event.key in ("enter", "escape") else None,
        )

        print(f"[NOTE]: To exit the plot, please don't use the 'x' button on the window,\notherwise the window hangs\nplease use the hit Enter/Esc/q")
        plt.show()
        plt.close('all')
    return None

def habit_quick_plot(
        instances: list[Instance],
        habit: Habit
    ) -> str | None:
    '''
        given instances from list_instances
        -> plot how often a habit was logged (cumulative), sized to the screen
    '''
    if not instances:
        return f"No logs for '{habit.name}' yet"

    times = sorted(_to_local(inst.occurred_at) for inst in instances)
    x = mdates.date2num(times)
    bins = _bins(times[0], times[-1])

    # figsize = screen_figsize()
    figsize = REF_FIGSIZE
    with mpl.rc_context(scaled_fonts(figsize)):
        fig, ax = plt.subplots(figsize=figsize, layout="constrained")
        fig.get_layout_engine().set(rect=(0.02, 0.02, 0.96, 0.96))

        ax.hist(x, bins=bins, cumulative=True, histtype="stepfilled", alpha=0.5)
        # one small tick along the bottom per log, so individual sessions are visible
        ax.plot(x, [0] * len(x), "|", markersize=15, color=COLOUR_SCHEME[0], clip_on=False)

        ax.set_title(f"{habit.name}: {len(instances)} logs", loc="left", fontweight="bold")
        ax.set_ylabel(f"cumulative instances\n[{_bin_label(bins)}]")
        ax.set_xlim((bins[0], bins[-1]))
        ax.set_ylim(bottom=0)
        ax.yaxis.set_major_locator(MaxNLocator(integer=True))

        locator = mdates.AutoDateLocator(tz=LOCAL_TZ)              # tz must match the formatter's
        ax.xaxis.set_major_locator(locator)
        ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(locator, tz=LOCAL_TZ))
        ax.grid(alpha=0.3)

        fig.canvas.mpl_connect(
            "key_press_event",
            lambda event: plt.close(fig) if event.key in ("enter", "escape") else None,
        )

        # print("To Close the window, or press Enter/Esc/q in it...")
        print(f"[NOTE]: To exit the plot, please don't use the 'x' button on the window,\notherwise the window hangs\nplease use the hit Enter/Esc/q")
        plt.show()
        # print(mpl.get_backend())
        # try:
        #     plt.show()
        # except KeyboardInterrupt:
        #     plt.close(fig)
        plt.close('all')
    return None

def xy_quick_plot(pairs: list[tuple[float, float]], x_title: str, y_title: str, caption: str) -> str | None:
    '''
        Scatter of (x, y) pairs from the x vs y plotter. Returns a message instead if there's nothing to draw.
    '''
    if not pairs:
        return "nothing to plot..."
    import matplotlib.pyplot as plt  # imported here so the basic install doesn't need it at launch

    xs, ys = zip(*pairs)
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.scatter(xs, ys)
    ax.set_xlabel(x_title)
    ax.set_ylabel(y_title)
    ax.set_title(f"{y_title} vs {x_title}")
    ax.grid(alpha=0.3)
    fig.text(0.01, 0.01, caption, fontsize=8, color="grey")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    plt.show()
    # plt.close('all')
    return None