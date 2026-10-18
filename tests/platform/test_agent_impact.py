"""Agent proposal impact preview without applying the mutation."""

from __future__ import annotations

from fastapi.testclient import TestClient

from riskflow.interfaces.api.main import create_app


def _client(tmp_path, monkeypatch) -> TestClient:
    monkeypatch.setenv("RISKFLOW_ADMIN_PASSWORD", "Riskflow123")
    app = create_app(tmp_path / "agent_impact.db", "data/risk_test_wide.db")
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
    return client


def test_agent_proposal_impact_does_not_mutate_draft(tmp_path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    draft = client.get("/api/v1/policy-drafts").json()["drafts"][0]
    before = client.get(f"/api/v1/policy-drafts/{draft['id']}").json()
    session = client.post(
        "/api/v1/agent/sessions",
        json={"draft_id": draft["id"], "dataset_id": "risk_test_wide"},
    ).json()
    response = client.post(
        f"/api/v1/agent/sessions/{session['id']}/messages",
        json={"content": "新增规则：人行征信评分低于 600，拒绝"},
    )
    assert response.status_code == 200, response.text
    proposal = response.json()["proposal"]

    impact = client.post(f"/api/v1/agent/proposals/{proposal['id']}/impact")
    assert impact.status_code == 200, impact.text
    payload = impact.json()
    assert payload["candidate_summary"]["total"] > 0
    assert "approval_rate" in payload["delta"]

    after = client.get(f"/api/v1/policy-drafts/{draft['id']}").json()
    assert after["revision"] == before["revision"]
