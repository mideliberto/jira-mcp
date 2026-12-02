"""jira_mcp.adf: markdown -> ADF, ADF validation, ADF -> text normaliser; CMA-only tool opt-in."""

import copy
import json

import pytest

from jira_mcp import server
from jira_mcp.adf import adf_to_text, md_to_adf, validate_adf
from jira_mcp.jira_client import JiraClient
from tests.conftest import SITE_FIELDS, meta_fields, meta_types, pri, seed_meta


def blocks(md, **kw):
    doc = md_to_adf(md, **kw)
    assert validate_adf(doc) == [], json.dumps(doc)
    return doc["content"]


def only(md, **kw):
    b = blocks(md, **kw)
    assert len(b) == 1, b
    return b[0]


def texts(node):
    return [(n["text"], [m["type"] for m in n.get("marks", [])]) for n in node["content"] if n["type"] == "text"]


# ---------------------------------------------------------------- blocks

def test_empty_and_none():
    for md in ("", None, "\n\n  \n"):
        doc = md_to_adf(md)
        assert doc == {"type": "doc", "version": 1, "content": [{"type": "paragraph", "content": []}]}
        assert validate_adf(doc) == []


def test_paragraphs():
    b = blocks("one\n\ntwo")
    assert [n["type"] for n in b] == ["paragraph", "paragraph"]
    assert b[1]["content"] == [{"type": "text", "text": "two"}]


@pytest.mark.parametrize("level", range(1, 7))
def test_headings(level):
    h = only("#" * level + " Title *x*")
    assert h["type"] == "heading" and h["attrs"] == {"level": level}
    assert texts(h) == [("Title ", []), ("x", ["em"])]


def test_setext_heading_multiline_has_no_hardbreak():
    h = only("Line one\nline two\n===")
    assert h["type"] == "heading" and h["attrs"]["level"] == 1
    assert all(n["type"] == "text" for n in h["content"])
    assert adf_to_text({"type": "doc", "version": 1, "content": [h]}) == "Line one line two"


def test_marks_bold_italic_strike():
    p = only("**b** *i* _i2_ ~~s~~ ***bi***")
    assert texts(p) == [("b", ["strong"]), (" ", []), ("i", ["em"]), (" ", []), ("i2", ["em"]), (" ", []),
                        ("s", ["strike"]), (" ", []), ("bi", ["em", "strong"])]


def test_nested_same_mark_not_duplicated():
    p = only("**a **b** c**")
    for n in p["content"]:
        types = [m["type"] for m in n.get("marks", [])]
        assert len(types) == len(set(types))


def test_inline_code_drops_other_marks_keeps_link():
    p = only("**bold `code` more** [`lc`](https://x.io)")
    by_text = {n["text"]: n.get("marks") for n in p["content"]}
    assert by_text["code"] == [{"type": "code"}]
    assert by_text["lc"] == [{"type": "link", "attrs": {"href": "https://x.io"}}, {"type": "code"}]


def test_inline_code_keeps_markdown_literal():
    p = only("`**not bold** [[not wiki]]`")
    assert texts(p) == [("**not bold** [[not wiki]]", ["code"])]


def test_fenced_code_with_language():
    cb = only("```powershell\nGet-Item x\n  indented\n```")
    assert cb == {"type": "codeBlock", "attrs": {"language": "powershell"},
                  "content": [{"type": "text", "text": "Get-Item x\n  indented"}]}


def test_fenced_code_info_string_first_word():
    assert only("```sql title=x\nselect 1\n```")["attrs"] == {"language": "sql"}


def test_fenced_code_no_language_and_empty():
    cb = only("```\n```")
    assert cb == {"type": "codeBlock", "content": []}
    assert "attrs" not in only("```\nx\n```")


def test_indented_code_block():
    cb = only("    x = 1\n    y = 2")
    assert cb["type"] == "codeBlock" and cb["content"][0]["text"] == "x = 1\ny = 2"


