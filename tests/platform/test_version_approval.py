"""Immutable strategy-version review workflow tests."""

from __future__ import annotations

import time

from fastapi.testclient import TestClient

from riskflow.interfaces.api.main import create_app


def _client_and_login(
    app: object,
    username: str,
    password: str,
) -> tuple[TestClient, dict]:
    client = TestClient(app)
    login = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert login.status_code == 200, login.text
    user = login.json()["user"]
    if user["must_change_password"]:
        changed = client.post(
            "/api/v1/auth/change-password",
            json={
                "current_password": password,
                "new_password": f"{password}New1",
            },
        )
        assert changed.status_code == 200, changed.text
        user = changed.json()
    return client, user


def _admin_client(tmp_path, monkeypatch) -> tuple[TestClient, dict]:
    monkeypatch.setenv("RISKFLOW_ADMIN_PASSWORD", "Riskflow123")
    app = create_app(tmp_path / "version_approval.db", "data/risk_test_wide.db")
    return _client_and_login(app, "admin", "Riskflow123")


def _create_reviewer(admin: TestClient) -> tuple[TestClient, dict]:
    created = admin.post(
        "/api/v1/users",
        json={
            "username": "reviewer",
            "display_name": "独立审批人",
            "role": "business",
            "can_review": True,
            "temporary_password": "Reviewer12345",
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["can_review"] is True
    return _client_and_login(admin.app, "reviewer", "Reviewer12345")


def _wait_for_run(client: TestClient, run_id: str) -> dict:
    for _ in range(200):
        run = client.get(f"/api/v1/backtests/{run_id}").json()
        if run["status"] in {"COMPLETED", "FAILED"}:
            return run
        time.sleep(0.05)
    raise AssertionError("backtest did not finish")


def _strategy_with_completed_run(admin: TestClient) -> tuple[dict, dict]:
    draft_summary = admin.get("/api/v1/policy-drafts").json()["drafts"][0]
    draft = admin.get(f"/api/v1/policy-drafts/{draft_summary['id']}").json()
    strategy = admin.post(
        "/api/v1/strategies",
        json={
            "draft_id": draft["id"],
            "revision": draft["revision"],
            "name": "待审批策略",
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
    return strategy, run


def test_reviewer_can_approve_submitted_version(tmp_path, monkeypatch) -> None:
    admin, _ = _admin_client(tmp_path, monkeypatch)
    reviewer, reviewer_user = _create_reviewer(admin)
    strategy, _ = _strategy_with_completed_run(admin)
    version = strategy["current_version"]

    submitted = admin.post(
        f"/api/v1/strategies/{strategy['id']}/versions/{version['id']}/submit-review"
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["review_status"] == "pending_review"

    inbox = reviewer.get("/api/v1/approvals/inbox")
    assert inbox.status_code == 200, inbox.text
    assert [item["version"]["id"] for item in inbox.json()["items"]] == [version["id"]]

    approved = reviewer.post(
        f"/api/v1/strategies/{strategy['id']}/versions/{version['id']}/approve",
        json={"decision": "approved", "comment": "OOT 与口径已复核"},
    )
    assert approved.status_code == 200, approved.text
    payload = approved.json()
    assert payload["review_status"] == "approved"
    assert payload["approved_by"]["id"] == reviewer_user["id"]

    versions = admin.get(f"/api/v1/strategies/{strategy['id']}/versions").json()["versions"]
    reviewed = next(item for item in versions if item["id"] == version["id"])
    assert reviewed["review_status"] == "approved"
    assert reviewed["approved_by_name"] == "独立审批人"


def test_creator_cannot_approve_own_version(tmp_path, monkeypatch) -> None:
    admin, _ = _admin_client(tmp_path, monkeypatch)
    strategy, _ = _strategy_with_completed_run(admin)
    version = strategy["current_version"]
    admin.post(f"/api/v1/strategies/{strategy['id']}/versions/{version['id']}/submit-review")

    denied = admin.post(
        f"/api/v1/strategies/{strategy['id']}/versions/{version['id']}/approve",
        json={"decision": "approved", "comment": "self approval"},
    )

    assert denied.status_code == 409
    assert "创建者" in denied.json()["detail"]


def test_non_reviewer_cannot_approve_version(tmp_path, monkeypatch) -> None:
    admin, _ = _admin_client(tmp_path, monkeypatch)
    created = admin.post(
        "/api/v1/users",
        json={
            "username": "analyst",
            "display_name": "普通分析员",
            "role": "business",
            "temporary_password": "Analyst12345",
        },
    )
    assert created.status_code == 201
    analyst, _ = _client_and_login(admin.app, "analyst", "Analyst12345")
    strategy, _ = _strategy_with_completed_run(admin)
    version = strategy["current_version"]
    admin.post(f"/api/v1/strategies/{strategy['id']}/versions/{version['id']}/submit-review")

    denied = analyst.post(
        f"/api/v1/strategies/{strategy['id']}/versions/{version['id']}/approve",
        json={"decision": "approved", "comment": "not allowed"},
    )

    assert denied.status_code == 403


def test_submit_review_requires_completed_strategy_run(tmp_path, monkeypatch) -> None:
    admin, _ = _admin_client(tmp_path, monkeypatch)
    draft_summary = admin.get("/api/v1/policy-drafts").json()["drafts"][0]
    draft = admin.get(f"/api/v1/policy-drafts/{draft_summary['id']}").json()
    strategy = admin.post(
        "/api/v1/strategies",
        json={
            "draft_id": draft["id"],
            "revision": draft["revision"],
            "name": "没有回测的策略",
            "version": "1.0.0",
        },
    ).json()
    version = strategy["current_version"]

    submitted = admin.post(
        f"/api/v1/strategies/{strategy['id']}/versions/{version['id']}/submit-review"
    )

    assert submitted.status_code == 409
    assert "回测" in submitted.json()["detail"]
