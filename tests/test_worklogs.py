"""worklogs.py: add_worklog / get_worklogs / log_worklogs_csv (handoff 2026-12-04_2155_pc_dev_jira-worklogs-and-estimates)."""

import datetime as dt

import pytest

from jira_mcp import worklogs as W

FIELDS = [{"name": "Billing", "id": "customfield_10060"}, {"name": "Billing role", "id": "customfield_10066"},
          {"name": "Summary", "id": "summary"}]


def issue(key, t="Task", parent=None, bill=None, role=None, labels=None, level=None):
    f = {"summary": f"{key} work", "issuetype": {"name": t}, "labels": labels or []}
    if level is not None:
        f["issuetype"]["hierarchyLevel"] = level
    if parent:
        f["parent"] = {"key": parent}
    if bill:
        f["customfield_10060"] = {"value": bill}
    if role:
        f["customfield_10066"] = {"value": role}
    return {"key": key, "fields": f}


def logs(*items):
    return {"startAt": 0, "total": len(items), "worklogs": list(items)}


def test_offset_us_dst_rule():
    assert W.chicago_offset(dt.date(2026, 12, 4), "17:05") == "-0600"
    assert W.chicago_offset(dt.date(2026, 7, 1), "09:00") == "-0500"
    assert W.chicago_offset(dt.date(2026, 3, 8), "01:59") == "-0600"   # 2nd Sunday of March 2026 = Mar 8
    assert W.chicago_offset(dt.date(2026, 3, 8), "03:00") == "-0500"
    assert W.chicago_offset(dt.date(2026, 11, 1), "01:30") == "-0500"  # 1st Sunday of November 2026 = Nov 1
    assert W.chicago_offset(dt.date(2026, 11, 1), "02:00") == "-0600"
    assert W.chicago_offset(dt.date(2026, 11, 3), "09:00") == "-0600"  # log_time.py's month rule said -0500 here


def test_preview_resolves_billing_from_parent(cma):
    r = cma._request
    r.add(200, FIELDS).add(200, issue("ENG-87", parent="ENG-1")).add(200, issue("ENG-1", "Epic", bill="SOW", role="Engineer"))
    r.add(200, logs())
    out = W._add_worklog(cma, "eng-87", 0.25, "step 0", "2026-12-04", "17:05")
    assert out["result"] == "preview" and out["billing"] == "SOW" and out["role"] == "Engineer"
    assert out["started"] == "2026-12-04T17:05:00.000-0600"
    assert [c["method"] for c in r.calls] == ["GET"] * 4


def test_apply_posts_silently(cma):
    r = cma._request
    r.add(200, FIELDS).add(200, issue("ENG-87", bill="SOW", role="Engineer")).add(200, logs()).add(201, {"id": "10097"})
    out = W._add_worklog(cma, "ENG-87", 1.5, "did it", "2026-12-04", "18:00", apply=True)
    assert out["result"] == "posted" and out["worklog_id"] == "10097"
    post = r.calls[-1]
    assert post["method"] == "POST" and post["params"] == {"notifyUsers": "false"}
    assert post["json"]["timeSpentSeconds"] == 5400 and post["json"]["started"] == "2026-12-04T18:00:00.000-0600"
    assert post["json"]["comment"]["content"][0]["content"][0]["text"] == "did it"


def test_already_logged_not_reposted(cma):
    r = cma._request
    r.add(200, FIELDS).add(200, issue("ENG-87", bill="SOW", role="Engineer"))
    r.add(200, logs({"id": "10085", "started": "2026-12-04T17:05:00.000-0600", "timeSpentSeconds": 900}))
    out = W._add_worklog(cma, "ENG-87", 0.25, "again", "2026-12-04", "17:05", apply=True)
    assert out["result"] == "already_logged" and out["worklog_id"] == "10085"
    assert all(c["method"] == "GET" for c in r.calls)


@pytest.mark.parametrize("t,labels,level,msg", [
    ("Epic", None, None, "is an Epic"), ("Ask", None, None, "is an Ask"), ("Task", ["ask"], None, "is an Ask"),
    ("Epic", None, 1, r"is an Epic \(level 1\)"), ("Engagement", None, 2, r"is an Engagement \(level 2\)"),
    ("Initiative", None, 2, r"is an Initiative \(level 2\)"), ("Portfolio", None, 3, r"is a Portfolio \(level 3\)"),
    ("Engagement", None, None, "is an Engagement"), ("Initiative", None, None, "is an Initiative")])
def test_refuses_ask_and_epic(cma, t, labels, level, msg):
    cma._request.add(200, FIELDS).add(200, issue("ENG-1", t, labels=labels, level=level))
    with pytest.raises(ValueError, match=msg):
        W._add_worklog(cma, "ENG-1", 1, "x", "2026-12-04", "09:00")


def test_mcf_needs_billing(cma):
    cma._request.add(200, FIELDS).add(200, issue("MCF-5", parent="MCF-1")).add(200, issue("MCF-1", "Epic"))
    with pytest.raises(ValueError, match="no Billing"):
        W._add_worklog(cma, "MCF-5", 1, "x", "2026-12-04", "09:00")


@pytest.mark.parametrize("h,d,s,c,msg", [(0, None, None, "x", "between"), (12.5, None, None, "x", "between"),
                                         ("a", None, None, "x", "number"), (1, "12/04/2026", None, "x", "YYYY-MM-DD"),
                                         (1, None, "9:00", "x", "HH:MM"), (1, None, None, " ", "comment")])