def test_code_block_text_has_no_marks_and_no_wikilink_rewrite():
    cb = only("```\n**x** [[Note]]\n```")
    assert cb["content"] == [{"type": "text", "text": "**x** [[Note]]"}]


def test_bullet_list():
    ul = only("- a\n- b\n* c" if False else "- a\n- b")
    assert ul["type"] == "bulletList"
    assert [i["content"][0]["content"][0]["text"] for i in ul["content"]] == ["a", "b"]


def test_ordered_list_start():
    assert "attrs" not in only("1. a\n2. b")
    assert only("3. a\n4. b")["attrs"] == {"order": 3}
    assert only("0. a\n1. b")["attrs"] == {"order": 0}  # schema: order minimum 0


def test_nested_lists_three_levels():
    ul = only("- a\n  - b\n    1. c\n    2. d\n- e")
    inner = ul["content"][0]["content"][1]
    assert inner["type"] == "bulletList"
    ol = inner["content"][0]["content"][1]
    assert ol["type"] == "orderedList" and len(ol["content"]) == 2


def test_loose_list_multiple_paragraphs():
    ul = only("- a\n\n  more\n- b")
    assert [n["type"] for n in ul["content"][0]["content"]] == ["paragraph", "paragraph"]


def test_empty_list_item_gets_empty_paragraph():
    ul = only("- a\n-\n- c")
    assert ul["content"][1]["content"] == [{"type": "paragraph", "content": []}]


def test_list_item_starting_with_list():
    ul = only("- - x")
    first = ul["content"][0]["content"]
    assert first[0] == {"type": "paragraph", "content": []} and first[1]["type"] == "bulletList"


def test_list_item_code_block():
    ul = only("- ```\n  x\n  ```")
    assert ul["content"][0]["content"][0]["type"] == "codeBlock"


def test_heading_in_list_item_becomes_bold_paragraph():
    ul = only("- # Head `c`")
    p = ul["content"][0]["content"][0]
    assert p["type"] == "paragraph"
    assert texts(p) == [("Head ", ["strong"]), ("c", ["code"])]


def test_blockquote_in_list_item_flattened():
    ul = only("- x\n  > quoted")
    assert [n["type"] for n in ul["content"][0]["content"]] == ["paragraph", "paragraph"]


def test_table_in_list_item_flattened_to_rows():
    ul = only("- x\n\n  | a | b |\n  |---|---|\n  | 1 | 2 |")
    rows = [adf_to_text({"type": "doc", "version": 1, "content": [p]}) for p in ul["content"][0]["content"][1:]]
    assert rows == ["a | b", "1 | 2"]


def test_rule_in_list_item_dropped():
    ul = only("- x\n\n  ---\n\n  y")
    assert [n["type"] for n in ul["content"][0]["content"]] == ["paragraph", "paragraph"]


def test_blockquote():
    q = only("> a\n> b\n>\n> c")
    assert q["type"] == "blockquote" and len(q["content"]) == 2


def test_blockquote_with_list_and_code():
    q = only("> - a\n> - b\n>\n> ```\n> x\n> ```")
    assert [n["type"] for n in q["content"]] == ["bulletList", "codeBlock"]


def test_blockquote_heading_and_nested_quote_flattened():
    q = only("> # H\n> > inner\n> text")
    assert [n["type"] for n in q["content"]] == ["paragraph", "paragraph"]
    assert texts(q["content"][0]) == [("H", ["strong"])]


def test_obsidian_callout_stays_blockquote_text():
    q = only("> [!note] Title\n> body")
    assert q["type"] == "blockquote"
    assert adf_to_text({"type": "doc", "version": 1, "content": [q]}) == "[!note] Title\nbody"


def test_horizontal_rule():
    b = blocks("a\n\n---\n\nb\n\n***")
    assert [n["type"] for n in b] == ["paragraph", "rule", "paragraph", "rule"]
    assert b[1] == {"type": "rule"}


