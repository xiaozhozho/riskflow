"""Managed dataset upload and sharing API tests."""

from __future__ import annotations

import io
import sqlite3

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from riskflow.interfaces.api.main import create_app


def _frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Y": [0, 1, 0, 1, 0, 0],
            "score": [620, 480, 700, 510, 590, 650],
            "application_date": pd.date_range("2024-01-01", periods=6),
        }
    )


def _admin_client(tmp_path, monkeypatch) -> tuple[TestClient, dict]:
    monkeypatch.setenv("RISKFLOW_ADMIN_PASSWORD", "Riskflow123")
    app = create_app(tmp_path / "datasets.db", "data/risk_test_wide.db")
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


def _business_client(admin: TestClient, app, username: str = "analyst") -> TestClient:
    admin.post(
        "/api/v1/users",
        json={
            "username": username,
            "display_name": username,
            "role": "business",
            "temporary_password": "Analyst12345",
        },
    )
    client = TestClient(app)
    client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": "Analyst12345"},
    )
    client.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": "Analyst12345",
            "new_password": "Analyst67890",
        },
    )
    return client


def _csv_bytes() -> bytes:
    return _frame().to_csv(index=False).encode("utf-8")


def test_upload_csv_and_read_preview_fields_quality(tmp_path, monkeypatch) -> None:
    client, _ = _admin_client(tmp_path, monkeypatch)

    response = client.post(
        "/api/v1/datasets",
        data={"name": "测试宽表", "visibility": "private"},
        files={"file": ("risk.csv", _csv_bytes(), "text/csv")},
    )

    assert response.status_code == 201, response.text
    dataset = response.json()
    assert dataset["status"] == "ready"
    assert dataset["row_count"] == 6
    assert dataset["format"] == "csv"
    detail = client.get(f"/api/v1/datasets/{dataset['id']}").json()
    assert detail["profile"]["rows"] == 6
    preview = client.get(f"/api/v1/datasets/{dataset['id']}/preview").json()
    assert preview["rows"][0]["Y"] in {0, 1}
    fields = client.get(f"/api/v1/datasets/{dataset['id']}/fields").json()["fields"]
    assert any(field["name"] == "Y" and not field["is_risk_feature"] for field in fields)
    quality = client.get(f"/api/v1/datasets/{dataset['id']}/quality").json()
    assert quality["bad"] == 2


@pytest.mark.parametrize("format_name", ["csv", "excel", "pickle", "sqlite"])
def test_all_four_formats_upload_through_same_endpoint(tmp_path, monkeypatch, format_name) -> None:
    client, _ = _admin_client(tmp_path, monkeypatch)
    frame = _frame()
    if format_name == "csv":
        filename = "risk.csv"
        payload = frame.to_csv(index=False).encode()
        content_type = "text/csv"
    elif format_name == "excel":
        filename = "risk.xlsx"
        buffer = io.BytesIO()
        frame.to_excel(buffer, index=False, sheet_name="data")
        payload = buffer.getvalue()
        content_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    elif format_name == "pickle":
        filename = "risk.pkl"
        buffer = io.BytesIO()
        frame.to_pickle(buffer)
        payload = buffer.getvalue()
        content_type = "application/octet-stream"
    else:
        filename = "risk.db"
        db_path = tmp_path / "source.db"
        with sqlite3.connect(db_path) as conn:
            frame.to_sql("dataset_data", conn, index=False)
        payload = db_path.read_bytes()
        content_type = "application/octet-stream"

    response = client.post(
        "/api/v1/datasets",
        data={"name": format_name, "source_name": "data" if format_name == "excel" else ""},
        files={"file": (filename, payload, content_type)},
    )
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "ready"


def test_shared_dataset_is_visible_but_not_editable(tmp_path, monkeypatch) -> None:
    admin, _ = _admin_client(tmp_path, monkeypatch)
    business = _business_client(admin, admin.app)
    created = admin.post(
        "/api/v1/datasets",
        data={"name": "共享宽表", "visibility": "shared"},
        files={"file": ("risk.csv", _csv_bytes(), "text/csv")},
    ).json()

    visible = business.get(f"/api/v1/datasets/{created['id']}")
    denied = business.patch(
        f"/api/v1/datasets/{created['id']}",
        json={"name": "hacked"},
    )
    assert visible.status_code == 200
    assert denied.status_code == 403


def test_delete_dataset_is_soft_and_removes_from_default_list(tmp_path, monkeypatch) -> None:
    client, _ = _admin_client(tmp_path, monkeypatch)
    created = client.post(
        "/api/v1/datasets",
        data={"name": "待删除"},
        files={"file": ("risk.csv", _csv_bytes(), "text/csv")},
    ).json()

    deleted = client.delete(f"/api/v1/datasets/{created['id']}")

    assert deleted.status_code == 200
    assert deleted.json()["status"] == "deleted"
    assert client.get(f"/api/v1/datasets/{created['id']}").status_code == 404
