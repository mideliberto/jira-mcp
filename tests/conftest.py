"""Shared fixtures for unit tests: a JiraClient whose _request is mocked (no network)."""

import json

import pytest

from jira_mcp import retry
from jira_mcp.jira_client import JiraClient

# test_integration.py is a live SITE-A script (run directly), not a pytest module
collect_ignore = ["test_integration.py"]

CMA_URL = "https://your-site.atlassian.net"
PWP_URL = "https://pwp-example.atlassian.net"


class FakeResponse:
    def __init__(self, status_code=200, body=None, headers=None):
        self.status_code = status_code
        self._body = body
        self.headers = headers or {}
        self.text = "" if body is None else json.dumps(body)

    def json(self):
        if self._body is None:
            raise ValueError("no body")
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(f"HTTP {self.status_code}")


class Recorder:
    """Replays queued responses in order and records every call."""

    def __init__(self):
        self.calls = []
        self.queue = []

    def add(self, status=200, body=None, headers=None):
        self.queue.append(FakeResponse(status, body, headers))
        return self

    def __call__(self, method, endpoint, params=None, json_data=None):
        self.calls.append({"method": method, "endpoint": endpoint, "params": params, "json": json_data})
        if not self.queue:
            raise AssertionError(f"unexpected call {method} {endpoint}")
        return self.queue.pop(0)


def _client(url):
    c = JiraClient(base_url=url, email="test@example.com", api_token="x")
    c._request = Recorder()
    return c


@pytest.fixture
def cma():
    return _client(CMA_URL)


@pytest.fixture
def pwp():
    return _client(PWP_URL)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    slept = []
    monkeypatch.setattr(retry, "_sleep", lambda s: slept.append(s))
    return slept


class StubMCP:
    """Captures functions registered with @mcp.tool()."""

    def __init__(self):
        self.tools = {}

    def tool(self):
        def deco(fn):
            self.tools[fn.__name__] = fn
            return fn
        return deco


@pytest.fixture
def stub_mcp():
    return StubMCP()


# GET /rest/api/3/field payload used by resolver tests
def field(fid, name, custom):
    return {"id": fid, "name": name, "custom": True,
            "schema": {"type": "any", "custom": f"com.atlassian.jira.plugin.system.customfieldtypes:{custom}"}}


SITE_FIELDS = [
    field("customfield_10100", "Vault ID", "textfield"),
    field("customfield_10101", "Current state", "textarea"),
    field("customfield_10103", "Waiting on", "select"),
    field("customfield_10106", "Systems", "multiselect"),
    field("customfield_10113", "Knowledge refs", "labels"),
    field("customfield_10116", "Vault created", "datepicker"),
    field("customfield_10125", "Cost (USD)", "float"),
    field("customfield_10139", "Gate", "multicheckboxes"),
    {"id": "customfield_10019", "name": "Rank", "custom": True,
     "schema": {"type": "any", "custom": "com.pyxis.greenhopper.jira:gh-lexo-rank"}},
    {"id": "summary", "name": "Summary", "custom": False, "schema": {"type": "string"}},
]
