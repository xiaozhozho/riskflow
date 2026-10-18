"""Report snapshots, exports, comments, and schedules."""

from __future__ import annotations

import time

from fastapi.testclient import TestClient

from riskflow.interfaces.api.main import create_app


def _admin_client(tmp_path, monkeypatch) -> TestClient:
    monkeypatch.setenv("RISKFLOW_ADMIN_PASSWORD", "Riskflow123")
    app = create_app(tmp_path / "report_center.db", "data/risk_test_wide.db")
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


def _wait_for_run(client: TestClient, run_id: str) -> dict:
    for _ in range(200):
        run = client.get(f"/api/v1/backtests/{run_id}").json()
        if run["status"] in {"COMPLETED", "FAILED"}:
            return run
        time.sleep(0.05)
    raise AssertionError("backtest did not finish")


def test_report_center_snapshot_export_comment_and_schedule(tmp_path, monkeypatch) -> None:
    client = _admin_client(tmp_path, monkeypatch)
    draft_summary = client.get("/api/v1/policy-drafts").json()["drafts"][0]
    draft = client.get(f"/api/v1/policy-drafts/{draft_summary['id']}").json()
    submitted = client.post(
        "/api/v1/backtests",
        json={
            "draft_id": draft["id"],
            "revision": draft["revision"],
            "sample_id": "risk_test_wide",
            "split": "oot",
        },
    )
    run = _wait_for_run(client, submitted.json()["id"])

    created = client.post(
        "/api/v1/reports",
        json={
            "run_id": run["id"],
            "title": "OOT 策略评审报告",
            "template": "review",
            "visibility": "shared",
        },
    )
    assert created.status_code == 201, created.text
    report = created.json()
    assert report["run_id"] == run["id"]
    assert report["template"] == "review"
    assert report["version_snapshot"]["sample_sha256"]

    listed = client.get("/api/v1/reports").json()["reports"]
    assert listed[0]["id"] == report["id"]

    html = client.get(f"/api/v1/reports/{report['id']}/html")
    assert html.status_code == 200
    assert "95% CI" in html.text

    excel = client.get(f"/api/v1/reports/{report['id']}/excel")
    assert excel.status_code == 200
    assert excel.content[:2] == b"PK"

    pdf = client.get(f"/api/v1/reports/{report['id']}/pdf")
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF")

    comment = client.post(
        f"/api/v1/reports/{report['id']}/comments",
        json={"content": "复核通过，建议补充投产后监控。"},
    )
    assert comment.status_code == 201, comment.text
    comments = client.get(f"/api/v1/reports/{report['id']}/comments").json()["comments"]
    assert comments[0]["content"].startswith("复核通过")

    schedule = client.post(
        "/api/v1/reports/schedules",
        json={
            "report_id": report["id"],
            "name": "策略月度复盘",
            "cadence": "monthly",
            "recipients": ["risk-review@example.com"],
        },
    )
    assert schedule.status_code == 201, schedule.text
    schedules = client.get("/api/v1/reports/schedules").json()["schedules"]
    assert schedules[0]["name"] == "策略月度复盘"
