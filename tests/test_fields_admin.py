"""create_field, list_trashed_fields, restore_field, trash_field (handoffs 2026-12-09_1313 3c, _1450 item 2, _1507 row 37).
Shapes as the MDRN site on 2026-12-09 (POST /field, /field/search?id=, /field/search/trashed, approximate-count);
values synthetic. GET /field lags a just-created field (cf 10144 live): the duplicate guard and read-back use
/field/search."""

import pytest

from jira_mcp import fields_admin as F

FIELDS = [{"id": "customfield_10098", "name": "Client"}, {"id": "customfield_10085", "name": "Actual hours - Total"},
          {"id": "summary", "name": "Summary"}]
EMPTY = {"isLast": True, "values": []}
TRASH = {"isLast": True, "values": [{"id": "customfield_10104", "name": "Program", "typeDisplayName": "Select List",
                                     "trashedDate": "2026-12-09", "plannedDeletionDate": "2027-02-07",
                                     "trashedBy": {"displayName": "Mike"}}]}


def writes(c):
    return [x for x in c._request.calls if x["method"] in ("POST", "PUT", "DELETE") and "approximate-count" not in x["endpoint"]]


def test_create_preview_then_apply_reads_back_via_search(pwp):
    r = pwp._request
    r.add(200, FIELDS).add(200, FIELDS).add(200, EMPTY).add(200, EMPTY)   # name lookup (cached + refetch), search fallback, trash
    out = F._create_field(pwp, "Contract link", "URL", "d", False)
    assert out["result"] == "preview" and out["jira_type"].endswith(":url") and writes(pwp) == []
    r.add(200, FIELDS).add(200, FIELDS).add(200, EMPTY).add(200, EMPTY)
    r.add(201, {"id": "customfield_10144"}).add(200, {"values": [{"id": "customfield_10144", "name": "Contract link"}]})
    out = F._create_field(pwp, "Contract link", "url", "d", True)
    post = writes(pwp)[0]
    assert out["result"] == "created" and out["field_id"] == "customfield_10144"
    assert post["json"] == {"name": "Contract link", "type": F.P + "url", "searcherKey": F.P + "exacttextsearcher", "description": "d"}


def test_create_refuses_live_name_any_case(pwp):
    pwp._request.add(200, FIELDS)
    with pytest.raises(ValueError, match="'Client' exists"):
        F._create_field(pwp, "CLIENT", "select", None, True)


def test_create_refuses_name_only_search_knows(pwp):   # just created: GET /field does not list it yet
    pwp._request.add(200, FIELDS).add(200, FIELDS).add(200, {"values": [{"id": "customfield_10144", "name": "Contract link"}]})
    with pytest.raises(ValueError, match="customfield_10144"):
        F._create_field(pwp, "contract link", "url", None, True)


def test_create_refuses_trashed_name(pwp):
    pwp._request.add(200, FIELDS).add(200, FIELDS).add(200, EMPTY).add(200, TRASH)
    with pytest.raises(ValueError, match="in the trash .*restore_field"):
        F._create_field(pwp, "program", "select", None, True)


def test_create_bad_type(pwp):
    with pytest.raises(ValueError, match="type must be one of"):
        F._create_field(pwp, "X", "checkbox", None, True)


def test_restore_preview_and_apply(pwp):
    pwp._request.add(200, TRASH)
    assert F._restore_field(pwp, "Program", False)["result"] == "preview" and writes(pwp) == []
    pwp._request.add(200, TRASH).add(200, None).add(200, FIELDS + [{"id": "customfield_10104", "name": "Program"}])
    out = F._restore_field(pwp, "customfield_10104", True)
    assert out["result"] == "restored" and writes(pwp)[0]["endpoint"] == "/rest/api/3/field/customfield_10104/restore"


def test_restore_not_in_trash(pwp):
    pwp._request.add(200, EMPTY)
    with pytest.raises(ValueError, match="not in the trash"):
        F._restore_field(pwp, "Program", True)


def test_trash_preview_counts_values_and_needs_confirm(pwp):
    pwp._request.add(200, FIELDS).add(200, {"count": 11})
    out = F._trash_field(pwp, "Actual hours - Total", False)
    assert out["issues_with_a_value"] == 11 and out["result"] == "preview" and writes(pwp) == []
    assert pwp._request.calls[1]["json"] == {"jql": "cf[10085] is not EMPTY"}


def test_trash_apply_reads_trash_back(pwp):
    pwp._request.add(200, FIELDS).add(200, {"count": 0}).add(204, None)
    pwp._request.add(200, {"isLast": True, "values": [{"id": "customfield_10085", "name": "Actual hours - Total"}]})
    assert F._trash_field(pwp, "customfield_10085", True)["result"] == "trashed"


def test_trash_refuses_system_field(pwp):
    pwp._request.add(200, FIELDS)
    with pytest.raises(ValueError, match="not a custom field"):
        F._trash_field(pwp, "Summary", True)