def test_table():
    t = only("| Name | **Val** |\n|:--|--:|\n| a | `1` |\n| b | [x](https://e.com) |")
    assert t["type"] == "table"
    rows = t["content"]
    assert [c["type"] for c in rows[0]["content"]] == ["tableHeader", "tableHeader"]
    assert [c["type"] for c in rows[1]["content"]] == ["tableCell", "tableCell"]
    assert texts(rows[0]["content"][1]["content"][0]) == [("Val", ["strong"])]
    assert adf_to_text(md_to_adf("| Name | **Val** |\n|:--|--:|\n| a | `1` |")) == "Name | Val\na | 1"


def test_table_short_row_padded_and_empty_cells():
    t = only("| a | b | c |\n|---|---|---|\n| 1 |\n|  | 2 | |")
    assert {len(r["content"]) for r in t["content"]} == {3}
    empty = t["content"][1]["content"][2]
    assert empty["content"] == [{"type": "paragraph", "content": []}]


def test_table_escaped_pipe_and_wikilink_alias():
    t = only("| a |\n|---|\n| [[Note\\|Alias]] x\\|y |")
    assert adf_to_text(md_to_adf("| a |\n|---|\n| [[Note\\|Alias]] x\\|y |")) == "a\nAlias x|y"
    assert t["type"] == "table"


def test_table_in_blockquote_flattened():
    q = only("> | a | b |\n> |---|---|\n> | 1 | 2 |")
    assert q["type"] == "blockquote" and [n["type"] for n in q["content"]] == ["paragraph", "paragraph"]


# ---------------------------------------------------------------- inline

def test_softbreak_default_is_hardbreak():
    p = only("a\nb")
    assert p["content"] == [{"type": "text", "text": "a"}, {"type": "hardBreak"}, {"type": "text", "text": "b"}]


def test_softbreak_commonmark_mode():
    assert only("a\nb", breaks=False)["content"] == [{"type": "text", "text": "a b"}]


@pytest.mark.parametrize("md", ["a  \nb", "a\\\nb"])
def test_hard_break(md):
    for breaks in (True, False):
        assert {"type": "hardBreak"} in only(md, breaks=breaks)["content"]


def test_crlf_input():
    assert md_to_adf("a\r\nb\r\n\r\nc") == md_to_adf("a\nb\n\nc")


def test_links_absolute_kept():
    for href in ("https://x.com/a?b=1", "http://h", "mailto:a@b.c"):
        p = only(f"[t]({href})")
        assert p["content"][0]["marks"][0]["type"] == "link"


def test_autolink():
    p = only("<https://x.com>")
    assert p["content"] == [{"type": "text", "text": "https://x.com",
                             "marks": [{"type": "link", "attrs": {"href": "https://x.com"}}]}]


def test_relative_link_is_text():
    p = only("see [doc](../Projects/PROJ-0001.md) and [a](#anchor)")
    assert p["content"] == [{"type": "text", "text": "see doc and a"}]


def test_javascript_link_not_linked():
    p = only("[x](javascript:alert(1))")
    assert all(n.get("marks") is None for n in p["content"])


def test_link_with_marks_inside():
    p = only("[**b** rest](https://x.com)")
    assert texts(p) == [("b", ["link", "strong"]), (" rest", ["link"])]
    assert adf_to_text(md_to_adf("[**b** rest](https://x.com)")) == "b rest (https://x.com)"


