"""
delete_worklog, update_worklog, move_worklog (handoff 2026-12-10_1350).

Re-homing hours (re-log on the right issue) left the originals live, so they counted twice in the Rolled-up hours
reconcile. These close that loop. Same rules as worklogs.py: preview by default, confirm=True applies; users not
notified; the remaining estimate is left alone (adjustEstimate=leave); every write is read back.

- update: 0 < hours <= 12, date YYYY-MM-DD and start HH:MM America/Chicago; an unchanged part keeps its value.
- move: the target is checked with the add_worklog rules (no Ask, no level 1+ issue, MCF-* needs Billing). The copy keeps
  the start, duration and text; its author is the API user. If the target already has a worklog with the same start
  and duration (the hours were re-logged by hand), only the original is deleted.

Endpoints: GET/PUT/DELETE /rest/api/3/issue/{key}/worklog/{id}, POST /rest/api/3/issue/{key}/worklog.

Lives in its own module per ~/dev/_claude/rules/mcp-source.md (new capability = new file).
"""

import datetime as dt
from typing import Any, Optional

from jira_mcp import worklogs as W
from jira_mcp.jira_client import JiraClient

NOTE = "preview only; call again with confirm=True to apply"


def _find(ctx: W._Ctx, key: str, worklog_id: Any) -> dict:
    wid = str(worklog_id).strip()
    logs = W._fetch_worklogs(ctx, key)
    hit = next((w for w in logs if str(w.get("id")) == wid), None)
    if hit is None:
        raise ValueError(f"worklog {wid} is not on {key}; its worklogs: {[w.get('id') for w in logs]}")
    return hit


def _total(ctx: W._Ctx, key: str) -> float:
    return round(sum(w.get("timeSpentSeconds") or 0 for w in W._fetch_worklogs(ctx, key)) / 3600, 2)


def _chicago(started: str) -> tuple[str, str]:
    """Jira 'started' (any offset) -> (YYYY-MM-DD, HH:MM) in America/Chicago."""
    t = dt.datetime.strptime(started[:19] + started[-5:], "%Y-%m-%dT%H:%M:%S%z")
    for off in ("-0600", "-0500"):
        loc = t.astimezone(dt.timezone(dt.timedelta(hours=int(off[:3])))).replace(tzinfo=None)
        if W.chicago_offset(loc.date(), loc.strftime("%H:%M")) == off:
            return loc.date().isoformat(), loc.strftime("%H:%M")
    raise ValueError(f"cannot place {started!r} in America/Chicago")


def _adf(text: str) -> dict:
    return {"type": "doc", "version": 1, "content": [{"type": "paragraph", "content": [{"type": "text", "text": text}]}]}


def _params() -> dict[str, str]:
    return {"adjustEstimate": "leave", "notifyUsers": "false"}


def _delete(client: JiraClient, key: str, wid: str) -> None:
    r = client._request("DELETE", f"/rest/api/3/issue/{key}/worklog/{wid}", params=_params())
    if r.status_code not in (200, 204):
        raise ValueError(f"delete worklog {wid} on {key} failed ({r.status_code}): {r.text[:300]}")


def _delete_worklog(client: JiraClient, issue_key: str, worklog_id: Any, confirm: bool) -> dict[str, Any]:
    ctx, key = W._Ctx(client), issue_key.strip().upper()
    w = _find(ctx, key, worklog_id)
    rec = W._record(ctx, w)
    before = _total(ctx, key)
    out = {"issue_key": key, "worklog": rec, "total_hours_before": before,
           "total_hours_after": round(before - rec["hours"], 2)}
    if not confirm:
        return dict(out, result="preview", note=NOTE)
    _delete(client, key, rec["id"])
    back = W._Ctx(client)
    gone = all(str(x.get("id")) != rec["id"] for x in W._fetch_worklogs(back, key))
    return dict(out, result="deleted" if gone else "not_applied", total_hours_read_back=_total(back, key))


def _update_worklog(client: JiraClient, issue_key: str, worklog_id: Any, hours: Any, date: Optional[str],
                    start: Optional[str], text: Optional[str], confirm: bool) -> dict[str, Any]:
    if hours is None and date is None and start is None and text is None:
        raise ValueError("nothing to change: give hours, date, start and/or text")
    ctx, key = W._Ctx(client), issue_key.strip().upper()
    w = _find(ctx, key, worklog_id)
    rec = W._record(ctx, w)
    d0, s0 = _chicago(w["started"])
    h, d, s, t = W._parse_entry(rec["hours"] if hours is None else hours, date or d0, start or s0,
                                rec["comment"] if text is None else text)
    started = f"{d.isoformat()}T{s}:00.000{W.chicago_offset(d, s)}"
    secs = int(round(h * 3600))
    body: dict[str, Any] = {}
    if secs != w.get("timeSpentSeconds"):
        body["timeSpentSeconds"] = secs
    if (d.isoformat(), s) != (d0, s0):
        body["started"] = started
    if t != rec["comment"]:
        body["comment"] = _adf(t)
    if not body:
        raise ValueError(f"worklog {rec['id']} on {key} already has those values")
    before = _total(ctx, key)
    out = {"issue_key": key, "worklog": rec,
           "after": {"hours": h, "started": started if "started" in body else rec["started"], "comment": t},
           "changes": sorted(body), "total_hours_before": before,
           "total_hours_after": round(before - rec["hours"] + h, 2)}
    if not confirm:
        return dict(out, result="preview", note=NOTE)
    r = client._request("PUT", f"/rest/api/3/issue/{key}/worklog/{rec['id']}", params=_params(), json_data=body)
    if r.status_code not in (200, 204):
        raise ValueError(f"update worklog {rec['id']} on {key} failed ({r.status_code}): {r.text[:300]}")
    back = W._Ctx(client)
    nw = _find(back, key, rec["id"])
    ok = nw.get("timeSpentSeconds") == secs and _chicago(nw["started"]) == (d.isoformat(), s) and \
        W._record(back, nw)["comment"] == t
    return dict(out, result="updated" if ok else "not_applied", read_back=W._record(back, nw),
                total_hours_read_back=_total(back, key))


