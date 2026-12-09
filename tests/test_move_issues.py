"""move_issues (handoff 2026-12-09_1313 item 10). Issue / search shapes as MDRN ENG; bulk move body and queue shape
per the Jira Cloud v3 bulk API docs (apply path not yet run live); values synthetic."""

import time

import pytest

from jira_mcp import move_issues as M
from tests.conftest import ENG_TYPES

TYPES = dict(ENG_TYPES, issueTypes=ENG_TYPES["issueTypes"] + [
    {"id": "10006", "name": "Story", "hierarchyLevel": 0, "subtask": False},
    {"id": "10051", "name": "Engagement", "hierarchyLevel": 2, "subtask": False}])


def seed(c):
    c.__dict__.setdefault("_meta_cache", {})["types:ENG"] = (time.monotonic(), [
        {"id": t["id"], "name": t["name"], "level": t["hierarchyLevel"], "subtask": t["subtask"]} for t in TYPES["issueTypes"]])
    return c


def iss(key, t, lvl, parent=None, status="To Do"):
    f = {"issuetype": {"name": t, "hierarchyLevel": lvl}, "project": {"key": "ENG", "id": "10007"},
         "status": {"name": status}, "summary": f"{key} s"}
    if parent:
        f["parent"] = {"key": parent}
    return {"key": key, "id": key.split("-")[1], "fields": f}


def kids(*k):
    return {"issues": [{"key": key, "fields": {"issuetype": {"name": t, "hierarchyLevel": l}}} for key, t, l in k], "isLast": True}


def writes(c):
    return [x for x in c._request.calls if x["method"] != "GET"]


def test_epic_with_task_children_refused(pwp):
    seed(pwp)._request.add(200, iss("ENG-110", "Epic", 1, "ENG-200")).add(200, kids(("ENG-121", "Task", 0)))
    pwp._request.add(200, iss("ENG-200", "Engagement", 2))
    out = M._move_issues(pwp, ["ENG-110"], "story", None, True)
    assert out["result"] == "refused" and "re-parent them first" in out["problems"][0] and writes(pwp) == []
    assert out["rows"][0]["children_that_cannot_stay"] == ["ENG-121 Task"]


def test_parent_no_longer_fits_needs_target_parent(pwp):
    seed(pwp)._request.add(200, iss("ENG-119", "Epic", 1, "ENG-200")).add(200, kids()).add(200, iss("ENG-200", "Engagement", 2))
    out = M._move_issues(pwp, ["ENG-119"], "Story", None, False)
    assert out["result"] == "refused" and "pass target_parent" in out["problems"][0]


def test_preview_with_target_parent(pwp):
    seed(pwp)._request.add(200, iss("ENG-119", "Epic", 1, "ENG-200")).add(200, iss("ENG-1", "Epic", 1)).add(200, kids())
    out = M._move_issues(pwp, ["ENG-119"], "Story", "ENG-1", False)
    assert out["result"] == "preview" and out["rows"][0]["old"] == "ENG Epic (level 1)" and out["rows"][0]["new"] == "ENG Story (level 0)"
    assert out["rows"][0]["parent_after"] == "ENG-1" and writes(pwp) == []


def test_target_parent_wrong_level_refused(pwp):
    seed(pwp)._request.add(200, iss("ENG-119", "Epic", 1)).add(200, iss("ENG-200", "Engagement", 2))
    with pytest.raises(ValueError, match="goes under a level-1 issue"):
        M._move_issues(pwp, ["ENG-119"], "Story", "ENG-200", True)


def test_subtask_needs_target_parent(pwp):
    seed(pwp)._request.add(200, iss("ENG-5", "Task", 0))
    with pytest.raises(ValueError, match="needs target_parent"):
        M._move_issues(pwp, ["ENG-5"], "Sub-task", None, True)


def test_mixed_projects_refused(pwp):
    seed(pwp)
    other = iss("MCF-1", "Epic", 1)
    other["fields"]["project"] = {"key": "MCF", "id": "10001"}
    pwp._request.add(200, iss("ENG-1", "Epic", 1)).add(200, other)
    with pytest.raises(ValueError, match="different projects"):
        M._move_issues(pwp, ["ENG-1", "MCF-1"], "Story", None, True)


