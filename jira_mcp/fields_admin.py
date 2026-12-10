"""
Custom field lifecycle (handoffs 2026-12-09_1313 item 3c, 2026-12-09_1450 item 2, 2026-12-09_1507 row 37):
create_field, list_trashed_fields, restore_field, trash_field.

Every write previews by default; confirm=True applies and reads back. create_field refuses a name already used by a
live or trashed field (any case). trash_field moves a custom field to Jira's trash (restorable for 60 days with
restore_field); it shows how many issues hold a value first and needs confirm_trash=True. Writes need Jira
administrator rights. Mike OK'd the trash tool on Wed Dec 9 2026 ("go on all").

Lives in its own module per ~/dev/_claude/rules/mcp-source.md (new capability = new file).
"""

from typing import Any, Optional

from jira_mcp import resolve
from jira_mcp.admin import _any_field, _check, _paged, _preview, _field
from jira_mcp.jira_client import JiraClient

P = "com.atlassian.jira.plugin.system.customfieldtypes:"
TYPES = {   # friendly type -> (field type, searcher)
    "url": (P + "url", P + "exacttextsearcher"),
    "text": (P + "textfield", P + "textsearcher"),
    "paragraph": (P + "textarea", P + "textsearcher"),
    "number": (P + "float", P + "exactnumber"),
    "select": (P + "select", P + "multiselectsearcher"),
    "multiselect": (P + "multiselect", P + "multiselectsearcher"),
    "date": (P + "datepicker", P + "daterange"),
    "labels": (P + "labels", P + "labelsearcher"),
}


def _trashed(client: JiraClient) -> list[dict[str, Any]]:
    return [{"id": f["id"], "name": f.get("name"), "type": f.get("typeDisplayName"),
             "trashed": f.get("trashedDate"), "deleted_on": f.get("plannedDeletionDate"),
             "trashed_by": (f.get("trashedBy") or {}).get("displayName")}
            for f in _paged(client, "/rest/api/3/field/search/trashed")]


def _list_trashed_fields(client: JiraClient) -> list[dict[str, Any]]:
    return _trashed(client)


def _create_field(client: JiraClient, name: str, type: str, description: Optional[str], confirm: bool) -> dict[str, Any]:
    name = (name or "").strip()
    if not name:
        raise ValueError("name is empty")
    t = TYPES.get((type or "").strip().lower())
    if not t:
        raise ValueError(f"type must be one of {sorted(TYPES)}")
    client._field_list = None
    try:
        fid, have = _any_field(client, name)   # also finds a just-created field GET /field does not list yet
    except ValueError:
        fid = None
    if fid:
        raise ValueError(f"a field named '{have}' exists ({fid})")
    dead = [f for f in _trashed(client) if (f["name"] or "").casefold() == name.casefold()]
    if dead:
        raise ValueError(f"a field named '{dead[0]['name']}' is in the trash ({dead[0]['id']}): restore_field it instead")
    body = {"name": name, "type": t[0], "searcherKey": t[1], "description": description or ""}
    out = {"name": name, "type": type.lower(), "jira_type": t[0], "description": body["description"]}
    if not confirm:
        return _preview(**out, then="add_field_to_screen to show it; add_field_option for select options")
    r = client._request("POST", "/rest/api/3/field", json_data=body)
    _check(r, f"create field {name}")
    resolve.invalidate(client)  # LG-0757
    fid = r.json().get("id")
    rb = client._request("GET", "/rest/api/3/field/search", params={"id": fid})   # GET /field lags a new field
    back = (rb.json().get("values") or []) if rb.status_code == 200 else []
    client._field_list = None   # next name lookup refetches
    return dict(out, result="created" if back and back[0].get("name") == name else "not_applied", field_id=fid)


def _restore_field(client: JiraClient, field: str, confirm: bool) -> dict[str, Any]:
    dead = _trashed(client)
    hit = [f for f in dead if f["id"] == field or (f["name"] or "").casefold() == field.strip().casefold()]
    if not hit:
        raise ValueError(f"'{field}' is not in the trash; trashed: " + (", ".join(f"{f['id']} {f['name']}" for f in dead) or "none"))
    if len(hit) > 1:
        raise ValueError(f"several trashed fields named '{field}': " + ", ".join(f["id"] for f in hit) + "; pass the id")
    f = hit[0]
    if not confirm:
        return _preview(**f)
    r = client._request("POST", f"/rest/api/3/field/{f['id']}/restore")
    _check(r, f"restore field {f['id']}")
    resolve.invalidate(client)  # LG-0757
    ok = any(x.get("id") == f["id"] for x in client._all_fields(True))
    return dict(f, result="restored" if ok else "not_applied")


def _trash_field(client: JiraClient, field: str, confirm_trash: bool) -> dict[str, Any]:
    fid, name = _field(client, field)
    num = fid.split("_", 1)[1]
    r = client._request("POST", "/rest/api/3/search/approximate-count", json_data={"jql": f"cf[{num}] is not EMPTY"})
    count = r.json().get("count") if r.status_code == 200 else None
    out = {"field": name, "field_id": fid, "issues_with_a_value": count,
           "note": "goes to Jira's trash; restore_field brings it back for 60 days, then Jira deletes it"}
    if not confirm_trash:
        return dict(out, result="preview", note2="preview only; call again with confirm_trash=True")
    r = client._request("POST", f"/rest/api/3/field/{fid}/trash")
    _check(r, f"trash field {fid}")
    resolve.invalidate(client)  # LG-0757
    ok = any(f["id"] == fid for f in _trashed(client))
    return dict(out, result="trashed" if ok else "not_applied")


def register(mcp: Any, get_client) -> None:
    """Register the custom field lifecycle tools with the FastMCP app."""

    @mcp.tool()
    def create_field(name: str, type: str, description: Optional[str] = None, confirm: bool = False) -> dict[str, Any]:
        """
        Create a custom field. type: url, text, paragraph, number, select, multiselect, date, labels. Refused if a
        live or trashed field has the name (any case). Preview by default; confirm=True creates (global context).
        Then add_field_to_screen, and add_field_option for select options.
        """
        return _create_field(get_client(), name, type, description, confirm)

    @mcp.tool()
    def list_trashed_fields() -> list[dict[str, Any]]:
        """Custom fields in Jira's trash: id, name, type, trashed date, planned deletion date, by whom. Read-only."""
        return _list_trashed_fields(get_client())

    @mcp.tool()
    def restore_field(field: str, confirm: bool = False) -> dict[str, Any]:
        """Restore a trashed custom field (id or name). Preview by default; confirm=True restores and reads back."""
        return _restore_field(get_client(), field, confirm)

    @mcp.tool()
    def trash_field(field: str, confirm_trash: bool = False) -> dict[str, Any]:
        """
        Move a custom field to Jira's trash (restorable for 60 days with restore_field). The preview shows how many
        issues hold a value. Destructive after 60 days: confirm with the user; needs confirm_trash=True.
        """
        return _trash_field(get_client(), field, confirm_trash)
