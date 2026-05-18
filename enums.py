import enum


class RuleType(enum.Enum):
    """Supported rule actions in a strategy tree."""

    block = "block"
    reject = "reject"
    accept = "accept"
    manual = "manual"
