"""
create_component / update_component (handoff 2026-12-09_1805 addendum 2). Set a component on issues with
create_issue / update_issue components=[...] or bulk_update(fields={"Components": [...]}) (a write replaces the list).

Lives in its own module per ~/dev/_claude/rules/mcp-source.md (new capability = new file).
"""

from typing import Any, Optional

from jira_mcp import resolve
from jira_mcp.admin import _check, _preview
from jira_mcp.jira_client import JiraClient


def _components(client: JiraClient, project: str) -> list[dict[str, Any]]:
    r = client._request("GET", f"/rest/api/3/project/{project}/components")
    _check(r, f"project {project}")
    return [{"id": c["id"], "name": c["name"], "description": c.get("description", ""),
             "lead": (c.get("lead") or {}).get("displayName")} for c in r.json()]


def _dup(have: list[dict[str, Any]], name: str, project: str, skip: Optional[str] = None) -> None:
    hit = [c for c in have if c["name"].casefold() == name.casefold() and c["id"] != skip]
    if hit:
        raise ValueError(f"{project} already has component '{hit[0]['name']}' ({hit[0]['id']})")


def _lead(client: JiraClient, lead: str) -> str:
    """Account id from an account id or an exact email / display name (one match only)."""
    r = client._request("GET", "/rest/api/3/user/search", params={"query": lead})
    _check(r, f"user {lead}")
    users = [u for u in r.json() if u.get("accountType") == "atlassian"]
    exact = [u for u in users if lead in (u.get("accountId"), u.get("emailAddress"), u.get("displayName"))]
    if len(exact) == 1:
        return exact[0]["accountId"]
    raise ValueError(f"lead {lead!r}: {len(exact)} exact matches; pass the account id")


def _create_component(client: JiraClient, project: str, name: str, description: Optional[str], lead: Optional[str],
                      confirm: bool) -> dict[str, Any]:
    project, name = project.strip().upper(), (name or "").strip()
    if not name:
        raise ValueError("name is empty")
    have = _components(client, project)
    _dup(have, name, project)
    body: dict[str, Any] = {"project": project, "name": name}
    if description:
        body["description"] = description
    if lead:
        body["leadAccountId"] = _lead(client, lead)
    out = {"project": project, "name": name, "description": description or "", "lead": lead,
           "existing": [c["name"] for c in have]}
    if not confirm:
        return _preview(**out)
    r = client._request("POST", "/rest/api/3/component", json_data=body)
    _check(r, f"create component {name}")
    resolve.invalidate(client)  # LG-0757: Components allowed values are cached 10 min
    cid = r.json().get("id")
    ok = any(c["id"] == cid and c["name"] == name for c in _components(client, project))
    return dict(out, result="created" if ok else "not_applied", component_id=cid)


def _update_component(client: JiraClient, project: str, component: str, new_name: Optional[str],
                      description: Optional[str], confirm: bool) -> dict[str, Any]:
    project = project.strip().upper()
    have = _components(client, project)
    hit = [c for c in have if c["id"] == str(component).strip() or c["name"].casefold() == str(component).strip().casefold()]
    if not hit:
        raise ValueError(f"{project} has no component {component!r}; components: {[c['name'] for c in have]}")
    c = hit[0]
    body: dict[str, Any] = {}
    if new_name is not None and new_name.strip() and new_name.strip() != c["name"]:
        _dup(have, new_name.strip(), project, skip=c["id"])
        body["name"] = new_name.strip()
    if description is not None and description != c["description"]:
        body["description"] = description
    if not body:
        raise ValueError("nothing to change (give new_name and/or description)")
    out = {"project": project, "component_id": c["id"], "name": c["name"], "changes": body}
    if not confirm:
        return _preview(**out)
    r = client._request("PUT", f"/rest/api/3/component/{c['id']}", json_data=body)
    _check(r, f"update component {c['name']}")
    resolve.invalidate(client)  # LG-0757
    back = next((x for x in _components(client, project) if x["id"] == c["id"]), {})
    ok = all(back.get(k) == v for k, v in body.items())
    return dict(out, result="updated" if ok else "not_applied", read_back=back)


def register(mcp: Any, get_client) -> None:
    """Register create_component / update_component with the FastMCP app."""

    @mcp.tool()
    def create_component(project: str, name: str, description: Optional[str] = None, lead: Optional[str] = None,
                         confirm: bool = False) -> dict[str, Any]:
        """
        Create a component in a project. Refused if the name exists (any case). lead = account id, or an exact
        email / display name. Preview (with the existing components) by default; confirm=True creates and reads
        back. Then set it on issues with update_issue(components=[...]) (a write replaces the list).
        """
        return _create_component(get_client(), project, name, description, lead, confirm)

    @mcp.tool()
    def update_component(project: str, component: str, new_name: Optional[str] = None,
                         description: Optional[str] = None, confirm: bool = False) -> dict[str, Any]:
        """
        Rename a component and/or change its description (component = name, any case, or id). A rename to an
        existing name is refused. Issues keep the component (same id). Preview by default; confirm=True applies.
        """
        return _update_component(get_client(), project, component, new_name, description, confirm)
