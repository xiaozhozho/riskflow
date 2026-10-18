"""End-to-end API, report, and agent proposal tests."""

from __future__ import annotations

import time

from fastapi.testclient import TestClient

from riskflow.interfaces.api.main import create_app


def _app_client(tmp_path, name: str, monkeypatch) -> TestClient:
    monkeypatch.setenv("RISKFLOW_ADMIN_PASSWORD", "Riskflow123")
    app = create_app(tmp_path / name, "data/risk_test_wide.db")
    client = TestClient(app)
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "Riskflow123"},
    )
    assert login.status_code == 200
    if login.json()["user"]["must_change_password"]:
        changed = client.post(
            "/api/v1/auth/change-password",
            json={
                "current_password": "Riskflow123",
                "new_password": "Riskflow456",
            },
        )
        assert changed.status_code == 200
    return client


def _wait_for_run(client: TestClient, run_id: str) -> dict:
    for _ in range(120):
        response = client.get(f"/api/v1/backtests/{run_id}")
        assert response.status_code == 200
        run = response.json()
        if run["status"] in {"COMPLETED", "FAILED"}:
            return run
        time.sleep(0.1)
    raise AssertionError("backtest did not finish")


def test_policy_editor_backtest_and_report(tmp_path, monkeypatch) -> None:
    client = _app_client(tmp_path, "app.db", monkeypatch)

    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["sample_exists"] is True

    drafts = client.get("/api/v1/policy-drafts").json()["drafts"]
    assert drafts
    draft = client.get(f"/api/v1/policy-drafts/{drafts[0]['id']}").json()
    assert draft["nodes"]

    validation = client.post(f"/api/v1/policy-drafts/{draft['id']}/validate")
    assert validation.status_code == 200
    assert validation.json()["valid"] is True

    quality = client.get("/api/v1/samples/risk_test_wide/quality")
    assert quality.status_code == 200
    assert quality.json()["rows"] == 50_000
    assert quality.json()["unknown_target"] == 0

    frozen = client.post(
        f"/api/v1/policy-drafts/{draft['id']}/freeze",
        json={"revision": draft["revision"]},
    )
    assert frozen.status_code == 200
    assert len(frozen.json()["spec_hash"]) == 64

    submitted = client.post(
        "/api/v1/backtests",
        json={
            "draft_id": draft["id"],
            "revision": draft["revision"],
            "sample_id": "risk_test_wide",
            "split": "oot",
        },
    )
    assert submitted.status_code == 202
    run = _wait_for_run(client, submitted.json()["id"])
    assert run["status"] == "COMPLETED"
    assert run["result"]["summary"]["total"] > 0
    assert run["result"]["node_metrics"]

    report = client.get(f"/api/v1/backtests/{run['id']}/report")
    assert report.status_code == 200
    assert "RiskFlow" in report.text
    assert "剩余坏账率" in report.text
    assert "95% CI" in report.text
    assert run["result"]["manifest"]["metric_version"] in report.text

    approval = client.post(
        f"/api/v1/backtests/{run['id']}/approve",
        json={
            "reviewer": "test-reviewer",
            "decision": "approved",
            "comment": "指标口径已复核",
        },
    )
    assert approval.status_code == 200
    assert approval.json()["decision"] == "approved"
    assert approval.json()["reviewer"] == "系统管理员"
    assert approval.json()["reviewer_user_id"]
    history = client.get(f"/api/v1/backtests/{run['id']}/approvals")
    assert history.status_code == 200
    assert len(history.json()["approvals"]) == 1


def test_agent_proposal_is_not_applied_before_confirmation(tmp_path, monkeypatch) -> None:
    client = _app_client(tmp_path, "agent.db", monkeypatch)
    draft = client.get("/api/v1/policy-drafts").json()["drafts"][0]
    session = client.post("/api/v1/agent/sessions", json={"draft_id": draft["id"]})
    assert session.status_code == 201
    session_id = session.json()["id"]

    response = client.post(
        f"/api/v1/agent/sessions/{session_id}/messages",
        json={"content": "新增规则：人行征信评分低于 420 且 3 个月查询次数大于 3，拒绝"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["requires_confirmation"] is True
    proposal = payload["proposal"]
    assert proposal["status"] == "pending"

    unchanged = client.get(f"/api/v1/policy-drafts/{draft['id']}").json()
    assert unchanged["revision"] == draft["revision"]
    assert len(unchanged["nodes"]) == len(
        client.get(f"/api/v1/policy-drafts/{draft['id']}").json()["nodes"]
    )

    applied = client.post(
        f"/api/v1/agent/proposals/{proposal['id']}/apply",
        json={"run_after": False},
    )
    assert applied.status_code == 200
    assert applied.json()["draft"]["revision"] > draft["revision"]
    assert len(applied.json()["draft"]["nodes"]) > len(unchanged["nodes"])


def test_agent_can_apply_backtest_and_report(tmp_path, monkeypatch) -> None:
    client = _app_client(tmp_path, "agent_report.db", monkeypatch)
    draft = client.get("/api/v1/policy-drafts").json()["drafts"][0]
    session = client.post("/api/v1/agent/sessions", json={"draft_id": draft["id"]}).json()

    proposal_response = client.post(
        f"/api/v1/agent/sessions/{session['id']}/messages",
        json={"content": "新增规则：贷记卡使用率高于 1.1，拒绝"},
    )
    proposal = proposal_response.json()["proposal"]
    applied = client.post(
        f"/api/v1/agent/proposals/{proposal['id']}/apply",
        json={"run_after": True},
    )
    assert applied.status_code == 200
    run = applied.json()["run"]
    finished = _wait_for_run(client, run["id"])
    assert finished["status"] == "COMPLETED"

    report_message = client.post(
        f"/api/v1/agent/sessions/{session['id']}/messages",
        json={"content": "生成回测报告"},
    )
    assert report_message.status_code == 200
    assert report_message.json()["report_url"].endswith("/report")
