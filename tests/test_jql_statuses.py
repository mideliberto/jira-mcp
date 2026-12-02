import pytest

from jira_mcp import jql, statuses


def test_validate_jql_missing_errors_is_valid(cma):
    cma._request.add(200, {"queries": [{"query": "project = IT"},
                                       {"query": "project = NOPE", "errors": ["The value 'NOPE' does not exist"]}]})
    out = jql.validate_jql(cma, ["project = IT", "project = NOPE"])
    assert out[0] == {"query": "project = IT", "valid": True, "errors": []}
    assert out[1]["valid"] is False and out[1]["errors"]
    c = cma._request.calls[0]
    assert c["method"] == "POST" and c["endpoint"] == "/rest/api/3/jql/parse"
    assert c["params"] == {"validation": "strict"}


def test_validate_jql_chunks(cma):
    qs = [f"key = IT-{i}" for i in range(120)]
    for n in (50, 50, 20):
        cma._request.add(200, {"queries": [{"query": "q"}] * n})
    out = jql.validate_jql(cma, qs)
    assert len(out) == 120 and all(o["valid"] for o in out)
    assert [len(c["json"]["queries"]) for c in cma._request.calls] == [50, 50, 20]


def test_validate_jql_count_mismatch(cma):
    cma._request.add(200, {"queries": []})
    with pytest.raises(ValueError):
        jql.validate_jql(cma, ["x"])


def test_validate_jql_tool_registered(cma, stub_mcp):
    jql.register(stub_mcp, lambda: cma)
    cma._request.add(200, {"queries": [{"query": "x"}]})
    assert stub_mcp.tools["validate_jql"](["x"])[0]["valid"]


def test_list_statuses(cma, stub_mcp):
    body = [
        {"id": "1", "name": "Epic", "subtask": False, "statuses": [
            {"id": "10", "name": "Backlog", "statusCategory": {"key": "new"}},
            {"id": "11", "name": "Done", "statusCategory": {"key": "done"}}]},
        {"id": "2", "name": "Sub-task", "subtask": True, "statuses": [
            {"id": "11", "name": "Done", "statusCategory": {"key": "done"}},
            {"id": "12", "name": "In Progress", "statusCategory": {"key": "indeterminate"}}]},
    ]
    statuses.register(stub_mcp, lambda: cma)
    cma._request.add(200, body)
    out = stub_mcp.tools["list_statuses"]("ITPROJECT")
    assert cma._request.calls[0]["endpoint"] == "/rest/api/3/project/ITPROJECT/statuses"
    assert [s["name"] for s in out["statuses"]] == ["Backlog", "Done", "In Progress"]
    assert out["by_issue_type"][1]["subtask"] is True
    assert out["by_issue_type"][0]["statuses"][1] == {"id": "11", "name": "Done", "category": "done"}


def test_list_statuses_404(cma):
    cma._request.add(404, {})
    with pytest.raises(ValueError, match="not found"):
        statuses._list_statuses(cma, "NOPE")
