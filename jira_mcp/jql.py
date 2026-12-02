"""
JQL Validation Tool (spec §2.7)

validate_jql(queries): POST /rest/api/3/jql/parse?validation=strict, 50 queries
per call. A query with no "errors" key is valid.

Lives in its own module per the repo pattern (new capability = new file).
"""

from typing import Any

from jira_mcp import retry
from jira_mcp.jira_client import JiraClient

CHUNK = 50


def validate_jql(client: JiraClient, queries: list[str]) -> list[dict[str, Any]]:
    """[{query, valid, errors}] in input order."""
    out: list[dict[str, Any]] = []
    for i in range(0, len(queries), CHUNK):
        chunk = queries[i:i + CHUNK]
        r = retry.request(client, "POST", "/rest/api/3/jql/parse",
                          params={"validation": "strict"}, json_data={"queries": chunk})
        if r.status_code == 400:
            raise ValueError(f"jql/parse failed: {r.json()}")
        r.raise_for_status()
        parsed = r.json().get("queries", [])
        if len(parsed) != len(chunk):
            raise ValueError(f"jql/parse returned {len(parsed)} results for {len(chunk)} queries")
        for q, p in zip(chunk, parsed):
            errs = p.get("errors", []) or []
            out.append({"query": q, "valid": not errs, "errors": errs})
    return out


def register(mcp: Any, get_client) -> None:
    """Register validate_jql with the FastMCP app."""

    @mcp.tool()
    def validate_jql(queries: list[str]) -> list[dict[str, Any]]:
        """
        Validate JQL queries on the site (strict: unknown fields, values and functions are
        errors). Returns query, valid, errors for each, in order. Read-only.
        """
        return _validate(get_client(), queries)


_validate = validate_jql
