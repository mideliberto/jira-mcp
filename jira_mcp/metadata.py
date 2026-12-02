"""
Site Metadata Tools (read-only)

list_projects, list_issue_types, list_fields, get_create_fields.
Used to discover project styles (company- vs team-managed), issue type IDs and
custom-field IDs after configuration, so field_mappings.py can be filled in.

Lives in its own module per ~/dev/_claude/rules/mcp-source.md
(new capability = new file).
"""

from typing import Any, Optional

from jira_mcp.jira_client import JiraClient


def _check(response, what: str) -> None:
    if response.status_code == 404:
        raise ValueError(f"{what}: not found")
    if response.status_code == 400:
        raise ValueError(f"{what} failed: {response.json()}")
    response.raise_for_status()


def _list_projects(client: JiraClient) -> list[dict[str, Any]]:
    out, start = [], 0
    while True:
        r = client._request("GET", "/rest/api/3/project/search",
                            params={"startAt": start, "maxResults": 50, "expand": "issueTypes,lead"})
        _check(r, "list projects")
        d = r.json()
        for p in d.get("values", []):
            out.append({"key": p["key"], "name": p["name"], "id": p["id"],
                        "type": p.get("projectTypeKey"), "style": p.get("style"),
                        "company_managed": p.get("style") == "classic",
                        "lead": (p.get("lead") or {}).get("displayName"),
                        "issue_types": [t["name"] for t in p.get("issueTypes", [])]})
        if d.get("isLast", True):
            return out
        start += 50


def _list_issue_types(client: JiraClient, project_key: Optional[str]) -> list[dict[str, Any]]:
    if project_key:
        r = client._request("GET", f"/rest/api/3/project/{project_key}")
        _check(r, f"project {project_key}")
        types = r.json().get("issueTypes", [])
    else:
        r = client._request("GET", "/rest/api/3/issuetype")
        _check(r, "list issue types")
        types = r.json()
    return [{"id": t["id"], "name": t["name"], "subtask": t.get("subtask", False),
             "hierarchy_level": t.get("hierarchyLevel"),
             "scope_project": ((t.get("scope") or {}).get("project") or {}).get("id")} for t in types]


def _list_fields(client: JiraClient, custom_only: bool, name_contains: Optional[str]) -> list[dict[str, Any]]:
    r = client._request("GET", "/rest/api/3/field")
    _check(r, "list fields")
    out = []
    for f in r.json():
        if custom_only and not f.get("custom"):
            continue
        if name_contains and name_contains.lower() not in f["name"].lower():
            continue
        out.append({"id": f["id"], "name": f["name"], "custom": f.get("custom", False),
                    "type": (f.get("schema") or {}).get("type"),
                    "custom_type": (f.get("schema") or {}).get("custom")})
    return out


def _get_create_fields(client: JiraClient, project_key: str, issue_type_id: str) -> list[dict[str, Any]]:
    out, start = [], 0
    while True:
        r = client._request("GET", f"/rest/api/3/issue/createmeta/{project_key}/issuetypes/{issue_type_id}",
                            params={"startAt": start, "maxResults": 50})
        _check(r, f"create fields {project_key}/{issue_type_id}")
        d = r.json()
        for f in d.get("fields", d.get("values", [])):
            out.append({"id": f["fieldId"], "name": f["name"], "required": f.get("required", False),
                        "type": (f.get("schema") or {}).get("type"),
                        "allowed_values": [v.get("value") or v.get("name") for v in f.get("allowedValues", [])][:50]})
        if start + 50 >= d.get("total", 0):
            return out
        start += 50


def register(mcp: Any, get_client) -> None:
    """Register the metadata tools with the FastMCP app."""

    @mcp.tool()
    def list_projects() -> list[dict[str, Any]]:
        """
        List projects: key, name, type (software / service_desk / business), style
        (classic = company-managed, next-gen = team-managed), lead and issue type names.
        """
        return _list_projects(get_client())

    @mcp.tool()
    def list_issue_types(project_key: Optional[str] = None) -> list[dict[str, Any]]:
        """
        List issue types (id, name, subtask, hierarchy level). With project_key, only that
        project's types; without it, every type on the site.
        """
        return _list_issue_types(get_client(), project_key)

    @mcp.tool()
    def list_fields(custom_only: bool = True, name_contains: Optional[str] = None) -> list[dict[str, Any]]:
        """
        List fields with their IDs (customfield_NNNNN) and schema types.
        Use to find the ID of a custom field by name, e.g. name_contains="Vault ID".
        """
        return _list_fields(get_client(), custom_only, name_contains)

    @mcp.tool()
    def get_create_fields(project_key: str, issue_type_id: str) -> list[dict[str, Any]]:
        """
        Fields on the create screen for one project + issue type: id, name, required,
        and up to 50 allowed values for selects. Get issue_type_id from list_issue_types.
        """
        return _get_create_fields(get_client(), project_key, issue_type_id)
