"""Administrator user-management API tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from riskflow.interfaces.api.main import create_app


def _admin_client(tmp_path, monkeypatch) -> tuple[TestClient, dict]:
    monkeypatch.setenv("RISKFLOW_ADMIN_USERNAME", "admin")
    monkeypatch.setenv("RISKFLOW_ADMIN_PASSWORD", "Riskflow123")
    app = create_app(tmp_path / "users.db", "data/risk_test_wide.db")
    client = TestClient(app)
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "Riskflow123"},
    )
    assert login.status_code == 200
    user = login.json()["user"]
    if user["must_change_password"]:
        changed = client.post(
            "/api/v1/auth/change-password",
            json={
                "current_password": "Riskflow123",
                "new_password": "Riskflow456",
            },
        )
        assert changed.status_code == 200
        user = changed.json()
    return client, user


def test_admin_create_disable_reset_and_delete_user(tmp_path, monkeypatch) -> None:
    client, _ = _admin_client(tmp_path, monkeypatch)

    created = client.post(
        "/api/v1/users",
        json={
            "username": "analyst",
            "display_name": "策略分析员",
            "role": "business",
            "temporary_password": "Analyst12345",
        },
    )
    assert created.status_code == 201
    user = created.json()
    assert user["must_change_password"] is True
    assert "password_hash" not in user

    disabled = client.patch(
        f"/api/v1/users/{user['id']}",
        json={"status": "disabled"},
    )
    assert disabled.status_code == 200
    assert disabled.json()["status"] == "disabled"

    reset = client.post(
        f"/api/v1/users/{user['id']}/reset-password",
        json={"new_password": "Analyst67890"},
    )
    assert reset.status_code == 200
    assert reset.json()["must_change_password"] is True

    deleted = client.delete(f"/api/v1/users/{user['id']}")
    assert deleted.status_code == 200
    listed = client.get("/api/v1/users").json()["users"]
    deleted_user = next(item for item in listed if item["id"] == user["id"])
    assert deleted_user["deleted_at"] is not None


def test_business_user_cannot_access_user_management(tmp_path, monkeypatch) -> None:
    admin, _ = _admin_client(tmp_path, monkeypatch)
    admin.post(
        "/api/v1/users",
        json={
            "username": "analyst",
            "display_name": "策略分析员",
            "role": "business",
            "temporary_password": "Analyst12345",
        },
    )
    app = admin.app
    business = TestClient(app)
    business.post(
        "/api/v1/auth/login",
        json={"username": "analyst", "password": "Analyst12345"},
    )
    business.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": "Analyst12345",
            "new_password": "Analyst67890",
        },
    )

    assert business.get("/api/v1/users").status_code == 403


def test_last_admin_cannot_disable_delete_or_demote_self(tmp_path, monkeypatch) -> None:
    client, admin = _admin_client(tmp_path, monkeypatch)

    for payload in (
        {"status": "disabled"},
        {"role": "business"},
    ):
        response = client.patch(f"/api/v1/users/{admin['id']}", json=payload)
        assert response.status_code == 409

    deleted = client.delete(f"/api/v1/users/{admin['id']}")
    assert deleted.status_code == 409


def test_disable_user_revokes_existing_session(tmp_path, monkeypatch) -> None:
    admin, _ = _admin_client(tmp_path, monkeypatch)
    created = admin.post(
        "/api/v1/users",
        json={
            "username": "analyst",
            "display_name": "策略分析员",
            "role": "business",
            "temporary_password": "Analyst12345",
        },
    ).json()
    app = admin.app
    business = TestClient(app)
    business.post(
        "/api/v1/auth/login",
        json={"username": "analyst", "password": "Analyst12345"},
    )
    business.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": "Analyst12345",
            "new_password": "Analyst67890",
        },
    )
    assert business.get("/api/v1/auth/me").status_code == 200

    admin.patch(f"/api/v1/users/{created['id']}", json={"status": "disabled"})

    assert business.get("/api/v1/auth/me").status_code == 401
