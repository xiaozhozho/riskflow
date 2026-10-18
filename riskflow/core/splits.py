"""Time-based sample splitting for out-of-time validation (pandas only)."""

from __future__ import annotations

import pandas as pd


def split_by_time(
    df: pd.DataFrame,
    on: str,
    train_end: str,
    valid_end: str,
) -> dict[str, pd.DataFrame]:
    """Split a frame into train/valid/oot buckets by a date column.

    Rows with ``on < train_end`` go to train, ``train_end <= on < valid_end``
    to valid, and ``on >= valid_end`` to oot. Every input row lands in exactly
    one bucket; bucket frames are copies sorted by ``on``.
    """
    if on not in df.columns:
        raise ValueError(f"split_by_time missing date column {on!r}.")
    stamps = pd.to_datetime(df[on], errors="raise")
    train_end_ts = pd.Timestamp(train_end)
    valid_end_ts = pd.Timestamp(valid_end)
    if not train_end_ts < valid_end_ts:
        raise ValueError("split_by_time requires train_end < valid_end.")
    train = df.loc[stamps < train_end_ts].copy().sort_values(on)
    valid = df.loc[(stamps >= train_end_ts) & (stamps < valid_end_ts)].copy().sort_values(on)
    oot = df.loc[stamps >= valid_end_ts].copy().sort_values(on)
    return {"train": train, "valid": valid, "oot": oot}
