import pytest

from jira_mcp import bulk


@pytest.fixture(autouse=True)
def reset_link_orientation(monkeypatch):
    monkeypatch.setattr(bulk, "_payload_swapped", None)


def test_create_issue_raw(cma):
    cma._request.add(201, {"key": "IT-5", "id": "10005"})
    assert bulk.create_issue_raw(cma, {"summary": "s"}) == {"key": "IT-5", "id": "10005"}
    assert cma._request.calls[0]["json"] == {"fields": {"summary": "s"}}


def test_create_issue_raw_400(cma):
    cma._request.add(400, {"errors": {"priority": "bad"}, "errorMessages": []})
    with pytest.raises(ValueError, match="priority"):
        bulk.create_issue_raw(cma, {"summary": "s"})


def test_bulk_create_partial_maps_failed_element_number(cma):
    cma._request.add(201, {
        "issues": [{"id": "1", "key": "IT-1"}, {"id": "3", "key": "IT-3"}],
        "errors": [{"status": 400, "failedElementNumber": 1,
                    "elementErrors": {"errors": {"summary": "required"}, "errorMessages": []}}]})
    out = bulk.bulk_create(cma, [{"summary": "a"}, {}, {"summary": "c"}])
    assert out["created"] == [{"index": 0, "key": "IT-1", "id": "1"}, {"index": 2, "key": "IT-3", "id": "3"}]
    assert out["errors"] == [{"index": 1, "status": 400, "errors": {"summary": "required"}, "error_messages": []}]
    assert cma._request.calls[0]["endpoint"] == "/rest/api/3/issue/bulk"
    assert len(cma._request.calls[0]["json"]["issueUpdates"]) == 3


def test_bulk_create_chunks_and_global_index(cma):
    items = [{"summary": str(i)} for i in range(120)]
    cma._request.add(201, {"issues": [{"id": str(i), "key": f"IT-{i}"} for i in range(50)], "errors": []})
    cma._request.add(400, {"issues": [], "errors": [
        {"status": 400, "failedElementNumber": i, "elementErrors": {"errors": {"x": "y"}}} for i in range(50)]})
    cma._request.add(201, {"issues": [{"id": "a", "key": "IT-A"}] * 19, "errors": [
        {"status": 400, "failedElementNumber": 0, "elementErrors": {"errorMessages": ["m"]}}]})
    out = bulk.bulk_create(cma, items)
    assert len(cma._request.calls) == 3
    assert len(out["created"]) == 69 and len(out["errors"]) == 51
    assert out["errors"][0]["index"] == 50 and out["errors"][-1]["index"] == 100
    assert out["created"][-1]["index"] == 119


def test_bulk_create_count_mismatch_raises(cma):
    cma._request.add(201, {"issues": [{"id": "1", "key": "IT-1"}], "errors": []})
    with pytest.raises(ValueError, match="successful elements"):
        bulk.bulk_create(cma, [{}, {}])


def test_bulk_create_400_without_errors_raises(cma):
    cma._request.add(400, {"errorMessages": ["bad request"]})
    with pytest.raises(ValueError, match="bad request"):
        bulk.bulk_create(cma, [{}])


def _links_body(*links):
    return {"fields": {"issuelinks": list(links)}}


BLOCKS = {"name": "Blocks", "inward": "is blocked by", "outward": "blocks"}
RELATES = {"name": "Relates", "inward": "relates to", "outward": "relates to"}


def test_link_idempotent_when_present(cma):
    cma._request.add(200, _links_body({"id": "77", "type": BLOCKS, "outwardIssue": {"key": "IT-2"}}))
    out = bulk.link(cma, "Blocks", "IT-1", "IT-2")
    assert out == {"created": False, "link_id": "77", "type": "Blocks", "outward": "IT-1", "inward": "IT-2"}
    assert len(cma._request.calls) == 1


def test_link_created_and_calibrated(cma):
    cma._request.add(200, _links_body())
    cma._request.add(201, None)
    cma._request.add(200, _links_body({"id": "80", "type": BLOCKS, "outwardIssue": {"key": "IT-2"}}))
    out = bulk.link(cma, "Blocks", "IT-1", "IT-2")
    assert out["created"] and out["link_id"] == "80"
    post = cma._request.calls[1]["json"]
    # default orientation: Jira's source issue goes in inwardIssue
    assert post["inwardIssue"] == {"key": "IT-1"} and post["outwardIssue"] == {"key": "IT-2"}
    assert bulk._payload_swapped is True


