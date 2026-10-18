"""Typed enums for strategy rules, result views, and data splits."""

import enum


class RuleType(str, enum.Enum):
    """Supported rule actions in a strategy tree."""

    BLOCK = "block"
    REJECT = "reject"
    ACCEPT = "accept"
    MANUAL = "manual"

    # Lowercase aliases keep ``RuleType.reject`` working alongside ``RuleType.REJECT``.
    @classmethod
    def values(cls) -> tuple[str, ...]:
        """Return every rule type value."""
        return tuple(item.value for item in cls)

    @classmethod
    def from_str(cls, value: object) -> "RuleType":
        """Normalize a string (case-insensitive) into a RuleType."""
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            try:
                return cls(value.strip().lower())
            except ValueError:
                pass
        raise ValueError(f"Unknown rule type {value!r}; expected one of {cls.values()}.")

    @property
    def is_intercept(self) -> bool:
        """Whether this rule type intercepts samples out of the portfolio."""
        return self in (RuleType.BLOCK, RuleType.REJECT)

    @property
    def is_terminal(self) -> bool:
        """Whether this rule type must be a leaf decision node."""
        return self in (RuleType.BLOCK, RuleType.ACCEPT, RuleType.MANUAL)


# Backward compatibility: the codebase historically used lowercase members.
RuleType.block = RuleType.BLOCK  # type: ignore[attr-defined]
RuleType.reject = RuleType.REJECT  # type: ignore[attr-defined]
RuleType.accept = RuleType.ACCEPT  # type: ignore[attr-defined]
RuleType.manual = RuleType.MANUAL  # type: ignore[attr-defined]


def coerce_rule_type(value: object) -> RuleType:
    """Coerce a string or RuleType into a RuleType."""
    return RuleType.from_str(value)


class ResultKind(str, enum.Enum):
    """Computed result views for a strategy run."""

    PARAM = "param"
    ROOT = "root"
    REJECT = "reject"
    ACCEPT = "accept"
    MANUAL = "manual"
    BLOCK = "block"
    PORTFOLIO = "portfolio"

    @classmethod
    def values(cls) -> tuple[str, ...]:
        """Return every result kind value."""
        return tuple(item.value for item in cls)

    @classmethod
    def from_str(cls, value: object) -> "ResultKind":
        """Normalize a string (case-insensitive) into a ResultKind."""
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            try:
                return cls(value.strip().lower())
            except ValueError:
                pass
        raise ValueError(f"Unknown result kind {value!r}; expected one of {cls.values()}.")


class SplitKind(str, enum.Enum):
    """Time-split buckets for out-of-time validation."""

    TRAIN = "train"
    VALID = "valid"
    OOT = "oot"

    @classmethod
    def values(cls) -> tuple[str, ...]:
        """Return every split kind value."""
        return tuple(item.value for item in cls)
