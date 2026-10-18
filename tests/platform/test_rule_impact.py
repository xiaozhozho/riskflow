"""Rule-library impact preview tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from riskflow.interfaces.api.main import create_app


def _admin_client(tmp_path, monkeypatch) -> TestClient:
    monkeypatch.setenv("RISKFLOW_ADMIN_PASSWORD", "Riskflow123")
    app = create_app(tmp_path / "rule_impact.db", "data/risk_test_wide.db")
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


def test_rule_impact_previews_hit_rate_and_draft_overlap(tmp_path, monkeypatch) -> None:
    client = _admin_client(tmp_path, monkeypatch)
    draft_summary = client.get("/api/v1/policy-drafts").json()["drafts"][0]
    draft = client.get(f"/api/v1/policy-drafts/{draft_summary['id']}").json()
    rule = client.post(
        "/api/v1/rules",
        json={
            "name": "高负债规则",
            "description": "用于影响预览",
            "category": "准入",
            "action": "reject",
            "condition": {
                "field": "debt_service_ratio",
                "operator": "gt",
                "value": 0.5,
            },
            "expr": None,
            "reason_code": "R_DTI",
            "tags": [],
            "visibility": "private",
        },
    )
    assert rule.status_code == 201, rule.text

    response = client.post(
        f"/api/v1/rules/{rule.json()['id']}/impact",
        json={
            "dataset_id": "risk_test_wide",
            "split": "oot",
            "draft_id": draft["id"],
        },
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["matched_total"] > 0
    assert 0.0 <= payload["matched_rate"] <= 1.0
    assert payload["bad_capture"] >= 0.0
    assert payload["draft_overlap"]["overlap_count"] >= 0
