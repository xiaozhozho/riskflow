"""Operational monitoring endpoint tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from riskflow.interfaces.api.main import create_app


def test_admin_can_read_monitoring_summary(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("RISKFLOW_ADMIN_PASSWORD", "Riskflow123")
    app = create_app(tmp_path / "monitoring.db", "data/risk_test_wide.db")
    admin = TestClient(app)
    login = admin.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "Riskflow123"},
    )
    if login.json()["user"]["must_change_password"]:
        admin.post(
            "/api/v1/auth/change-password",
            json={
                "current_password": "Riskflow123",
                "new_password": "Riskflow456",
            },
        )
    response = admin.get("/api/v1/monitoring/summary")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["counts"]["users"] >= 1
    assert payload["counts"]["datasets"] >= 1
