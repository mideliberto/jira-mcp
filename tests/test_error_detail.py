"""Jira HTTP errors carry Jira's body (errorMessages / errors), method, path and request id."""
import json
from unittest.mock import patch

import pytest
import requests

from jira_mcp.jira_client import JiraClient, JiraHTTPError, describe_error

BASE = "https://example.atlassian.net"


def _resp(status, body=None, method="DELETE", path="/rest/api/3/issue/ENG-441", reason="Forbidden", rid="abc123"):
    r = requests.Response()
    r.status_code = status
    r.reason = reason
    r.url = BASE + path
    r._content = json.dumps(body).encode() if isinstance(body, (dict, list)) else (body or "").encode()
    if rid:
        r.headers["X-AREQUESTID"] = rid
    r.request = requests.Request(method, BASE + path).prepare()
    return r


def _client():
    return JiraClient(base_url=BASE, email="a@b.c", api_token="t")


FORBIDDEN = {"errorMessages": ["You do not have permission to delete issues in this project."], "errors": {}}


def test_describe_error_has_status_method_path_body_and_request_id():
    msg = describe_error(_resp(403, FORBIDDEN))
    assert msg.startswith("Jira HTTP 403 Forbidden on DELETE /rest/api/3/issue/ENG-441")
    assert "You do not have permission to delete issues" in msg
    assert "request_id=abc123" in msg


def test_describe_error_field_errors_and_non_json():
    msg = describe_error(_resp(400, {"errorMessages": [], "errors": {"priority": "bad"}},
                               method="POST", path="/rest/api/3/issue", reason="Bad Request"))
    assert "errors={'priority': 'bad'}" in msg and "errorMessages" not in msg
    msg = describe_error(_resp(502, "<html>gateway</html>", reason="Bad Gateway", rid=None))
    assert "body=<html>gateway</html>" in msg and "request_id" not in msg


def test_request_raise_for_status_is_detailed_and_still_httperror():
    with patch("jira_mcp.jira_client.requests.request", return_value=_resp(403, FORBIDDEN, method="GET")):
        r = _client()._request("GET", "/rest/api/3/issue/ENG-441")
    with pytest.raises(requests.HTTPError) as ei:
        r.raise_for_status()
    assert isinstance(ei.value, JiraHTTPError)
    assert ei.value.response is r
    assert "You do not have permission" in str(ei.value)


def test_request_raise_for_status_ok_is_silent():
    with patch("jira_mcp.jira_client.requests.request", return_value=_resp(200, {}, reason="OK")):
        _client()._request("GET", "/rest/api/3/myself").raise_for_status()


def test_delete_issue_403_is_readable_with_hint():
    with patch("jira_mcp.jira_client.requests.request", return_value=_resp(403, FORBIDDEN)):
        with pytest.raises(ValueError) as ei:
            _client().delete_issue("ENG-441")
    msg = str(ei.value)
    assert "Jira HTTP 403" in msg and "You do not have permission" in msg
    assert "'Delete issues' permission" in msg and "nothing was deleted" in msg
    assert "403 Client Error" not in msg
