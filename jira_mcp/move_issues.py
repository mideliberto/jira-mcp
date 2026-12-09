"""
move_issues (handoff 2026-12-09_1313 item 10): change the work type of issues in their own project (e.g. Epic -> Story
for the SOW-line re-map), through Jira's bulk move API (POST /rest/api/3/bulk/issues/move, task polled on
/rest/api/3/bulk/queue/{taskId}).

Preview first, per issue: old type / level -> new type / level, its parent and whether the parent still fits, and its
children with whether each can stay. Refused (nothing submitted) when:
- an issue's children could not sit under the new type (a child must be exactly one level below): re-parent them first
  with bulk_update, or retype them too;
- the new level does not fit under the current parent and no target_parent is given (target_parent is checked);
- the new type is a Sub-task type and no target_parent is given;
- the issues are in different projects, or the type is not in the project.
Apply: one bulk move (no notification; field and status defaults inferred by Jira), polled until done (60 s), then
each issue's type read back. Status may change: Jira maps it to the new workflow's default when needed.

Lives in its own module per ~/dev/_claude/rules/mcp-source.md (new capability = new file).
"""

import time
from typing import Any, Optional

from jira_mcp import resolve
from jira_mcp.jira_client import JiraClient

MAX = 100
POLL_S, POLL_MAX = 2, 30


def _issue(client: JiraClient, key: str) -> dict[str, Any]:
    r = client._request("GET", f"/rest/api/3/issue/{key}", params={"fields": "issuetype,project,parent,status,summary"})
    if r.status_code == 404:
        raise ValueError(f"{key}: not found")
    r.raise_for_status()
    d = r.json()
    f = d.get("fields") or {}
    t = f.get("issuetype") or {}
    return {"key": d["key"], "id": d.get("id"), "summary": f.get("summary"), "type": t.get("name"),
            "level": t.get("hierarchyLevel"), "project": (f.get("project") or {}).get("key"),
            "project_id": (f.get("project") or {}).get("id"), "status": (f.get("status") or {}).get("name"),
            "parent": (f.get("parent") or {}).get("key")}


def _children(client: JiraClient, key: str) -> list[dict[str, Any]]:
    out, tok = [], None
    while True:
        r = client.search_issues(jql=f"parent = {key}", max_results=100, fields=["key", "issuetype"], next_page_token=tok)
        out += [{"key": i["key"], "type": (i.get("issuetype") or {}).get("name"),
                 "level": (i.get("issuetype") or {}).get("hierarchyLevel")} for i in r["issues"]]
        tok = r.get("next_page_token")
        if not tok:
            return out


