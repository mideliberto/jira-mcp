"""
Read-only views (handoff 2026-12-09_1313 items 11-13): worklog_report, get_tree, get_edit_fields.

worklog_report: every worklog in a date range under the matched issues (JQL and/or a resolved Client), with Billing,
Billing role and Client resolved up the parent chain (the issue's own value, else the nearest ancestor's: the same
rule as add_worklog) and the Epic / level-2 (Engagement, Initiative) ancestors, written to a CSV under the export
root (C:\\data\\exports, or env JIRA_EXPORT_ROOT). Hours only, no rates.
get_tree: an issue and its descendants, one row each, with own / resolved Billing, Client, Budget, Rolled-up hours and
logged hours (own and subtree).
get_edit_fields: the fields on an issue's edit screen (editmeta), like describe_create for create screens.

Lives in its own module per ~/dev/_claude/rules/mcp-source.md (new capability = new file).
"""

import csv
import datetime as dt
import os
from typing import Any, Optional

from jira_mcp import resolve
from jira_mcp.jira_client import JiraClient

EXPORT_ROOT = os.environ.get("JIRA_EXPORT_ROOT", r"C:\data\exports")
MAX_ISSUES = 2000
NAMED = ("Billing", "Billing role", "Client", "Budget", "Rolled-up hours")
BASE = ["summary", "issuetype", "parent", "status", "timespent"]


def _opt(v: Any) -> Any:
    if isinstance(v, dict):
        return v.get("value") or v.get("name") or v.get("key")
    if isinstance(v, list):
        return ", ".join(str(_opt(x)) for x in v if x is not None) or None
    return v


class _Walk:
    """Issue cache and resolution up the parent chain."""

    def __init__(self, client: JiraClient):
        self.client = client
        fl = client._all_fields()
        self.ids = {n: next((f["id"] for f in fl if f.get("name") == n), None) for n in NAMED}
        self.fields = BASE + [i for i in self.ids.values() if i]
        self.cache: dict[str, dict[str, Any]] = {}

    def row(self, raw: dict[str, Any]) -> dict[str, Any]:
        f = raw.get("fields") or raw
        t = f.get("issuetype") or {}
        r = {"key": raw["key"], "summary": f.get("summary"), "type": t.get("name"), "level": t.get("hierarchyLevel"),
             "status": (f.get("status") or {}).get("name") if isinstance(f.get("status"), dict) else f.get("status"),
             "parent": (f.get("parent") or {}).get("key"), "hours": round((f.get("timespent") or 0) / 3600, 2)}
        for n, i in self.ids.items():
            r[n] = _opt(f.get(i)) if i else None
        self.cache[r["key"]] = r
        return r

    def get(self, key: str) -> dict[str, Any]:
        if key not in self.cache:
            resp = self.client._request("GET", f"/rest/api/3/issue/{key}", params={"fields": ",".join(self.fields)})
            if resp.status_code == 404:
                raise ValueError(f"{key}: not found")
            resp.raise_for_status()
            self.row(resp.json())
        return self.cache[key]

    def search(self, jql: str) -> list[dict[str, Any]]:
        out, tok = [], None
        while True:
            r = self.client.search_issues(jql=jql, max_results=100, fields=self.fields, next_page_token=tok)
            out += [self.row({"key": i["key"], "fields": {k: i.get(k) for k in self.fields}}) for i in r["issues"]]
            tok = r.get("next_page_token")
            if not tok or len(out) > MAX_ISSUES:
                break
        if len(out) > MAX_ISSUES:
            raise ValueError(f"more than {MAX_ISSUES} issues; narrow the query")
        return out

    def chain(self, key: str) -> list[dict[str, Any]]:
        out, seen, cur = [], set(), self.get(key)
        while cur and cur["key"] not in seen:
            seen.add(cur["key"])
            out.append(cur)
            cur = self.get(cur["parent"]) if cur["parent"] else None
        return out

    def resolved(self, key: str) -> dict[str, Any]:
        ch = self.chain(key)
        first = lambda n: next((c[n] for c in ch if c.get(n)), None)
        at = lambda lv: next((c for c in ch if c["level"] == lv), None)
        epic, top = at(1), at(2)
        return {"billing": first("Billing"), "billing_role": first("Billing role"), "client": first("Client"),
                "epic": epic["key"] if epic else None, "epic_summary": epic["summary"] if epic else None,
                "level2": top["key"] if top else None, "level2_type": top["type"] if top else None,
                "level2_summary": top["summary"] if top else None}

    def descendants(self, keys: list[str], depth: int) -> list[dict[str, Any]]:
        out, layer = [], list(keys)
        for _ in range(depth):
            nxt = []
            for i in range(0, len(layer), 50):
                nxt += self.search("parent in (%s) ORDER BY key" % ",".join(layer[i:i + 50]))
            if not nxt:
                break
            out += nxt
            layer = [r["key"] for r in nxt]
        return out