@pytest.mark.parametrize("md,expect", [
    ("[[Note]]", "Note"),
    ("[[Note|Alias text]]", "Alias text"),
    ("[[Note#Heading]]", "Note > Heading"),
    ("[[Note#Heading|A]]", "A"),
    ("[[Note^block]]", "Note > block"),
    ("![[image.png]]", "image.png"),
    ("[[PROJ-0024 - Jira build]] and [[ISS-0001]]", "PROJ-0024 - Jira build and ISS-0001"),
    ("**[[Bold Note]]**", "Bold Note"),
    ("[[]]", ""),
    ("![[image.png|300]]", "image.png"),  # embed size, not an alias
    ("![[image.png|300x200]]", "image.png"),
    ("[[Note|2026]]", "2026"),  # numeric alias on a plain link stays
])
def test_wikilinks_plain_text(md, expect):
    doc = md_to_adf(md)
    assert validate_adf(doc) == []
    assert adf_to_text(doc) == expect
    assert "[[" not in json.dumps(doc)


def test_wikilink_keeps_marks():
    assert texts(only("**[[Bold Note]]**")) == [("Bold Note", ["strong"])]


def test_image_renders_alt_text():
    assert only("![alt text](https://x/y.png)")["content"] == [{"type": "text", "text": "alt text"}]


def test_raw_html_is_text():
    p = only("a <b>x</b> <!-- c -->")
    assert adf_to_text({"type": "doc", "version": 1, "content": [p]}) == "a <b>x</b> <!-- c -->"
    assert blocks("<div>\nhi\n</div>")[0]["type"] == "paragraph"


def test_task_list_box_is_text():
    ul = only("- [ ] todo\n- [x] done")
    assert adf_to_text(md_to_adf("- [ ] todo\n- [x] done")) == "[ ] todo\n[x] done"
    assert ul["type"] == "bulletList"


def test_escapes():
    assert texts(only(r"\*not em\* \[[x]] 1\. a")) in ([("*not em* x 1. a", [])], [("*not em* [[x]] 1. a", [])])


def test_adjacent_text_merged():
    p = only("a & b < c")
    assert p["content"] == [{"type": "text", "text": "a & b < c"}]


def test_no_empty_text_nodes_anywhere():
    doc = md_to_adf("**** __ ~~~~ ``  `` [](https://x) ![](y)\n\n- \n\n>")
    assert validate_adf(doc) == []


def test_unicode_preserved():
    assert adf_to_text(md_to_adf("Café — “quotes” ✓")) == "Café — “quotes” ✓"


# ---------------------------------------------------------------- validator

def test_validator_catches_errors():
    bad = {"type": "doc", "version": 1, "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": ""}]},
        {"type": "paragraph", "content": [{"type": "text", "text": "x", "marks": [{"type": "code"}, {"type": "strong"}]}]},
        {"type": "bulletList", "content": []},
        {"type": "bulletList", "content": [{"type": "listItem", "content": [{"type": "heading", "attrs": {"level": 1}, "content": []}]}]},
        {"type": "blockquote", "content": [{"type": "blockquote", "content": [{"type": "paragraph", "content": []}]}]},
        {"type": "table", "content": [
            {"type": "tableRow", "content": [{"type": "tableCell", "content": [{"type": "paragraph", "content": []}]}]},
            {"type": "tableRow", "content": [{"type": "tableCell", "content": []}, {"type": "tableCell", "content": [{"type": "paragraph"}]}]}]},
        {"type": "codeBlock", "content": [{"type": "text", "text": "x", "marks": [{"type": "em"}]}]},
        {"type": "heading", "attrs": {"level": 7}, "content": []},
        {"type": "paragraph", "content": [{"type": "text", "text": "x", "marks": [{"type": "link", "attrs": {}}]}]},
        {"type": "panel", "content": []},
    ]}
    errs = "\n".join(validate_adf(bad))
    for frag in ("empty text node", "code mark combined", "bulletList must not be empty", "listItem must start",
                 "heading not allowed in listItem", "blockquote not allowed in blockquote",
                 "different cell counts", "tableCell must not be empty", "content must be a list",
                 "marks in codeBlock", "heading level", "link without href", "unsupported node 'panel'"):
        assert frag in errs, frag
    assert validate_adf({"type": "doc", "content": []}) != []


