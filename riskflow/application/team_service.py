"""Team creation, membership, and access orchestration."""

from __future__ import annotations

from typing import Any

from riskflow.adapters.persistence.identity_store import IdentityStore
from riskflow.adapters.persistence.team_store import TeamStore


class TeamService:
    """Manage local organization teams and their members."""

    def __init__(self, teams: TeamStore, identity: IdentityStore) -> None:
        self.teams = teams
        self.identity = identity

    def create(
        self,
        *,
        user: dict[str, Any],
        name: str,
        description: str = "",
    ) -> dict[str, Any]:
        if user["role"] != "admin" and user["role"] != "business":
            raise PermissionError("Team creation is not allowed")
        if not name.strip():
            raise ValueError("Team name is required")
        return self.teams.create(
            name=name,
            description=description,
            owner_user_id=user["id"],
        )

    def list(self, user: dict[str, Any]) -> list[dict[str, Any]]:
        if user["role"] == "admin":
            return self.teams.list_all()
        team_ids = self.teams.team_ids_for_user(user["id"])
        return [team for team in self.teams.list_all() if team["id"] in team_ids]

    def get(self, user: dict[str, Any], team_id: str) -> dict[str, Any]:
        team = self.teams.get(team_id)
        if user["role"] != "admin" and team_id not in self.teams.team_ids_for_user(user["id"]):
            raise PermissionError("Team is not visible")
        return {**team, "members": self.teams.members(team_id)}

    def add_member(
        self,
        *,
        user: dict[str, Any],
        team_id: str,
        member_user_id: str,
    ) -> dict[str, Any]:
        team = self.teams.get(team_id)
        _require_team_manager(user, team)
        self.identity.get_user_by_id(member_user_id)
        self.teams.add_member(team_id, member_user_id)
        return self.teams.get(team_id)

    def remove_member(
        self,
        *,
        user: dict[str, Any],
        team_id: str,
        member_user_id: str,
    ) -> dict[str, Any]:
        team = self.teams.get(team_id)
        _require_team_manager(user, team)
        self.teams.remove_member(team_id, member_user_id)
        return self.teams.get(team_id)


def _require_team_manager(user: dict[str, Any], team: dict[str, Any]) -> None:
    if user["role"] != "admin" and team["owner_user_id"] != user["id"]:
        raise PermissionError("Only the team owner can manage membership")
