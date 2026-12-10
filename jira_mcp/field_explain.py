"""
explain_field and set_field_visibility (handoff 2026-12-10_1400): "why can't I edit field X on issue Y", and the fix
for one of the causes.

explain_field walks what decides editability for a company-managed project, read-only, straight from Jira (no cache):
- screens: the project's issue type screen scheme -> the screen scheme for the issue's type (else "default") -> the
  edit screen (its "edit" screen, else its "default" one), and whether the field is on it (which tab);
- field configuration: the project's field configuration scheme -> the configuration for the type (else default;
  no scheme = the site's Default Field Configuration) -> whether the field is hidden / required;
- custom field contexts: whether one covers the project and the issue type (no context = Jira hides the field);
- the issue's edit meta now: whether Jira offers the field.
Then a verdict naming the first blocker, or the leftovers (workflow status "jira.issue.editable", permissions) when all
the checks pass but the edit meta still lacks the field.

set_field_visibility(field_config, field, hidden): preview by default, confirm=True applies and reads back.

Lives in its own module per ~/dev/_claude/rules/mcp-source.md (new capability = new file).
"""

from typing import Any, Optional

from jira_mcp import admin as A
from jira_mcp import resolve
from jira_mcp.jira_client import JiraClient


def _get(client: JiraClient, path: str, params: Optional[dict[str, Any]] = None) -> Any:
    r = client._request("GET", path, params=params)
    A._check(r, path)
    return r.json()


def _edit_screen(client: JiraClient, project_id: str, type_id: str) -> dict[str, Any]:
    itss = A._paged(client, "/rest/api/3/issuetypescreenscheme/project", {"projectId": project_id})
    if not itss:
        return {"note": "no issue type screen scheme (team-managed project?)"}
    scheme = itss[0]["issueTypeScreenScheme"]
    maps = A._paged(client, "/rest/api/3/issuetypescreenscheme/mapping", {"issueTypeScreenSchemeId": scheme["id"]})
    by = {m["issueTypeId"]: m["screenSchemeId"] for m in maps}
    ssid = by.get(type_id) or by.get("default")
    ss = A._paged(client, "/rest/api/3/screenscheme", {"id": ssid})[0]
    screens = ss.get("screens") or {}
    sid = screens.get("edit") or screens.get("default")
    name = next((s["name"] for s in A._paged(client, "/rest/api/3/screens", {"id": str(sid)}) if str(s["id"]) == str(sid)), None)
    return {"issue_type_screen_scheme": f"{scheme['id']} {scheme.get('name', '')}".strip(),
            "screen_scheme": f"{ss['id']} {ss.get('name', '')}" + ("" if type_id in by else " (the scheme's default row)"),
            "edit_screen_id": sid, "edit_screen": name, "screen_scheme_screens": screens}


def _field_config(client: JiraClient, project_id: str, type_id: str) -> dict[str, Any]:
    vals = _get(client, "/rest/api/3/fieldconfigurationscheme/project", {"projectId": project_id}).get("values") or []
    fcs = (vals[0] if vals else {}).get("fieldConfigurationScheme")
    configs = {str(c["id"]): c for c in A._paged(client, "/rest/api/3/fieldconfiguration")}
    if not fcs:   # seen 2026-12-10: empty even for DESK, which has its own JSM scheme; don't assume the default
        return {"scheme": "unknown: Jira's API returned no field configuration scheme for this project",
                "id": None, "name": None, "configurations": [f"{c['id']} {c['name']}" for c in configs.values()]}
    maps = _get(client, "/rest/api/3/fieldconfigurationscheme/mapping",
                {"fieldConfigurationSchemeId": fcs["id"]}).get("values") or []
    by = {m["issueTypeId"]: str(m["fieldConfigurationId"]) for m in maps}
    fid = by.get(type_id) or by.get("default")
    return {"scheme": f"{fcs['id']} {fcs.get('name', '')}", "id": fid, "name": (configs.get(fid) or {}).get("name")}


def _fc_item(client: JiraClient, fc_id: str, fid: str) -> Optional[dict[str, Any]]:
    return next((i for i in A._paged(client, f"/rest/api/3/fieldconfiguration/{fc_id}/fields") if i["id"] == fid), None)


def _contexts_cover(client: JiraClient, fid: str, project_id: str, type_id: str) -> dict[str, Any]:
    ctxs = A._contexts(client, fid)
    ids = [str(c["id"]) for c in ctxs]
    pm = A._paged(client, f"/rest/api/3/field/{fid}/context/projectmapping", {"contextId": ids}) if ids else []
    tm = A._paged(client, f"/rest/api/3/field/{fid}/context/issuetypemapping", {"contextId": ids}) if ids else []
    ok = [c for c in ids
          if any(str(m["contextId"]) == c and (m.get("isGlobalContext") or str(m.get("projectId")) == project_id) for m in pm)
          and any(str(m["contextId"]) == c and (m.get("isAnyIssueType") or str(m.get("issueTypeId")) == type_id) for m in tm)]
    return {"contexts": [f"{c['id']} {c.get('name', '')}" for c in ctxs], "covering": ok}


