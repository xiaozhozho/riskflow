"""Authentication, password, and session tests."""

from __future__ import annotations

from fastapi import HTTPException
from fastapi.testclient import TestClient

from riskflow.application.auth_service import AuthService
from riskflow.interfaces.api.dependencies import require_ready_user
from riskflow.interfaces.api.main import create_app
from riskflow.security.passwords import hash_password, verify_password


def test_password_round_trip() -> None:
    encoded = hash_password("Riskflow123")

    assert encoded.startswith("scrypt$")
    assert verify_password("Riskflow123", encoded)
    assert not verify_password("wrong", encoded)
    assert not verify_password("Riskflow123", "not-a-valid-hash")


def test_login_session_can_be_resolved_and_revoked(tmp_path) -> None:
    app = create_app(tmp_path / "auth.db", "data/risk_test_wide.db")
    identity = app.state.context.identity
    identity.create_user(
        username="analyst",
        display_name="策略分析员",
        password_hash=hash_password("Riskflow123"),
        role="business",
        must_change_password=False,
    )
    service = AuthService(identity)

    result = service.login("analyst", "Riskflow123", "test-agent", "127.0.0.1")

    assert result["user"]["username"] == "analyst"
    assert service.resolve(result["token"])["display_name"] == "策略分析员"
    service.logout(result["token"])
    assert service.resolve(result["token"]) is None


def test_login_sets_httponly_cookie_and_logout_clears_it(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("RISKFLOW_ADMIN_PASSWORD", "Riskflow123")
    app = create_app(tmp_path / "auth.db", "data/risk_test_wide.db")
    client = TestClient(app)

    response = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "Riskflow123"},
    )

    assert response.status_code == 200
    assert response.json()["user"]["role"] == "admin"
    cookie = response.headers["set-cookie"].lower()
    assert "riskflow_session=" in cookie
    assert "httponly" in cookie
    assert client.get("/api/v1/auth/me").status_code == 200

    logout = client.post("/api/v1/auth/logout")
    assert logout.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401


def test_change_password_rejects_weak_password_and_updates_hash(tmp_path) -> None:
    app = create_app(tmp_path / "auth.db", "data/risk_test_wide.db")
    app.state.context.identity.create_user(
        username="analyst",
        display_name="策略分析员",
        password_hash=hash_password("Riskflow123"),
        role="business",
        must_change_password=True,
    )
    client = TestClient(app)
    client.post(
        "/api/v1/auth/login",
        json={"username": "analyst", "password": "Riskflow123"},
    )

    weak = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "Riskflow123", "new_password": "short"},
    )
    assert weak.status_code == 422

    changed = client.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": "Riskflow123",
            "new_password": "Analyst67890",
        },
    )
    assert changed.status_code == 200
    assert changed.json()["must_change_password"] is False
    user = app.state.context.identity.get_user_by_username("analyst")
    assert verify_password("Analyst67890", user["password_hash"])


def test_require_ready_user_blocks_first_login_password_change() -> None:
    try:
        require_ready_user({"id": "u1", "must_change_password": True})
    except HTTPException as error:
        assert error.status_code == 403
        assert error.detail == "PASSWORD_CHANGE_REQUIRED"
    else:  # pragma: no cover - assertion is the expected path
        raise AssertionError("must_change_password user should be blocked")
