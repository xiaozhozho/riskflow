"""Deterministic policy compiler and backtest engine."""

from .compiler import CompiledPlan, compile_policy
from .executor import evaluate_policy, evaluate_policy_with_decisions

ENGINE_VERSION = "2.0.0"
METRIC_VERSION = "1.0"

__all__ = [
    "CompiledPlan",
    "ENGINE_VERSION",
    "METRIC_VERSION",
    "compile_policy",
    "evaluate_policy",
    "evaluate_policy_with_decisions",
]
