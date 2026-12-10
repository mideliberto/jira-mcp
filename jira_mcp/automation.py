"""
list_automation_rules (handoff 2026-12-09_1313 item 15): read-only list of Jira Automation rules, to check what was
built. Uses the Automation public REST API through the site gateway
(/gateway/api/automation/public/jira/{cloudId}/rest/v1), API-token auth: rule/summary (paged by cursor) and
rule/{uuid} for each rule's trigger. The public API gives no last-run time (that is in the audit log UI only).

Lives in its own module per ~/dev/_claude/rules/mcp-source.md (new capability = new file).
"""

import copy
from typing import Any, Optional
from urllib.parse import parse_qs, urlsplit

from jira_mcp.jira_client import JiraClient

# The "Automation for Jira" app user: the default rule actor (Jira's UI default; the actor of every exported rule).
AUTOMATION_APP_ACCOUNT = "557058:f58131cb-b67d-43c7-b30d-6b58d40bd077"


def _ok(r, what: str) -> Any:
    if r.status_code in (401, 403):
        raise ValueError(f"{what}: not allowed ({r.status_code}); automation needs a Jira administrator token")
    if r.status_code == 404:
        raise ValueError(f"{what}: not found")
    r.raise_for_status()
    return r.json()


def _base(client: JiraClient) -> str:
    cid = getattr(client, "_cloud_id", None)
    if not cid:
        cid = _ok(client._request("GET", "/_edge/tenant_info"), "tenant info")["cloudId"]
        client._cloud_id = cid
    return f"/gateway/api/automation/public/jira/{cid}/rest/v1"


def _project_keys(client: JiraClient) -> dict[str, str]:
    out, start = {}, 0
    while True:
        d = _ok(client._request("GET", "/rest/api/3/project/search", params={"startAt": start, "maxResults": 50}), "projects")
        for p in d.get("values", []):
            out[str(p["id"])] = p["key"]
        if d.get("isLast", True) or not d.get("values"):
            return out
        start += 50


def _list_automation_rules(client: JiraClient, project_key: Optional[str], name_contains: Optional[str],
                           with_trigger: bool) -> dict[str, Any]:
    base = _base(client)
    rules, cursor = [], None
    while True:
        params = {"cursor": cursor} if cursor else None
        d = _ok(client._request("POST", f"{base}/rule/summary", params=params, json_data={"limit": 100}), "rule summary")
        rules += d.get("data", [])
        nxt = (d.get("links") or {}).get("next")
        cursor = (parse_qs(urlsplit(nxt).query).get("cursor") or [None])[0] if nxt else None
        if not cursor or not d.get("data"):
            break
    keys = _project_keys(client)
    out = []
    for r in rules:
        scope = []
        for ari in r.get("ruleScopeARIs") or []:
            tail = ari.rsplit(":", 1)[-1]
            scope.append(keys.get(tail.split("/", 1)[1], tail) if tail.startswith("project/") else tail)
        if project_key and project_key.upper() not in scope:
            continue
        if name_contains and name_contains.casefold() not in (r.get("name") or "").casefold():
            continue
        row = {"uuid": r["uuid"], "name": r.get("name"), "state": r.get("state"), "scope": scope or ["global"],
               "description": r.get("description") or "", "labels": r.get("labels") or [],
               "created": r.get("created"), "updated": r.get("updated")}
        if with_trigger:
            full = _ok(client._request("GET", f"{base}/rule/{r['uuid']}"), f"rule {r['uuid']}").get("rule") or {}
            t = full.get("trigger") or {}
            row["trigger"] = t.get("type")
            row["components"] = len(full.get("components") or [])
        out.append(row)
    return {"count": len(out), "rules": out, "note": "last run is not in the public API; see the rule's audit log"}


def _rule(client: JiraClient, uuid: str) -> dict[str, Any]:
    return _ok(client._request("GET", f"{_base(client)}/rule/{uuid}"), f"rule {uuid}")


def _get_automation_rule(client: JiraClient, uuid: str) -> dict[str, Any]:
    return _rule(client, uuid)


def _strip(c: dict[str, Any]) -> None:
    for k in ("id", "parentId", "conditionParentId"):
        c.pop(k, None)
    for s in (c.get("children") or []) + (c.get("conditions") or []):
        _strip(s)


def _components(rule: dict[str, Any]) -> list[str]:
    out: list[str] = []

    def walk(cs: list[dict[str, Any]], depth: int) -> None:
        for c in cs or []:
            out.append("  " * depth + str(c.get("type")))
            walk(c.get("conditions") or [], depth + 1)
            walk(c.get("children") or [], depth + 1)
    walk(rule.get("components") or [], 0)
    return out


