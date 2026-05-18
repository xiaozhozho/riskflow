import sys
import warnings
import pandas as pd
import numpy as np
from copy import deepcopy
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
        self.init()

    def __len__(self) -> int:
        return len(self.data)

    def __eq__(self, other: object) -> bool:
        return (
            self.by == other.by
            and self.on == other.on
            and self.data.columns == other.data.columns
            and self.data.shape == other.data.shape
        )

    def __hash__(self) -> int:
        _hashstr_ = str(self.by) + str(self.on) + str(self.data.columns) + str(self.data.shape)
        return hash(_hashstr_)

    def __sizeof__(self) -> int:
        return sys.getsizeof(self.data)

    def __add__(self, data: DataFrame, on: str, by: str | list, sorted=False):
        self.add(data, on, by, sorted)

    def __getitem__(self, key):
        return self.data[key]

    def __setitem__(self, key, value):
        self.data[key] = value

    def __contains__(self, col):
        return col in self.data.columns

    def init(self):
        """Normalize date ordering and configured missing values."""
        if str(self.data.dtypes[self.on]) != "datetime64[ns]":
            self.data[self.on] = self.data[self.on].astype("datetime64[ns]")

        if not self.sorted:
            self.data = self.data.sort_values(self.on)
            self.sorted = True

        if self.nan:
            self.data = self.data.replace(self.nan, np.nan)

    def copy(self, shell=False):
        """Return a full or shell copy of this metadata object."""
        if not shell:
            return deepcopy(self)
        else:
            data = self.data
            self.data = None
            shell = deepcopy(self)
            self.data = data
            return shell

    def replace(self, data):
        """Replace the underlying DataFrame."""
        self.data = data
        return self

    def add(self, data: DataFrame, on: str = None, by: str | list = None, sorted: bool = False, axis=1):
        """Add a DataFrame by column merge or row concatenation."""
        if axis == 1:
            if on is not None:
                if str(data.dtypes[on]) != "datetime64[ns]":
                    data[on] = data[on].astype("datetime64[ns]")

                if not sorted:
                    data = data.sort_values(on)
            self.data = self.__universal_merge__(data, on, by)

        else:
            self.sorted = False
            self.data = pd.concat([self.data, data], axis=0)

        self.init()
        return self

    def __universal_merge__(self, data: DataFrame, on: str = None, by: str | list = None):
        """Merge static or time-series features into the base sample."""
        __inlen__ = len(self.data)
        if not on:
            if isinstance(self.by, str) and isinstance(by, str):
                _data_ = pd.merge(self.data, data, left_on=self.by, right_on=by)

            elif isinstance(self.by, list) and isinstance(self.by, list):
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
                    )
                else:
                    raise ValueError("pd.merge_asof params error!")

        __outlen__ = len(_data_)

        if __outlen__ > __inlen__:
            warnings.warn("The length of the data has increased, and be careful.")

        return _data_
