"""Side-by-side immutable strategy version comparison tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from riskflow.interfaces.api.main import create_app


def _admin_client(tmp_path, monkeypatch) -> TestClient:
    monkeypatch.setenv("RISKFLOW_ADMIN_PASSWORD", "Riskflow123")
    app = create_app(tmp_path / "version_compare.db", "data/risk_test_wide.db")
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


def test_compare_versions_returns_metric_delta_and_rule_diff(tmp_path, monkeypatch) -> None:
    client = _admin_client(tmp_path, monkeypatch)
    draft_summary = client.get("/api/v1/policy-drafts").json()["drafts"][0]
    draft = client.get(f"/api/v1/policy-drafts/{draft_summary['id']}").json()
    strategy = client.post(
        "/api/v1/strategies",
        json={
            "draft_id": draft["id"],
            "revision": draft["revision"],
            "name": "版本对比策略",
            "version": "1.0.0",
        },
    ).json()
    base_version = strategy["current_version"]

    nodes = [
        *draft["nodes"],
        {
            "id": "compare_high_dti",
            "parent_id": None,
            "order": 65,
            "action": "reject",
            "tag": "高负债对比规则",
            "condition": {
                "field": "debt_service_ratio",
                "operator": "gt",
                "value": 0.5,
            },
            "expr": None,
            "reason_code": "R_COMPARE_DTI",
            "owner": "test",
            "note": "",
        },
    ]
    updated = client.put(
        f"/api/v1/policy-drafts/{draft['id']}",
        json={
            "revision": draft["revision"],
            "name": draft["name"],
            "version": "1.0.1",
            "min_sample": draft["min_sample"],
            "nodes": nodes,
        },
    )
    assert updated.status_code == 200, updated.text
    candidate_version = client.post(
        f"/api/v1/strategies/{strategy['id']}/versions",
        json={
            "draft_id": draft["id"],
            "revision": updated.json()["revision"],
            "version": "1.0.1",
        },
    ).json()

    compared = client.post(
        f"/api/v1/strategies/{strategy['id']}/compare",
        json={
            "base_version_id": base_version["id"],
            "candidate_version_id": candidate_version["id"],
            "dataset_id": "risk_test_wide",
            "split": "oot",
        },
    )

    assert compared.status_code == 200, compared.text
    payload = compared.json()
    assert payload["base_version"]["id"] == base_version["id"]
    assert payload["candidate_version"]["id"] == candidate_version["id"]
    assert "compare_high_dti" in {item["node_id"] for item in payload["rule_diff"]["added"]}
    assert set(payload["metrics"]["delta"]) >= {
        "approval_rate",
        "bad_capture",
        "remaining_bad_rate",
        "risk_reduction",
    }
    assert payload["decision_shift"]["candidate_minus_base"]