def _date(s: str, what: str) -> dt.date:
    try:
        return dt.date.fromisoformat(s)
    except (TypeError, ValueError):
        raise ValueError(f"{what} must be YYYY-MM-DD, got {s!r}") from None


def _export_path(out_csv: Optional[str], default: str, overwrite: bool) -> str:
    root = os.path.realpath(EXPORT_ROOT)
    path = os.path.realpath(os.path.join(root, out_csv or default))
    if os.path.commonpath([root, path]) != root:
        raise ValueError(f"out_csv must be under {EXPORT_ROOT}")
    if not path.lower().endswith(".csv"):
        raise ValueError("out_csv must end in .csv")
    if os.path.exists(path) and not overwrite:
        raise ValueError(f"{path} exists; pass overwrite=True or another name")
    return path


COLUMNS = ["worklog_id", "date", "started", "author", "hours", "issue", "issue_type", "summary", "billing", "billing_role",
           "client", "epic", "epic_summary", "level2", "level2_type", "level2_summary", "comment"]


def _worklog_report(client: JiraClient, jql: Optional[str], client_name: Optional[str], since: str, until: str,
                    out_csv: Optional[str], include_children: bool, overwrite: bool) -> dict[str, Any]:
    d0, d1 = _date(since, "since"), _date(until, "until")
    if d1 < d0:
        raise ValueError("until is before since")
    tag = f"-{client_name.lower().replace(' ', '-')}" if client_name else ""
    path = _export_path(out_csv, f"worklog-report-{d0}_{d1}{tag}.csv", overwrite)
    w = _Walk(client)
    if jql:
        issues = w.search(jql)
        if include_children:
            issues += w.descendants([i["key"] for i in issues], 4)
    else:
        issues = w.search(f'worklogDate >= "{d0}" AND worklogDate <= "{d1}" ORDER BY key')
    issues = list({i["key"]: i for i in issues}.values())
    after = int(dt.datetime.combine(d0 - dt.timedelta(days=1), dt.time()).timestamp() * 1000)
    before = int(dt.datetime.combine(d1 + dt.timedelta(days=2), dt.time()).timestamp() * 1000)
    rows = []
    for i in issues:
        if not i["hours"]:
            continue
        res = w.resolved(i["key"])
        if client_name and (res["client"] or "").casefold() != client_name.casefold():
            continue
        start = 0
        while True:
            r = client._request("GET", f"/rest/api/3/issue/{i['key']}/worklog",
                                params={"startAt": start, "maxResults": 1000, "startedAfter": after, "startedBefore": before})
            r.raise_for_status()
            data = r.json()
            page = data.get("worklogs", [])
            for x in page:
                day = (x.get("started") or "")[:10]
                if not (str(d0) <= day <= str(d1)):
                    continue
                rows.append({"worklog_id": x.get("id"), "date": day, "started": x.get("started"),
                             "author": (x.get("author") or {}).get("displayName"),
                             "hours": round((x.get("timeSpentSeconds") or 0) / 3600, 2), "issue": i["key"],
                             "issue_type": i["type"], "summary": i["summary"], **res,
                             "comment": client._extract_description(x.get("comment")) if x.get("comment") else ""})
            start += len(page)
            if not page or start >= data.get("total", 0):
                break
    rows.sort(key=lambda r: (r["date"], r["issue"], r["started"] or ""))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        wr = csv.DictWriter(fh, fieldnames=COLUMNS)
        wr.writeheader()
        wr.writerows(rows)

    def by(k: str) -> dict[str, float]:
        out: dict[str, float] = {}
        for r in rows:
            out[r[k] or "(none)"] = round(out.get(r[k] or "(none)", 0) + r["hours"], 2)
        return dict(sorted(out.items(), key=lambda x: -x[1]))
    return {"path": path, "since": str(d0), "until": str(d1), "issues_scanned": len(issues), "worklogs": len(rows),
            "total_hours": round(sum(r["hours"] for r in rows), 2), "by_client": by("client"), "by_billing": by("billing"),
            "by_role": by("billing_role"), "by_author": by("author")}


