"""Resource authorization matrix tests."""

from __future__ import annotations

import pytest

from riskflow.application.access_policy import (
    can_edit,
    can_view,
    visibility_where,
)


@pytest.mark.parametrize(
    ("user", "resource", "view", "edit"),
    [
        (
            {"id": "u1", "role": "business"},
            {"owner_user_id": "u1", "visibility": "private", "deleted_at": None},
            True,
            True,
        ),
        (
            {"id": "u2", "role": "business"},
            {"owner_user_id": "u1", "visibility": "private", "deleted_at": None},
            False,
            False,
        ),
        (
            {"id": "u2", "role": "business"},
            {"owner_user_id": "u1", "visibility": "shared", "deleted_at": None},
            True,
            False,
        ),
        (
            {"id": "a1", "role": "admin"},
            {"owner_user_id": "u1", "visibility": "private", "deleted_at": None},
            True,
            True,
        ),
        (
            {"id": "u1", "role": "business"},
            {"owner_user_id": "u1", "visibility": "private", "deleted_at": "now"},
            False,
            False,
        ),
    ],
)
def test_access_matrix(user, resource, view, edit) -> None:
    assert can_view(user, resource) is view
    assert can_edit(user, resource) is edit


def test_visibility_where_limits_business_queries() -> None:
    sql, params = visibility_where(
        {"id": "u1", "role": "business"},
        alias="r",
    )

    assert "r.owner_user_id = ?" in sql
    assert "r.visibility = 'shared'" in sql
    assert params == ["u1"]


def test_visibility_where_allows_admin_queries() -> None:
    sql, params = visibility_where({"id": "a1", "role": "admin"})

    assert sql == "1 = 1"
    assert params == []
