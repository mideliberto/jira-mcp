"""Time tracking: read (get_issue, search_issues), clear (update_issue), set on create (2026-12-07 handoff
2026-12-07_0655 jira-mdrn estimate fields). Shapes copied from MDRN ENG (ENG-314 read, ENG editmeta /
createmeta 2026-12-07); values synthetic."""

import pytest

from jira_mcp import server
from tests.conftest import CLIENT, ENG_TYPES, _client, meta_fields, pri, seed_meta

MDRN_URL = "https://mdrn-example.atlassian.net"
TT_FIELD = {"fieldId": "timetracking", "key": "timetracking", "name": "Time tracking", "required": False,
            "hasDefaultValue": False, "operations": ["set", "edit"],
            "schema": {"type": "timetracking", "system": "timetracking"}}
ENG_TASK = meta_fields(pri("P1", "P2", "P3", "P4"), CLIENT, TT_FIELD)
ENG_NO_TT = meta_fields(pri("P1", "P2", "P3", "P4"), CLIENT)
EDIT = {"fields": {"priority": pri("P1", "P2", "P3", "P4"), "customfield_10098": CLIENT,
                   "timetracking": {k: v for k, v in TT_FIELD.items() if k != "fieldId"}}}
TT_8H = {"originalEstimate": "1d", "remainingEstimate": "0m", "timeSpent": "15m",
         "originalEstimateSeconds": 28800, "remainingEstimateSeconds": 0, "timeSpentSeconds": 900}
TT_3H = {"originalEstimate": "3h", "remainingEstimate": "3h",
         "originalEstimateSeconds": 10800, "remainingEstimateSeconds": 10800}


@pytest.fixture
def mdrn(monkeypatch):
    monkeypatch.delenv("JIRA_DEFAULTS", raising=False)
    c = _client(MDRN_URL)
    seed_meta(c, "ENG", ENG_TYPES, {"10015": ENG_TASK, "10016": ENG_NO_TT})
    monkeypatch.setattr(server, "_client", c)
    return c


def issue_body(key, tt, agg_orig, agg_spent):
    return {"key": key, "fields": {"summary": "s", "project": {"key": "ENG"}, "updated": "u",
                                   "issuetype": {"name": "Task"}, "timetracking": tt,
                                   "aggregatetimeoriginalestimate": agg_orig, "aggregatetimespent": agg_spent}}


def put_body(c):
    puts = [x for x in c._request.calls if x["method"] == "PUT"]
    assert len(puts) == 1
    return puts[0]["json"]


# --- read -------------------------------------------------------------------

def test_get_issue_returns_timetracking(mdrn):
    mdrn._request.add(200, issue_body("ENG-314", TT_8H, 28800, 900))
    out = server.get_issue("ENG-314")
    assert out["timetracking"] == TT_8H
    assert out["aggregatetimeoriginalestimate"] == 28800
    assert out["aggregatetimespent"] == 900


def test_get_issue_no_estimate_is_empty_not_missing(mdrn):
    mdrn._request.add(200, issue_body("ENG-1", {}, None, None))
    out = server.get_issue("ENG-1")
    assert out["timetracking"] == {} and out["aggregatetimeoriginalestimate"] is None


def test_search_returns_requested_timetracking(mdrn):
    mdrn._request.add(200, {"issues": [{"key": "ENG-314", "fields": {"timetracking": TT_8H}}], "isLast": True})
    out = server.search_issues("key = ENG-314", fields=["timetracking"])
    assert mdrn._request.calls[0]["params"]["fields"] == "timetracking"
    assert out["issues"][0]["timetracking"] == TT_8H


def test_search_default_fields_shape_unchanged(mdrn):
    mdrn._request.add(200, {"issues": [{"key": "ENG-1", "fields": {"summary": "s", "timetracking": TT_8H}}],
                            "isLast": True})
    out = server.search_issues("key = ENG-1")
    assert out["issues"][0] == {"key": "ENG-1", "summary": "s", "status": None, "created": None, "updated": None}


# --- clear / set on update ----------------------------------------------------

@pytest.mark.parametrize("value", [{"originalEstimate": ""}, {"originalEstimate": None}, "", None])
def test_update_clear_uses_edit_operation(mdrn, value):
    mdrn._request.add(200, EDIT)
    mdrn._request.add(204, None)
    mdrn._request.add(200, issue_body("ENG-9", {}, None, None))
    out = server.update_issue(issue_key="ENG-9", fields={"timetracking": value})
    body = put_body(mdrn)
    assert body["update"] == {"timetracking": [{"edit": {"originalEstimate": ""}}]}
    assert "timetracking" not in body["fields"]   # the fields form is the 204 no-op
    assert out["timetracking"] == {}


