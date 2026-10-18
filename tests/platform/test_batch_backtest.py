"""Batch backtest submission for one immutable strategy version."""

from __future__ import annotations

from fastapi.testclient import TestClient

from riskflow.interfaces.api.main import create_app


def test_batch_backtest_creates_one_run_per_target(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("RISKFLOW_ADMIN_PASSWORD", "Riskflow123")
    app = create_app(tmp_path / "batch_backtest.db", "data/risk_test_wide.db")
    client = TestClient(app)
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "Riskflow123"},
    )
    if login.json()["user"]["must_change_password"]:
        client.post(
            "/api/v1/auth/change-password",
            json={
                "current_password": "Riskflow123",
                "new_password": "Riskflow456",
            },
        )
    draft = client.get("/api/v1/policy-drafts").json()["drafts"][0]
    full_draft = client.get(f"/api/v1/policy-drafts/{draft['id']}").json()
    strategy = client.post(
        "/api/v1/strategies",
        json={
            "draft_id": full_draft["id"],
            "revision": full_draft["revision"],
            "name": "批量策略",
            "version": "1.0.0",
        },
    ).json()

    response = client.post(
        f"/api/v1/strategies/{strategy['id']}/batch-backtests",
        json={
            "targets": [
                {"dataset_id": "risk_test_wide", "split": "train"},
                {"dataset_id": "risk_test_wide", "split": "oot"},
            ]
        },
    )

    assert response.status_code == 202, response.text
    runs = response.json()["runs"]
    assert len(runs) == 2
    assert {run["id"] for run in runs}
