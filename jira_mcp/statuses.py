"""
Project Status Tool (spec §2.6)

list_statuses(project_key): statuses per issue type from
GET /rest/api/3/project/{key}/statuses, plus the de-duplicated union
(BOARDS-SPEC check 1: every status mapped to a board column).

Lives in its own module per the repo pattern (new capability = new file).
"""

from typing import Any

from jira_mcp import retry
from jira_mcp.jira_client import JiraClient


def _list_statuses(client: JiraClient, project_key: str) -> dict[str, Any]:
    r = retry.request(client, "GET", f"/rest/api/3/project/{project_key}/statuses")
    if r.status_code == 404:
        raise ValueError(f"project {project_key}: not found")
    r.raise_for_status()
    by_type, union = [], {}
    for t in r.json():
        sts = []
        for s in t.get("statuses", []):
            rec = {"id": s["id"], "name": s["name"],
                   "category": (s.get("statusCategory") or {}).get("key")}
            sts.append(rec)
            union.setdefault(s["id"], rec)
        by_type.append({"issue_type": t.get("name"), "issue_type_id": t.get("id"),
                        "subtask": t.get("subtask", False), "statuses": sts})
    return {"project": project_key, "by_issue_type": by_type,
            "statuses": sorted(union.values(), key=lambda s: s["name"].lower())}


def register(mcp: Any, get_client) -> None:
    """Register list_statuses with the FastMCP app."""

    @mcp.tool()
    def list_statuses(project_key: str) -> dict[str, Any]:
        """
        Statuses of a project: per issue type (id, name, category) and the de-duplicated
        union. Use to check that every status is mapped to a board column.
        """
        return _list_statuses(get_client(), project_key)
