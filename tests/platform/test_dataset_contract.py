"""Dataset contract, field mapping, and preview masking tests."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from riskflow.interfaces.api.main import create_app


def _admin_client(tmp_path, monkeypatch) -> TestClient:
    monkeypatch.setenv("RISKFLOW_ADMIN_PASSWORD", "Riskflow123")
    app = create_app(tmp_path / "dataset_contract.db", "data/risk_test_wide.db")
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


def _business_client(admin: TestClient) -> TestClient:
    created = admin.post(
        "/api/v1/users",
        json={
            "username": "analyst",
            "display_name": "策略分析员",
            "role": "business",
            "temporary_password": "Analyst12345",
        },
    )
    assert created.status_code == 201, created.text
    client = TestClient(admin.app)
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


def _upload_mapped_dataset(client: TestClient, visibility: str = "private") -> dict:
    csv = (
        "bad_flag,cust_no,apply_dt,mobile,score\n"
        "1,C001,2024-01-01,13812345678,650\n"
        "0,C002,2024-02-01,13987654321,720\n"
    )
    response = client.post(
        "/api/v1/datasets",
        files={"file": ("mapped.csv", csv.encode("utf-8"), "text/csv")},
        data={
            "name": "映射宽表",
            "visibility": visibility,
            "field_mapping": json.dumps(
                {
                    "target": "bad_flag",
                    "key": "cust_no",
                    "application_date": "apply_dt",
                }
            ),
            "sensitive_columns": json.dumps(["mobile"]),
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_dataset_upload_accepts_field_mapping_and_requires_confirmation(
    tmp_path, monkeypatch
) -> None:
    client = _admin_client(tmp_path, monkeypatch)
    dataset = _upload_mapped_dataset(client)

    assert dataset["contract_status"] == "draft"
    assert dataset["field_mapping"]["target"] == "bad_flag"
    assert dataset["field_mapping"]["key"] == "cust_no"
    assert set(dataset["profile"]["auto_generated"]) == {"sample_split", "vintage_month"}
    assert set(dataset["label_spec"]) >= {
        "target_column",
        "definition",
        "performance_window_months",
        "dpd_threshold",
    }

    confirmed = client.patch(
        f"/api/v1/datasets/{dataset['id']}",
        json={
            "label_spec": {
                "target_column": "Y",
                "definition": "Y=1：6 个月内逾期 1 期及以上",
                "performance_window_months": 6,
                "dpd_threshold": 1,
            },
            "confirm_contract": True,
        },
    )
    assert confirmed.status_code == 200, confirmed.text
    payload = confirmed.json()
    assert payload["contract_status"] == "confirmed"
    assert payload["label_spec"]["performance_window_months"] == 6
    assert payload["contract_confirmed_at"]


def test_dataset_preview_masks_configured_and_sensitive_columns(tmp_path, monkeypatch) -> None:
    admin = _admin_client(tmp_path, monkeypatch)
    business = _business_client(admin)
    dataset = _upload_mapped_dataset(admin, visibility="shared")

    preview = business.get(f"/api/v1/datasets/{dataset['id']}/preview")
    assert preview.status_code == 200, preview.text
    row = preview.json()["rows"][0]
    assert row["customer_id"] == "C001"
    assert row["mobile"] != "13812345678"
    assert "*" in str(row["mobile"])


def test_unconfirmed_dataset_cannot_be_used_for_strategy_backtest(tmp_path, monkeypatch) -> None:
    client = _admin_client(tmp_path, monkeypatch)
    dataset = _upload_mapped_dataset(client)
    draft_summary = client.get("/api/v1/policy-drafts").json()["drafts"][0]
    draft = client.get(f"/api/v1/policy-drafts/{draft_summary['id']}").json()
    strategy = client.post(
        "/api/v1/strategies",
        json={
            "draft_id": draft["id"],
            "revision": draft["revision"],
            "name": "数据口径门禁策略",
            "version": "1.0.0",
        },
    ).json()

    blocked = client.post(
        f"/api/v1/strategies/{strategy['id']}/backtests",
        json={"dataset_id": dataset["id"], "split": "all"},
    )
    assert blocked.status_code == 409
    assert "口径" in blocked.json()["detail"]

    client.patch(
        f"/api/v1/datasets/{dataset['id']}",
        json={"confirm_contract": True},
    )
    allowed = client.post(
        f"/api/v1/strategies/{strategy['id']}/backtests",
        json={"dataset_id": dataset["id"], "split": "all"},
    )
    assert allowed.status_code == 202, allowed.text
