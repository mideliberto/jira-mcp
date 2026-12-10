"""worklog_edit.py: delete_worklog / update_worklog / move_worklog (handoff 2026-12-10_1350). Worklog shapes as
GET /issue/{key}/worklog on the MDRN site; values synthetic."""

import pytest

from jira_mcp import worklog_edit as E
from tests.test_worklogs import FIELDS, issue, logs


def wl(wid, secs, started="2026-12-04T09:00:00.000-0600", text="did it", author="Mike"):
    return {"id": wid, "timeSpentSeconds": secs, "started": started, "author": {"displayName": author},
            "comment": {"type": "doc", "version": 1,
                        "content": [{"type": "paragraph", "content": [{"type": "text", "text": text}]}]}}


def writes(c):
    return [x for x in c._request.calls if x["method"] in ("POST", "PUT", "DELETE")]


def test_chicago_converts_any_offset():
    assert E._chicago("2026-12-04T15:00:00.000+0000") == ("2026-12-04", "09:00")
    assert E._chicago("2026-07-01T09:30:00.000-0500") == ("2026-07-01", "09:30")


def test_delete_preview_apply_and_unknown_id(cma):
    r = cma._request
    r.add(200, logs(wl("10077", 1800), wl("10078", 3600)))
    out = E._delete_worklog(cma, "eng-303", "10077", False)
    assert out["result"] == "preview" and out["total_hours_before"] == 1.5 and out["total_hours_after"] == 1.0
    assert writes(cma) == []
    r.add(200, logs(wl("10077", 1800), wl("10078", 3600))).add(204, None).add(200, logs(wl("10078", 3600)))
    out = E._delete_worklog(cma, "ENG-303", "10077", True)
    d = writes(cma)[0]
    assert d["endpoint"] == "/rest/api/3/issue/ENG-303/worklog/10077"
    assert d["params"] == {"adjustEstimate": "leave", "notifyUsers": "false"}
    assert out["result"] == "deleted" and out["total_hours_read_back"] == 1.0
    r.add(200, logs(wl("10078", 3600)))
    with pytest.raises(ValueError, match=r"not on ENG-303.*10078"):
        E._delete_worklog(cma, "ENG-303", "99", True)


def test_update_hours_only_keeps_start_and_text(cma):
    r = cma._request
    r.add(200, logs(wl("10088", 1800)))
    out = E._update_worklog(cma, "ENG-57", "10088", 0.25, None, None, None, False)
    assert out["result"] == "preview" and out["changes"] == ["timeSpentSeconds"] and out["total_hours_after"] == 0.25
    r.add(200, logs(wl("10088", 1800))).add(200, {}).add(200, logs(wl("10088", 900)))
    out = E._update_worklog(cma, "ENG-57", "10088", 0.25, None, None, None, True)
    put = writes(cma)[0]
    assert put["json"] == {"timeSpentSeconds": 900} and put["params"]["adjustEstimate"] == "leave"
    assert out["result"] == "updated"


def test_update_refusals(cma):
    with pytest.raises(ValueError, match="nothing to change"):
        E._update_worklog(cma, "ENG-57", "1", None, None, None, None, True)
    cma._request.add(200, logs(wl("1", 1800))).add(200, logs(wl("1", 1800))).add(200, logs(wl("1", 1800)))
    with pytest.raises(ValueError, match="between 0 and 12"):
        E._update_worklog(cma, "ENG-57", "1", 13, None, None, None, True)
    with pytest.raises(ValueError, match="HH:MM"):
        E._update_worklog(cma, "ENG-57", "1", None, None, "9am", None, True)
    with pytest.raises(ValueError, match="already has those values"):
        E._update_worklog(cma, "ENG-57", "1", 0.5, None, "09:00", "did it", True)
    assert writes(cma) == []


def src_tgt(r, tgt_logs, tgt=None):
    r.add(200, logs(wl("10094", 3600)))                                   # source worklogs
    r.add(200, FIELDS).add(200, tgt or issue("ENG-529", bill="SOW", role="Engineer"))
    r.add(200, tgt_logs)                                                  # target worklogs (dup check)
    r.add(200, {"displayName": "Mike"})                                   # /myself


def test_move_adds_then_deletes(cma):
    r = cma._request
    src_tgt(r, logs())
    out = E._move_worklog(cma, "ENG-161", "10094", "ENG-529", False)
    assert out["result"] == "preview" and out["steps"] == ["add on ENG-529", "delete 10094 on ENG-161"]
    assert out["totals_after"] == {"ENG-161": 0.0, "ENG-529": 1.0} and writes(cma) == []
    src_tgt(r, logs())
    r.add(201, {"id": "10200"}).add(204, None).add(200, logs()).add(200, logs(wl("10200", 3600)))
    out = E._move_worklog(cma, "ENG-161", "10094", "ENG-529", True)
    post, delete = writes(cma)
    assert post["endpoint"] == "/rest/api/3/issue/ENG-529/worklog" and post["json"]["timeSpentSeconds"] == 3600
    assert post["json"]["started"] == "2026-12-04T09:00:00.000-0600"
    assert delete["endpoint"] == "/rest/api/3/issue/ENG-161/worklog/10094"
    assert out["result"] == "moved" and out["new_worklog_id"] == "10200"


def test_move_when_target_already_has_it_only_deletes(cma):
    r = cma._request
    src_tgt(r, logs(wl("10123", 3600)))
    r.add(204, None).add(200, logs()).add(200, logs(wl("10123", 3600)))
    out = E._move_worklog(cma, "ENG-16", "10094", "ENG-529", True)
    assert [w["method"] for w in writes(cma)] == ["DELETE"]
    assert out["result"] == "moved" and out["new_worklog_id"] == "10123" and out["totals_after"]["ENG-529"] == 1.0


def test_move_refused_on_epic_target_nothing_written(cma):
    r = cma._request
    r.add(200, logs(wl("10094", 3600))).add(200, FIELDS).add(200, issue("ENG-500", "Epic", level=1))
    with pytest.raises(ValueError, match="Epic"):
        E._move_worklog(cma, "ENG-161", "10094", "ENG-500", True)
    assert writes(cma) == []


def test_move_delete_failure_reports_both(cma):
    r = cma._request
    src_tgt(r, logs())
    r.add(201, {"id": "10200"}).add(403, {"errorMessages": ["no"]})
    out = E._move_worklog(cma, "ENG-161", "10094", "ENG-529", True)
    assert out["result"] == "added_not_deleted" and out["new_worklog_id"] == "10200"
    assert "delete_worklog('ENG-161', '10094')" in out["note"]
