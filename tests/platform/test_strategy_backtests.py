"""Strategy-version backtest integration tests."""

from __future__ import annotations

import time

from fastapi.testclient import TestClient

from riskflow.interfaces.api.main import create_app


def _admin_client(tmp_path, monkeypatch) -> tuple[TestClient, dict]:
    monkeypatch.setenv("RISKFLOW_ADMIN_PASSWORD", "Riskflow123")
    app = create_app(tmp_path / "strategy_runs.db", "data/risk_test_wide.db")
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


def _business_client(admin: TestClient, app) -> TestClient:
    admin.post(
        "/api/v1/users",
        json={
            "username": "analyst",
            "display_name": "策略分析员",
            "role": "business",
            "temporary_password": "Analyst12345",
        },
    )
    client = TestClient(app)
    client.post(
        "/api/v1/auth/login",
        json={"username": "analyst", "password": "Analyst12345"},
    )
    client.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": "Analyst12345",
            "new_password": "Analyst67890",
        },
    )
    return client


def _wait_for_run(client: TestClient, run_id: str) -> dict:
    for _ in range(200):
        response = client.get(f"/api/v1/backtests/{run_id}")
        assert response.status_code == 200
        run = response.json()
        if run["status"] in {"COMPLETED", "FAILED"}:
            return run
        time.sleep(0.05)
    raise AssertionError("backtest did not finish")


def test_strategy_backtest_uses_seed_dataset_and_archives_links(tmp_path, monkeypatch) -> None:
    admin, _ = _admin_client(tmp_path, monkeypatch)
    draft_summary = admin.get("/api/v1/policy-drafts").json()["drafts"][0]
    draft = admin.get(f"/api/v1/policy-drafts/{draft_summary['id']}").json()
    strategy = admin.post(
        "/api/v1/strategies",
        json={
            "draft_id": draft["id"],
            "revision": draft["revision"],
            "name": "回测策略",
            "version": "1.0.0",
            "in_library": True,
            "visibility": "shared",
        },
    ).json()

    submitted = admin.post(
        f"/api/v1/strategies/{strategy['id']}/backtests",
        json={"dataset_id": "risk_test_wide", "split": "oot"},
    )

    assert submitted.status_code == 202, submitted.text
    run = _wait_for_run(admin, submitted.json()["id"])
    assert run["status"] == "COMPLETED"
    assert run["dataset_id"] == "risk_test_wide"
    assert run["strategy_version_id"] == strategy["current_version"]["id"]
    assert run["owner_user_id"]
    manifest = run["result"]["manifest"]
    assert manifest["engine_version"]
    assert manifest["metric_version"] == "1.0"
    assert manifest["label_spec"]["definition"]
    assert manifest["sample_sha256"]
    runs = admin.get(f"/api/v1/strategies/{strategy['id']}/runs").json()["runs"]
    assert runs[0]["id"] == run["id"]


def test_shared_strategy_and_seed_dataset_can_be_run_by_business_user(
    tmp_path, monkeypatch
) -> None:
    admin, _ = _admin_client(tmp_path, monkeypatch)
    business = _business_client(admin, admin.app)
    draft_summary = admin.get("/api/v1/policy-drafts").json()["drafts"][0]
    draft = admin.get(f"/api/v1/policy-drafts/{draft_summary['id']}").json()
    strategy = admin.post(
        "/api/v1/strategies",
        json={
            "draft_id": draft["id"],
            "revision": draft["revision"],
            "name": "共享回测策略",
            "version": "1.0.0",
            "in_library": True,
            "visibility": "shared",
        },
    ).json()

    submitted = business.post(
        f"/api/v1/strategies/{strategy['id']}/backtests",
        json={"dataset_id": "risk_test_wide", "split": "all"},
    )
    run = _wait_for_run(business, submitted.json()["id"])

    assert run["status"] == "COMPLETED"
    assert run["owner_user_id"] != strategy["owner"]["id"]
    assert run["triggered_by_name"] == "策略分析员"