def _explain_field(client: JiraClient, issue_key: str, field: str) -> dict[str, Any]:
    key = issue_key.strip().upper()
    i = _get(client, f"/rest/api/3/issue/{key}", {"fields": "issuetype,project"})
    t, p = i["fields"]["issuetype"], i["fields"]["project"]
    fid, fname = A._any_field(client, field)
    out: dict[str, Any] = {"issue": key, "project": p["key"], "issue_type": f"{t['id']} {t['name']}",
                           "field": f"{fid} {fname}"}
    scr = _edit_screen(client, p["id"], t["id"])
    out["screens"] = scr
    on = None
    if scr.get("edit_screen_id") is not None:
        on = next((tab["name"] for tab in A._screen_fields(client, scr["edit_screen_id"])
                   if any(f["id"] == fid for f in tab["fields"])), None)
        scr["field_on_edit_screen"] = f"yes (tab {on})" if on else "no"
    fc = _field_config(client, p["id"], t["id"])
    item = _fc_item(client, fc["id"], fid) if fc.get("id") else None
    hidden_in: list[str] = []
    if fc.get("id"):
        fc.update(hidden=(item or {}).get("isHidden"), required=(item or {}).get("isRequired"))
    else:
        for c in fc["configurations"]:
            it = _fc_item(client, c.split(" ", 1)[0], fid)
            if it and it.get("isHidden"):
                hidden_in.append(c)
        fc["field_hidden_in"] = hidden_in
    out["field_configuration"] = fc
    if fid.startswith("customfield_"):
        out["contexts"] = _contexts_cover(client, fid, str(p["id"]), str(t["id"]))
    resolve.invalidate(client)
    em = _get(client, f"/rest/api/3/issue/{key}/editmeta").get("fields") or {}
    out["editable_now"] = fid in em
    if fid in em:
        verdict = "editable: Jira offers it on the edit form now"
    elif scr.get("edit_screen_id") is not None and not on:
        verdict = (f"not on the edit screen {scr['edit_screen_id']} '{scr.get('edit_screen')}': "
                   f"add_field_to_screen({scr['edit_screen_id']}, '{fname}')")
    elif item and item.get("isHidden"):
        verdict = (f"hidden in field configuration {fc['id']} '{fc['name']}': "
                   f"set_field_visibility('{fc['id']}', '{fname}', hidden=False)")
    elif hidden_in:
        verdict = (f"hidden in field configuration(s) {hidden_in}; Jira's API does not say which one {p['key']} uses "
                   f"(the JSM ones are named '... for Space <KEY>'): set_field_visibility('<id>', '{fname}', "
                   "hidden=False) on the right one")
    elif fid.startswith("customfield_") and not out["contexts"]["covering"]:
        verdict = (f"no context of {fname} covers {p['key']} / {t['name']}: add the project and type to a context "
                   "(Jira admin > Custom fields > Contexts)")
    else:
        verdict = ("screen, field configuration and contexts all allow it, but Jira does not offer it: check the "
                   "workflow status property jira.issue.editable=false and the Edit Issues permission")
    out["verdict"] = verdict
    return out


def _set_field_visibility(client: JiraClient, field_config: str, field: str, hidden: bool,
                          confirm: bool) -> dict[str, Any]:
    configs = A._paged(client, "/rest/api/3/fieldconfiguration")
    hit = [c for c in configs if str(c["id"]) == str(field_config).strip()
           or c["name"].casefold() == str(field_config).strip().casefold()]
    if len(hit) != 1:
        raise ValueError(f"field configuration {field_config!r} not found; configurations: "
                         + ", ".join(f"{c['id']} {c['name']}" for c in configs))
    fc = hit[0]
    fid, fname = A._any_field(client, field)
    item = _fc_item(client, str(fc["id"]), fid)
    if item is None:
        raise ValueError(f"{fname} ({fid}) is not in field configuration {fc['id']} '{fc['name']}'")
    if bool(item.get("isHidden")) == bool(hidden):
        raise ValueError(f"{fname} is already {'hidden' if hidden else 'shown'} in {fc['id']} '{fc['name']}'")
    out = {"field_configuration": f"{fc['id']} {fc['name']}", "field": f"{fid} {fname}",
           "hidden_before": item.get("isHidden"), "hidden_after": bool(hidden),
           "note_scope": "applies to every project and issue type that uses this field configuration"}
    if not confirm:
        return A._preview(**out)
    r = client._request("PUT", f"/rest/api/3/fieldconfiguration/{fc['id']}/fields",
                        json_data={"fieldConfigurationItems": [{"id": fid, "isHidden": bool(hidden)}]})
    A._check(r, f"set visibility of {fid} in {fc['id']}")
    resolve.invalidate(client)
    back = _fc_item(client, str(fc["id"]), fid) or {}
    return dict(out, result="updated" if bool(back.get("isHidden")) == bool(hidden) else "not_applied")


def register(mcp: Any, get_client) -> None:
    """Register explain_field and set_field_visibility with the FastMCP app."""

    @mcp.tool()
    def explain_field(issue_key: str, field: str) -> dict[str, Any]:
        """
        Why a field is (not) editable on an issue, read-only and straight from Jira: the edit screen that serves the
        issue (issue type screen scheme -> screen scheme -> edit screen) and whether the field is on it; the field
        configuration and whether it hides the field; for custom fields, whether a context covers the project and
        type; whether the edit form offers it now. verdict names the first blocker and the tool call that fixes it.
        """
        return _explain_field(get_client(), issue_key, field)

    @mcp.tool()
    def set_field_visibility(field_config: str, field: str, hidden: bool = False,
                             confirm: bool = False) -> dict[str, Any]:
        """
        Show (hidden=False) or hide a field in a field configuration (id or exact name; explain_field names the one
        an issue uses). Applies to every project / issue type using that configuration. Preview by default;
        confirm=True applies and reads back.
        """
        return _set_field_visibility(get_client(), field_config, field, hidden, confirm)