# ---------------------------------------------------------------- adf_to_text / round trip

CORPUS = [
    "Plain sentence.",
    "# Summary\n\nVendor **ERP** says the *GL* posting ~~failed~~ succeeded.\n\nSee [[ISS-0001]] and [ticket](https://x.atlassian.net/browse/IT-1).",
    "- one\n- two\n  - two.a\n  - two.b\n- three\n\n1. first\n2. second",
    "> quote line one\n> quote line two\n>\n> - quoted list",
    "```sql\nSELECT *\nFROM gl_detail  -- comment\nWHERE x = 1\n```",
    "| Server | Role | Notes |\n|---|---|---|\n| APP01 | prod ERP app | **not** a test box |\n| DC02 | AD | |",
    "Line with trailing spaces  \nnext line\nsoft line\n\n---\n\nAfter rule.",
    "## Steps\n\n1. Log in\n2. Run `Get-Service`\n   ```\n   output\n   ```\n3. Done",
    "Mixed **bold *both* bold** and `code` and [**link bold**](https://e.com) end.",
    "Café —  “quotes” nbsp\ttab",
]


def jira_rewrite(node):
    """Simulate what Jira may hand back: localIds/extra attrs, split text nodes, reordered marks."""
    node = copy.deepcopy(node)

    def walk(n):
        if isinstance(n, dict):
            if n.get("type") not in ("text", "doc"):
                n.setdefault("attrs", {})["localId"] = "abc"
            if n.get("type") == "hardBreak":
                n["attrs"]["text"] = "\n"
            if "marks" in n:
                n["marks"] = list(reversed(n["marks"]))
            if isinstance(n.get("content"), list):
                new = []
                for c in n["content"]:
                    if c.get("type") == "text" and len(c["text"]) > 3 and not any(
                            m["type"] == "link" for m in c.get("marks", [])):
                        a, b = dict(c), dict(c)
                        a["text"], b["text"] = c["text"][:2], c["text"][2:]
                        new += [a, b]
                    else:
                        new.append(c)
                n["content"] = new
                for c in n["content"]:
                    walk(c)
    walk(node)
    return node


@pytest.mark.parametrize("md", CORPUS)
def test_corpus_valid_and_deterministic(md):
    a, b = md_to_adf(md), md_to_adf(md)
    assert a == b and validate_adf(a) == []
    for breaks in (True, False):
        assert validate_adf(md_to_adf(md, breaks=breaks)) == []


@pytest.mark.parametrize("md", CORPUS)
def test_text_insensitive_to_jira_reserialisation(md):
    doc = md_to_adf(md)
    assert adf_to_text(jira_rewrite(doc)) == adf_to_text(doc)


@pytest.mark.parametrize("md", CORPUS)
def test_round_trip_text_stable(md):
    """md -> adf -> text -> adf -> text is a fixed point for prose (markdown syntax consumed once)."""
    t1 = adf_to_text(md_to_adf(md))
    t2 = adf_to_text(md_to_adf(t1))
    if md.startswith("```"):  # code text may itself look like markdown; only check idempotence of text
        assert adf_to_text(t1) == t1
    else:
        assert t2 == t1
    assert adf_to_text(t1) == t1  # normaliser is idempotent


def test_text_formatting_insensitive():
    assert adf_to_text(md_to_adf("**a** *b* ~~c~~ `d`")) == adf_to_text(md_to_adf("a b c d")) == "a b c d"
    assert adf_to_text(md_to_adf("# a\n\n- b\n1. c")) == adf_to_text(md_to_adf("a\n\nb\n\nc"))


def test_text_whitespace_normalised():
    assert adf_to_text(md_to_adf("a    b\n\n\n\nc  ")) == "a b\nc"
    assert adf_to_text("  a  b \n\n c ") == "a b\nc"


