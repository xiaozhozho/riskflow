"""Strategy library, versioning, and sharing tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from riskflow.interfaces.api.main import create_app


def _admin_client(tmp_path, monkeypatch) -> tuple[TestClient, dict]:
    monkeypatch.setenv("RISKFLOW_ADMIN_PASSWORD", "Riskflow123")
    app = create_app(tmp_path / "strategies.db", "data/risk_test_wide.db")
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


def _first_draft(client: TestClient) -> dict:
    summary = client.get("/api/v1/policy-drafts").json()["drafts"][0]
    return client.get(f"/api/v1/policy-drafts/{summary['id']}").json()


def test_create_strategy_and_immutable_versions(tmp_path, monkeypatch) -> None:
    client, _ = _admin_client(tmp_path, monkeypatch)
    draft = _first_draft(client)

    created = client.post(
        "/api/v1/strategies",
        json={
            "draft_id": draft["id"],
            "revision": draft["revision"],
            "name": "A卡准入策略",
            "description": "第一版",
            "version": "1.0.0",
            "in_library": True,
            "visibility": "private",
        },
    )
    assert created.status_code == 201, created.text
    strategy = created.json()
    old_version = strategy["current_version"]
    assert strategy["in_library"] is True
    assert strategy["owner"]["role"] == "admin"

    update = client.put(
        f"/api/v1/policy-drafts/{draft['id']}",
        json={
            "revision": draft["revision"],
            "name": draft["name"],
            "version": "1.0.1",
            "min_sample": draft["min_sample"],
            "nodes": draft["nodes"],
        },
    )
    assert update.status_code == 200
    new_revision = update.json()["revision"]
    version_response = client.post(
        f"/api/v1/strategies/{strategy['id']}/versions",
        json={
            "draft_id": draft["id"],
            "revision": new_revision,
            "version": "1.0.1",
        },
    )
    assert version_response.status_code == 201, version_response.text
    versions = client.get(f"/api/v1/strategies/{strategy['id']}/versions").json()["versions"]
    first = next(item for item in versions if item["version"] == "1.0.0")
    assert first["id"] == old_version["id"]
    assert first["spec_hash"] == old_version["spec_hash"]


def test_shared_strategy_is_visible_but_not_editable(tmp_path, monkeypatch) -> None:
    admin, _ = _admin_client(tmp_path, monkeypatch)
    business = _business_client(admin, admin.app)
    draft = _first_draft(admin)
    strategy = admin.post(
        "/api/v1/strategies",
        json={
            "draft_id": draft["id"],
            "revision": draft["revision"],
            "name": "共享策略",
            "version": "1.0.0",
            "in_library": True,
            "visibility": "shared",
        },
    ).json()

    shared = business.get(
        "/api/v1/strategies",
        params={"scope": "shared"},
    ).json()["strategies"]
    assert [item["id"] for item in shared] == [strategy["id"]]
    denied = business.patch(
        f"/api/v1/strategies/{strategy['id']}",
        json={"name": "hacked"},
    )
    assert denied.status_code == 403


def test_library_and_private_scope(tmp_path, monkeypatch) -> None:
    admin, _ = _admin_client(tmp_path, monkeypatch)
    business = _business_client(admin, admin.app)
    draft = _first_draft(admin)

    library = admin.post(
        "/api/v1/strategies",
        json={
            "draft_id": draft["id"],
            "revision": draft["revision"],
            "name": "库内策略",
            "version": "1.0.0",
            "in_library": True,
            "visibility": "shared",
        },
    ).json()
    personal = admin.post(
        "/api/v1/strategies",
        json={
            "draft_id": draft["id"],
            "revision": draft["revision"],
            "name": "个人策略",
            "version": "1.0.0",
            "in_library": False,
            "visibility": "private",
        },
    ).json()

    mine = admin.get("/api/v1/strategies", params={"scope": "mine"}).json()["strategies"]
    library_items = admin.get(
        "/api/v1/strategies",
        params={"scope": "library"},
    ).json()["strategies"]
    business_mine = business.get(
        "/api/v1/strategies",
        params={"scope": "mine"},
    ).json()["strategies"]
    assert {item["id"] for item in mine} == {library["id"], personal["id"]}
    assert [item["id"] for item in library_items] == [library["id"]]
    assert business_mine == []


def test_business_user_can_open_own_strategy(tmp_path, monkeypatch) -> None:
    """A non-admin owner can read the strategy they just created."""
    admin, _ = _admin_client(tmp_path, monkeypatch)
    business = _business_client(admin, admin.app)
    draft = business.post(
        "/api/v1/policy-drafts",
        json={
            "name": "业务员自建策略",
            "version": "1.0.0",
            "nodes": [
                {
                    "id": "score_block",
                    "parent_id": None,
                    "order": 10,
                    "node_type": "block",
                    "tag": "评分拒绝",
                    "condition": {
                        "field": "pboc_credit_score",
                        "operator": "lt",
                        "value": 600,
                    },
                }
            ],
        },
    ).json()
    created = business.post(
        "/api/v1/strategies",
        json={
            "draft_id": draft["id"],
            "revision": draft["revision"],
            "name": "业务员自建策略",
            "version": "1.0.0",
            "in_library": True,
            "visibility": "private",
        },
    )
    assert created.status_code == 201, created.text
    strategy_id = created.json()["id"]

    read_back = business.get(f"/api/v1/strategies/{strategy_id}")
    assert read_back.status_code == 200, read_back.text
    assert read_back.json()["owner_user_id"] == created.json()["owner_user_id"]


def test_draft_rejects_children_under_accept_or_manual(tmp_path, monkeypatch) -> None:
    """Leaf-only node types cannot be persisted with child nodes."""
    client, _ = _admin_client(tmp_path, monkeypatch)
    invalid = client.post(
        "/api/v1/policy-drafts",
        json={
            "name": "非法叶节点结构",
            "version": "1.0.0",
            "nodes": [
                {
                    "id": "accept_parent",
                    "parent_id": None,
                    "order": 10,
                    "node_type": "accept",
                    "tag": "接受",
                    "condition": {"field": "score", "operator": "ge", "value": 0},
                },
                {
                    "id": "child_block",
                    "parent_id": "accept_parent",
                    "order": 10,
                    "node_type": "block",
                    "tag": "子规则",
                    "condition": {"field": "score", "operator": "lt", "value": 0},
                },
            ],
        },
    )

    assert invalid.status_code == 422, invalid.text
    assert "ACCEPT/MANUAL" in invalid.text

    has_successor = client.post(
        "/api/v1/policy-drafts",
        json={
            "name": "非法叶节点后继",
            "version": "1.0.0",
            "nodes": [
                {
                    "id": "manual_first",
                    "parent_id": None,
                    "order": 10,
                    "node_type": "manual",
                    "tag": "人工",
                    "condition": {"field": "score", "operator": "ge", "value": 0},
                },
                {
                    "id": "block_after",
                    "parent_id": None,
                    "order": 20,
                    "node_type": "block",
                    "tag": "后续阻断",
                    "condition": {"field": "score", "operator": "lt", "value": 0},
                },
            ],
        },
    )
    assert has_successor.status_code == 422, has_successor.text
    assert "next_id" in has_successor.text

    valid = client.post(
        "/api/v1/policy-drafts",
        json={
            "name": "合法父子结构",
            "version": "1.0.0",
            "nodes": [
                {
                    "id": "block_parent",
                    "parent_id": None,
                    "order": 10,
                    "node_type": "block",
                    "tag": "阻断",
                    "condition": {"field": "score", "operator": "ge", "value": 0},
                },
                {
                    "id": "child_manual",
                    "parent_id": "block_parent",
                    "order": 10,
                    "node_type": "manual",
                    "tag": "人工",
                    "condition": {"field": "score", "operator": "lt", "value": 0},
                },
            ],
        },
    )
    assert valid.status_code == 201, valid.text
    draft = valid.json()
    nodes = draft["nodes"]
    nodes[0]["node_type"] = "manual"
    updated = client.put(
        f"/api/v1/policy-drafts/{draft['id']}",
        json={
            "revision": draft["revision"],
            "name": draft["name"],
            "version": draft["version"],
            "min_sample": draft["min_sample"],
            "nodes": nodes,
        },
    )
    assert updated.status_code == 409, updated.text
    assert "ACCEPT/MANUAL" in updated.text