def _create_automation_rule(client: JiraClient, spec: dict[str, Any], confirm: bool) -> dict[str, Any]:
    """spec: an exported rule ({"rule": ..., "connections": ...}) or the rule object. Always created DISABLED."""
    if not isinstance(spec, dict):
        raise ValueError("spec_json must be a JSON object (an exported rule)")
    rule = copy.deepcopy(spec.get("rule") or spec)
    connections = (spec.get("connections") or []) if "rule" in spec else []
    if not rule.get("name") or not isinstance(rule.get("trigger"), dict):
        raise ValueError("spec needs rule.name and rule.trigger (export a rule with get_automation_rule for the shape)")
    for k in ("uuid", "created", "updated", "id"):
        rule.pop(k, None)
    _strip(rule["trigger"])
    for c in rule.get("components") or []:
        _strip(c)
    rule["state"] = "DISABLED"
    existing = _list_automation_rules(client, None, None, False)["rules"]
    dup = [r for r in existing if (r["name"] or "").casefold() == rule["name"].casefold()]
    if dup:
        raise ValueError(f"a rule named '{dup[0]['name']}' exists ({dup[0]['uuid']}, {dup[0]['state']}); rename the spec")
    # Jira's create answers 400 "body could not be parsed" unless BOTH are present (live, 2026-12-09; LG-0754).
    if not rule.get("authorAccountId"):
        rule["authorAccountId"] = _ok(client._request("GET", "/rest/api/3/myself"), "myself")["accountId"]
    actor = rule.get("actor")
    if not actor:
        rule["actor"] = actor = {"type": "ACCOUNT_ID", "actor": AUTOMATION_APP_ACCOUNT}
    if not (isinstance(actor, dict) and actor.get("type") and actor.get("actor")):
        raise ValueError('rule.actor must be {"type": "ACCOUNT_ID", "actor": "<accountId>"} (omit it for Automation for Jira)')
    out = {"name": rule["name"], "state": "DISABLED", "trigger": rule["trigger"].get("type"),
           "components": _components(rule), "scope": rule.get("ruleScopeARIs") or ["global"],
           "actor": "Automation for Jira" if actor["actor"] == AUTOMATION_APP_ACCOUNT else actor["actor"],
           "author": rule["authorAccountId"]}
    if not confirm:
        return dict(out, result="preview", note="preview only; call again with confirm=True to create (always disabled)")
    r = client._request("POST", f"{_base(client)}/rule", json_data={"rule": rule, "connections": connections})
    if r.status_code not in (200, 201):
        try:
            err = r.json()
        except ValueError:
            err = r.text[:500]
        raise ValueError(f"create refused by Jira ({r.status_code}): {err}")
    uuid = r.json().get("ruleUuid")
    back = _rule(client, uuid).get("rule") or {}
    same = back.get("name") == rule["name"] and _components(back) == out["components"] and \
        (back.get("trigger") or {}).get("type") == out["trigger"]
    return dict(out, result="created" if same else "created_differs", uuid=uuid, state=back.get("state"),
                read_back_components=_components(back))


def _set_automation_rule_state(client: JiraClient, uuid: str, enabled: bool, confirm: bool) -> dict[str, Any]:
    cur = _rule(client, uuid).get("rule") or {}
    want = "ENABLED" if enabled else "DISABLED"
    out = {"uuid": uuid, "name": cur.get("name"), "old": cur.get("state"), "new": want}
    if cur.get("state") == want:
        return dict(out, result="unchanged")
    if not confirm:
        return dict(out, result="preview", note="preview only; call again with confirm=True")
    r = client._request("PUT", f"{_base(client)}/rule/{uuid}/state", json_data={"value": want})
    if r.status_code not in (200, 204):
        _ok(r, f"rule {uuid} state")
    back = (_rule(client, uuid).get("rule") or {}).get("state")
    return dict(out, result="updated" if back == want else "not_applied", read_back=back)


def _delete_automation_rule(client: JiraClient, uuid: str, confirm_delete: bool) -> dict[str, Any]:
    cur = _rule(client, uuid).get("rule") or {}
    out = {"uuid": uuid, "name": cur.get("name"), "state": cur.get("state"), "trigger": (cur.get("trigger") or {}).get("type")}
    if cur.get("state") == "ENABLED":
        raise ValueError(f"rule '{cur.get('name')}' is ENABLED: disable it first (set_automation_rule_state)")
    if not confirm_delete:
        return dict(out, result="preview", note="preview only; call again with confirm_delete=True to delete")
    r = client._request("DELETE", f"{_base(client)}/rule/{uuid}")
    if r.status_code not in (200, 204):
        _ok(r, f"delete rule {uuid}")
    gone = client._request("GET", f"{_base(client)}/rule/{uuid}").status_code == 404
    return dict(out, result="deleted" if gone else "not_applied")


