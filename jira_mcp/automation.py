"""
list_automation_rules (handoff 2026-12-09_1313 item 15): read-only list of Jira Automation rules, to check what was
built. Uses the Automation public REST API through the site gateway
(/gateway/api/automation/public/jira/{cloudId}/rest/v1), API-token auth: rule/summary (paged by cursor) and
rule/{uuid} for each rule's trigger. The public API gives no last-run time (that is in the audit log UI only).

Lives in its own module per ~/dev/_claude/rules/mcp-source.md (new capability = new file).
"""

from typing import Any, Optional
from urllib.parse import parse_qs, urlsplit

from jira_mcp.jira_client import JiraClient


def _ok(r, what: str) -> Any:
    if r.status_code in (401, 403):
        raise ValueError(f"{what}: not allowed ({r.status_code}); automation needs a Jira administrator token")
    if r.status_code == 404:
        raise ValueError(f"{what}: not found")
    r.raise_for_status()
    return r.json()


def _base(client: JiraClient) -> str:
    cid = getattr(client, "_cloud_id", None)
    if not cid:
        cid = _ok(client._request("GET", "/_edge/tenant_info"), "tenant info")["cloudId"]
        client._cloud_id = cid
    return f"/gateway/api/automation/public/jira/{cid}/rest/v1"


def _project_keys(client: JiraClient) -> dict[str, str]:
    out, start = {}, 0
    while True:
        d = _ok(client._request("GET", "/rest/api/3/project/search", params={"startAt": start, "maxResults": 50}), "projects")
        for p in d.get("values", []):
            out[str(p["id"])] = p["key"]
        if d.get("isLast", True) or not d.get("values"):
            return out
        start += 50


def _list_automation_rules(client: JiraClient, project_key: Optional[str], name_contains: Optional[str],
                           with_trigger: bool) -> dict[str, Any]:
    base = _base(client)
    rules, cursor = [], None
    while True:
        params = {"cursor": cursor} if cursor else None
        d = _ok(client._request("POST", f"{base}/rule/summary", params=params, json_data={"limit": 100}), "rule summary")
        rules += d.get("data", [])
        nxt = (d.get("links") or {}).get("next")
        cursor = (parse_qs(urlsplit(nxt).query).get("cursor") or [None])[0] if nxt else None
        if not cursor or not d.get("data"):
            break
    keys = _project_keys(client)
    out = []
    for r in rules:
        scope = []
        for ari in r.get("ruleScopeARIs") or []:
            tail = ari.rsplit(":", 1)[-1]
            scope.append(keys.get(tail.split("/", 1)[1], tail) if tail.startswith("project/") else tail)
        if project_key and project_key.upper() not in scope:
            continue
        if name_contains and name_contains.casefold() not in (r.get("name") or "").casefold():
            continue
        row = {"uuid": r["uuid"], "name": r.get("name"), "state": r.get("state"), "scope": scope or ["global"],
               "description": r.get("description") or "", "labels": r.get("labels") or [],
               "created": r.get("created"), "updated": r.get("updated")}
        if with_trigger:
            full = _ok(client._request("GET", f"{base}/rule/{r['uuid']}"), f"rule {r['uuid']}").get("rule") or {}
            t = full.get("trigger") or {}
            row["trigger"] = t.get("type")
            row["components"] = len(full.get("components") or [])
        out.append(row)
    return {"count": len(out), "rules": out, "note": "last run is not in the public API; see the rule's audit log"}


def register(mcp: Any, get_client) -> None:
    """Register list_automation_rules with the FastMCP app."""

    @mcp.tool()
    def list_automation_rules(project_key: Optional[str] = None, name_contains: Optional[str] = None,
                              with_trigger: bool = True) -> dict[str, Any]:
        """
        Jira Automation rules (read-only): uuid, name, state (ENABLED / DISABLED), scope (project keys or global),
        description, labels, created / updated (epoch seconds), and with_trigger the trigger type and component
        count. Filter by project_key or name. Last run time is not available from the API.
        """
        return _list_automation_rules(get_client(), project_key, name_contains, with_trigger)
