"""
Worklog tools: add_worklog, get_worklogs, log_worklogs_csv.

Same rules as mdrn-jira `_tools/log_time.py` (HOW-WE-LOG-TIME.md):
- preview by default; apply=True posts;
- never on an Ask (issue type or label) or any level 1+ issue (Epic, Engagement, Initiative; by issuetype.hierarchyLevel,
  else by name);
- Billing / Billing role resolve from the issue, else the nearest parent; an MCF-* issue with no Billing is refused;
- hours are decimals, 0 < hours <= 12; start is local America/Chicago time on `date`.
Added: a worklog with the same start and duration already on the issue is reported as already_logged and not posted
again (so a re-run of a CSV never double-posts). The UTC offset follows the US DST rule (2nd Sunday of March to 1st
Sunday of November) instead of log_time.py's month approximation.

Endpoints: GET/POST /rest/api/3/issue/{key}/worklog, GET /rest/api/3/issue/{key}, GET /rest/api/3/field.

Lives in its own module per ~/dev/_claude/rules/mcp-source.md (new capability = new file).
"""

import csv
import datetime as dt
import re
from typing import Any, Optional

from jira_mcp.jira_client import JiraClient

MAX_HOURS = 12
CSV_COLUMNS = ("key", "action", "hours", "date", "start", "text", "status")


def _check(response: Any, what: str) -> Any:
    if response.status_code == 404:
        raise ValueError(f"Not found: {what}")
    response.raise_for_status()
    return response.json() if response.status_code != 204 else {}


def _nth_sunday(year: int, month: int, n: int) -> dt.date:
    d = dt.date(year, month, 1)
    d += dt.timedelta(days=(6 - d.weekday()) % 7)
    return d + dt.timedelta(weeks=n - 1)


def chicago_offset(date: dt.date, hhmm: str) -> str:
    """'-0500' in CDT, '-0600' in CST. Switches at 02:00 local on the 2nd Sunday of March / 1st Sunday of November."""
    t = dt.datetime.combine(date, dt.time(int(hhmm[:2]), int(hhmm[3:5])))
    start = dt.datetime.combine(_nth_sunday(date.year, 3, 2), dt.time(2))
    end = dt.datetime.combine(_nth_sunday(date.year, 11, 1), dt.time(2))
    return "-0500" if start <= t < end else "-0600"


def _parse_entry(hours: Any, date: Optional[str], start: Optional[str], comment: str) -> tuple[float, dt.date, str, str]:
    try:
        h = float(hours)
    except (TypeError, ValueError):
        raise ValueError(f"hours must be a number (got {hours!r})")
    if not 0 < h <= MAX_HOURS:
        raise ValueError(f"hours must be between 0 and {MAX_HOURS} (got {h:g})")
    try:
        d = dt.date.fromisoformat(date) if date else dt.date.today()
    except ValueError:
        raise ValueError(f"date must be YYYY-MM-DD (got {date!r})")
    s = start or "09:00"
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", s):
        raise ValueError(f"start must be HH:MM, 24-hour (got {start!r})")
    if not (comment or "").strip():
        raise ValueError("comment is required")
    return h, d, s, comment.strip()


class _Ctx:
    """Per-call cache: field ids by name, issues by key, worklogs by key."""

    def __init__(self, client: JiraClient):
        self.client = client
        self._fields: Optional[dict[str, str]] = None
        self.issues: dict[str, dict] = {}
        self.logs: dict[str, list[dict]] = {}

    def field(self, name: str) -> Optional[str]:
        if self._fields is None:
            data = _check(self.client._request("GET", "/rest/api/3/field"), "fields")
            self._fields = {f["name"]: f["id"] for f in data}
        return self._fields.get(name)

    def issue(self, key: str) -> dict:
        if key not in self.issues:
            extra = [i for i in (self.field("Billing"), self.field("Billing role")) if i]
            params = {"fields": ",".join(["summary", "issuetype", "parent", "labels"] + extra)}
            self.issues[key] = _check(self.client._request("GET", f"/rest/api/3/issue/{key}", params=params),
                                      f"issue {key}")
        return self.issues[key]


def _option(value: Any) -> Optional[str]:
    if isinstance(value, dict):
        return value.get("value") or value.get("name")
    return value or None