def _get_tree(client: JiraClient, key: str, depth: int) -> dict[str, Any]:
    if not 0 <= depth <= 5:
        raise ValueError("depth must be 0..5")
    w = _Walk(client)
    root = w.get(key.strip().upper())
    rows = [root] + w.descendants([root["key"]], depth)
    kids: dict[str, list[str]] = {}
    for r in rows[1:]:
        kids.setdefault(r["parent"], []).append(r["key"])
    by = {r["key"]: r for r in rows}

    def sub(k: str) -> float:
        return by[k]["hours"] + sum(sub(c) for c in kids.get(k, []))

    def dep(k: str) -> int:
        n = 0
        while k != root["key"]:
            k, n = by[k]["parent"], n + 1
        return n
    out = []
    for r in rows:
        res = w.resolved(r["key"])
        out.append({"key": r["key"], "depth": dep(r["key"]), "parent": r["parent"], "type": r["type"], "level": r["level"],
                    "summary": r["summary"], "status": r["status"], "billing": r["Billing"],
                    "billing_resolved": res["billing"], "client": res["client"], "budget": r["Budget"],
                    "rolled_up_hours": r["Rolled-up hours"], "hours_logged": r["hours"],
                    "hours_subtree": round(sub(r["key"]), 2)})
    order = {k: i for i, k in enumerate(by)}

    def path(k: str) -> list[int]:
        p = []
        while k is not None and k in by:
            p.insert(0, order[k])
            k = by[k]["parent"] if k != root["key"] else None
        return p
    out.sort(key=lambda r: path(r["key"]))
    missing = [n for n, i in w.ids.items() if not i]
    return {"root": root["key"], "rows": out, "count": len(out), "fields_missing_on_site": missing}


def _get_edit_fields(client: JiraClient, issue_key: str) -> dict[str, Any]:
    key = issue_key.strip().upper()
    resolve.invalidate(client)  # LG-0757: a diagnostic reads Jira, never the 10-min cache
    fields = resolve.edit_fields(client, key)
    return {"issue": key, "fields": [{"name": f["name"], "id": f["id"], "required": f["required"],
                                      "type": f["custom_type"] or f["schema"].get("type"),
                                      **({"allowed": [resolve._label(a) for a in f["allowed"]][:100]} if f["allowed"] else {})}
                                     for f in fields]}


def register(mcp: Any, get_client) -> None:
    """Register worklog_report, get_tree and get_edit_fields with the FastMCP app."""

    @mcp.tool()
    def worklog_report(since: str, until: str, jql: Optional[str] = None, client: Optional[str] = None,
                       out_csv: Optional[str] = None, include_children: bool = True,
                       overwrite: bool = False) -> dict[str, Any]:
        """
        Every worklog dated since..until (YYYY-MM-DD, inclusive) to a CSV, with Billing, Billing role and Client
        resolved up the parent chain and the Epic / Engagement-Initiative ancestors. Hours only, no rates.

        Scope: jql (plus its descendants unless include_children=False) and/or client (resolved Client); neither =
        every issue with a worklog in the range. out_csv: a file name or path under the export root
        (C:\\data\\exports); default worklog-report-<since>_<until>[-client].csv; an existing file needs overwrite=True.
        Returns the path and totals by client, billing, role and author.
        """
        return _worklog_report(get_client(), jql, client, since, until, out_csv, include_children, overwrite)

    @mcp.tool()
    def get_tree(key: str, depth: int = 3) -> dict[str, Any]:
        """
        An issue (Engagement, Initiative, Epic, ...) and its descendants to depth levels, one row each in tree order:
        key, depth, type, level, summary, status, billing (own) and billing_resolved, client (resolved), budget,
        rolled_up_hours, hours_logged (own) and hours_subtree.
        """
        return _get_tree(get_client(), key, depth)

    @mcp.tool()
    def get_edit_fields(issue_key: str) -> dict[str, Any]:
        """Fields on an issue's edit screen (name, id, required, type, allowed values). Read-only."""
        return _get_edit_fields(get_client(), issue_key)