def test_apply_submits_one_move_polls_and_reads_back(pwp, monkeypatch):
    monkeypatch.setattr(M.time, "sleep", lambda s: None)
    seed(pwp)._request.add(200, iss("ENG-119", "Epic", 1)).add(200, kids())
    pwp._request.add(201, {"taskId": "77"}).add(200, {"status": "RUNNING"}).add(200, {"status": "COMPLETE", "failedAccessibleIssues": {}})
    pwp._request.add(200, iss("ENG-119", "Story", 0, status="Backlog"))
    out = M._move_issues(pwp, ["ENG-119"], "Story", None, True)
    w = writes(pwp)
    assert len(w) == 1 and w[0]["endpoint"] == "/rest/api/3/bulk/issues/move"
    assert w[0]["json"]["sendBulkNotification"] is False
    assert w[0]["json"]["targetToSourcesMapping"]["10007,10006"]["issueIdsOrKeys"] == ["ENG-119"]
    assert out["result"] == "moved" and out["status_after"] == {"ENG-119": "Backlog"}


def test_apply_partial_when_type_did_not_change(pwp, monkeypatch):
    monkeypatch.setattr(M.time, "sleep", lambda s: None)
    seed(pwp)._request.add(200, iss("ENG-119", "Epic", 1)).add(200, kids())
    pwp._request.add(201, {"taskId": "77"}).add(200, {"status": "COMPLETE", "failedAccessibleIssues": {"10119": ["x"]}})
    pwp._request.add(200, iss("ENG-119", "Epic", 1))
    out = M._move_issues(pwp, ["ENG-119"], "Story", None, True)
    assert out["result"] == "partial" and out["not_moved"] == ["ENG-119"] and out["failed"] == {"10119": ["x"]}


def test_cross_project_preview_and_mapping(pwp, monkeypatch):
    monkeypatch.setattr(M.time, "sleep", lambda s: None)
    seed(pwp)
    src = iss("MDRN-14", "Epic", 1)
    src["fields"]["project"] = {"key": "MDRN", "id": "10010"}
    pwp._request.add(200, src).add(200, {"id": "10007", "key": "ENG"}).add(200, kids())
    out = M._move_issues(pwp, ["MDRN-14"], "Epic", None, False, "eng")
    assert out["result"] == "preview" and out["rows"][0]["new"] == "ENG Epic (level 1)" and "note_cross_project" in out
    moved = iss("ENG-500", "Epic", 1)
    pwp._request.add(200, src).add(200, {"id": "10007", "key": "ENG"}).add(200, kids())
    pwp._request.add(201, {"taskId": "9"}).add(200, {"status": "COMPLETE"}).add(200, moved)
    out = M._move_issues(pwp, ["MDRN-14"], "Epic", None, True, "ENG")
    post = [c for c in pwp._request.calls if c["method"] == "POST"][0]["json"]
    assert list(post["targetToSourcesMapping"]) == ["10007,10000"]
    assert out["result"] == "moved" and out["new_keys"] == {"MDRN-14": "ENG-500"}


def test_subtask_to_task_needs_drop_parent_or_target(pwp):
    seed(pwp)._request.add(200, iss("ENG-130", "Sub-task", -1, "ENG-124")).add(200, kids()).add(200, iss("ENG-124", "Task", 0))
    out = M._move_issues(pwp, ["ENG-130"], "Task", None, False)
    assert out["result"] == "refused" and "drop_parent=True" in out["problems"][0]
    seed(pwp)._request.add(200, iss("ENG-130", "Sub-task", -1, "ENG-124")).add(200, kids())
    out = M._move_issues(pwp, ["ENG-130"], "Task", None, False, None, True)
    assert out["result"] == "preview" and out["rows"][0]["parent_after"] is None


def test_target_parent_and_drop_parent_exclusive(pwp):
    seed(pwp)._request.add(200, iss("ENG-130", "Sub-task", -1, "ENG-124"))
    with pytest.raises(ValueError, match="not both"):
        M._move_issues(pwp, ["ENG-130"], "Task", "ENG-1", True, None, True)


def test_unchanged(pwp):
    seed(pwp)._request.add(200, iss("ENG-3", "Story", 0)).add(200, kids())
    assert M._move_issues(pwp, ["ENG-3"], "Story", None, True)["result"] == "unchanged" and writes(pwp) == []
