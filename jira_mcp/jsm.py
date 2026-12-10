"""
JSM requests with a request type (handoff 2026-12-09_1837): list_request_types, create_request, set_request_type.

create_issue posts to /rest/api/3/issue and leaves Request Type empty, which breaks JSM comments and SLAs.
create_request posts to /rest/servicedeskapi/request (the request type's form fields only), then sets every other
field with one issue update (notifyUsers=false) and reads the issue back.

Field names and values resolve like create_issue (resolve.py, against the request type's issue type create screen),
so fields={"Client": "MCF", "Partner ref": "X-1", "Billing": "..."} works.

Notifications: the servicedesk request API has no switch to suppress the customer "request created" email; it goes
to the reporter (raise_on_behalf_of, or the API user when that is None) per the project's customer notification
settings. The follow-up field update is sent with notifyUsers=false.

Lives in its own module per ~/dev/_claude/rules/mcp-source.md (new capability = new file).
"""

from typing import Any, Optional

from jira_mcp import move_issues, resolve
from jira_mcp.admin import _check, _preview
from jira_mcp.jira_client import JiraClient

REQUEST_TYPE_FIELD_NAME = "Request Type"


def _service_desk(client: JiraClient, project: str) -> dict[str, Any]:
    project = project.strip().upper()
    r = client._request("GET", "/rest/servicedeskapi/servicedesk", params={"limit": 100})
    _check(r, "service desks")
    desks = r.json().get("values", [])
    for sd in desks:
        if sd.get("projectKey", "").upper() == project:
            return sd
    raise ValueError(f"{project} is not a service desk project; service desks: {[d.get('projectKey') for d in desks]}")


def _types(client: JiraClient, sd_id: str) -> list[dict[str, Any]]:
    r = client._request("GET", f"/rest/servicedeskapi/servicedesk/{sd_id}/requesttype", params={"limit": 100})
    _check(r, f"request types of service desk {sd_id}")
    return r.json().get("values", [])


def _form(client: JiraClient, sd_id: str, rt_id: str) -> dict[str, Any]:
    r = client._request("GET", f"/rest/servicedeskapi/servicedesk/{sd_id}/requesttype/{rt_id}/field")
    _check(r, f"request type {rt_id} fields")
    return r.json()


def _match(types: list[dict[str, Any]], given: Any, project: str) -> dict[str, Any]:
    g = str(given).strip()
    for t in types:
        if t["id"] == g:
            return t
    hits = [t for t in types if t["name"].casefold() == g.casefold()]
    if len(hits) == 1:
        return hits[0]
    valid = [f"{t['id']}: {t['name']}" for t in types]
    raise ValueError(f"unknown_request_type: {given!r} in {project}; valid: {valid}")


def _list_request_types(client: JiraClient, project: str, with_fields: bool) -> dict[str, Any]:
    sd = _service_desk(client, project)
    out = []
    for t in _types(client, sd["id"]):
        row = {"id": t["id"], "name": t["name"], "issue_type_id": t.get("issueTypeId")}
        if with_fields:
            form = _form(client, sd["id"], t["id"])
            row["fields"] = [{"id": f["fieldId"], "name": f["name"], "required": f.get("required", False)}
                             for f in form.get("requestTypeFields", [])]
        out.append(row)
    return {"project": sd["projectKey"], "service_desk_id": sd["id"], "request_types": out}


def _sample_issue(client: JiraClient, project: str, type_id: str) -> Optional[str]:
    r = client._request("GET", "/rest/api/3/search/jql", params={
        "jql": f"project = {project} AND issuetype = {type_id} ORDER BY created DESC", "fields": "key", "maxResults": 1})
    _check(r, f"{project} sample issue")
    issues = r.json().get("issues") or []
    return issues[0]["key"] if issues else None


def _rt_field(client: JiraClient) -> str:
    r = client._request("GET", "/rest/api/3/field")
    _check(r, "fields")
    for f in r.json():
        if (f.get("schema") or {}).get("custom") == "com.atlassian.servicedesk:vp-origin":
            return f["id"]
    raise ValueError("no Request Type (vp-origin) field on this site")


