"""Spec §1.2: unit tests for the 2026-10-30 links / metadata / boards modules."""

import pytest

from jira_mcp import boards, links, metadata

BLOCKS = {"name": "Blocks", "inward": "is blocked by", "outward": "blocks"}


# ---------------- links

def test_link_issues_payload(cma):
    cma._request.add(201, None)
    out = links._link_issues(cma, "Blocks", "IT-1", "IT-2", "why")
    p = cma._request.calls[0]["json"]
    assert p["type"] == {"name": "Blocks"}
    # payload is swapped: Jira reads payload inwardIssue with the outward phrase (live ZTEST check 2026-10-30)
    assert p["outwardIssue"] == {"key": "IT-2"} and p["inwardIssue"] == {"key": "IT-1"}
    assert p["comment"]["body"]["type"] == "doc"
    assert out == {"linked": True, "type": "Blocks", "outward": "IT-1", "inward": "IT-2"}


def test_get_issue_links_direction_phrase(cma):
    cma._request.add(200, {"fields": {"issuelinks": [
        {"id": "1", "type": BLOCKS, "outwardIssue": {"key": "IT-2", "fields": {"summary": "b"}}},
        {"id": "2", "type": BLOCKS, "inwardIssue": {"key": "IT-3", "fields": {"summary": "c"}}},
    ]}})
    out = links._get_issue_links(cma, "IT-1")
    assert out[0]["direction"] == "outward" and out[0]["phrase"] == "blocks" and out[0]["issue"] == "IT-2"
    assert out[1]["direction"] == "inward" and out[1]["phrase"] == "is blocked by" and out[1]["issue"] == "IT-3"


def test_delete_issue_link_requires_confirm(cma, stub_mcp):
    links.register(stub_mcp, lambda: cma)
    with pytest.raises(ValueError, match="confirm_delete"):
        stub_mcp.tools["delete_issue_link"]("55")
    assert cma._request.calls == []
    cma._request.add(204, None)
    assert stub_mcp.tools["delete_issue_link"]("55", confirm_delete=True) == {"deleted": True, "link_id": "55"}
    assert cma._request.calls[0]["method"] == "DELETE"


def test_list_link_types(cma):
    cma._request.add(200, {"issueLinkTypes": [dict(BLOCKS, id="10000")]})
    assert links._list_link_types(cma) == [{"id": "10000", "name": "Blocks", "outward": "blocks",
                                            "inward": "is blocked by"}]


def test_check_404_400(cma):
    cma._request.add(404, {})
    with pytest.raises(ValueError, match="not found"):
        links._get_issue_links(cma, "IT-404")


# ---------------- metadata

def _proj(k):
    return {"key": k, "name": k, "id": "1", "projectTypeKey": "software", "style": "classic",
            "lead": {"displayName": "Mike"}, "issueTypes": [{"name": "Epic"}]}


def test_list_projects_pages_on_islast(cma):
    cma._request.add(200, {"values": [_proj("IMP")], "isLast": False})
    cma._request.add(200, {"values": [_proj("IT")], "isLast": True})
    out = metadata._list_projects(cma)
    assert [p["key"] for p in out] == ["IMP", "IT"]
    assert out[0]["company_managed"] is True
    assert [c["params"]["startAt"] for c in cma._request.calls] == [0, 50]


def test_get_create_fields_pages_on_total(cma):
    page = [{"fieldId": f"f{i}", "name": "n", "required": False, "schema": {"type": "string"}} for i in range(50)]
    cma._request.add(200, {"fields": page, "total": 60})
    cma._request.add(200, {"fields": page[:10], "total": 60})
    out = metadata._get_create_fields(cma, "IT", "10001")
    assert len(out) == 60
    assert [c["params"]["startAt"] for c in cma._request.calls] == [0, 50]


def test_list_fields_filters(cma):
    cma._request.add(200, [{"id": "customfield_10100", "name": "Vault ID", "custom": True,
                            "schema": {"type": "string", "custom": "x:textfield"}},
                           {"id": "summary", "name": "Summary", "custom": False, "schema": {"type": "string"}}])
    out = metadata._list_fields(cma, True, "vault")
    assert [f["id"] for f in out] == ["customfield_10100"]


def test_list_issue_types_project(cma):
    cma._request.add(200, {"issueTypes": [{"id": "1", "name": "Epic", "hierarchyLevel": 1}]})
    assert metadata._list_issue_types(cma, "ITPROJECT")[0]["hierarchy_level"] == 1


# ---------------- boards

def test_create_filter_and_board(cma):
    cma._request.add(200, {"id": "100", "name": "F", "jql": "project = IT"})
    assert boards._create_filter(cma, "F", "project = IT", None)["id"] == "100"
    cma._request.add(201, {"id": 5, "name": "B", "type": "kanban"})
    boards._create_board(cma, "B", "100", "kanban", "IT")
    p = cma._request.calls[1]["json"]
    assert p == {"name": "B", "type": "kanban", "filterId": 100,
                 "location": {"type": "project", "projectKeyOrId": "IT"}}


def test_get_board_configuration(cma):
    cma._request.add(200, {"id": 5, "name": "B", "filter": {"id": "100"},
                           "columnConfig": {"columns": [{"name": "To Do", "statuses": [{"id": "1"}], "max": 3}]},
                           "ranking": {"rankCustomFieldId": 10019}})
    out = boards._get_board_configuration(cma, "5")
    assert out["columns"] == [{"name": "To Do", "status_ids": ["1"], "max": 3}]
    assert out["ranking_field"] == 10019


def test_create_filter_400(cma):
    cma._request.add(400, {"errorMessages": ["bad jql"]})
    with pytest.raises(ValueError, match="bad jql"):
        boards._create_filter(cma, "F", "x", None)
