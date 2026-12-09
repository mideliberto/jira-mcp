"""
bulk_update (handoff 2026-12-09_1313 item 9): set the same fields and/or parent on many issues with one preview.

keys or jql -> one table (key, field, old -> new), then one apply. Every issue is checked against its own edit screen
(the same matching as update_issue) and parent hierarchy before anything is written; if any issue is refused,
nothing is written. Apply stops at the first Jira error (later issues not_written). Users are not notified.
Time tracking is refused here (update_issue reads it back). Max 200 issues per call.

Lives in its own module per ~/dev/_claude/rules/mcp-source.md (new capability = new file).
"""

from typing import Any, Optional

from jira_mcp import resolve
from jira_mcp.jira_client import JiraClient

MAX = 200


def _show(v: Any) -> str:
    if v is None or v == [] or v == "":
        return ""
    if isinstance(v, list):
        return ", ".join(_show(x) for x in v)
    if isinstance(v, dict):
        for k in ("key", "value", "name", "displayName", "id"):
            if v.get(k) is not None:
                return str(v[k])
        return str(v)
    return str(v)


def _keys(client: JiraClient, keys: Optional[list[str]], jql: Optional[str]) -> list[str]:
    if bool(keys) == bool(jql):
        raise ValueError("pass keys=[...] or jql=..., not both")
    if keys:
        out = list(dict.fromkeys(k.strip().upper() for k in keys if k and k.strip()))
    else:
        out, tok = [], None
        while True:
            r = client.search_issues(jql=jql, max_results=100, fields=["key"], next_page_token=tok)
            out += [i["key"] for i in r["issues"]]
            tok = r.get("next_page_token")
            if not tok or len(out) > MAX:
                break
    if not out:
        raise ValueError("no issues matched")
    if len(out) > MAX:
        raise ValueError(f"{len(out)}+ issues; at most {MAX} per call (narrow the JQL)")
    return out


def _bulk_update(client: JiraClient, keys: Optional[list[str]], jql: Optional[str], fields: Optional[dict[str, Any]],
                 parent: Optional[str], confirm: bool) -> dict[str, Any]:
    fields = dict(fields or {})
    if not fields and not parent:
        raise ValueError("nothing to change: pass fields={...} and/or parent=")
    if any(str(k).strip().lower() in ("timetracking", "time tracking", "original estimate") for k in fields):
        raise ValueError("time tracking is not bulk-updated here: use update_issue per issue (it reads the value back)")
    issues = _keys(client, keys, jql)
    rows: list[dict[str, Any]] = []
    plan: dict[str, dict[str, Any]] = {}
    refused: list[dict[str, str]] = []
    for k in issues:
        where = f"{k} edit"
        try:
            screen = resolve.edit_fields(client, k)
            enc = resolve.encode_fields(client, screen, fields, where)
            if parent:
                info = resolve.issue_info(client, k)
                resolve.check_parent(client, resolve.issue_types(client, info["project"]), info["level"], info["type"],
                                     parent.strip(), where)
                enc["parent"] = {"key": parent.strip().upper()}
            r = client._request("GET", f"/rest/api/3/issue/{k}", params={"fields": ",".join(enc)})
            if r.status_code == 404:
                raise ValueError(f"{k}: not found")
            r.raise_for_status()
            cur = r.json().get("fields") or {}
        except ValueError as e:
            refused.append({"key": k, "reason": str(e)})
            continue
        names = {f["id"]: f["name"] for f in screen}
        given = {resolve.find_field(screen, n, where)["id"]: v for n, v in fields.items()}
        if parent:
            given["parent"], names["parent"] = parent.strip().upper(), "Parent"
        change = {}
        for fid, val in enc.items():
            old, new = _show(cur.get(fid)), _show(given.get(fid))
            if old.casefold() != new.casefold():
                change[fid] = val
            rows.append({"key": k, "field": names.get(fid, fid), "old": old, "new": new,
                         "result": "change" if fid in change else "unchanged"})
        if change:
            plan[k] = change
    out = {"issues": len(issues), "to_change": len(plan), "refused": refused, "rows": rows}
    if refused:
        return dict(out, result="refused", note="nothing written: fix or drop the refused issues and call again")
    if not plan:
        return dict(out, result="unchanged")
    if not confirm:
        return dict(out, result="preview", note="preview only; call again with confirm=True to apply")
    written, failed = [], None
    for k, change in plan.items():
        if failed:
            break
        r = client._request("PUT", f"/rest/api/3/issue/{k}", params={"notifyUsers": "false"}, json_data={"fields": change})
        if r.status_code in (200, 204):
            written.append(k)
        else:
            try:
                failed = {"key": k, "status": r.status_code, "error": r.json()}
            except ValueError:
                failed = {"key": k, "status": r.status_code, "error": r.text[:500]}
    not_written = [k for k in plan if k not in written and (not failed or k != failed["key"])]
    return dict(out, result="applied" if not failed else "error", written=written, error=failed, not_written=not_written)


def register(mcp: Any, get_client) -> None:
    """Register bulk_update with the FastMCP app."""

    @mcp.tool()
    def bulk_update(keys: Optional[list[str]] = None, jql: Optional[str] = None, fields: Optional[dict[str, Any]] = None,
                    parent: Optional[str] = None, confirm: bool = False) -> dict[str, Any]:
        """
        Set the same fields and/or parent on many issues: one preview table, then one apply.

        keys=[...] or jql=... (max 200). fields={name or id: plain value} as update_issue (None clears);
        parent="KEY" re-parents (hierarchy checked). Every issue is checked first; if any is refused nothing is
        written. Preview by default: rows of key, field, old, new (unchanged rows are marked and skipped).
        confirm=True writes (users not notified), stopping at the first Jira error.
        Time tracking: use update_issue.
        """
        return _bulk_update(get_client(), keys, jql, fields, parent, confirm)
