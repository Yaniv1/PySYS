from __future__ import annotations

import datetime as dt
import math
import webbrowser
from html import escape
from numbers import Real
from pathlib import Path

import pandas as pd


def plot_state_history(ts, series, y_ticks=None, x_max=None, output_dir="results", plot_name="plot",
                       fixed_name=False, open_browser=True):
    """Plot numeric series against timestamps and return the saved SVG path."""
    ts = list(ts)
    if not ts:
        raise ValueError("No state history is available to plot.")
    if not series:
        raise ValueError("At least one state series is required.")
    if any(not isinstance(t, Real) or not math.isfinite(t) for t in ts):
        raise ValueError("Timestamps must be finite numbers.")
    if any(a > b for a, b in zip(ts, ts[1:])):
        raise ValueError("Timestamps must be in chronological order.")
    if x_max is not None:
        if not isinstance(x_max, Real) or not math.isfinite(x_max) or x_max < 0:
            raise ValueError("x_max must be a finite non-negative number.")
    data = []
    for name, history in series.items():
        history = list(history)
        if len(history) != len(ts):
            raise ValueError(f"{name} must have one value for each timestamp.")
        points = []
        for t, value in zip(ts, history):
            if not pd.api.types.is_scalar(value):
                raise ValueError(f"{name} must contain numeric values or missing values.")
            if pd.isna(value):
                value = None
            elif not isinstance(value, Real) or not math.isfinite(value):
                raise ValueError(f"{name} must contain finite numeric values or missing values.")
            points.append((t, value))
        data.append((name, points))
    return _plot_series(data, "Timestamp (seconds)", "State", "State history",
                        step=True, x_ticks=list(dict.fromkeys(ts)), y_ticks=y_ticks,
                        x_max=x_max,
                        output_dir=output_dir, plot_name=plot_name, fixed_name=fixed_name,
                        open_browser=open_browser)


def plot_df(df, x_column, series_columns, output_dir="results"):
    """Plot numeric dataframe series against a numeric or datetime column.

    Missing series values are gaps. Returns the path of the SVG opened in the browser.
    """
    if isinstance(series_columns, str):
        raise ValueError("series_columns must be a non-empty sequence of column names.")
    series_columns = list(series_columns)
    if not series_columns:
        raise ValueError("series_columns must be a non-empty sequence of column names.")
    if not df.columns.is_unique:
        raise ValueError("Dataframe column names must be unique.")
    missing_columns = [name for name in [x_column, *series_columns] if name not in df.columns]
    if missing_columns:
        raise KeyError(f"Dataframe columns not found: {missing_columns}")
    if df.empty:
        raise ValueError("Cannot plot an empty dataframe.")

    x_values = df[x_column].tolist()
    if any(not pd.api.types.is_scalar(value) for value in x_values):
        raise ValueError(f"{x_column} must contain scalar values.")
    if any(pd.isna(value) for value in x_values):
        raise ValueError(f"{x_column} must not contain missing x values.")
    if all(isinstance(value, (dt.datetime, dt.date)) for value in x_values):
        dates = [pd.Timestamp(value) for value in x_values]
        try:
            origin = min(dates)
            x_values = [(value - origin).total_seconds() for value in dates]
        except TypeError as exc:
            raise ValueError("Datetime x values must have compatible timezones.") from exc
        x_label = f"{x_column} (seconds since {origin.isoformat()})"
        def format_x(value):
            return f"{value:.2f}"
    elif all(isinstance(value, Real) and math.isfinite(value) for value in x_values):
        x_label = str(x_column)
        def format_x(value):
            return f"{value:.8g}"
    else:
        raise ValueError(f"{x_column} must contain finite numeric or datetime values.")

    data = []
    for name in series_columns:
        points = []
        for x, value in zip(x_values, df[name].tolist()):
            if not pd.api.types.is_scalar(value):
                raise ValueError(f"{name} must contain scalar values.")
            if pd.isna(value):
                value = None
            elif not isinstance(value, Real) or not math.isfinite(value):
                raise ValueError(f"{name} must contain finite numeric values or missing values.")
            points.append((x, value))
        data.append((name, points))
    return _plot_series(data, x_label, "Value", "Dataframe plot", format_x=format_x,
                        output_dir=output_dir)


