import math
from collections.abc import Iterable

import numpy as np
import pandas as pd

from ..config import (
    ACCEPT_NODE_COLOR,
    BLOCK_NODE_COLOR,
    DEFAULT_ALPHA_PX_LENGTH,
    DEFAULT_NODE_WIDTH,
    MANUAL_NODE_COLOR,
    NODE_CMAP_NAME,
    REJECT_NODE_COLOR,
)


def get_color_scale_rgb(lift, min_val=-10, max_val=10, cmap_name=NODE_CMAP_NAME):
    """Generate a node color from a Matplotlib color map (imported lazily)."""
    import matplotlib.colors as mcolors
    import matplotlib.pyplot as plt

    nozero = 0.0001 if lift == 0 else lift
    lift = min(round(lift, 0), 10) if nozero >= 1 else max(-round(1 / nozero, 0), -10)
    norm = mcolors.Normalize(vmin=min_val, vmax=max_val)
    normalized_value = norm(lift)

    cmap = plt.get_cmap(cmap_name)
    rgb = f"rgb{tuple(map(lambda x: math.floor(x * 255), cmap(normalized_value)[:3]))}"
    return rgb


def set_text_hard(text, width=DEFAULT_NODE_WIDTH, max_rows=6):
    """Wrap node text by a maximum character width, capping box growth.

    Args:
        max_rows: at most this many text rows; longer text is truncated with
            an ellipsis marker so deep trees stay renderable. Pair with the
            node's ``fullText`` field (hover tooltip) for the complete rule.
    """
    max_rows = max(2, int(max_rows))
    alphas = min(width, max(len(text if text else ""), 16))
    hard_text = (
        "\n".join([text[i : i + alphas] for i in range(0, len(text), alphas)]) if text else ""
    )
    lines = hard_text.split("\n") if hard_text else []
    if len(lines) > max_rows:
        lines = lines[: max_rows - 1] + ["\u2026"]
    hard_text = "\n".join(lines)
    rows = max(hard_text.count("\n") + 2, 2) if hard_text else 2
    width, height = alphas * DEFAULT_ALPHA_PX_LENGTH, rows * DEFAULT_ALPHA_PX_LENGTH * 2
    return hard_text, width, height


def merge_asof_period(
    left,
    right,
    right_column,
    left_by,
    right_by,
    left_on="",
    right_on="",
    keep="last",
    period=None,
    right_copy_date="_dt_",
):
    """Join time-series data by nearest eligible date within a period."""
    if keep == "last":
        data = pd.merge_asof(
            left,
            right,
            left_on=left_on,
            right_on=right_on,
            left_by=left_by,
            right_by=right_by,
            direction="backward",
        )
        data["period"] = (data[left_on] - data[right_copy_date]).apply(lambda delta: delta.days)
        data.loc[data["period"] <= period, right_column] = data[right_column]

    elif keep == "all":
        data = pd.merge(left, right, left_on=left_on, right_on=right_on, how="left")
        data["period"] = (data[left_on] - data[right_copy_date]).apply(lambda delta: delta.days)
        data.loc[(data["period"] >= 0) & (data["period"] <= period), right_column] = data[
            right_column
        ]

    else:
        raise ValueError("Param keep error!")
    return data


def get_subset(*args):
    """Convert all input values to a deduplicated list."""
    subset = set()
    for arg in args:
        if isinstance(arg, Iterable) and not isinstance(arg, str):
            subset = subset.union(set(arg))
        else:
            subset = subset.union({arg})
    subset = list(filter(lambda x: True if x is not None else False, subset))
    return subset


def metadata(data, by: str | list, on: str, column: str, nan, dt: str | None = None):
    """Deduplicate, sort, and normalize a metadata frame."""
    data = data.drop_duplicates(by)
    if on is not None:
        subset = get_subset(by, on, column)
        data = data.sort_values(on).drop_duplicates(subset=subset)
        data[on] = data[on].astype("datetime64[ns]")
        if dt is not None:
            data[dt] = data[on]
    return data.replace(nan, np.nan)


NODE_BORDER_COLORS = {
    "reject": REJECT_NODE_COLOR,
    "accept": ACCEPT_NODE_COLOR,
    "block": BLOCK_NODE_COLOR,
    "manual": MANUAL_NODE_COLOR,
}


def get_border_color(type):
    """Return the border color for a rule node type."""
    try:
        type = type.value
    except AttributeError:
        pass
    try:
        return NODE_BORDER_COLORS[type]
    except KeyError:
        raise ValueError(f"Unknown type: {type}") from None


def round_float(num):
    """Round float values to four decimal places."""
    if isinstance(num, float):
        formatted = round(num, 4)
    else:
        formatted = num
    return formatted
