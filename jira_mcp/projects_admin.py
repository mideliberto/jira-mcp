"""
delete_project (handoff 2026-12-09_1507 row 43; Mike OK'd the tool Wed Dec 9 2026, "go on all"). Moves a project to
Jira's trash (DELETE /rest/api/3/project/{key}?enableUndo=true: restorable from the trash for 60 days, then Jira
deletes it). Refused without an export file (non-empty, under the export root) and without confirm_delete=True; the
preview shows the issue count and boards first. Deleting is Mike's decision: show him the preview.

Lives in its own module per ~/dev/_claude/rules/mcp-source.md (new capability = new file).
"""

import os
from typing import Any, Optional

from jira_mcp.admin import _check
from jira_mcp.jira_client import JiraClient
from jira_mcp.reports import EXPORT_ROOT


def _delete_project(client: JiraClient, key: str, export_path: Optional[str], confirm_delete: bool) -> dict[str, Any]:
    key = key.strip().upper()
    r = client._request("GET", f"/rest/api/3/project/{key}")
    _check(r, f"project {key}")
    p = r.json()
    c = client._request("POST", "/rest/api/3/search/approximate-count", json_data={"jql": f"project = {key}"})
    count = c.json().get("count") if c.status_code == 200 else None
    b = client._request("GET", "/rest/agile/1.0/board", params={"projectKeyOrId": key, "maxResults": 50})
    boards = [{"id": x["id"], "name": x["name"]} for x in (b.json().get("values") or [])] if b.status_code == 200 else []
    out = {"project": key, "name": p.get("name"), "id": p.get("id"), "issues": count, "boards": boards,
           "note": "goes to Jira's trash (restorable 60 days), then Jira deletes it; boards on it stop working"}
    root = os.path.realpath(EXPORT_ROOT)
    ok_export = False
    if export_path:
        ep = os.path.realpath(os.path.join(root, export_path))
        ok_export = os.path.commonpath([root, ep]) == root and os.path.isfile(ep) and os.path.getsize(ep) > 0
        out["export"] = ep if ok_export else f"not found or empty under {EXPORT_ROOT}: {export_path}"
    if not confirm_delete:
        return dict(out, result="preview", note2="preview only; call again with export_path= and confirm_delete=True")
    if not ok_export:
        raise ValueError(f"export first: pass export_path= an existing, non-empty file under {EXPORT_ROOT}")
    r = client._request("DELETE", f"/rest/api/3/project/{key}", params={"enableUndo": "true"})
    if r.status_code not in (200, 202, 204, 303):
        _check(r, f"delete project {key}")
    gone = client._request("GET", f"/rest/api/3/project/{key}").status_code == 404
    return dict(out, result="trashed" if gone else "not_applied")


def register(mcp: Any, get_client) -> None:
    """Register delete_project with the FastMCP app."""

    @mcp.tool()
    def delete_project(key: str, export_path: Optional[str] = None, confirm_delete: bool = False) -> dict[str, Any]:
        """
        Move a project to Jira's trash (restorable 60 days). Preview (name, issue count, boards) by default. Applying
        needs export_path= an existing non-empty export under C:\\data\\exports and confirm_delete=True. Destructive:
        Mike decides; show him the preview.
        """
        return _delete_project(get_client(), key, export_path, confirm_delete)
