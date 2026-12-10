"""bulk_update (handoff 2026-12-09_1313 item 9). Editmeta / issue shapes as MDRN ENG (2026-12-07); values synthetic."""

import time

import pytest

from jira_mcp import bulk_update as B
from jira_mcp import resolve
from tests.conftest import CLIENT, ENG_TYPES, mf

PROGRAM = mf("customfield_10104", "Program", "option", "select",
             [{"id": "300", "value": "Ops"}, {"id": "301", "value": "Project"}])
EDIT = [CLIENT, PROGRAM, mf("summary", "Summary")]


def seed_edit(c, *keys):
    now = time.monotonic()
    cache = c.__dict__.setdefault("_meta_cache", {})
    for k in keys:
        cache[f"edit:{k}"] = (now, [resolve._norm(f) for f in EDIT])
    cache["types:ENG"] = (now, [{"id": t["id"], "name": t["name"], "level": t["hierarchyLevel"], "subtask": t["subtask"]}
                                for t in ENG_TYPES["issueTypes"]])
    return c


def cur(key, **f):
    return {"key": key, "fields": f}


def writes(c):
    return [x for x in c._request.calls if x["method"] != "GET"]


def test_preview_table_and_no_writes(pwp):
    seed_edit(pwp, "ENG-1", "ENG-2")
    pwp._request.add(200, cur("ENG-1", customfield_10104={"value": "Ops"})).add(200, cur("ENG-2", customfield_10104=None))
    out = B._bulk_update(pwp, ["eng-1", "ENG-2"], None, {"Program": None}, None, False)
    assert out["result"] == "preview" and out["to_change"] == 1 and writes(pwp) == []
    assert out["rows"] == [{"key": "ENG-1", "field": "Program", "old": "Ops", "new": "", "result": "change"},
                           {"key": "ENG-2", "field": "Program", "old": "", "new": "", "result": "unchanged"}]


def test_apply_writes_changed_only_without_notify(pwp):
    seed_edit(pwp, "ENG-1", "ENG-2")
    pwp._request.add(200, cur("ENG-1", customfield_10098={"value": "DHR"})).add(200, cur("ENG-2", customfield_10098={"value": "MCF"}))
    pwp._request.add(204, None)
    out = B._bulk_update(pwp, ["ENG-1", "ENG-2"], None, {"client": "mcf"}, None, True)
    w = writes(pwp)
    assert out["result"] == "applied" and out["written"] == ["ENG-1"] and len(w) == 1
    assert w[0]["endpoint"] == "/rest/api/3/issue/ENG-1" and w[0]["params"] == {"notifyUsers": "false"}
    assert w[0]["json"] == {"fields": {"customfield_10098": {"id": "10200"}}}


def test_one_refused_issue_writes_nothing(pwp):
    seed_edit(pwp, "ENG-1", "ENG-2")
    meta = {"fields": {f["fieldId"]: f for f in EDIT}}
    pwp._request.add(200, meta).add(200, meta).add(200, meta)   # LG-0757: each refusal re-reads the edit screen once
    out = B._bulk_update(pwp, ["ENG-1", "ENG-2"], None, {"Program": "Nope"}, None, True)
    assert out["result"] == "refused" and {r["key"] for r in out["refused"]} == {"ENG-1", "ENG-2"} and writes(pwp) == []


def test_reparent_checked_and_shown(pwp):
    seed_edit(pwp, "ENG-5")
    pwp._request.add(200, {"key": "ENG-5", "fields": {"issuetype": {"name": "Task", "hierarchyLevel": 0}, "project": {"key": "ENG"}}})
    pwp._request.add(200, {"key": "ENG-9", "fields": {"issuetype": {"name": "Epic", "hierarchyLevel": 1}, "project": {"key": "ENG"}}})
    pwp._request.add(200, cur("ENG-5", parent={"key": "ENG-1"}))
    out = B._bulk_update(pwp, ["ENG-5"], None, None, "eng-9", False)
    assert out["rows"] == [{"key": "ENG-5", "field": "Parent", "old": "ENG-1", "new": "ENG-9", "result": "change"}]


def test_reparent_wrong_level_refused(pwp):
    seed_edit(pwp, "ENG-5")
    pwp._request.add(200, {"key": "ENG-5", "fields": {"issuetype": {"name": "Task", "hierarchyLevel": 0}, "project": {"key": "ENG"}}})
    pwp._request.add(200, {"key": "ENG-7", "fields": {"issuetype": {"name": "Task", "hierarchyLevel": 0}, "project": {"key": "ENG"}}})
    out = B._bulk_update(pwp, ["ENG-5"], None, None, "ENG-7", True)
    assert out["result"] == "refused" and "invalid_parent" in out["refused"][0]["reason"] and writes(pwp) == []


def test_stops_at_first_error(pwp):
    seed_edit(pwp, "ENG-1", "ENG-2", "ENG-3")
    for k in ("ENG-1", "ENG-2", "ENG-3"):
        pwp._request.add(200, cur(k, customfield_10104=None))
    pwp._request.add(204, None).add(400, {"errors": {"customfield_10104": "bad"}})
    out = B._bulk_update(pwp, ["ENG-1", "ENG-2", "ENG-3"], None, {"Program": "Ops"}, None, True)
    assert out["result"] == "error" and out["written"] == ["ENG-1"] and out["error"]["key"] == "ENG-2"
    assert out["not_written"] == ["ENG-3"] and len(writes(pwp)) == 2


def test_jql_selects_keys(pwp):
    seed_edit(pwp, "ENG-1")
    pwp._request.add(200, {"issues": [{"key": "ENG-1", "fields": {}}], "isLast": True}).add(200, cur("ENG-1", customfield_10104=None))
    out = B._bulk_update(pwp, None, "project = ENG", {"Program": "Ops"}, None, False)
    assert out["issues"] == 1 and out["rows"][0]["new"] == "Ops"


@pytest.mark.parametrize("kw,msg", [({"keys": ["ENG-1"], "jql": "x"}, "not both"), ({}, "not both"),
                                    ({"keys": ["ENG-1"], "fields": {"timetracking": "3h"}}, "time tracking"),
                                    ({"keys": ["ENG-1"]}, "nothing to change")])
def test_argument_refusals(pwp, kw, msg):
    args = dict(keys=None, jql=None, fields={"Program": "Ops"}, parent=None, confirm=True)
    args.update(kw)
    if "fields" not in kw and kw.get("keys") == ["ENG-1"] and len(kw) == 1:
        args["fields"] = None
    with pytest.raises(ValueError, match=msg):
        B._bulk_update(pwp, args["keys"], args["jql"], args["fields"], args["parent"], args["confirm"])
    assert pwp._request.calls == []