def test_text_matches_plain_to_adf_for_plain_text():
    c = JiraClient(base_url="https://pwp-example.atlassian.net", email="t@e.com", api_token="x")
    plain = "First line\nsecond line\n\nThird paragraph after blank"
    assert adf_to_text(c._to_adf(plain)) == adf_to_text(md_to_adf(plain))


def test_text_link_href_counts():
    a = adf_to_text(md_to_adf("[x](https://a.com)"))
    b = adf_to_text(md_to_adf("[x](https://b.com)"))
    assert a != b and a == "x (https://a.com)"


def test_text_handles_other_jira_nodes():
    doc = {"type": "doc", "version": 1, "content": [
        {"type": "paragraph", "content": [
            {"type": "mention", "attrs": {"id": "1", "text": "@Mike"}},
            {"type": "text", "text": " "},
            {"type": "emoji", "attrs": {"shortName": ":ok:", "text": "👌"}},
            {"type": "inlineCard", "attrs": {"url": "https://x"}}]},
        {"type": "panel", "attrs": {"panelType": "info"}, "content": [{"type": "paragraph", "content": [{"type": "text", "text": "p"}]}]},
        {"type": "mediaSingle", "content": [{"type": "media", "attrs": {"id": "m"}}]},
    ]}
    assert adf_to_text(doc) == "@Mike 👌https://x\np"
    assert adf_to_text(None) == "" and adf_to_text("") == ""


# ---------------------------------------------------------------- MCP tools: CMA opt-in, SITE-A unchanged

@pytest.fixture
def use(monkeypatch):
    def _use(client):
        monkeypatch.setattr(server, "_client", client)
        # createmeta cached up front: these tests are about descriptions, not value resolution
        seed_meta(client, "IT", meta_types(("1", "Task", 0)), {"1": meta_fields(pri("P1", "P2", "P3"))})
        seed_meta(client, "ITCM", meta_types(("5", "Normal Change", 0)), {"5": meta_fields(pri("Medium"))})
        return client
    return _use


MD = "## Head\n\n- **a**\n- b [[Note]]"


def test_create_issue_cma_markdown_description(cma, use):
    use(cma)
    cma._request.add(201, {"key": "IT-7", "id": "7"})
    server.create_issue(project="IT", issue_type="Task", summary="s", description=MD)
    f = cma._request.calls[0]["json"]["fields"]
    assert f["description"] == md_to_adf(MD)
    assert len(cma._request.calls) == 1  # no GET /field needed


def test_create_issue_cma_default_description_is_summary(cma, use):
    use(cma)
    cma._request.add(201, {"key": "IT-7", "id": "7"})
    server.create_issue(project="IT", issue_type="Task", summary="**s**")
    assert cma._request.calls[0]["json"]["fields"]["description"] == md_to_adf("**s**")


def test_create_issue_cma_raw_custom_description_wins(cma, use):
    use(cma)
    cma._request.add(201, {"key": "IT-7", "id": "7"})
    raw = {"type": "doc", "version": 1, "content": []}
    server.create_issue(project="IT", issue_type="Task", summary="s", description="x",
                        custom_fields={"description": raw})
    assert cma._request.calls[0]["json"]["fields"]["description"] == raw


def test_create_issue_pwp_description_plain(pwp, use):
    use(pwp)
    pwp._request.add(201, {"key": "ITCM-1", "id": "1"})
    server.create_issue(project="ITCM", issue_type="Normal Change", summary="s", description=MD)
    assert pwp._request.calls[0]["json"]["fields"]["description"] == pwp._to_adf(MD)


def test_update_issue_cma_markdown_description(cma, use):
    use(cma)
    cma._request.add(204, None)
    cma._request.add(200, {"key": "IT-7", "fields": {"updated": "u", "project": {"key": "IT"}}})
    server.update_issue(issue_key="IT-7", description=MD)
    assert cma._request.calls[0]["json"] == {"fields": {"description": md_to_adf(MD)}}