def _read_back(client: JiraClient, key: str, ids: list[str], rt_field: str) -> dict[str, Any]:
    r = client._request("GET", f"/rest/api/3/issue/{key}", params={"fields": ",".join(["issuetype", rt_field, *ids])})
    _check(r, key)
    f = r.json().get("fields") or {}
    rt = f.get(rt_field) or {}
    return {"issue_type": (f.get("issuetype") or {}).get("name"),
            "request_type": ((rt.get("requestType") or {}).get("name")) if isinstance(rt, dict) else rt,
            "fields": {i: f.get(i) for i in ids}}


def _create_request(client: JiraClient, project: str, request_type: Any, summary: str, description: Optional[str],
                    fields: Optional[dict[str, Any]], raise_on_behalf_of: Optional[str],
                    confirm: bool) -> dict[str, Any]:
    if not (summary or "").strip():
        raise ValueError("summary is empty")
    sd = _service_desk(client, project)
    project = sd["projectKey"]
    rt = _match(_types(client, sd["id"]), request_type, project)
    form = _form(client, sd["id"], rt["id"])
    on_form = {f["fieldId"] for f in form.get("requestTypeFields", [])}
    where = f"{project}/{rt['name']}"
    given = fields or {}
    screen = resolve.create_fields(client, project, rt["issueTypeId"])
    edit_only = [n for n in given if resolve.find_field(screen, n, where) is None]
    screen, enc = resolve.encode_fresh(client, lambda: resolve.create_fields(client, project, rt["issueTypeId"]),
                                       {n: v for n, v in given.items() if n not in edit_only}, where)
    if edit_only:  # e.g. Billing: not on the create screen; checked on the edit screen of a same-type issue
        sample = _sample_issue(client, project, rt["issueTypeId"])
        if sample is None:
            raise ValueError(f"unknown_field: {edit_only} not on the {where} create screen and no {project} issue of "
                             f"that type to check the edit screen against; set them with update_issue after create")
        edit, more = resolve.encode_fresh(client, lambda: resolve.edit_fields(client, sample),
                                          {n: given[n] for n in edit_only}, f"{project} edit screen")
        enc.update(more)
        screen = screen + [f for f in edit if f["id"] not in {s["id"] for s in screen}]
    defaults, applied = resolve.apply_defaults(client, screen, project, enc, where)
    enc = {**defaults, **enc}
    req = {"summary": summary.strip(), **({"description": description} if description else {}),
           **{k: v for k, v in enc.items() if k in on_form}}
    after = {k: v for k, v in enc.items() if k not in on_form}
    missing = [f["name"] for f in form.get("requestTypeFields", []) if f.get("required") and f["fieldId"] not in req]
    if missing:
        raise ValueError(f"missing_required: {where} form requires {missing}")
    if raise_on_behalf_of and not form.get("canRaiseOnBehalfOf", False):
        raise ValueError(f"{where}: raise_on_behalf_of is not allowed for this user")
    names = {f["id"]: f["name"] for f in screen}
    out = {"project": project, "request_type": f"{rt['id']}: {rt['name']}", "summary": req["summary"],
           "on_request_form": {names.get(k, k): v for k, v in req.items() if k not in ("summary", "description")},
           "set_after_create": {names.get(k, k): v for k, v in after.items()},
           "reporter": raise_on_behalf_of or "you (the API user)",
           "notifications": "the request API sends the project's customer 'request created' notification to the "
                            "reporter; it cannot be suppressed per call. The field update after it is silent.",
           **({"defaults_applied": applied} if applied else {})}
    if not confirm:
        return _preview(**out)
    body = {"serviceDeskId": sd["id"], "requestTypeId": rt["id"], "requestFieldValues": req}
    if raise_on_behalf_of:
        body["raiseOnBehalfOf"] = raise_on_behalf_of
    r = client._request("POST", "/rest/servicedeskapi/request", json_data=body)
    _check(r, f"create request in {where}")
    key = r.json().get("issueKey")
    if after:
        u = client._request("PUT", f"/rest/api/3/issue/{key}", params={"notifyUsers": "false"},
                            json_data={"fields": after})
        if u.status_code >= 400:
            return dict(out, result="created_fields_not_set", key=key,
                        error=f"field update failed ({u.status_code}): {u.text[:500]}")
    rtf = _rt_field(client)
    back = _read_back(client, key, list(enc), rtf)
    ok = back["request_type"] == rt["name"] and all(back["fields"].get(i) is not None for i in enc)
    return dict(out, result="created" if ok else "created_check_read_back", key=key, read_back=back)


