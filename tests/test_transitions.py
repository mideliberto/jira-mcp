"""transition_issue resolution (handoff 2026-12-11_0815). Shapes as GET /issue/{key}/transitions?expand=transitions.fields
on the MDRN site 2026-12-11 (two resolutions named Done, 10000 used, 10001 never); values synthetic."""

import pytest

from jira_mcp import server
from jira_mcp import transitions as T

ALLOWED = [{"id": "10000", "name": "Done"}, {"id": "10001", "name": "Done"}, {"id": "10002", "name": "Won't Do"},
           {"id": "10003", "name": "Duplicate"}]
DONE = {"id": "41", "name": "Done", "to": {"name": "Done", "statusCategory": {"key": "done"}},
        "fields": {"resolution": {"required": True, "allowedValues": ALLOWED}}}
PROG = {"id": "31", "name": "In Progress", "to": {"name": "In Progress", "statusCategory": {"key": "indeterminate"}},
        "fields": {}}


def q(c, res_back):
    c._request.add(200, {"transitions": [PROG, DONE]}).add(204, None)
    c._request.add(200, {"fields": {"status": {"name": "Done"}, "resolution": res_back, "updated": "u"}})


def posted(c):
    return [x for x in c._request.calls if x["method"] == "POST"][0]["json"]


def test_done_defaults_resolution_done(pwp, monkeypatch):
    """Old code posted {"transition": {"id": "41"}} only: Done with an empty resolution (20 such in ENG)."""
    monkeypatch.setattr(server, "_client", pwp)
    q(pwp, {"id": "10000", "name": "Done"})
    out = server.transition_issue("eng-300", "done")
    assert posted(pwp) == {"transition": {"id": "41"}, "fields": {"resolution": {"id": "10000"}}}
    assert out["resolution"] == "Done" and out["resolution_defaulted"] is True


def test_explicit_resolution_by_name(pwp):
    q(pwp, {"id": "10003", "name": "Duplicate"})
    out = T._transition(pwp, "ENG-300", "Done", "duplicate")
    assert posted(pwp)["fields"] == {"resolution": {"id": "10003"}} and out["resolution"] == "Duplicate"
    assert "resolution_defaulted" not in out and "warning" not in out


def test_resolution_not_offered_refused_before_post(pwp):
    pwp._request.add(200, {"transitions": [PROG, DONE]})
    with pytest.raises(ValueError, match=r"not offered.*Won't Do"):
        T._transition(pwp, "ENG-300", "Done", "Fixed")
    pwp._request.add(200, {"transitions": [PROG, DONE]})
    with pytest.raises(ValueError, match="no Resolution on its screen"):
        T._transition(pwp, "ENG-300", "In Progress", "Done")
    assert not any(c["method"] == "POST" for c in pwp._request.calls)


def test_non_done_transition_sends_no_resolution(pwp):
    pwp._request.add(200, {"transitions": [PROG, DONE]}).add(204, None)
    pwp._request.add(200, {"fields": {"status": {"name": "In Progress"}, "resolution": None, "updated": "u"}})
    out = T._transition(pwp, "ENG-300", "in progress")
    assert posted(pwp) == {"transition": {"id": "31"}} and out["new_status"] == "In Progress"


def test_unknown_transition_lists_valid(pwp):
    pwp._request.add(200, {"transitions": [PROG, DONE]})
    with pytest.raises(ValueError, match="Available: In Progress, Done"):
        T._transition(pwp, "ENG-300", "Closed")


def test_read_back_mismatch_warns(pwp):
    q(pwp, None)
    out = T._transition(pwp, "ENG-300", "Done", "Won't Do")
    assert "warning" in out