def test_update_clear_not_applied_raises(mdrn):
    mdrn._request.add(200, EDIT)
    mdrn._request.add(204, None)
    mdrn._request.add(200, issue_body("ENG-9", TT_3H, 10800, None))
    with pytest.raises(ValueError, match=r"not_applied: ENG-9 time tracking \['originalEstimate'\] reads back"):
        server.update_issue(issue_key="ENG-9", fields={"timetracking": {"originalEstimate": ""}})


def test_update_raw_custom_fields_noop_is_caught(mdrn):
    mdrn._request.add(204, None)
    mdrn._request.add(200, issue_body("ENG-9", TT_3H, 10800, None))
    with pytest.raises(ValueError, match="not_applied"):
        server.update_issue(issue_key="ENG-9", custom_fields={"timetracking": {"originalEstimate": ""}})


def test_update_set_by_name_reads_back(mdrn):
    mdrn._request.add(200, EDIT)
    mdrn._request.add(204, None)
    mdrn._request.add(200, issue_body("ENG-9", TT_3H, 10800, None))
    out = server.update_issue(issue_key="ENG-9", fields={"Time tracking": "3h"})
    body = put_body(mdrn)
    assert body["fields"]["timetracking"] == {"originalEstimate": "3h"} and "update" not in body
    assert out["timetracking"] == TT_3H


def test_update_other_fields_result_unchanged(mdrn):
    mdrn._request.add(204, None)
    mdrn._request.add(200, issue_body("ENG-9", TT_3H, 10800, None))
    assert server.update_issue(issue_key="ENG-9", summary="x") == {"key": "ENG-9", "updated": "u"}


@pytest.mark.parametrize("bad", ["3", "three hours", {"originalEstimate": "3x"}, {"estimate": "3h"}])
def test_update_bad_value_refused_before_put(mdrn, bad):
    mdrn._request.add(200, EDIT)
    with pytest.raises(ValueError, match="invalid_value: Time tracking"):
        server.update_issue(issue_key="ENG-9", fields={"timetracking": bad})
    assert not any(c["method"] == "PUT" for c in mdrn._request.calls)


# --- create -------------------------------------------------------------------

def created(c):
    post = [x for x in c._request.calls if x["method"] == "POST"]
    assert len(post) == 1
    return post[0]["json"]["fields"]


@pytest.mark.parametrize("kw", [{"original_estimate": "3h"}, {"fields": {"timetracking": "3h"}},
                                {"fields": {"Time tracking": {"originalEstimate": "3h"}}}])
def test_create_sets_original_estimate(mdrn, kw):
    mdrn._request.add(201, {"key": "ENG-1", "id": "1"})
    server.create_issue(project="ENG", issue_type="Task", summary="s", **kw)
    assert created(mdrn)["timetracking"] == {"originalEstimate": "3h"}


def test_create_estimate_with_remaining(mdrn):
    mdrn._request.add(201, {"key": "ENG-1", "id": "1"})
    server.create_issue(project="ENG", issue_type="Task", summary="s", original_estimate="1d  4h",
                        fields={"timetracking": {"remainingEstimate": "2h"}})
    assert created(mdrn)["timetracking"] == {"remainingEstimate": "2h", "originalEstimate": "1d 4h"}


@pytest.mark.parametrize("bad", ["3", "3 hours", "", "h"])
def test_create_bad_estimate_refused_before_jira(mdrn, bad):
    with pytest.raises(ValueError, match="invalid_value: Time tracking"):
        server.create_issue(project="ENG", issue_type="Task", summary="s", original_estimate=bad)
    assert mdrn._request.calls == []


def test_create_estimate_not_on_screen_refused(mdrn):
    mdrn._request.add(200, {"key": "ENG-2", "fields": {"issuetype": {"name": "Task", "hierarchyLevel": 0},
                                                       "project": {"key": "ENG"}}})
    with pytest.raises(ValueError, match="unknown_field: Time tracking is not on the ENG/Sub-task screen"):
        server.create_issue(project="ENG", issue_type="Sub-task", summary="s", parent="ENG-2",
                            original_estimate="3h")
    assert not any(c["method"] == "POST" for c in mdrn._request.calls)


def test_create_estimate_twice_refused(mdrn):
    with pytest.raises(ValueError, match="pass one"):
        server.create_issue(project="ENG", issue_type="Task", summary="s", original_estimate="3h",
                            fields={"timetracking": "2h"})
