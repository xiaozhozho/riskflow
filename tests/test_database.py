"""Verify database module API surface."""


def test_no_excute_sql_method():
    """The misspelled excute_sql alias must not exist."""
    from riskflow.io.database import Database

    assert not hasattr(Database, "excute_sql"), (
        "Database.excute_sql() should be removed"
    )


def test_execute_sql_exists():
    """Correctly spelled execute_sql must exist."""
    from riskflow.io.database import Database

    assert hasattr(Database, "execute_sql"), (
        "Database.execute_sql() must exist"
    )