def _issue_ari(client: JiraClient, key: str) -> tuple[str, str]:
    _base(client)   # sets client._cloud_id
    r = client._request("GET", f"/rest/api/3/issue/{key}", params={"fields": "summary"})
    d = _ok(r, f"issue {key}")
    return f"ari:cloud:jira:{client._cloud_id}:issue/{d['id']}", d["key"]


def _run_automation_rule(client: JiraClient, rule: str, issue_key: str, confirm: bool) -> dict[str, Any]:
    """Run a manual-trigger rule on one issue. rule = name or uuid of a rule offered for that issue."""
    ari, key = _issue_ari(client, issue_key.strip().upper())
    base = _base(client)
    avail = _ok(client._request("POST", f"{base}/rule/manual/search", json_data={"objects": [ari]}), "manual rules").get("data", [])
    hit = [m for m in avail if m.get("idUuid") == rule or str(m.get("id")) == str(rule)
           or (m.get("name") or "").casefold() == str(rule).casefold()]
    if not hit:
        raise ValueError(f"no manual rule '{rule}' is offered for {key}; offered: " + (", ".join(m["name"] for m in avail) or "none")
                         + ". Scheduled and event rules cannot be run from the API.")
    m = hit[0]
    if m.get("userInputs"):
        raise ValueError(f"rule '{m['name']}' asks for user inputs {m['userInputs']}; run it from the issue in Jira")
    out = {"rule": m["name"], "rule_id": m["id"], "issue": key}
    if not confirm:
        return dict(out, result="preview", note="preview only; call again with confirm=True to run it now")
    r = client._request("POST", f"{base}/rule/manual/{m['id']}/invocation", json_data={"objects": [ari]})
    if r.status_code not in (200, 201, 202, 204):
        try:
            err = r.json()
        except ValueError:
            err = r.text[:500]
        raise ValueError(f"run refused by Jira ({r.status_code}): {err}")
    return dict(out, result="started", note="runs async; check the rule's audit log or the issue")


def register(mcp: Any, get_client) -> None:
    """Register the automation tools with the FastMCP app."""

    @mcp.tool()
    def get_automation_rule(uuid: str) -> dict[str, Any]:
        """Export a rule as JSON ({rule, connections}): the template shape for create_automation_rule. Read-only."""
        return _get_automation_rule(get_client(), uuid)

    @mcp.tool()
    def create_automation_rule(spec_json: dict[str, Any], confirm: bool = False) -> dict[str, Any]:
        """
        Create a rule from an exported-rule JSON spec ({rule, connections} or the rule object). Always created
        DISABLED: enabling is set_automation_rule_state, a separate call Mike OKs. Ids and uuids in the spec are
        dropped; a rule with the same name (any case) is refused. Preview (name, trigger, component tree, scope) by
        default; confirm=True creates and reads back.
        """
        return _create_automation_rule(get_client(), spec_json, confirm)

    @mcp.tool()
    def set_automation_rule_state(uuid: str, enabled: bool, confirm: bool = False) -> dict[str, Any]:
        """Enable or disable a rule. Preview by default; confirm=True applies and reads back."""
        return _set_automation_rule_state(get_client(), uuid, enabled, confirm)

    @mcp.tool()
    def delete_automation_rule(uuid: str, confirm_delete: bool = False) -> dict[str, Any]:
        """Delete a DISABLED rule (an enabled one is refused). Preview by default. Destructive: confirm with the user."""
        return _delete_automation_rule(get_client(), uuid, confirm_delete)

    @mcp.tool()
    def run_automation_rule(rule: str, issue_key: str, confirm: bool = False) -> dict[str, Any]:
        """
        Run a manual-trigger rule (name or uuid) on one issue now. Only rules Jira offers for that issue; scheduled
        and event rules cannot be run from the API. Preview by default; confirm=True starts it (async).
        """
        return _run_automation_rule(get_client(), rule, issue_key, confirm)

    @mcp.tool()
    def list_automation_rules(project_key: Optional[str] = None, name_contains: Optional[str] = None,
                              with_trigger: bool = True) -> dict[str, Any]:
        """
        Jira Automation rules (read-only): uuid, name, state (ENABLED / DISABLED), scope (project keys or global),
        description, labels, created / updated (epoch seconds), and with_trigger the trigger type and component
        count. Filter by project_key or name. Last run time is not available from the API.
        """
        return _list_automation_rules(get_client(), project_key, name_contains, with_trigger)
