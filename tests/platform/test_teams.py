"""Team-scoped sharing and sensitive-field access tests."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from riskflow.interfaces.api.main import create_app


def _login(app: object, username: str, password: str) -> TestClient:
    client = TestClient(app)
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert response.status_code == 200, response.text
    if response.json()["user"]["must_change_password"]:
        changed = client.post(
            "/api/v1/auth/change-password",
            json={
                "current_password": password,
                "new_password": f"{password}New1",
            },
        )
        assert changed.status_code == 200, changed.text
    return client


def _setup(
    tmp_path,
    monkeypatch,
) -> tuple[object, TestClient, TestClient, TestClient, TestClient]:
    monkeypatch.setenv("RISKFLOW_ADMIN_PASSWORD", "Riskflow123")
    app = create_app(tmp_path / "teams.db", "data/risk_test_wide.db")
    admin = _login(app, "admin", "Riskflow123")
    for username, sensitive in (("member", False), ("privileged", True), ("outsider", False)):
        created = admin.post(
            "/api/v1/users",
            json={
                "username": username,
                "display_name": username,
                "role": "business",
                "can_view_sensitive": sensitive,
                "temporary_password": "Analyst12345",
            },
        )
        assert created.status_code == 201, created.text
    member = _login(app, "member", "Analyst12345")
    privileged = _login(app, "privileged", "Analyst12345")
    outsider = _login(app, "outsider", "Analyst12345")
    return app, admin, member, privileged, outsider


def test_team_shared_dataset_is_visible_only_to_members(tmp_path, monkeypatch) -> None:
    _, admin, member, _, outsider = _setup(tmp_path, monkeypatch)
    team = admin.post(
        "/api/v1/teams",
        json={"name": "零售风控组", "description": "A 卡策略团队"},
    )
    assert team.status_code == 201, team.text
    team_id = team.json()["id"]
    users = admin.get("/api/v1/users").json()["users"]
    member_id = next(item["id"] for item in users if item["username"] == "member")
    joined = admin.post(
        f"/api/v1/teams/{team_id}/members",
        json={"user_id": member_id},
    )
    assert joined.status_code == 200, joined.text

    dataset = admin.post(
        "/api/v1/datasets",
        data={
            "name": "团队宽表",
            "visibility": "shared",
            "team_id": team_id,
            "sensitive_columns": json.dumps(["mobile"]),
        },
        files={
            "file": (
                "team.csv",
                b"Y,customer_id,mobile,score\n1,C001,13812345678,650\n",
                "text/csv",
            )
        },
    )
    assert dataset.status_code == 201, dataset.text
    dataset_id = dataset.json()["id"]

    assert member.get(f"/api/v1/datasets/{dataset_id}").status_code == 200
    assert outsider.get(f"/api/v1/datasets/{dataset_id}").status_code == 404


def test_sensitive_preview_requires_explicit_permission(tmp_path, monkeypatch) -> None:
    _, admin, member, privileged, _ = _setup(tmp_path, monkeypatch)
    team = admin.post("/api/v1/teams", json={"name": "隐私测试组"}).json()
    users = admin.get("/api/v1/users").json()["users"]
    for username in ("member", "privileged"):
        user_id = next(item["id"] for item in users if item["username"] == username)
        admin.post(
            f"/api/v1/teams/{team['id']}/members",
            json={"user_id": user_id},
        )
    dataset = admin.post(
        "/api/v1/datasets",
        data={
            "name": "敏感字段宽表",
            "visibility": "shared",
            "team_id": team["id"],
            "sensitive_columns": json.dumps(["mobile"]),
        },
        files={
            "file": (
                "sensitive.csv",
                b"Y,customer_id,mobile,score\n1,C001,13812345678,650\n",
                "text/csv",
            )
        },
    ).json()

    masked = member.get(f"/api/v1/datasets/{dataset['id']}/preview").json()
    visible = privileged.get(f"/api/v1/datasets/{dataset['id']}/preview").json()

    assert masked["rows"][0]["mobile"] != "13812345678"
    assert str(visible["rows"][0]["mobile"]) == "13812345678"