def test_input_checks_before_any_call(cma, h, d, s, c, msg):
    with pytest.raises(ValueError, match=msg):
        W._add_worklog(cma, "ENG-1", h, c, d, s)
    assert cma._request.calls == []


def test_get_worklogs_pages(cma):
    w = lambda i: {"id": str(i), "author": {"displayName": "Mike"}, "started": "2026-12-04T17:05:00.000-0600",
                   "timeSpentSeconds": 900, "comment": {"type": "doc", "version": 1, "content": [
                       {"type": "paragraph", "content": [{"type": "text", "text": f"c{i}"}]}]}}
    cma._request.add(200, {"total": 3, "worklogs": [w(1), w(2)]}).add(200, {"total": 3, "worklogs": [w(3)]})
    out = W._get_worklogs(cma, "ENG-87")
    assert out["count"] == 3 and out["total_hours"] == 0.75 and out["worklogs"][2]["comment"].strip() == "c3"
    assert [c["params"]["startAt"] for c in cma._request.calls] == [0, 2]


CSV = """key,action,hours,date,start,text,status
ENG-87,worklog,0.25,2026-12-04,17:05,"step 0, captures",POSTED worklog 10085
ENG-38,worklog,0.50,2026-12-04,17:20,step 1,
ENG-1,description-append,,,,"Planned hours",DONE
ENG-39,worklog,1,2026-12-04,18:00,step 2,PENDING
"""


def _csv(tmp_path, text=CSV):
    p = tmp_path / "load.csv"
    p.write_text("﻿" + text, encoding="utf-8")
    return str(p)


def test_csv_preview_then_apply(cma, tmp_path):
    path = _csv(tmp_path)
    r = cma._request
    r.add(200, FIELDS).add(200, issue("ENG-38", bill="SOW", role="Engineer")).add(200, logs())
    r.add(200, issue("ENG-39", bill="SOW", role="Engineer")).add(200, logs())
    out = W._log_worklogs_csv(cma, path)
    assert out["rows_to_post"] == 2 and out["skipped_posted"] == 1 and out["posted"] == 0
    assert [x["line"] for x in out["rows"]] == [3, 5] and "_p" not in out["rows"][0]
    r.calls.clear()
    r.add(200, FIELDS).add(200, issue("ENG-38", bill="SOW", role="Engineer")).add(200, logs())
    r.add(200, issue("ENG-39", bill="SOW", role="Engineer")).add(200, logs())
    r.add(201, {"id": "10100"}).add(201, {"id": "10101"})
    out = W._log_worklogs_csv(cma, path, apply=True)
    assert out["posted"] == 2 and [x["worklog_id"] for x in out["rows"]] == ["10100", "10101"]
    assert [c["method"] for c in r.calls].count("POST") == 2
    assert all("_p" not in x for x in out["rows"])


def test_csv_one_refused_row_posts_nothing(cma, tmp_path):
    path = _csv(tmp_path)
    r = cma._request
    r.add(200, FIELDS).add(200, issue("ENG-38", bill="SOW")).add(200, logs()).add(200, issue("ENG-39", "Epic"))
    out = W._log_worklogs_csv(cma, path, apply=True)
    assert out["posted"] == 0 and out["refused"] == 1 and "nothing posted" in out["note"]
    assert out["rows"][1]["result"] == "refused" and "Epic" in out["rows"][1]["reason"]
    assert all(c["method"] == "GET" for c in r.calls)


def test_csv_refuses_level_2_row(cma, tmp_path):
    path = _csv(tmp_path)
    r = cma._request
    r.add(200, FIELDS).add(200, issue("ENG-38", bill="SOW", level=0)).add(200, logs()).add(200, issue("ENG-39", "Engagement", level=2))
    out = W._log_worklogs_csv(cma, path, apply=True)
    assert out["posted"] == 0 and out["refused"] == 1 and "nothing posted" in out["note"]
    assert out["rows"][1]["result"] == "refused" and "Engagement (level 2)" in out["rows"][1]["reason"]
    assert all(c["method"] == "GET" for c in r.calls)


def test_level_0_task_and_subtask_allowed(cma):
    for k, t, lv in (("ENG-87", "Task", 0), ("ENG-88", "Sub-task", -1)):
        cma._request.add(200, FIELDS).add(200, issue(k, t, bill="SOW", level=lv)).add(200, logs())
        assert W._add_worklog(cma, k, 1, "x", "2026-12-04", "09:00")["result"] == "preview"


def test_csv_stops_at_first_post_error(cma, tmp_path):
    path = _csv(tmp_path)
    r = cma._request
    r.add(200, FIELDS).add(200, issue("ENG-38", bill="SOW")).add(200, logs()).add(200, issue("ENG-39", bill="SOW")).add(200, logs())
    r.add(500, {"errorMessages": ["boom"]})
    out = W._log_worklogs_csv(cma, path, apply=True)
    assert out["posted"] == 0 and [x["result"] for x in out["rows"]] == ["error", "not_posted"]
    assert all("_p" not in x for x in out["rows"])


def test_csv_missing_columns(cma, tmp_path):
    with pytest.raises(ValueError, match="missing columns"):
        W._log_worklogs_csv(cma, _csv(tmp_path, "key,hours\nENG-1,1\n"))


def test_tools_registered(cma, stub_mcp):
    W.register(stub_mcp, lambda: cma)
    assert {"add_worklog", "get_worklogs", "log_worklogs_csv"} <= set(stub_mcp.tools)
