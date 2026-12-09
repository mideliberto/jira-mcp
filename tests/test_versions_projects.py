"""create_version and delete_project (handoff 2026-12-09_1507 rows 36, 43). Shapes as the MDRN site; values synthetic."""

import pytest

from jira_mcp import projects_admin as PA
from jira_mcp import reports
from jira_mcp import versions as V

VERS = [{"id": "1", "name": "MCF SOW 3 Inst 4", "released": True}]


def writes(c):
    return [x for x in c._request.calls if x["method"] in ("POST", "DELETE") and "approximate-count" not in x["endpoint"]]


def test_create_version_preview_apply(pwp):
    pwp._request.add(200, VERS).add(200, {"id": "10007"})
    out = V._create_version(pwp, "eng", "MCF SOW 4 Inst 1", "2027-01-31", None, False)
    assert out["result"] == "preview" and out["existing"] == ["MCF SOW 3 Inst 4"] and writes(pwp) == []
    pwp._request.add(200, VERS).add(200, {"id": "10007"}).add(201, {"id": "9"}).add(200, VERS + [{"id": "9", "name": "MCF SOW 4 Inst 1"}])
    out = V._create_version(pwp, "ENG", "MCF SOW 4 Inst 1", "2027-01-31", "d", True)
    assert out["result"] == "created" and writes(pwp)[0]["json"] == {"projectId": 10007, "name": "MCF SOW 4 Inst 1",
                                                                     "releaseDate": "2027-01-31", "description": "d"}


def test_create_version_refuses_dup_and_bad_date(pwp):
    pwp._request.add(200, VERS)
    with pytest.raises(ValueError, match="already has version"):
        V._create_version(pwp, "ENG", "mcf sow 3 inst 4", None, None, True)
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        V._create_version(pwp, "ENG", "X", "31/01/2027", None, True)


def proj(c):
    c._request.add(200, {"id": "10001", "name": "MCF"}).add(200, {"count": 314}).add(200, {"values": [{"id": 3, "name": "MCF board"}]})
    return c


@pytest.fixture
def export(tmp_path, monkeypatch):
    monkeypatch.setattr(PA, "EXPORT_ROOT", str(tmp_path))
    (tmp_path / "mcf.csv").write_text("key\nMCF-1\n")
    (tmp_path / "empty.csv").write_text("")
    return tmp_path


def test_delete_project_preview(pwp, export):
    out = PA._delete_project(proj(pwp), "mcf", None, False)
    assert out["result"] == "preview" and out["issues"] == 314 and out["boards"] == [{"id": 3, "name": "MCF board"}]
    assert writes(pwp) == []


@pytest.mark.parametrize("path", [None, "missing.csv", "empty.csv", "..\\outside.csv"])
def test_delete_project_needs_real_export(pwp, export, path):
    with pytest.raises(ValueError, match="export first"):
        PA._delete_project(proj(pwp), "MCF", path, True)
    assert writes(pwp) == []


def test_delete_project_trashes_with_undo(pwp, export):
    proj(pwp)._request.add(204, None).add(404, {})
    out = PA._delete_project(pwp, "MCF", "mcf.csv", True)
    d = writes(pwp)[0]
    assert out["result"] == "trashed" and d["endpoint"] == "/rest/api/3/project/MCF" and d["params"] == {"enableUndo": "true"}
