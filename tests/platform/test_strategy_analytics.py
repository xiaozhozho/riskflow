"""Strategy version analytics for segments, stability, and economics."""

from __future__ import annotations

from fastapi.testclient import TestClient

from riskflow.interfaces.api.main import create_app


def _admin_client(tmp_path, monkeypatch) -> TestClient:
    monkeypatch.setenv("RISKFLOW_ADMIN_PASSWORD", "Riskflow123")
    app = create_app(tmp_path / "strategy_analytics.db", "data/risk_test_wide.db")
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


def test_version_analytics_returns_segments_psi_and_economics(tmp_path, monkeypatch) -> None:
    client = _admin_client(tmp_path, monkeypatch)
    draft_summary = client.get("/api/v1/policy-drafts").json()["drafts"][0]
    draft = client.get(f"/api/v1/policy-drafts/{draft_summary['id']}").json()
    strategy = client.post(
        "/api/v1/strategies",
        json={
            "draft_id": draft["id"],
            "revision": draft["revision"],
            "name": "分群分析策略",
            "version": "1.0.0",
        },
    ).json()

    response = client.post(
        f"/api/v1/strategies/{strategy['id']}/versions/"
        f"{strategy['current_version']['id']}/analytics",
        json={
            "dataset_id": "risk_test_wide",
            "split": "oot",
            "segment_columns": ["product_type", "channel"],
            "score_columns": ["a_card_score"],
        },
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["summary"]["total"] > 0
    assert payload["segments"]["product_type"]
    assert payload["segments"]["channel"]
    assert payload["psi"][0]["column"] == "a_card_score"
    assert set(payload["manual_sensitivity"]) == {"separate", "approve", "reject"}
    assert payload["economics"]["expected_profit"] is not None
    assert payload["cutoff_curve"]
