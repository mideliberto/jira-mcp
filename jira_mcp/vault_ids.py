"""
Vault ID lookup (spec §2.3) — CMA only

find_by_vault_id: JQL text search on the Vault ID field ("~" is tokenised, so
ISS-0001 can also hit other ids) followed by an EXACT post-filter.
vault_id_index (library): one paged search -> {vault_id: [issue records]} so the
loader does not run one query per item.

Lives in its own module per the repo pattern (new capability = new file).
"""

from typing import Any, Iterable, Optional

from jira_mcp import retry
from jira_mcp.cma_fields import get_resolver, is_cma
from jira_mcp.jira_client import JiraClient
from jira_mcp.search_paging import search_all

DEFAULT_PROJECTS = ("IT", "IMP", "ITPROJECT", "CHM")
LOOKUP_PROJECTS = DEFAULT_PROJECTS + ("GRC",)   # find_by_vault_id default (Phase 3): GRC once it exists on the site


def _jql_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _cf(field_id: str) -> str:
    return f"cf[{field_id.split('_')[-1]}]"


def _record(issue: dict[str, Any], fid: str) -> dict[str, Any]:
    f = issue.get("fields", {})
    return {"key": issue.get("key"), "id": issue.get("id"),
            "project": (f.get("project") or {}).get("key"),
            "issue_type": (f.get("issuetype") or {}).get("name"),
            "status": (f.get("status") or {}).get("name"),
            "summary": f.get("summary"), "updated": f.get("updated"),
            "vault_id": (f.get(fid) or "").strip()}


def _require_cma(client: JiraClient) -> None:
    if not is_cma(client):
        raise ValueError("Vault ID lookups are CMA-only (your-site.atlassian.net)")


def _project_clause(project_keys: Optional[Iterable[str]]) -> str:
    keys = list(project_keys or [])
    return f" AND project in ({', '.join(_jql_str(k) for k in keys)})" if keys else ""


def _existing(client: JiraClient, keys: Iterable[str]) -> list[str]:
    """The keys that exist on the site (JQL refuses a project that does not exist)."""
    keys = list(keys)
    r = retry.request(client, "GET", "/rest/api/3/project/search", params={"keys": keys, "maxResults": 50})
    if r.status_code != 200:
        r.raise_for_status()
        raise ValueError(f"project search: HTTP {r.status_code}")
    have = {p.get("key") for p in r.json().get("values", [])}
    return [k for k in keys if k in have]


def find_by_vault_id(client: JiraClient, vault_id: str,
                     project_keys: Optional[Iterable[str]] = None) -> list[dict[str, Any]]:
    """Issues whose Vault ID equals vault_id exactly (after strip), in project_keys (default: the production
    projects + GRC, those that exist on the site; pass other keys, e.g. ["ZTEST"], to look elsewhere). >1 = duplicate."""
    _require_cma(client)
    vid = vault_id.strip()
    if not vid:
        raise ValueError("vault_id is empty")
    fid = get_resolver(client).id("vault_id")
    if project_keys is None:
        project_keys = _existing(client, LOOKUP_PROJECTS)
        if not project_keys:
            return []
    jql = f"{_cf(fid)} ~ {_jql_str(vid)}{_project_clause(project_keys)}"
    issues = search_all(client, jql, [fid, "project", "issuetype", "status", "summary", "updated"])
    return [rec for rec in (_record(i, fid) for i in issues) if rec["vault_id"] == vid]


def vault_id_index(client: JiraClient, project_keys: Optional[Iterable[str]] = DEFAULT_PROJECTS,
                   extra_fields: Optional[list[str]] = None) -> dict[str, list[dict[str, Any]]]:
    """{vault_id: [record]} for every issue with a Vault ID in the projects. Records:
    key, id, project, issue_type, status, summary, updated, vault_id (+ "fields" raw when extra_fields)."""
    _require_cma(client)
    fid = get_resolver(client).id("vault_id")
    fields = [fid, "project", "issuetype", "status", "summary", "updated"] + list(extra_fields or [])
    jql = f"{_cf(fid)} is not EMPTY{_project_clause(project_keys)} ORDER BY key ASC"
    out: dict[str, list[dict[str, Any]]] = {}
    for issue in search_all(client, jql, fields):
        rec = _record(issue, fid)
        if extra_fields:
            rec["fields"] = issue.get("fields", {})
        if rec["vault_id"]:
            out.setdefault(rec["vault_id"], []).append(rec)
    return out


def register(mcp: Any, get_client) -> None:
    """Register find_by_vault_id with the FastMCP app."""

    @mcp.tool()
    def find_by_vault_id(vault_id: str, project_keys: Optional[list[str]] = None) -> list[dict[str, Any]]:
        """
        CMA only. Find issues by Vault ID (e.g. "ISS-0001", "PROJ-0024-T-0003"): exact match
        after a JQL text search. Returns key, project, issue_type, status, summary, updated,
        vault_id. Searches IT, IMP, ITPROJECT, CHM and GRC (when it exists) unless project_keys is given;
        more than one result there means a duplicate load.

        Args:
            vault_id: the vault item ID
            project_keys: optional project keys to search instead (e.g. ["IT", "IMP"], or ["ZTEST"] for a pilot)
        """
        return _find(get_client(), vault_id, project_keys or None)


_find = find_by_vault_id
