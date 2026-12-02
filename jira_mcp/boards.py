"""
Filter and Board Tools

list_filters, create_filter, list_boards, create_board, get_board_configuration.
Used to build the boards in the CMA BOARDS-SPEC (each Kanban board sits on a saved filter).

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


def _list_filters(client: JiraClient, name_contains: Optional[str]) -> list[dict[str, Any]]:
    params: dict[str, Any] = {"maxResults": 100, "expand": "jql"}
    if name_contains:
        params["filterName"] = name_contains
    out: list[dict[str, Any]] = []
    while True:   # page on startAt until isLast (the server may cap maxResults)
        r = client._request("GET", "/rest/api/3/filter/search", params=dict(params, startAt=len(out)))
        _check(r, "list filters")
        d = r.json()
        vals = d.get("values", [])
        out += [{"id": f["id"], "name": f["name"], "jql": f.get("jql")} for f in vals]
        if d.get("isLast", True) or not vals:
            return out


def _create_filter(client: JiraClient, name: str, jql: str, description: Optional[str]) -> dict[str, Any]:
    payload: dict[str, Any] = {"name": name, "jql": jql}
    if description:
        payload["description"] = description
    r = client._request("POST", "/rest/api/3/filter", json_data=payload)
    _check(r, f"create filter {name}")
    d = r.json()
    return {"id": d["id"], "name": d["name"], "jql": d.get("jql")}


def _list_boards(client: JiraClient, project_key: Optional[str]) -> list[dict[str, Any]]:
    params: dict[str, Any] = {"maxResults": 100}
    if project_key:
        params["projectKeyOrId"] = project_key
    out: list[dict[str, Any]] = []
    while True:   # page on startAt until isLast (the agile API caps maxResults at 50)
        r = client._request("GET", "/rest/agile/1.0/board", params=dict(params, startAt=len(out)))
        _check(r, "list boards")
        d = r.json()
        vals = d.get("values", [])
        out += [{"id": b["id"], "name": b["name"], "type": b["type"],
                 "project": (b.get("location") or {}).get("projectKey")} for b in vals]
        if d.get("isLast", True) or not vals:
            return out


def _create_board(client: JiraClient, name: str, filter_id: str, board_type: str,
                  location_project_key: Optional[str]) -> dict[str, Any]:
    payload: dict[str, Any] = {"name": name, "type": board_type, "filterId": int(filter_id)}
    if location_project_key:
        payload["location"] = {"type": "project", "projectKeyOrId": location_project_key}
    r = client._request("POST", "/rest/agile/1.0/board", json_data=payload)
    _check(r, f"create board {name}")
    d = r.json()
    return {"id": d["id"], "name": d["name"], "type": d["type"]}


def _get_board_configuration(client: JiraClient, board_id: str) -> dict[str, Any]:
    r = client._request("GET", f"/rest/agile/1.0/board/{board_id}/configuration")
    _check(r, f"board {board_id}")
    d = r.json()
    return {"id": d["id"], "name": d["name"], "filter_id": (d.get("filter") or {}).get("id"),
            "columns": [{"name": c["name"], "status_ids": [s["id"] for s in c.get("statuses", [])],
                         "max": c.get("max")} for c in (d.get("columnConfig") or {}).get("columns", [])],
            "ranking_field": (d.get("ranking") or {}).get("rankCustomFieldId")}


def register(mcp: Any, get_client) -> None:
    """Register the filter and board tools with the FastMCP app."""

    @mcp.tool()
    def list_filters(name_contains: Optional[str] = None) -> list[dict[str, Any]]:
        """List saved filters (id, name, JQL), optionally by name."""
        return _list_filters(get_client(), name_contains)

    @mcp.tool()
    def create_filter(name: str, jql: str, description: Optional[str] = None) -> dict[str, Any]:
        """Create a saved filter owned by the current user. Returns its id for create_board."""
        return _create_filter(get_client(), name, jql, description)

    @mcp.tool()
    def list_boards(project_key: Optional[str] = None) -> list[dict[str, Any]]:
        """List boards (id, name, kanban/scrum, location project)."""
        return _list_boards(get_client(), project_key)

    @mcp.tool()
    def create_board(name: str, filter_id: str, board_type: str = "kanban",
                     location_project_key: Optional[str] = None) -> dict[str, Any]:
        """
        Create a board on a saved filter. board_type "kanban" (default) or "scrum".
        Columns, swimlanes, quick filters and card layout are set in the web UI
        (no public REST); check them with get_board_configuration.
        """
        return _create_board(get_client(), name, filter_id, board_type, location_project_key)

    @mcp.tool()
    def get_board_configuration(board_id: str) -> dict[str, Any]:
        """A board's filter, columns (status IDs, WIP max) and ranking field."""
        return _get_board_configuration(get_client(), board_id)
