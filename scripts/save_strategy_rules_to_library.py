"""Save all nodes from a policy draft into the owned rule library."""

from __future__ import annotations

import argparse
import os

import httpx

DEFAULT_DRAFT_ID = "draft_8d7e3d3599ce"
CATEGORY_BY_TYPE = {
    "accept": "接受规则",
    "block": "拒绝规则",
    "manual": "人工复核",
    "branch": "客群分层",
}


def main() -> None:
    """Synchronize policy nodes into the rule library without duplicates."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--draft-id", default=DEFAULT_DRAFT_ID)
    args = parser.parse_args()

    username = os.getenv("RISKFLOW_USERNAME", "xiaoyuyu")
    password = os.getenv("RISKFLOW_PASSWORD")
    if not password:
        raise SystemExit("Set RISKFLOW_PASSWORD before running this script.")

    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=30.0) as client:
        login = client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": password},
        )
        login.raise_for_status()
        if login.json()["user"]["must_change_password"]:
            raise SystemExit("The user must change the initial password before syncing rules.")

        draft_response = client.get(f"/api/v1/policy-drafts/{args.draft_id}")
        draft_response.raise_for_status()
        draft = draft_response.json()
        existing_response = client.get("/api/v1/rules", params={"scope": "mine"})
        existing_response.raise_for_status()
        existing = existing_response.json()["rules"]
        by_marker = {
            marker: rule
            for rule in existing
            if (marker := _source_marker(rule.get("description", ""))) is not None
        }

        created = 0
        updated = 0
        for node in draft["nodes"]:
            marker = f"[source:{draft['id']}/{node['id']}]"
            payload = {
                "name": node["tag"] or node["id"],
                "description": (
                    f"{marker} 来源策略：{draft['name']}；"
                    f"策略版本：{draft['version']}；策略 revision：{draft['revision']}。"
                ),
                "category": CATEGORY_BY_TYPE.get(node["node_type"], "通用"),
                "node_type": node["node_type"],
                "condition": node["condition"],
                "expr": node["expr"],
                "reason_code": node["reason_code"],
                "tags": [draft["name"], node["node_type"], node["id"]],
                "visibility": "private",
            }
            current = by_marker.get(marker)
            if current:
                response = client.patch(f"/api/v1/rules/{current['id']}", json=payload)
                response.raise_for_status()
                updated += 1
            else:
                response = client.post("/api/v1/rules", json=payload)
                response.raise_for_status()
                created += 1

        synced = client.get("/api/v1/rules", params={"scope": "mine"})
        synced.raise_for_status()
        synced_count = sum(
            _source_marker(rule.get("description", "")) is not None
            for rule in synced.json()["rules"]
        )
        print(f"draft_id={draft['id']}")
        print(f"nodes={len(draft['nodes'])}")
        print(f"created={created} updated={updated} synced={synced_count}")


def _source_marker(description: str) -> str | None:
    """Extract the stable source marker from a rule description."""
    start = description.find("[source:")
    if start < 0:
        return None
    end = description.find("]", start)
    return description[start : end + 1] if end >= 0 else None


if __name__ == "__main__":
    main()