def _resolve(ctx: _Ctx, key: str) -> dict[str, Any]:
    """Refuses an Ask or any level 1+ issue (Epic, Engagement, Initiative); returns {key, type, summary, billing, role};
    Billing/role from the issue or nearest parent."""
    i = ctx.issue(key)
    f = i["fields"]
    it = f.get("issuetype") or {}
    t, lv = it.get("name", ""), it.get("hierarchyLevel")
    a = "an" if t[:1].lower() in "aeiou" else "a"
    if isinstance(lv, int) and lv >= 1:
        raise ValueError(f"{i['key']} is {a} {t} (level {lv}): log time on the Task or Sub-task doing the work")
    if lv is None and t in ("Epic", "Engagement", "Initiative"):
        raise ValueError(f"{i['key']} is {a} {t}: log time on the Task or Sub-task doing the work")
    if t == "Ask" or "ask" in (f.get("labels") or []):
        raise ValueError(f"{i['key']} is an Ask: log time on the Task or Sub-task doing the work")
    bill_id, role_id = ctx.field("Billing"), ctx.field("Billing role")
    bill = role = None
    cur, seen = i, set()
    while cur and cur["key"] not in seen:
        seen.add(cur["key"])
        cf = cur["fields"]
        bill = bill or (_option(cf.get(bill_id)) if bill_id else None)
        role = role or (_option(cf.get(role_id)) if role_id else None)
        p = cf.get("parent")
        cur = ctx.issue(p["key"]) if p and not (bill and role) else None
    if not bill and i["key"].startswith("MCF"):
        raise ValueError(f"{i['key']}: no Billing on the issue or its parents; set Billing first (P0-2)")
    return {"key": i["key"], "type": t, "summary": f.get("summary", ""), "billing": bill, "role": role}


def _fetch_worklogs(ctx: _Ctx, key: str) -> list[dict]:
    if key not in ctx.logs:
        out, start = [], 0
        while True:
            data = _check(ctx.client._request("GET", f"/rest/api/3/issue/{key}/worklog",
                                              params={"startAt": start, "maxResults": 1000}), f"issue {key}")
            page = data.get("worklogs", [])
            out += page
            start += len(page)
            if not page or start >= data.get("total", 0):
                break
        ctx.logs[key] = out
    return ctx.logs[key]


def _minute(started: str) -> str:
    """'2026-12-04T17:05:00.000-0600' -> '2026-12-04T17:05-0600' (compare at minute precision)."""
    m = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d)[^+-]*([+-]\d\d:?\d\d)$", started or "")
    return f"{m.group(1)}{m.group(2).replace(':', '')}" if m else started


def _record(ctx: _Ctx, w: dict) -> dict[str, Any]:
    a = w.get("author") or {}
    return {
        "id": w.get("id"),
        "author": a.get("displayName"),
        "started": w.get("started"),
        "hours": round((w.get("timeSpentSeconds") or 0) / 3600, 2),
        "comment": ctx.client._extract_description(w.get("comment")) if w.get("comment") else "",
    }


def _plan(ctx: _Ctx, key: str, hours: Any, date: Optional[str], start: Optional[str], comment: str) -> dict[str, Any]:
    h, d, s, text = _parse_entry(hours, date, start, comment)
    info = _resolve(ctx, key.strip().upper())
    started = f"{d.isoformat()}T{s}:00.000{chicago_offset(d, s)}"
    secs = int(round(h * 3600))
    dup = next((w for w in _fetch_worklogs(ctx, info["key"])
                if _minute(w.get("started", "")) == _minute(started) and w.get("timeSpentSeconds") == secs), None)
    return dict(info, hours=h, started=started, comment=text, seconds=secs,
                already_logged=dup.get("id") if dup else None)


def _post(ctx: _Ctx, p: dict) -> str:
    body = {"timeSpentSeconds": p["seconds"], "started": p["started"],
            "comment": {"type": "doc", "version": 1,
                        "content": [{"type": "paragraph", "content": [{"type": "text", "text": p["comment"]}]}]}}
    w = _check(ctx.client._request("POST", f"/rest/api/3/issue/{p['key']}/worklog",
                                   params={"notifyUsers": "false"}, json_data=body), f"issue {p['key']}")
    return w["id"]


def _public(p: dict) -> dict[str, Any]:
    return {k: p[k] for k in ("key", "type", "summary", "hours", "started", "billing", "role", "comment")}


def _add_worklog(client: JiraClient, issue_key: str, hours: Any, comment: str, date: Optional[str] = None,
                start: Optional[str] = None, apply: bool = False) -> dict[str, Any]:
    ctx = _Ctx(client)
    p = _plan(ctx, issue_key, hours, date, start, comment)
    out = _public(p)
    if p["already_logged"]:
        return dict(out, result="already_logged", worklog_id=p["already_logged"])
    if not apply:
        return dict(out, result="preview", note="preview only; call again with apply=True to post")
    return dict(out, result="posted", worklog_id=_post(ctx, p))


def _get_worklogs(client: JiraClient, issue_key: str) -> dict[str, Any]:
    ctx = _Ctx(client)
    key = issue_key.strip().upper()
    logs = [_record(ctx, w) for w in _fetch_worklogs(ctx, key)]
    return {"issue_key": key, "count": len(logs), "total_hours": round(sum(w["hours"] for w in logs), 2),
            "worklogs": logs}


