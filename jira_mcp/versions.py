"""
create_version (handoff 2026-12-09_1507 row 36). Setting a fix version on issues is bulk_update(fields={"Fix versions":
"<name>"}) (or update_issue): the value is matched against the project's versions like any allowed value. Note that
Fix versions is a list and a write replaces it.

Lives in its own module per ~/dev/_claude/rules/mcp-source.md (new capability = new file).
"""

import datetime as dt
from typing import Any, Optional

from jira_mcp import resolve
from jira_mcp.admin import _check, _preview
from jira_mcp.jira_client import JiraClient


def _versions(client: JiraClient, project: str) -> list[dict[str, Any]]:
    r = client._request("GET", f"/rest/api/3/project/{project}/versions")
    _check(r, f"project {project}")
    return [{"id": v["id"], "name": v["name"], "released": v.get("released", False), "archived": v.get("archived", False),
             "release_date": v.get("releaseDate")} for v in r.json()]


def _create_version(client: JiraClient, project: str, name: str, release_date: Optional[str],
                    description: Optional[str], confirm: bool) -> dict[str, Any]:
    project, name = project.strip().upper(), (name or "").strip()
    if not name:
        raise ValueError("name is empty")
    if release_date:
        try:
            dt.date.fromisoformat(release_date)
        except ValueError:
            raise ValueError(f"release_date must be YYYY-MM-DD, got {release_date!r}") from None
    have = _versions(client, project)
    dup = [v for v in have if v["name"].casefold() == name.casefold()]
    if dup:
        raise ValueError(f"{project} already has version '{dup[0]['name']}' ({dup[0]['id']})")
    r = client._request("GET", f"/rest/api/3/project/{project}")
    _check(r, f"project {project}")
    body = {"projectId": int(r.json()["id"]), "name": name}
    if release_date:
        body["releaseDate"] = release_date
    if description:
        body["description"] = description
    out = {"project": project, "name": name, "release_date": release_date, "description": description or "",
           "existing": [v["name"] for v in have]}
    if not confirm:
        return _preview(**out)
    r = client._request("POST", "/rest/api/3/version", json_data=body)
    _check(r, f"create version {name}")
    resolve.invalidate(client)  # LG-0757: Fix versions allowed values are cached 10 min
    vid = r.json().get("id")
    ok = any(v["id"] == vid for v in _versions(client, project))
    return dict(out, result="created" if ok else "not_applied", version_id=vid,
                then='bulk_update(keys=[...], fields={"Fix versions": "%s"})' % name)


def register(mcp: Any, get_client) -> None:
    """Register create_version with the FastMCP app."""

    @mcp.tool()
    def create_version(project: str, name: str, release_date: Optional[str] = None, description: Optional[str] = None,
                       confirm: bool = False) -> dict[str, Any]:
        """
        Create a version (fix version) in a project. Refused if the name exists (any case). release_date YYYY-MM-DD.
        Preview (with the existing versions) by default; confirm=True creates and reads back. Then set it on issues
        with bulk_update(fields={"Fix versions": "<name>"}) (a write replaces the issue's whole Fix versions list).
        """
        return _create_version(get_client(), project, name, release_date, description, confirm)