def _plot_series(series, x_label, y_label, title, *, step=False, format_x=None, x_ticks=None, y_ticks=None,
                 x_max=None, output_dir="results", plot_name="plot.png", fixed_name=False, open_browser=True):
    x_values = [x for _, points in series for x, _ in points]
    values = [value for _, points in series for _, value in points if value is not None]
    xmin, xmax = min(x_values), max(x_values)
    if x_max is not None:
        xmin = 0
        xmax = x_max
    duration = xmax - xmin or 1
    ymin, ymax = (min(values), max(values)) if values else (0, 1)
    if y_ticks is not None:
        y_ticks = list(dict.fromkeys(y_ticks))
        if any(not isinstance(tick, Real) or not math.isfinite(tick) for tick in y_ticks):
            raise ValueError("Y-axis ticks must be finite numbers.")
        if y_ticks:
            y_ticks = sorted(y_ticks)
            ymin = y_ticks[0]
            ymax = y_ticks[-1]
    if ymin == ymax:
        ymin, ymax = ymin - 1, ymax + 1
    legend_rows = len(series)
    left, top, width, height = 100, 30, 890, 420
    svg_height = 500
    colors = (
        "#1565c0", "#d32f2f", "#2e7d32", "#7b1fa2",
        "#ef6c00", "#00838f", "#5d4037", "#ad1457",
        "#1b5e20", "#283593", "#827717", "#01579b",
        "#4e342e", "#880e4f", "#33691e", "#006064",
    )
    format_x = format_x or (lambda value: f"{value:.2f}")
    right_margin = 10
    if x_ticks is not None:
        x_ticks = list(dict.fromkeys(x_ticks))
        if len(x_ticks) > 11:
            tick_indices = [
                round(index * (len(x_ticks) - 1) / 10)
                for index in range(11)
            ]
            x_ticks = [x_ticks[index] for index in dict.fromkeys(tick_indices)]

    def x_pos(timestamp):
        clipped = min(max(timestamp, xmin), xmax)
        return left + (clipped - xmin) / duration * width

    def y_pos(value):
        clipped = min(max(value, ymin), ymax)
        return top + (ymax - clipped) / (ymax - ymin) * height

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" height="100%" '
        f'viewBox="0 0 {left + width + right_margin} {svg_height}" preserveAspectRatio="xMidYMid meet" '
        f'role="img" aria-label="{escape(title, quote=True)}">',
        '<rect width="100%" height="100%" fill="white"/>',
        '<g font-family="sans-serif" font-size="13" fill="#222">',
        f'<text x="{left + width / 2}" y="18" text-anchor="middle" font-size="18">{escape(title)}</text>',
    ]
    y_tick_values = y_ticks if y_ticks is not None else [
        ymax - (ymax - ymin) * i / 5 for i in range(6)
    ]
    for value in y_tick_values:
        y = y_pos(value)
        svg.extend([
            f'<path d="M {left} {y:.2f} H {left + width}" '
            'stroke="#ddd" fill="none"/>',
            f'<text x="{left - 10}" y="{y + 4:.2f}" text-anchor="end">{value:.3g}</text>',
        ])
    if x_max is not None:
        ticks = [
            (xmin + duration * i / 10, f"{xmin + duration * i / 10:.3g}")
            for i in range(11)
        ]
    else:
        ticks = ([(value, str(value)) for value in x_ticks] if x_ticks is not None else
                 [(xmin + duration * i / 5, format_x(xmin + duration * i / 5)) for i in range(6)])
    for value, label in ticks:
        x = x_pos(value)
        svg.extend([
            f'<path d="M {x:.2f} {top} V {top + height}" stroke="#ddd" fill="none"/>',
            f'<text x="{x:.2f}" y="{top + height + 20}" text-anchor="middle">{escape(label)}</text>',
        ])
    svg.extend([
        f'<rect x="{left}" y="{top}" width="{width}" height="{height}" fill="none" stroke="#333"/>',
        f'<text x="{left + width / 2}" y="{svg_height - 8}" text-anchor="middle">{escape(x_label)}</text>',
        f'<text x="96" y="{top + height / 2}" text-anchor="middle" '
        f'transform="rotate(-90 96 {top + height / 2})">{escape(y_label)}</text>',
    ])
    def light_color(hex_color):
        channels = [int(hex_color[index:index + 2], 16) for index in (1, 3, 5)]
        light = [round(channel + (255 - channel) * 0.55) for channel in channels]
        return "#{:02x}{:02x}{:02x}".format(*light)

    group_colors = {}
    for name, _ in series:
        series_name = str(name)
        if series_name.endswith("_Error"):
            group = series_name[:-6]
        elif series_name.endswith("_State"):
            group = series_name[:-6]
        elif series_name == "StateMean":
            group = "StateMean"
        else:
            group = series_name
        if group not in group_colors:
            group_colors[group] = colors[len(group_colors) % len(colors)]

    for index, (name, data) in enumerate(series):
        series_name = str(name)
        if series_name.endswith("_Error"):
            group = series_name[:-6]
        elif series_name.endswith("_State"):
            group = series_name[:-6]
        elif series_name == "StateMean":
            group = "StateMean"
        else:
            group = series_name
        base_color = group_colors[group]
        color = light_color(base_color) if series_name.endswith("_Error") else base_color
        legend_x = 8
        legend_y = 55 + 24 * index
        svg.append(f'<path d="M {legend_x} {legend_y} h 18" stroke="{color}" stroke-width="2"/>')
        svg.append(
            f'<text x="{legend_x + 22}" y="{legend_y + 4}" '
            f'font-size="8">{escape(str(name))}</text>'
        )
        commands = []
        points = []
        previous = False
        for x_value, value in data:
            if value is None:
                previous = False
                continue
            x, y = x_pos(x_value), y_pos(value)
            if previous:
                commands.append(f"H {x:.2f} V {y:.2f}" if step else f"L {x:.2f} {y:.2f}")
            else:
                commands.append(f"M {x:.2f} {y:.2f}")
            label = f"{value:.3g}" if isinstance(value, Real) else str(value)
            timestamp_label = f"{x_value:.3g}" if isinstance(x_value, Real) else str(x_value)
            points.append(
                f'<circle cx="{x:.2f}" cy="{y:.2f}" r="3" fill="{color}">'
                f'<title>{escape(str(name))} at {escape(timestamp_label)}: {escape(label)}</title></circle>'
            )
            previous = True
        svg.append(f'<path d="{" ".join(commands)}" fill="none" stroke="{color}" stroke-width="2"/>')
        svg.extend(points)
    if not values:
        svg.append(f'<text x="{left + width / 2}" y="{top + height / 2}" text-anchor="middle">No recorded numeric values</text>')
    svg.append("</g></svg>")

    directory = (Path(output_dir) / plot_name).expanduser().resolve()
    directory.mkdir(parents=True, exist_ok=True)
    stem = Path(plot_name).stem
    if fixed_name:
        path = directory / f"{stem}.svg"
    else:
        timestamp = dt.datetime.now().strftime("%Y%m%dT%H%M%S%f")
        path = directory / f"{stem}_{timestamp}.svg"
        collision = 1
        while path.exists():
            path = directory / f"{stem}_{timestamp}_{collision}.svg"
            collision += 1
    path.write_text("\n".join(svg), encoding="utf-8")
    print(f"State history plot saved to {path}")
    if open_browser:
        url = path.as_uri()
        if fixed_name:
            url = f"{url}?refresh={dt.datetime.now().strftime('%Y%m%d%H%M%S%f')}"
        opened = (webbrowser.open(url, new=0) if fixed_name
                  else webbrowser.open(url))
        if not opened:
            raise RuntimeError(f"Could not open the plot in a browser. Open {path} manually.")
    return path