def _move_worklog(client: JiraClient, issue_key: str, worklog_id: Any, target_key: str,
                  confirm: bool) -> dict[str, Any]:
    ctx, key, target = W._Ctx(client), issue_key.strip().upper(), target_key.strip().upper()
    if key == target:
        raise ValueError("target_key is the same issue")
    w = _find(ctx, key, worklog_id)
    rec = W._record(ctx, w)
    d, s = _chicago(w["started"])
    p = W._plan(ctx, target, (w.get("timeSpentSeconds") or 0) / 3600, d, s, rec["comment"] or f"moved from {key}")
    me = (client._request("GET", "/rest/api/3/myself").json() or {}).get("displayName")
    src_before, tgt_before = _total(ctx, key), _total(ctx, target)
    out = {"from": key, "worklog": rec, "to": W._public(p),
           "target_has_it": p["already_logged"],
           "steps": (["delete the original (the target already has the same start and duration: "
                      f"worklog {p['already_logged']})"] if p["already_logged"] else
                     [f"add on {target}", f"delete {rec['id']} on {key}"]),
           "totals_before": {key: src_before, target: tgt_before},
           "totals_after": {key: round(src_before - rec["hours"], 2),
                            target: tgt_before if p["already_logged"] else round(tgt_before + p["hours"], 2)}}
    if rec["author"] != me and not p["already_logged"]:
        out["author_note"] = f"the copy's author will be {me} (the original is {rec['author']})"
    if not confirm:
        return dict(out, result="preview", note=NOTE)
    new_id = p["already_logged"] or W._post(ctx, p)
    try:
        _delete(client, key, rec["id"])
    except ValueError as e:
        return dict(out, result="added_not_deleted", new_worklog_id=new_id, error=str(e),
                    note=f"the hours are on both issues now: delete_worklog('{key}', '{rec['id']}')")
    back = W._Ctx(client)
    gone = all(str(x.get("id")) != rec["id"] for x in W._fetch_worklogs(back, key))
    there = any(str(x.get("id")) == str(new_id) for x in W._fetch_worklogs(back, target))
    return dict(out, result="moved" if gone and there else "check_read_back", new_worklog_id=new_id,
                totals_read_back={key: _total(back, key), target: _total(back, target)})


def register(mcp: Any, get_client) -> None:
    """Register delete_worklog, update_worklog and move_worklog with the FastMCP app."""

    @mcp.tool()
    def delete_worklog(issue_key: str, worklog_id: str, confirm: bool = False) -> dict[str, Any]:
        """
        Delete a worklog (e.g. after its hours were re-logged on the right issue). Refused if the id is not on that
        issue. Preview (the worklog, the issue's total before / after) by default; confirm=True deletes (estimate
        left alone, users not notified) and reads the worklogs back.
        """
        return _delete_worklog(get_client(), issue_key, worklog_id, confirm)

    @mcp.tool()
    def update_worklog(issue_key: str, worklog_id: str, hours: Optional[float] = None, date: Optional[str] = None,
                       start: Optional[str] = None, text: Optional[str] = None,
                       confirm: bool = False) -> dict[str, Any]:
        """
        Change a worklog's hours (0 < hours <= 12), date (YYYY-MM-DD), start (HH:MM America/Chicago) and/or text;
        parts not given keep their value. Preview by default; confirm=True applies (estimate left alone, users not
        notified) and reads back.
        """
        return _update_worklog(get_client(), issue_key, worklog_id, hours, date, start, text, confirm)

    @mcp.tool()
    def move_worklog(issue_key: str, worklog_id: str, target_key: str, confirm: bool = False) -> dict[str, Any]:
        """
        Move a worklog to another issue: add it on target_key (same start, duration and text; refused where
        add_worklog would refuse: Ask, level 1+, MCF-* without Billing) and delete the original, as one previewed
        step. If the target already has a worklog with the same start and duration, only the original is deleted.
        The copy's author is you. Preview shows both issues' totals before / after; confirm=True applies and reads
        back.
        """
        return _move_worklog(get_client(), issue_key, worklog_id, target_key, confirm)
