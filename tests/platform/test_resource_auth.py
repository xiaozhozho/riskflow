"""Existing business routes must enforce authentication and ownership."""

from __future__ import annotations

import time

from fastapi.testclient import TestClient

from riskflow.interfaces.api.main import create_app


def _admin_client(tmp_path, monkeypatch) -> tuple[TestClient, dict]:
    monkeypatch.setenv("RISKFLOW_ADMIN_PASSWORD", "Riskflow123")
    app = create_app(tmp_path / "resource_auth.db", "data/risk_test_wide.db")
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


def _business_client(admin: TestClient, app) -> tuple[TestClient, dict]:
    admin.post(
        "/api/v1/users",
        json={
            "username": "analyst",
            "display_name": "策略分析员",
            "role": "business",
            "temporary_password": "Analyst12345",
        },
    ).json()
    client = TestClient(app)
    client.post(
        "/api/v1/auth/login",
        json={"username": "analyst", "password": "Analyst12345"},
    )
    changed = client.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": "Analyst12345",
            "new_password": "Analyst67890",
        },
    ).json()
    return client, changed


def _wait_for_run(client: TestClient, run_id: str) -> dict:
    for _ in range(200):
        response = client.get(f"/api/v1/backtests/{run_id}")
        if response.status_code in {200, 404}:
            data = response.json()
            if response.status_code == 404 or data["status"] in {
                "COMPLETED",
                "FAILED",
            }:
                return response
        time.sleep(0.05)
    raise AssertionError("run did not finish")


def test_business_drafts_require_login_and_ownership(tmp_path, monkeypatch) -> None:
    admin, _ = _admin_client(tmp_path, monkeypatch)
    business, _ = _business_client(admin, admin.app)
    anonymous = TestClient(admin.app)
    assert anonymous.get("/api/v1/policy-drafts").status_code == 401

    admin_draft = admin.get("/api/v1/policy-drafts").json()["drafts"][0]
    assert business.get(f"/api/v1/policy-drafts/{admin_draft['id']}").status_code == 404

    created = business.post(
        "/api/v1/policy-drafts",
        json={"name": "业务策略", "version": "0.1.0", "nodes": []},
    )
    assert created.status_code == 201
    own_id = created.json()["id"]
    assert business.get(f"/api/v1/policy-drafts/{own_id}").status_code == 200
    assert admin.get(f"/api/v1/policy-drafts/{own_id}").status_code == 200


def test_business_cannot_read_admin_run_or_agent_session(tmp_path, monkeypatch) -> None:
    admin, _ = _admin_client(tmp_path, monkeypatch)
    business, _ = _business_client(admin, admin.app)
    admin.app.state.context.dataset_store.update_metadata(
        "risk_test_wide",
        visibility="private",
    )
    draft = admin.get("/api/v1/policy-drafts").json()["drafts"][0]
    submitted = admin.post(
        "/api/v1/backtests",
        json={
            "draft_id": draft["id"],
            "revision": draft["revision"],
            "sample_id": "risk_test_wide",
            "split": "all",
        },
    )
    assert submitted.status_code == 202
    run_id = submitted.json()["id"]
    _wait_for_run(admin, run_id)
    assert business.get(f"/api/v1/backtests/{run_id}").status_code == 404

    session = admin.post(
        "/api/v1/agent/sessions",
        json={"draft_id": draft["id"]},
    )
    assert session.status_code == 201
    assert business.get(f"/api/v1/agent/sessions/{session.json()['id']}").status_code == 404
