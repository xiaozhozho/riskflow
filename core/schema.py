"""Declarative strategy specification: schema, validation, and expression guards."""

import re

from ..enums import RuleType

# Rule node types accepted in a declarative specification.
NODE_TYPES = RuleType.values()

# Top-level fields understood by the specification.
SPEC_FIELDS = ("name", "version", "author", "min_sample", "nodes")

# Fields consumed explicitly when a node is created.
NODE_FIELDS = ("id", "parent", "tag", "type", "expr", "sql")

# Rule metadata carried on the node and round-tripped by to_dict().
EXTRA_NODE_FIELDS = ("owner", "note", "effective_from", "priority")

# Names that would clobber internal rule state through Rule(**kwargs).
RESERVED_NODE_FIELDS = (
    "tree",
    "input",
    "output",
    "reject",
    "optb",
    "status",
    "stats",
    "identifier",
    "expanded",
    "data",
    "previous",
    "nexts",
)

# Structural markers that must never appear in a rule expression.
FORBIDDEN_PATTERNS = (
    (";", "a statement separator"),
    ("--", "a line comment"),
    ("/*", "a block comment"),
    ("*/", "a block comment"),
)

# DuckDB functions that reach the filesystem, the network, or the process.
FORBIDDEN_FUNCTIONS = (
    "read_csv",
    "read_csv_auto",
    "read_parquet",
    "read_json",
    "read_json_auto",
    "read_ndjson",
    "read_ndjson_auto",
    "read_text",
    "read_blob",
    "read_xlsx",
    "parquet_scan",
    "csv_scan",
    "json_scan",
    "delta_scan",
    "iceberg_scan",
    "sqlite_scan",
    "postgres_scan",
    "mysql_scan",
    "glob",
    "sniff_csv",
    "install",
    "load",
    "attach",
    "detach",
    "copy",
    "export",
    "import",
    "pragma",
    "system",
    "shell",
    "getenv",
    "st_read",
)

_FUNCTION_RE = re.compile(r"\b([a-zA-Z_][a-zA-Z0-9_]*)\s*\(")
_SUBQUERY_RE = re.compile(r"\(\s*select\b", re.IGNORECASE)


def yaml_module():
    """Return PyYAML, raising an actionable error when it is unavailable."""
    try:
        import yaml
    except ImportError as error:  # pragma: no cover - depends on the environment
        raise ImportError("YAML support requires PyYAML: pip install pyyaml") from error
    return yaml


def validate_expr(expr: str) -> str:
    """Return a cleaned rule expression, rejecting anything unsafe.

    Guards are applied in order: type, emptiness, statement separators and
    comments, sub-selects, then DuckDB functions that can touch the filesystem,
    the network, or the shell. Callers should additionally dry-run the expression
    on a connection with ``enable_external_access`` disabled (see
    ``Strategy.validate_exprs``) as defense in depth.
    """
    if not isinstance(expr, str):
        raise ValueError(f"Rule expression must be a string, got {type(expr).__name__}.")

    cleaned = expr.strip()
    if not cleaned:
        raise ValueError("Rule expression must not be empty.")

    for token, label in FORBIDDEN_PATTERNS:
        if token in cleaned:
            raise ValueError(f"Rule expression must not contain {label}: {token!r}.")

    if _SUBQUERY_RE.search(cleaned):
        raise ValueError("Rule expression must not contain a sub-select.")

    for function in _FUNCTION_RE.findall(cleaned):
        if function.lower() in FORBIDDEN_FUNCTIONS:
            raise ValueError(f"Rule expression must not call {function}().")

    return cleaned


def validate_spec(spec: dict) -> dict:
    """Validate and normalize a declarative strategy specification."""
    if not isinstance(spec, dict):
        raise ValueError("Strategy specification must be a mapping.")

    unknown = sorted(set(spec) - set(SPEC_FIELDS))
    if unknown:
        raise ValueError(f"Unknown strategy field(s): {', '.join(unknown)}.")

    nodes = spec.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        raise ValueError("Strategy specification requires a non-empty 'nodes' list.")

    normalized = []
    seen = set()
    for index, raw in enumerate(nodes):
        if not isinstance(raw, dict):
            raise ValueError(f"Node #{index} must be a mapping.")

        node = dict(raw)
        missing = [field for field in ("id", "parent", "type") if field not in node]
        if missing:
            raise ValueError(f"Node #{index} is missing field(s): {', '.join(missing)}.")

        ident = node["id"]
        if not isinstance(ident, int) or isinstance(ident, bool) or ident == 0:
            raise ValueError(f"Node id must be a non-zero integer, got {ident!r}.")
        if ident in seen:
            raise ValueError(f"Duplicate node id: {ident}.")
        seen.add(ident)

        for field in node:
            if field in RESERVED_NODE_FIELDS:
                raise ValueError(f"Node {ident}: field {field!r} is reserved for internal use.")

        parent = node["parent"]
        if not isinstance(parent, int) or isinstance(parent, bool):
            raise ValueError(f"Node {ident}: parent must be an integer, got {parent!r}.")
        if parent == ident:
            raise ValueError(f"Node {ident}: parent must differ from the node id.")

        if node["type"] not in NODE_TYPES:
            raise ValueError(
                f"Node {ident}: unknown type {node['type']!r}; expected one of {NODE_TYPES}."
            )

        has_expr = bool(node.get("expr"))
        has_sql = bool(node.get("sql"))
        if has_expr and has_sql:
            raise ValueError(f"Node {ident}: 'expr' and 'sql' are mutually exclusive.")
        if not has_expr and not has_sql:
            raise ValueError(f"Node {ident}: 'expr' or 'sql' is required.")
        if has_expr:
            node["expr"] = validate_expr(node["expr"])

        normalized.append(node)

    parents = {node["id"]: node["parent"] for node in normalized}
    for ident, parent in parents.items():
        if parent != 0 and parent not in parents:
            raise ValueError(f"Node {ident}: parent {parent} does not exist.")

    for ident in parents:
        walk = ident
        path = set()
        while walk != 0:
            if walk in path:
                raise ValueError(f"Cycle detected in the parent chain at node {walk}.")
            path.add(walk)
            walk = parents[walk]

    return {**spec, "nodes": normalized}