def test_link_reversed_is_deleted_and_recreated(cma):
    cma._request.add(200, _links_body())
    cma._request.add(201, None)
    cma._request.add(200, _links_body({"id": "81", "type": BLOCKS, "inwardIssue": {"key": "IT-2"}}))
    cma._request.add(204, None)  # delete the reversed link this call made
    cma._request.add(201, None)
    cma._request.add(200, _links_body({"id": "82", "type": BLOCKS, "outwardIssue": {"key": "IT-2"}}))
    out = bulk.link(cma, "Blocks", "IT-1", "IT-2")
    assert out["link_id"] == "82"
    assert cma._request.calls[3]["method"] == "DELETE" and cma._request.calls[3]["endpoint"].endswith("/81")
    assert cma._request.calls[4]["json"]["outwardIssue"] == {"key": "IT-1"}
    assert bulk._payload_swapped is False


def test_link_symmetric_any_direction(cma):
    cma._request.add(200, _links_body({"id": "90", "type": RELATES, "inwardIssue": {"key": "IT-2"}}))
    assert bulk.link(cma, "Relates", "IT-1", "IT-2")["created"] is False


def test_set_rank_chunks_after(cma):
    keys = [f"IT-{i}" for i in range(1, 76)]
    cma._request.add(204, None)
    cma._request.add(204, None)
    out = bulk.set_rank(cma, keys, rank_after="IT-0")
    assert out == {"ranked": keys, "errors": []}
    c1, c2 = cma._request.calls
    assert c1["method"] == "PUT" and c1["endpoint"] == "/rest/agile/1.0/issue/rank"
    assert c1["json"] == {"issues": keys[:50], "rankAfterIssue": "IT-0"}
    assert c2["json"] == {"issues": keys[50:], "rankAfterIssue": "IT-50"}


def test_set_rank_207_partial(cma):
    cma._request.add(207, {"entries": [{"issueKey": "IT-1", "status": 200},
                                       {"issueKey": "IT-2", "status": 404, "errors": ["missing"]}]})
    out = bulk.set_rank(cma, ["IT-1", "IT-2"], rank_before="IT-9", rank_field_id=10019)
    assert out["ranked"] == ["IT-1"]
    assert out["errors"] == [{"key": "IT-2", "status": 404, "errors": ["missing"]}]
    assert cma._request.calls[0]["json"]["rankCustomFieldId"] == 10019


def test_set_rank_207_anchor_skips_failed_key(cma):
    keys = [f"K-{i}" for i in range(1, 101)]
    cma._request.add(207, {"entries": [{"issueKey": k, "status": 400 if k == "K-50" else 204} for k in keys[:50]]})
    cma._request.add(204, None)
    out = bulk.set_rank(cma, keys, rank_after="K-0")
    assert [e["key"] for e in out["errors"]] == ["K-50"]
    assert cma._request.calls[1]["json"]["rankAfterIssue"] == "K-49"


def test_set_rank_needs_one_anchor(cma):
    with pytest.raises(ValueError):
        bulk.set_rank(cma, ["IT-1"])
    with pytest.raises(ValueError):
        bulk.set_rank(cma, ["IT-1"], rank_before="A", rank_after="B")


def test_properties(cma):
    cma._request.add(404, {})
    assert bulk.get_property(cma, "IT-1", "cma.vaultsync") is None
    cma._request.add(200, {"key": "cma.vaultsync", "value": {"hash": "h"}})
    assert bulk.get_property(cma, "IT-1", "cma.vaultsync") == {"hash": "h"}
    cma._request.add(201, None)
    bulk.set_property(cma, "IT-1", "cma.vaultsync", {"hash": "h2"})
    c = cma._request.calls[-1]
    assert c["method"] == "PUT" and c["endpoint"] == "/rest/api/3/issue/IT-1/properties/cma.vaultsync"
    assert c["json"] == {"hash": "h2"}


def test_transitions(cma):
    cma._request.add(200, {"transitions": [{"id": "91", "name": "Import / admin set status",
                                            "to": {"id": "3", "name": "Done"}, "hasScreen": False}]})
    t = bulk.list_transitions(cma, "IT-1")
    assert t == [{"id": "91", "name": "Import / admin set status", "to_status": "Done",
                  "to_status_id": "3", "has_screen": False}]
    cma._request.add(204, None)
    bulk.transition_raw(cma, "IT-1", "91", fields={"resolution": {"name": "Done"}})
    assert cma._request.calls[-1]["json"] == {"transition": {"id": "91"}, "fields": {"resolution": {"name": "Done"}}}
    cma._request.add(400, {"errorMessages": ["no"], "errors": {}})
    with pytest.raises(ValueError):
        bulk.transition_raw(cma, "IT-1", "91")