def _move_issues(client: JiraClient, keys: list[str], new_issue_type: str, target_parent: Optional[str],
                 confirm: bool, target_project: Optional[str] = None, drop_parent: bool = False) -> dict[str, Any]:
    keys = list(dict.fromkeys(k.strip().upper() for k in keys or [] if k and k.strip()))
    if not keys:
        raise ValueError("no keys given")
    if len(keys) > MAX:
        raise ValueError(f"{len(keys)} issues; at most {MAX} per call")
    issues = [_issue(client, k) for k in keys]
    projects = {i["project"] for i in issues}
    if len(projects) != 1:
        raise ValueError(f"issues are in different projects {sorted(projects)}: move one project at a time")
    project = projects.pop()
    dest = (target_project or project).strip().upper()
    if target_parent and drop_parent:
        raise ValueError("pass target_parent or drop_parent, not both")
    if dest == project:
        dest_id = issues[0]["project_id"]
    else:
        r = client._request("GET", f"/rest/api/3/project/{dest}")
        if r.status_code == 404:
            raise ValueError(f"target_project {dest}: not found")
        r.raise_for_status()
        dest_id = r.json()["id"]
    types = resolve.issue_types(client, dest)
    tt = resolve.match_issue_type(types, new_issue_type, dest)
    new_level = tt["level"]
    tp = None
    if target_parent:
        tp = _issue(client, target_parent.strip().upper())
        if tp["level"] is not None and new_level is not None and tp["level"] != new_level + 1:
            raise ValueError(f"target_parent {tp['key']} is a {tp['type']} (level {tp['level']}); a {tt['name']} "
                             f"(level {new_level}) goes under a level-{new_level + 1} issue")
    elif tt.get("subtask") or (new_level is not None and new_level < 0):
        raise ValueError(f"a {tt['name']} needs target_parent=<issue key>")
    rows, problems = [], []
    for i in issues:
        kids = _children(client, i["key"])
        bad = [c for c in kids if c["level"] is not None and new_level is not None and c["level"] != new_level - 1]
        parent_after = tp["key"] if tp else (None if drop_parent else i["parent"])
        parent_ok = True
        if not tp and not drop_parent and i["parent"] and new_level is not None:
            p = _issue(client, i["parent"])
            parent_ok = p["level"] is None or p["level"] == new_level + 1
        row = {"key": i["key"], "summary": i["summary"], "status": i["status"],
               "old": f"{i['project']} {i['type']} (level {i['level']})", "new": f"{dest} {tt['name']} (level {new_level})",
               "parent": i["parent"], "parent_after": parent_after, "parent_fits": parent_ok,
               "children": len(kids), "children_that_cannot_stay": [f"{c['key']} {c['type']}" for c in bad]}
        if i["type"] == tt["name"] and dest == project and parent_after == i["parent"]:
            row["result"] = "unchanged"
        rows.append(row)
        if bad:
            problems.append(f"{i['key']}: {len(bad)} child(ren) cannot sit under a {tt['name']} "
                            f"({', '.join(c['key'] for c in bad[:5])}{'...' if len(bad) > 5 else ''}); "
                            "re-parent them first (bulk_update parent=) or retype them")
        if not parent_ok:
            problems.append(f"{i['key']}: parent {i['parent']} does not fit a {tt['name']}; pass target_parent= "
                            "(or drop_parent=True)")
    todo = [r["key"] for r in rows if r.get("result") != "unchanged"]
    out = {"project": project, "target_project": dest, "new_issue_type": tt["name"],
           "target_parent": tp["key"] if tp else None, "drop_parent": drop_parent, "rows": rows}
    if dest != project:
        out["note_cross_project"] = "keys change (the old key redirects); fields not on the target screens are dropped"
    if problems:
        return dict(out, result="refused", problems=problems, note="nothing submitted")
    if not todo:
        return dict(out, result="unchanged")
    if not confirm:
        return dict(out, result="preview", note="preview only; call again with confirm=True to apply. Status may be "
                                                 "mapped to the new workflow's default.")
    target = f"{dest_id},{tt['id']}" + (f",{tp['key']}" if tp else "")
    body = {"sendBulkNotification": False, "targetToSourcesMapping": {target: {
        "issueIdsOrKeys": todo, "inferClassificationDefaults": True, "inferFieldDefaults": True,
        "inferStatusDefaults": True, "inferSubtaskTypeDefault": True}}}
    r = client._request("POST", "/rest/api/3/bulk/issues/move", json_data=body)
    if r.status_code not in (200, 201):
        try:
            err = r.json()
        except ValueError:
            err = r.text[:500]
        raise ValueError(f"bulk move refused by Jira ({r.status_code}): {err}")
    task = r.json().get("taskId")
    st: dict[str, Any] = {}
    for _ in range(POLL_MAX):
        q = client._request("GET", f"/rest/api/3/bulk/queue/{task}")
        q.raise_for_status()
        st = q.json()
        if st.get("status") in ("COMPLETE", "FAILED", "CANCELLED", "DEAD"):
            break
        time.sleep(POLL_S)
    after = {k: _issue(client, k) for k in todo}   # an old key still resolves after a cross-project move
    moved = [k for k in todo if after[k]["type"] == tt["name"] and after[k]["project"] == dest
             and (not tp or after[k]["parent"] == tp["key"]) and (not drop_parent or after[k]["parent"] is None)]
    return dict(out, result="moved" if len(moved) == len(todo) else "partial", task_id=task, task_status=st.get("status"),
                failed=st.get("failedAccessibleIssues") or {}, moved=moved, not_moved=[k for k in todo if k not in moved],
                new_keys={k: after[k]["key"] for k in todo}, status_after={k: after[k]["status"] for k in todo})


def register(mcp: Any, get_client) -> None:
    """Register move_issues with the FastMCP app."""

    @mcp.tool()
    def move_issues(keys: list[str], new_issue_type: str, target_parent: Optional[str] = None,
                    target_project: Optional[str] = None, drop_parent: bool = False,
                    confirm: bool = False) -> dict[str, Any]:
        """
        Change the work type and/or project of issues via Jira's bulk move: Epic -> Story, Task <-> Sub-task
        (target_parent= for a Sub-task; drop_parent=True to leave a Sub-task turned Task without a parent), or another
        project (target_project="ENG": keys change, the old key redirects).

        Preview by default, per issue: old -> new project, type and level, parent and whether it still fits, children
        and which cannot stay. Refused (nothing submitted) if children could not sit under the new type (re-parent them
        first with bulk_update), if the parent no longer fits and neither target_parent nor drop_parent is given, or for
        a Sub-task type without target_parent. confirm=True submits one bulk move (no notification), waits for it and
        reads each issue back. Status may be mapped to the new workflow's default.
        """
        return _move_issues(get_client(), keys, new_issue_type, target_parent, confirm, target_project, drop_parent)