def _set_request_type(client: JiraClient, key: str, request_type: Any, confirm: bool) -> dict[str, Any]:
    key = key.strip().upper()
    info = resolve.issue_info(client, key)
    sd = _service_desk(client, info["project"])
    rt = _match(_types(client, sd["id"]), request_type, sd["projectKey"])
    rtf = _rt_field(client)
    before = _read_back(client, key, [], rtf)
    types = {t["id"]: t["name"] for t in resolve.issue_types(client, sd["projectKey"])}
    new_type = types.get(rt["issueTypeId"])
    change_type = info["type"] != new_type
    out = {"key": key, "request_type": f"{rt['id']}: {rt['name']}", "request_type_before": before["request_type"],
           "issue_type": info["type"], **({"issue_type_after": new_type} if change_type else {})}
    if change_type:  # an edit cannot change the type ("The issue type selected is invalid."): bulk move first
        mv = move_issues._move_issues(client, [key], new_type, None, False)
        if mv["result"] == "refused":
            raise ValueError(f"{key}: cannot change {info['type']} -> {new_type}: {mv['problems']}")
        out["move"] = "issue type changed first with a bulk move (no notification); status may map to the new " \
                      "workflow's default"
    if not confirm:
        return _preview(**out)
    if change_type:
        mv = move_issues._move_issues(client, [key], new_type, None, True)
        if mv["result"] != "moved":
            return dict(out, result="not_applied", move=mv)
        out["status_after_move"] = mv["status_after"].get(key)
    r = client._request("PUT", f"/rest/api/3/issue/{key}", params={"notifyUsers": "false"},
                        json_data={"fields": {rtf: rt["id"]}})
    _check(r, f"set request type on {key}")
    after = _read_back(client, key, [], rtf)
    ok = after["request_type"] == rt["name"]
    return dict(out, result="updated" if ok else "not_applied", read_back=after)


def register(mcp: Any, get_client) -> None:
    """Register the JSM request tools with the FastMCP app."""

    @mcp.tool()
    def list_request_types(project: str, with_fields: bool = True) -> dict[str, Any]:
        """
        Request types of a JSM project (DESK, INTAKE, MCF): id, name, issue type id, the service desk id, and with
        with_fields each type's form fields (id, name, required).
        """
        return _list_request_types(get_client(), project, with_fields)

    @mcp.tool()
    def create_request(project: str, request_type: str, summary: str, description: Optional[str] = None,
                       fields: Optional[dict[str, Any]] = None, raise_on_behalf_of: Optional[str] = None,
                       confirm: bool = False) -> dict[str, Any]:
        """
        Create a JSM request with a request type (id or name; unknown types are refused with the valid list).
        Fields by name or id with plain values, as create_issue: those on the request type's form go in the
        request, the rest (e.g. SLA plan, and edit-screen-only fields like Billing, checked first against the edit
        screen of the project's latest issue of that type) are set right after with a silent issue update.
        Required form fields are checked first. raise_on_behalf_of = customer email or account id (default: you).
        Preview by default; confirm=True creates and returns the key with the fields read back.
        Note: the request API sends the project's customer "request created" notification to the reporter; there
        is no per-call switch.
        """
        return _create_request(get_client(), project, request_type, summary, description, fields,
                               raise_on_behalf_of, confirm)

    @mcp.tool()
    def set_request_type(issue_key: str, request_type: str, confirm: bool = False) -> dict[str, Any]:
        """
        Set the request type of an existing issue in a JSM project (e.g. one made with create_issue). If the
        request type's issue type differs (Task -> [System] Service request), the issue type is changed first with
        a bulk move (as move_issues; status may map to the new workflow's default). Silent. Preview by default; confirm=True applies and reads back.
        """
        return _set_request_type(get_client(), issue_key, request_type, confirm)
