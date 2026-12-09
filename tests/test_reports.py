"""worklog_report, get_tree, get_edit_fields (handoff 2026-12-09_1313 items 11-13). Shapes as MDRN (field list,
search/jql, issue, worklog, editmeta on 2026-12-09); values synthetic."""

import csv
import time

import pytest

from jira_mcp import reports as R
from jira_mcp import resolve
from tests.conftest import CLIENT, mf

FIELDS = [{"id": "customfield_10060", "name": "Billing"}, {"id": "customfield_10066", "name": "Billing role"},
          {"id": "customfield_10098", "name": "Client"}, {"id": "customfield_10200", "name": "Budget"}]   # no Rolled-up hours


def node(key, t, lvl, parent=None, hours=0, **cf):
    f = {"summary": f"{key} s", "issuetype": {"name": t, "hierarchyLevel": lvl}, "status": {"name": "To Do"},
         "timespent": int(hours * 3600) or None}
    if parent:
        f["parent"] = {"key": parent}
    for k, v in cf.items():
        f[{"billing": "customfield_10060", "role": "customfield_10066", "client": "customfield_10098",
           "budget": "customfield_10200"}[k]] = {"value": v} if k != "budget" else v
    return {"key": key, "fields": f}


def search(*nodes):   # search/jql returns summary / status flattened by JiraClient
    return {"issues": [{"key": n["key"], "fields": n["fields"]} for n in nodes], "isLast": True}


def wl(i, day, h, who="Mike"):
    return {"id": str(i), "started": f"{day}T09:00:00.000-0600", "timeSpentSeconds": int(h * 3600), "author": {"displayName": who}}


ENGAGEMENT = node("ENG-200", "Engagement", 2, client="MCF")
EPIC = node("ENG-105", "Epic", 1, "ENG-200", billing="SOW")
TASK = node("ENG-124", "Task", 0, "ENG-105", hours=1.5, role="Senior engineer")
SUB = node("ENG-130", "Sub-task", -1, "ENG-124", hours=0.5, billing="IR", role="Architect")


@pytest.fixture
def export(tmp_path, monkeypatch):
    monkeypatch.setattr(R, "EXPORT_ROOT", str(tmp_path))
    return tmp_path


def test_report_resolves_chain_filters_dates_and_writes_csv(pwp, export):
    r = pwp._request
    r.add(200, FIELDS).add(200, search(TASK, SUB))
    r.add(200, EPIC).add(200, ENGAGEMENT)                              # chain of ENG-124 (task is cached from the search)
    r.add(200, {"worklogs": [wl(1, "2026-12-02", 1.0), wl(2, "2026-11-30", 0.5)], "total": 2})
    r.add(200, {"worklogs": [wl(3, "2026-12-03", 0.5)], "total": 1})
    out = R._worklog_report(pwp, None, "mcf", "2026-12-01", "2026-12-08", None, True, False)
    assert 'worklogDate >= "2026-12-01"' in r.calls[1]["params"]["jql"]
    assert out["worklogs"] == 2 and out["total_hours"] == 1.5
    assert out["by_billing"] == {"SOW": 1.0, "IR": 0.5} and out["by_role"] == {"Senior engineer": 1.0, "Architect": 0.5}
    rows = list(csv.DictReader(open(out["path"], encoding="utf-8")))
    assert rows[0]["issue"] == "ENG-124" and rows[0]["client"] == "MCF" and rows[0]["epic"] == "ENG-105"
    assert rows[0]["level2"] == "ENG-200" and rows[0]["level2_type"] == "Engagement"
    assert rows[1]["issue"] == "ENG-130" and rows[1]["billing"] == "IR"


def test_report_client_filter_drops_other_clients(pwp, export):
    other = node("DESK-9", "Task", 0, hours=1, client="DHR")
    pwp._request.add(200, FIELDS).add(200, search(other))
    out = R._worklog_report(pwp, None, "MCF", "2026-12-01", "2026-12-08", None, True, False)
    assert out["worklogs"] == 0 and len(pwp._request.calls) == 2   # no worklog fetch for a filtered-out issue


def test_report_jql_includes_children(pwp, export):
    r = pwp._request
    r.add(200, FIELDS).add(200, search(EPIC)).add(200, search(TASK)).add(200, search())
    r.add(200, ENGAGEMENT).add(200, {"worklogs": [wl(1, "2026-12-02", 1.5)], "total": 1})
    out = R._worklog_report(pwp, "key = ENG-105", None, "2026-12-01", "2026-12-08", "eng105.csv", True, False)
    assert r.calls[2]["params"]["jql"] == "parent in (ENG-105) ORDER BY key" and out["worklogs"] == 1


@pytest.mark.parametrize("name", ["..\\evil.csv", "C:\\Windows\\x.csv", "x.txt"])
def test_report_path_must_be_csv_under_root(pwp, export, name):
    with pytest.raises(ValueError, match="under|end in .csv"):
        R._worklog_report(pwp, None, None, "2026-12-01", "2026-12-08", name, True, False)
    assert pwp._request.calls == []


def test_report_refuses_overwrite_and_bad_dates(pwp, export):
    (export / "x.csv").write_text("old")
    with pytest.raises(ValueError, match="exists; pass overwrite=True"):
        R._worklog_report(pwp, None, None, "2026-12-01", "2026-12-08", "x.csv", True, False)
    with pytest.raises(ValueError, match="until is before since"):
        R._worklog_report(pwp, None, None, "2026-12-08", "2026-12-01", None, True, False)
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        R._worklog_report(pwp, None, None, "12/1/2026", "2026-12-08", None, True, False)


def test_tree_order_resolution_and_subtree_hours(pwp):
    r = pwp._request
    t2 = node("ENG-125", "Task", 0, "ENG-105", hours=2)
    r.add(200, FIELDS).add(200, EPIC).add(200, search(TASK, t2)).add(200, search(SUB)).add(200, search())
    r.add(200, ENGAGEMENT)
    out = R._get_tree(pwp, "eng-105", 3)
    assert [x["key"] for x in out["rows"]] == ["ENG-105", "ENG-124", "ENG-130", "ENG-125"]
    by = {x["key"]: x for x in out["rows"]}
    assert by["ENG-105"]["hours_subtree"] == 4.0 and by["ENG-124"]["hours_subtree"] == 2.0
    assert by["ENG-124"]["billing"] is None and by["ENG-124"]["billing_resolved"] == "SOW" and by["ENG-124"]["client"] == "MCF"
    assert by["ENG-130"]["billing_resolved"] == "IR" and by["ENG-130"]["depth"] == 2
    assert out["fields_missing_on_site"] == ["Rolled-up hours"]


def test_tree_depth_bounds(pwp):
    with pytest.raises(ValueError, match="depth"):
        R._get_tree(pwp, "ENG-1", 9)


def test_get_edit_fields(pwp):
    pwp.__dict__.setdefault("_meta_cache", {})["edit:ENG-1"] = (time.monotonic(), [resolve._norm(f) for f in
                                                                                  [CLIENT, mf("summary", "Summary")]])
    out = R._get_edit_fields(pwp, "eng-1")
    assert out["issue"] == "ENG-1" and out["fields"][0]["name"] == "Client" and "MCF" in out["fields"][0]["allowed"]
    assert out["fields"][1] == {"name": "Summary", "id": "summary", "required": False, "type": "string"}