def _log_worklogs_csv(client: JiraClient, csv_path: str, apply: bool = False) -> dict[str, Any]:
    with open(csv_path, encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        missing = [c for c in CSV_COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"CSV is missing columns {missing}; expected {list(CSV_COLUMNS)}")
        rows = list(reader)
    ctx = _Ctx(client)
    table, skipped = [], 0
    for n, r in enumerate(rows, start=2):   # line 1 is the header
        if (r.get("action") or "").strip().lower() != "worklog":
            continue
        if (r.get("status") or "").strip().upper().startswith("POSTED"):
            skipped += 1
            continue
        row: dict[str, Any] = {"line": n, "key": (r.get("key") or "").strip()}
        try:
            p = _plan(ctx, row["key"], r.get("hours"), (r.get("date") or "").strip() or None,
                      (r.get("start") or "").strip() or None, r.get("text") or "")
            row.update(_public(p), _p=p)
            row["result"] = "already_logged" if p["already_logged"] else "ok"
            if p["already_logged"]:
                row["worklog_id"] = p["already_logged"]
        except Exception as e:   # one bad row refuses the whole batch below
            row.update(result="refused", reason=str(e))
        table.append(row)
    refused = [r for r in table if r["result"] == "refused"]
    summary = {"csv": csv_path, "rows_to_post": sum(r["result"] == "ok" for r in table),
               "already_logged": sum(r["result"] == "already_logged" for r in table),
               "refused": len(refused), "skipped_posted": skipped}
    if not apply or refused:
        for r in table:
            r.pop("_p", None)
        note = ("nothing posted: fix the refused rows first" if refused and apply
                else "preview only; call again with apply=True to post the ok rows")
        return dict(summary, posted=0, note=note, rows=table)
    posted = 0
    for r in table:
        p = r.pop("_p", None)
        if r["result"] != "ok":
            continue
        try:
            r["worklog_id"] = _post(ctx, p)
            r["result"] = "posted"
            posted += 1
        except Exception as e:   # stop: later rows stay unposted, the table says which went in
            r.update(result="error", reason=str(e))
            for rest in table[table.index(r) + 1:]:
                rest.pop("_p", None)
                if rest["result"] == "ok":
                    rest["result"] = "not_posted"
            return dict(summary, posted=posted, note="stopped at the first post error", rows=table)
    return dict(summary, posted=posted, note="mark the posted rows 'POSTED worklog <id>' in the CSV", rows=table)


def register(mcp: Any, get_client) -> None:
    """Register add_worklog, get_worklogs and log_worklogs_csv with the FastMCP app."""

    @mcp.tool()
    def add_worklog(issue_key: str, hours: float, comment: str, date: Optional[str] = None,
                    start: Optional[str] = None, apply: bool = False) -> dict[str, Any]:
        """
        Log time on a Task or Sub-task. Preview by default; apply=True posts (users not notified).

        Refused on an Ask or any level 1+ issue (Epic, Engagement, Initiative), on an MCF-* issue whose Billing does not resolve (issue, else nearest
        parent), and for hours outside 0 < hours <= 12. A worklog with the same start and duration already on the
        issue is reported as already_logged and not posted again.

        Args:
            issue_key: e.g. "ENG-87"
            hours: decimal hours, e.g. 0.25
            comment: what was done (plain text)
            date: YYYY-MM-DD (default today)
            start: HH:MM local America/Chicago time (default 09:00)
            apply: False = preview only

        Returns: key, type, summary, hours, started, billing, role, comment, result
        (preview | posted | already_logged) and worklog_id when posted or already logged.
        """
        return _add_worklog(get_client(), issue_key, hours, comment, date, start, apply)

    @mcp.tool()
    def get_worklogs(issue_key: str) -> dict[str, Any]:
        """
        List the worklogs on an issue (check before posting more).

        Returns: {issue_key, count, total_hours, worklogs: [{id, author, started, hours, comment}]}
        """
        return _get_worklogs(get_client(), issue_key)

    @mcp.tool()
    def log_worklogs_csv(csv_path: str, apply: bool = False) -> dict[str, Any]:
        """
        Batch-log worklogs from a CSV with columns key, action, hours, date, start, text, status.

        Only rows with action=worklog whose status does not start with POSTED are used. Every row is checked
        first with the add_worklog rules; preview (default) returns the table. With apply=True the ok rows are
        posted, but only if no row is refused; rows already on the issue (same start and duration) are skipped
        as already_logged. Posting stops at the first error. The CSV is not modified: mark posted rows
        "POSTED worklog <id>" yourself.

        Args:
            csv_path: absolute path to the CSV (UTF-8)
            apply: False = preview only

        Returns: {csv, rows_to_post, already_logged, refused, skipped_posted, posted, note,
                  rows: [{line, key, result (ok|refused|already_logged|posted|error|not_posted), worklog_id?, reason?, ...}]}
        """
        return _log_worklogs_csv(get_client(), csv_path, apply)
