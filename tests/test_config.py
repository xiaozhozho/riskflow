"""Verify config has no hardcoded credential defaults."""

import ast
import os


def _parse_env_calls():
    """Parse config.py and return {key: arg_count} for every os.getenv call."""
    config_path = os.path.join(os.path.dirname(__file__), "..", "riskflow", "config.py")
    with open(config_path) as f:
        source = f.read()

    tree = ast.parse(source)
    env_calls = {}

    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "os"
            and node.func.attr == "getenv"
            and len(node.args) >= 1
            and isinstance(node.args[0], ast.Constant)
        ):
            env_calls[node.args[0].value] = len(node.args)

    return env_calls


def test_no_credential_fallbacks():
    """Credential keys must call os.getenv('KEY') without a fallback default."""
    cred_keys = [
        "DOLPHINDB_USER",
        "DOLPHINDB_PASSWORD",
        "MYSQL_USER",
        "MYSQL_PASSWORD",
        "MYSQL_DATABASE",
        "POSTGRESQL_USER",
        "POSTGRESQL_PASSWORD",
        "POSTGRESQL_DATABASE",
        "HIVE_DATABASE",
        "HIVE_USER",
        "HIVE_PASSWORD",
        "EMAIL_USERNAME",
        "EMAIL_PASSWORD",
        "EMAIL_SENDER",
        "EMAIL_RECEIVER",
    ]

    env_calls = _parse_env_calls()

    for key in cred_keys:
        assert key in env_calls, f"Missing os.getenv call for {key}"
        assert env_calls[key] == 1, (
            f"os.getenv('{key}') has a fallback default (second argument). "
            "Remove it for credential keys."
        )


def test_host_port_keep_defaults():
    """Host and port may safely keep localhost / standard-port defaults."""
    safe_with_default = [
        "DOLPHINDB_HOST",
        "DOLPHINDB_PORT",
        "MYSQL_HOST",
        "MYSQL_PORT",
        "POSTGRESQL_HOST",
        "POSTGRESQL_PORT",
        "HIVE_HOST",
        "HIVE_PORT",
    ]

    env_calls = _parse_env_calls()

    for key in safe_with_default:
        assert key in env_calls, f"Missing os.getenv call for {key}"
        assert env_calls[key] == 2, (
            f"os.getenv('{key}') should have a safe default like 'localhost' "
            "or a standard port number"
        )
