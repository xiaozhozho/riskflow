"""Rule library and insert-into-draft tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from riskflow.interfaces.api.main import create_app


def _admin_client(tmp_path, monkeypatch) -> tuple[TestClient, dict]:
    monkeypatch.setenv("RISKFLOW_ADMIN_PASSWORD", "Riskflow123")
    app = create_app(tmp_path / "rules.db", "data/risk_test_wide.db")
    client = TestClient(app)
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "Riskflow123"},
    ).json()
    user = login["user"]
    if user["must_change_password"]:
        user = client.post(
            "/api/v1/auth/change-password",
            json={
                "current_password": "Riskflow123",
                "new_password": "Riskflow456",
            },
        ).json()
    return client, user


def _business_client(admin: TestClient, app, username: str) -> TestClient:
    admin.post(
        "/api/v1/users",
        json={
            "username": username,
            "display_name": username,
            "role": "business",
            "temporary_password": "Analyst12345",
        },
    )
    client = TestClient(app)
    client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": "Analyst12345"},
    )
    client.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": "Analyst12345",
            "new_password": "Analyst67890",
        },
    )
    return client


def _rule_payload(visibility: str = "private") -> dict:
    return {
        "name": "高风险征信查询",
        "description": "近三个月查询次数过多",
        "category": "人行征信",
        "action": "reject",
        "condition": {
            "field": "pboc_query_3m",
            "operator": "gt",
            "value": 6,
        },
        "reason_code": "R_PBOC_QUERY_HIGH",
        "tags": ["征信", "查询"],
        "visibility": visibility,
    }


def test_rule_crud_and_shared_access(tmp_path, monkeypatch) -> None:
    admin, _ = _admin_client(tmp_path, monkeypatch)
    other = _business_client(admin, admin.app, "other")

    private = admin.post("/api/v1/rules", json=_rule_payload()).json()
    assert private["node_type"] == "block"
    assert "action" not in private
    assert other.get(f"/api/v1/rules/{private['id']}").status_code == 404

    shared_payload = _rule_payload("shared")
    shared_payload["name"] = "共享查询规则"
    shared = admin.post("/api/v1/rules", json=shared_payload).json()
    visible = other.get(f"/api/v1/rules/{shared['id']}")
    denied = other.patch(
        f"/api/v1/rules/{shared['id']}",
        json={"visibility": "private"},
    )
    assert visible.status_code == 200
    assert visible.json()["visibility"] == "shared"
    assert denied.status_code == 403

    updated = admin.patch(
        f"/api/v1/rules/{shared['id']}",
        json={"name": "共享查询规则 v2", "tags": ["征信", "共享"]},
    )
    assert updated.status_code == 200
    deleted = admin.delete(f"/api/v1/rules/{shared['id']}")
    assert deleted.status_code == 200
    assert admin.get(f"/api/v1/rules/{shared['id']}").status_code == 404


def test_insert_rule_copies_new_node(tmp_path, monkeypatch) -> None:
    admin, _ = _admin_client(tmp_path, monkeypatch)
    rule = admin.post("/api/v1/rules", json=_rule_payload()).json()
    drafts = admin.get("/api/v1/policy-drafts").json()["drafts"]
    draft = admin.get(f"/api/v1/policy-drafts/{drafts[0]['id']}").json()
    before_ids = {node["id"] for node in draft["nodes"]}

    response = admin.post(
        f"/api/v1/policy-drafts/{draft['id']}/rules/from-library",
        json={"rule_id": rule["id"], "parent_id": None, "order": 999},
    )

    assert response.status_code == 200, response.text
    after = response.json()
    inserted = next(node for node in after["nodes"] if node["id"] not in before_ids)
    assert inserted["condition"]["field"] == "pboc_query_3m"
    assert inserted["reason_code"] == "R_PBOC_QUERY_HIGH"
    assert inserted["note"].startswith(f"rule_library:{rule['id']}")
    unchanged = admin.get(f"/api/v1/rules/{rule['id']}").json()
    assert unchanged["name"] == rule["name"]


def test_branch_rule_can_be_reused_from_library(tmp_path, monkeypatch) -> None:
    """A branch routing template is a first-class library node type."""
    admin, _ = _admin_client(tmp_path, monkeypatch)
    response = admin.post(
        "/api/v1/rules",
        json={
            "name": "年龄分类路由",
            "description": "按年龄区间分类",
            "category": "客群分层",
            "node_type": "branch",
            "condition": {"field": "age", "operator": "lt", "value": 18},
            "reason_code": "BRANCH_AGE",
            "tags": ["年龄"],
            "visibility": "private",
        },
    )

    assert response.status_code == 201, response.text
    assert response.json()["node_type"] == "branch"
