import datetime
import sys
import warnings
from copy import deepcopy

import numpy as np
import pandas as pd
from pandas import DataFrame


class Metadata:
    """Container for strategy sample data and merge metadata."""

    def __init__(
        self,
        data: DataFrame = None,
        on: str = "",
        by: str | list = "",
        target: str = "",
        bad: int = 1,
        nan: int = 99999999,
        sorted: bool = False,
    ) -> None:
        self.data = data
        self.on = on
        self.by = by
        self.target = target
        self.bad = bad
        self.nan = nan
        self.sorted = sorted
        self.lineage: list[dict] = []
        self.init()
        self.__record__("init", f"rows={len(self.data)} on={on} by={by} target={target}")

    def __len__(self) -> int:
        return len(self.data)

    def __eq__(self, other: object) -> bool:
        return (
            self.by == other.by
            and self.on == other.on
            and list(self.data.columns) == list(other.data.columns)
            and self.data.shape == other.data.shape
        )

    def __hash__(self) -> int:
        _hashstr_ = (
            str(self.by) + str(self.on) + str(list(self.data.columns)) + str(self.data.shape)
        )
        return hash(_hashstr_)

    def __sizeof__(self) -> int:
        return sys.getsizeof(self.data)

    def __add__(self, data: DataFrame):
        """Concatenate rows via ``metadata + frame`` without mutating self."""
        if not isinstance(data, DataFrame):
            return NotImplemented
        return self.merged(data, axis=0)

    def __getitem__(self, key):
        return self.data[key]

    def __setitem__(self, key, value):
        self.data[key] = value

    def __contains__(self, col):
        return col in self.data.columns

    def __record__(self, op: str, detail: str = "") -> None:
        """Append one lineage entry for data governance."""
        self.lineage.append(
            {
                "time": datetime.datetime.now().isoformat(timespec="seconds"),
                "op": op,
                "detail": detail,
                "rows": len(self.data) if self.data is not None else 0,
                "columns": list(self.data.columns) if self.data is not None else [],
            }
        )

    def lineage_frame(self) -> DataFrame:
        """Return the lineage log as a DataFrame."""
        return pd.DataFrame(self.lineage, columns=["time", "op", "detail", "rows", "columns"])

    def __validate__(self) -> None:
        """Validate key columns exist before normalizing."""
        if self.data is None:
            raise ValueError("Metadata requires a DataFrame, got None.")
        if not isinstance(self.data, DataFrame):
            raise ValueError(f"Metadata data must be a DataFrame, got {type(self.data).__name__}.")
        if self.data.empty:
            raise ValueError("Metadata requires a non-empty DataFrame.")
        for label, col in (("on", self.on), ("target", self.target)):
            if col and col not in self.data.columns:
                raise ValueError(f"Metadata {label} column {col!r} not in data.")
        by_keys = [self.by] if isinstance(self.by, str) else list(self.by or [])
        for key in by_keys:
            if key and key not in self.data.columns:
                raise ValueError(f"Metadata by key {key!r} not in data.")

    def init(self):
        """Normalize date ordering and configured missing values."""
        self.__validate__()
        if str(self.data.dtypes[self.on]) != "datetime64[ns]":
            self.data[self.on] = pd.to_datetime(self.data[self.on], errors="raise")

        if not self.sorted:
            self.data = self.data.sort_values(self.on)
            self.sorted = True

        if self.nan is not None and self.nan == self.nan:  # guard NaN sentinel
            try:
                self.data = self.data.replace(self.nan, np.nan)
            except (TypeError, ValueError):
                pass

    def copy(self, shell=False):
        """Return a full or shell copy of this metadata object."""
        if not shell:
            dup = deepcopy(self)
            dup.lineage = list(self.lineage)
            return dup
        else:
            data = self.data
            self.data = None
            shell = deepcopy(self)
            self.data = data
            shell.lineage = list(self.lineage)
            return shell

    def replace(self, data):
        """Replace the underlying DataFrame."""
        self.data = data
        self.sorted = False
        self.init()
        self.__record__("replace", f"rows={len(self.data)}")
        return self

    def split_by_time(self, train_end: str, valid_end: str) -> dict[str, "Metadata"]:
        """Split into train/valid/oot Metadata buckets by the date column."""
        from .splits import split_by_time as _split

        parts = _split(self.data, self.on, train_end, valid_end)
        out = {}
        for kind, frame in parts.items():
            if frame.empty:
                raise ValueError(f"split_by_time produced an empty '{kind}' bucket.")
            dup = self.copy()
            dup.data = frame.reset_index(drop=True)
            dup.sorted = True
            dup.__record__(f"split:{kind}", f"rows={len(frame)}")
            out[kind] = dup
        return out

    def add(
        self,
        data: DataFrame,
        on: str = None,
        by: str | list = None,
        sorted: bool = False,
        axis=1,
        inplace: bool = True,
    ):
        """Add a DataFrame by column merge or row concatenation.

        Args:
            inplace: default True preserves the historical mutating
                behaviour and returns self. Pass False to return a new
                Metadata, leaving the original untouched for parallel
                what-if simulations. Use merged() as the explicit
                non-mutating alias.
        """
        target = self if inplace else self.copy()
        if axis == 1:
            if on is not None:
                if on not in data.columns:
                    raise ValueError(f"add() on column {on!r} not in data.")
                data = data.copy()
                if str(data.dtypes[on]) != "datetime64[ns]":
                    data[on] = pd.to_datetime(data[on], errors="raise")

                if not sorted:
                    data = data.sort_values(on)
            by_keys = [target.by] if isinstance(target.by, str) else list(target.by or [])
            for key in by_keys:
                if key and key not in target.data.columns:
                    raise ValueError(f"add() base missing by key {key!r}.")
            target.data = target.__universal_merge__(data, on, by)

        else:
            target.sorted = False
            target.data = pd.concat([target.data, data], axis=0)

        target.init()
        target.__record__("add", f"axis={axis} on={on} by={by} rows={len(target.data)}")
        return target

    def merged(
        self,
        data: DataFrame,
        on: str = None,
        by: str | list = None,
        sorted: bool = False,
        axis=1,
    ):
        """Return a new Metadata with ``data`` merged, leaving self untouched."""
        return self.add(data, on=on, by=by, sorted=sorted, axis=axis, inplace=False)

    def __universal_merge__(self, data: DataFrame, on: str = None, by: str | list = None):
        """Merge static or time-series features into the base sample."""
        __inlen__ = len(self.data)
        if not on:
            if isinstance(self.by, str) and isinstance(by, str):
                _data_ = pd.merge(self.data, data, left_on=self.by, right_on=by)

            elif isinstance(self.by, list) and isinstance(by, list):
                _ixs_ = [ix for (ix, value) in enumerate(by) if value is not None]
                _lby_ = [value for ix, value in enumerate(self.by) if ix in _ixs_]
                _rby_ = list(filter(lambda col: col, by))
                _data_ = pd.merge(self.data, data, left_on=_lby_, right_on=_rby_)

            else:
                raise ValueError("pd.merge params error!")

        else:
            if isinstance(self.by, str) and isinstance(by, str):
                _data_ = pd.merge_asof(
                    self.data,
                    data,
                    left_on=self.on,
                    right_on=on,
                    left_by=self.by,
                    right_by=by,
                    direction="backward",
                )

            elif isinstance(self.by, list) and isinstance(by, list):
                if None not in by:
                    _data_ = pd.merge_asof(
                        self.data,
                        data,
                        left_on=self.on,
                        right_on=on,
                        left_by=self.by,
                        right_by=by,
                        direction="backward",
                    )
                elif None in by:
                    _ixs_ = [ix for (ix, value) in enumerate(by) if value is not None]
                    _lby_ = [value for ix, value in enumerate(self.by) if ix in _ixs_]
                    _rby_ = list(filter(lambda col: col, by))
                    _data_ = pd.merge_asof(
                        self.data,
                        data,
                        left_on=self.on,
                        right_on=on,
                        left_by=_lby_,
                        right_by=_rby_,
                        direction="backward",
                    )
                else:
                    raise ValueError("pd.merge_asof params error!")
            else:
                raise ValueError("pd.merge_asof params error!")

        __outlen__ = len(_data_)

        if __outlen__ > __inlen__:
            warnings.warn(
                "The length of the data has increased, and be careful.",
                UserWarning,
                stacklevel=2,
            )

        return _data_