def test_update_issue_pwp_description_plain(pwp, use):
    use(pwp)
    pwp._request.add(204, None)
    pwp._request.add(200, {"key": "ITCM-1", "fields": {"updated": "u", "project": {"key": "ITCM"}}})
    server.update_issue(issue_key="ITCM-1", description=MD)
    assert pwp._request.calls[0]["json"] == {"fields": {"description": pwp._to_adf(MD)}}


def test_update_issue_cma_textarea_markdown(cma, use):
    use(cma)
    cma._request.add(200, SITE_FIELDS)
    cma._request.add(204, None)
    cma._request.add(200, {"key": "IT-7", "fields": {"updated": "u", "project": {"key": "IT"}}})
    server.update_issue(issue_key="IT-7", cma_fields={"current_state": MD, "waiting_on": "Vendor"})
    f = cma._request.calls[1]["json"]["fields"]
    assert f["customfield_10101"] == md_to_adf(MD)
    assert f["customfield_10103"] == {"value": "Vendor"}


def test_add_comment_cma_markdown(cma, use):
    use(cma)
    cma._request.add(201, {"id": "9", "created": "c"})
    out = server.add_comment(issue_key="IT-7", body=MD)
    assert out == {"comment_id": "9", "created": "c"}
    call = cma._request.calls[0]
    assert call["method"] == "POST" and call["endpoint"] == "/rest/api/3/issue/IT-7/comment"
    assert call["json"] == {"body": md_to_adf(MD)}


@pytest.mark.parametrize("status,match", [(404, "Issue not found"), (400, "Comment failed")])
def test_add_comment_cma_errors(cma, use, status, match):
    use(cma)
    cma._request.add(status, {"errorMessages": ["x"]})
    with pytest.raises(ValueError, match=match):
        server.add_comment(issue_key="IT-7", body="x")


def test_add_comment_pwp_plain(pwp, use):
    use(pwp)
    pwp._request.add(201, {"id": "9", "created": "c"})
    server.add_comment(issue_key="ITCM-1", body=MD)
    assert pwp._request.calls[0]["json"] == {"body": pwp._to_adf(MD)}


def test_fuzz_random_markdown_always_valid():
    """Random mixes of markdown fragments (nested in lists / quotes) always give valid ADF."""
    import random
    rnd = random.Random(20261031)
    frags = ["# h", "## *h* `c`", "**b**", "*i*", "~~s~~", "`c`", "[l](https://x.io)", "[r](a.md)", "[[W|a]]",
             "![[e]]", "```py\nx\n```", "---", "| a | b |\n|---|---|\n| 1 |", "> q", "> > qq", "- a", "1. n",
             "3) m", "plain", "a  ", "<b>h</b>", "- [ ] t", "    code", "", "***", "\\*", "~~**`x`**~~"]
    prefixes = ["", "- ", "  - ", "> ", "1. ", "> - ", "- > ", "    "]
    for _ in range(400):
        lines = [rnd.choice(prefixes) + rnd.choice(frags) for _ in range(rnd.randint(1, 12))]
        md = rnd.choice(["\n", "\n\n"]).join(lines)
        for breaks in (True, False):
            doc = md_to_adf(md, breaks=breaks)
            assert validate_adf(doc) == [], md
            t = adf_to_text(doc)
            assert adf_to_text(jira_rewrite(doc)) == t, md


@pytest.mark.parametrize("md", ["[UPDATE]: vendor", "[1]:\n10.0.0.1", "Note:\n[ref]: http://x 'T'\nmore"])
def test_link_definition_lines_kept_as_text(md):
    """A '[label]: dest' line (pasted CLI output, notes) must not vanish: CommonMark link definitions are off."""
    t = adf_to_text(md_to_adf(md))
    assert "[" in t and t.replace("\n", " ").split()[-1] == md.replace("\n", " ").split()[-1]
