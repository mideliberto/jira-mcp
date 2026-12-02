"""
Markdown -> Atlassian Document Format (ADF), plus an ADF -> text normaliser.

CMA rich text (vault markdown in descriptions, textarea custom fields, comments).
SITE-A keeps JiraClient._to_adf (plain text, one paragraph per line); nothing here is
used unless a caller opts in (server.py does so only when is_cma(client)).

Public API:
    md_to_adf(markdown, *, breaks=True) -> dict     ADF doc, valid per validate_adf
    adf_to_text(adf) -> str                         formatting-insensitive text for hashing/drift
    validate_adf(adf) -> list[str]                  Jira ADF structure errors ([] = valid)

Supported markdown (markdown-it-py, CommonMark + GFM tables + ~~strike~~, raw HTML off):
paragraphs, headings, **bold**, *italic*, ~~strike~~, `code`, fenced/indented code,
bullet/ordered lists (nested), links (http/https/mailto/ftp only; other hrefs, e.g.
vault-relative paths, render as their text), blockquotes, horizontal rules, tables,
hard breaks. [[wikilinks]] / ![[embeds]] render as plain text (alias, else
"Note > Heading", else "Note"). Anything else (images, raw HTML, task boxes, link
reference definitions "[x]: y") renders as text.

breaks=True turns single newlines into hardBreak (Obsidian's default display);
breaks=False follows CommonMark (newline = space).

Nodes that ADF does not allow in a container are flattened rather than dropped:
heading -> bold paragraph (in list items / blockquotes), nested blockquote -> its
children, table -> one paragraph per row ("a | b") outside the document root,
rule -> removed outside the document root / table cells.
"""

import re
import unicodedata
from typing import Any, Optional, Union

from markdown_it import MarkdownIt
from markdown_it.tree import SyntaxTreeNode

# "reference" off: a line like "[UPDATE]: vendor" or "[1]:\n10.0.0.1" (pasted CLI output) is a CommonMark link
# definition and would vanish from Jira with no drift signal (both hashes come from the converted text); kept as text.
_MD = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"]).disable("reference")

_LINK_OK = re.compile(r"^(https?|mailto|ftp):", re.I)
_EMBED_SIZE = re.compile(r"^\d+(x\d+)?$")  # ![[img.png|300]] / |300x200 is a size, not an alias
_WIKI = re.compile(r"!?\[\[([^\[\]|#^]*)(?:[#^]([^\[\]|]*))?(?:\|([^\[\]]*))?\]\]")

# container -> block node types ADF allows inside it
_DOC = {"paragraph", "heading", "codeBlock", "bulletList", "orderedList", "blockquote", "rule", "table"}
_LIST_ITEM = {"paragraph", "codeBlock", "bulletList", "orderedList"}
_QUOTE = {"paragraph", "codeBlock", "bulletList", "orderedList"}
_CELL = {"paragraph", "codeBlock", "bulletList", "orderedList", "heading", "blockquote", "rule"}
_INLINE = {"text", "hardBreak"}
_MARKS = {"strong", "em", "strike", "code", "link"}


# ---------------------------------------------------------------- md -> adf

def _wiki_text(m: "re.Match[str]") -> str:
    target, sub, alias = (m.group(1) or "").strip(), (m.group(2) or "").strip(), m.group(3)
    if alias is not None and alias.strip() and not (m.group(0).startswith("!") and _EMBED_SIZE.match(alias.strip())):
        return alias.strip()
    if target and sub:
        return f"{target} > {sub}"
    return target or sub


def _text(s: str, marks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not s:
        return []
    node: dict[str, Any] = {"type": "text", "text": s}
    if marks:
        node["marks"] = [dict(m) for m in marks]
    return [node]


def _add_mark(marks: list[dict[str, Any]], mark: dict[str, Any]) -> list[dict[str, Any]]:
    if any(m["type"] == mark["type"] for m in marks):
        return marks
    return marks + [mark]


def _inline(node: SyntaxTreeNode, marks: list[dict[str, Any]], breaks: bool, heading: bool) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for ch in node.children:
        t = ch.type
        if t == "text":
            out += _text(_WIKI.sub(_wiki_text, ch.content), marks)
        elif t == "code_inline":
            # ADF: code may only be combined with link
            out += _text(ch.content, [m for m in marks if m["type"] == "link"] + [{"type": "code"}])
        elif t == "strong":
            out += _inline(ch, _add_mark(marks, {"type": "strong"}), breaks, heading)
        elif t == "em":
            out += _inline(ch, _add_mark(marks, {"type": "em"}), breaks, heading)
        elif t == "s":
            out += _inline(ch, _add_mark(marks, {"type": "strike"}), breaks, heading)
        elif t == "link":
            href = str(ch.attrs.get("href", ""))
            sub = marks
            if _LINK_OK.match(href) and not any(m["type"] == "link" for m in marks):
                sub = marks + [{"type": "link", "attrs": {"href": href}}]
            out += _inline(ch, sub, breaks, heading)
        elif t == "hardbreak":
            out += _text(" ", marks) if heading else [{"type": "hardBreak"}]
        elif t == "softbreak":
            out += [{"type": "hardBreak"}] if breaks and not heading else _text(" ", marks)
        elif ch.children:  # image (alt text) and anything else with inline children
            out += _inline(ch, marks, breaks, heading)
        else:
            out += _text(ch.content, marks)
    return out


def _merge(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Join adjacent text nodes that carry the same marks."""
    out: list[dict[str, Any]] = []
    for n in nodes:
        if (out and n["type"] == "text" and out[-1]["type"] == "text"
                and out[-1].get("marks") == n.get("marks")):
            out[-1] = {**out[-1], "text": out[-1]["text"] + n["text"]}
        else:
            out.append(n)
    return out


def _inline_of(node: SyntaxTreeNode, breaks: bool, heading: bool = False) -> list[dict[str, Any]]:
    inl = next((c for c in node.children if c.type == "inline"), None)
    if inl is None:
        return []
    return _merge(_inline(inl, [], breaks, heading))


def _para(content: list[dict[str, Any]]) -> dict[str, Any]:
    return {"type": "paragraph", "content": content}


def _bold(content: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for n in content:
        if n["type"] == "text" and not any(m["type"] == "code" for m in n.get("marks", [])):
            n = {**n, "marks": _add_mark(n.get("marks", []), {"type": "strong"})}
        out.append(n)
    return out


def _row_paragraph(row: dict[str, Any]) -> dict[str, Any]:
    content: list[dict[str, Any]] = []
    for i, cell in enumerate(row["content"]):
        if i:
            content += _text(" | ", [])
        for b in cell["content"]:
            content += b.get("content", []) if b["type"] in ("paragraph", "heading") else []
    return _para(_merge(content))


def _fit(blocks: list[dict[str, Any]], allowed: set[str]) -> list[dict[str, Any]]:
    """Rewrite block nodes that ADF does not allow in this container."""
    out: list[dict[str, Any]] = []
    for b in blocks:
        t = b["type"]
        if t in allowed:
            out.append(b)
        elif t == "heading":
            out.append(_para(_bold(b.get("content", []))))
        elif t == "blockquote":
            out += _fit(b["content"], allowed)
        elif t == "table":
            out += [_row_paragraph(r) for r in b["content"]]
        elif t == "rule":
            continue
        else:
            out.append(_para(_text(adf_to_text(b), [])))
    return out


def _blocks(nodes: list[SyntaxTreeNode], breaks: bool) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for n in nodes:
        t = n.type
        if t == "paragraph":
            out.append(_para(_inline_of(n, breaks)))
        elif t == "heading":
            level = int(n.tag[1]) if n.tag[:1] == "h" and n.tag[1:].isdigit() else 1
            out.append({"type": "heading", "attrs": {"level": level},
                        "content": _inline_of(n, breaks, heading=True)})
        elif t in ("fence", "code_block"):
            code = n.content[:-1] if n.content.endswith("\n") else n.content
            cb: dict[str, Any] = {"type": "codeBlock", "content": _text(code, [])}
            lang = (n.info or "").strip().split()[0] if t == "fence" and (n.info or "").strip() else ""
            if lang:
                cb["attrs"] = {"language": lang}
            out.append(cb)
        elif t in ("bullet_list", "ordered_list"):
            items = []
            for li in n.children:
                content = _fit(_blocks(li.children, breaks), _LIST_ITEM)
                if not content or content[0]["type"] not in ("paragraph", "codeBlock"):
                    content.insert(0, _para([]))
                items.append({"type": "listItem", "content": content})
            if t == "bullet_list":
                out.append({"type": "bulletList", "content": items})
            else:
                ol: dict[str, Any] = {"type": "orderedList", "content": items}
                start = n.attrs.get("start")
                if isinstance(start, int) and start != 1:
                    ol["attrs"] = {"order": start}
                out.append(ol)
        elif t == "blockquote":
            content = _fit(_blocks(n.children, breaks), _QUOTE)
            out.append({"type": "blockquote", "content": content or [_para([])]})
        elif t == "hr":
            out.append({"type": "rule"})
        elif t == "table":
            rows = []
            for sect in n.children:  # thead / tbody
                for tr in sect.children:
                    rows.append([("tableHeader" if c.type == "th" else "tableCell", c) for c in tr.children])
            width = max((len(r) for r in rows), default=0)
            adf_rows = []
            for r in rows:
                cells = [{"type": ct, "attrs": {}, "content": [_para(_inline_of(c, breaks))]} for ct, c in r]
                kind = r[-1][0] if r else "tableCell"
                cells += [{"type": kind, "attrs": {}, "content": [_para([])]} for _ in range(width - len(cells))]
                adf_rows.append({"type": "tableRow", "content": cells})
            if adf_rows:
                out.append({"type": "table", "attrs": {"isNumberColumnEnabled": False, "layout": "default"},
                            "content": adf_rows})
        elif t == "inline":
            out.append(_para(_merge(_inline(n, [], breaks, False))))
        else:  # html_block (html is off, so not produced) or anything unknown
            if n.children:
                out += _blocks(n.children, breaks)
            elif n.content.strip():
                out.append(_para(_text(n.content.strip("\n"), [])))
    return out


def md_to_adf(markdown: Optional[str], *, breaks: bool = True) -> dict[str, Any]:
    """Vault markdown -> ADF doc ({"type": "doc", "version": 1, "content": [...]})."""
    src = (markdown or "").replace("\r\n", "\n").replace("\r", "\n")
    tree = SyntaxTreeNode(_MD.parse(src))
    content = _fit(_blocks(tree.children, breaks), _DOC)
    return {"type": "doc", "version": 1, "content": content or [_para([])]}


# ---------------------------------------------------------------- adf -> text

def _render(node: Any, out: list[str]) -> None:
    if isinstance(node, list):
        _render_inline_run(node, out)
        return
    if not isinstance(node, dict):
        return
    t = node.get("type")
    content = node.get("content") or []
    attrs = node.get("attrs") or {}
    if t == "text":
        out.append(str(node.get("text", "")))
    elif t == "hardBreak":
        out.append("\n")
    elif t in ("mention", "emoji", "status"):
        out.append(str(attrs.get("text") or attrs.get("shortName") or ""))
    elif t in ("inlineCard", "blockCard", "embedCard"):
        out.append(str(attrs.get("url", "")))
        if t != "inlineCard":
            out.append("\n")
    elif t == "date":
        out.append(str(attrs.get("timestamp", "")))
    elif t == "tableRow":
        cells = []
        for c in content:
            sub: list[str] = []
            _render(c, sub)
            cells.append(" ".join("".join(sub).split()))
        out.append(" | ".join(cells) + "\n")
    elif t in ("media", "mediaInline"):
        return
    else:
        _render_inline_run(content, out)
        if t not in ("listItem", "doc", "tableCell", "tableHeader"):
            out.append("\n")


def _link_href(node: dict[str, Any]) -> Optional[str]:
    for m in node.get("marks") or []:
        if m.get("type") == "link":
            return str((m.get("attrs") or {}).get("href", ""))
    return None


def _render_inline_run(nodes: list[Any], out: list[str]) -> None:
    """Render siblings; consecutive text nodes under one link mark become 'text (href)'."""
    i = 0
    while i < len(nodes):
        n = nodes[i]
        href = _link_href(n) if isinstance(n, dict) and n.get("type") == "text" else None
        if href is None:
            _render(n, out)
            i += 1
            continue
        txt = []
        while (i < len(nodes) and isinstance(nodes[i], dict) and nodes[i].get("type") == "text"
               and _link_href(nodes[i]) == href):
            txt.append(str(nodes[i].get("text", "")))
            i += 1
        joined = "".join(txt)
        out.append(joined if " ".join(joined.split()) == href or not href else f"{joined} ({href})")


def adf_to_text(adf: Union[dict[str, Any], str, None]) -> str:
    """
    ADF (or a plain string) -> normalised text for hashing / drift checks.

    Ignores marks, attrs (localId, layout, ...), list markers, heading levels and how
    text is split into nodes; one line per block / hard break, whitespace collapsed
    within lines, blank lines dropped, NFC. Link hrefs count as text ("label (href)").
    """
    if adf is None:
        return ""
    if isinstance(adf, str):
        raw = adf
    else:
        parts: list[str] = []
        _render(adf, parts)
        raw = "".join(parts)
    raw = unicodedata.normalize("NFC", raw).replace(" ", " ")
    lines = (" ".join(line.split()) for line in raw.split("\n"))
    return "\n".join(line for line in lines if line)


# ---------------------------------------------------------------- validation

_CHILDREN: dict[str, set[str]] = {
    "doc": _DOC,
    "paragraph": _INLINE,
    "heading": _INLINE,
    "codeBlock": {"text"},
    "bulletList": {"listItem"},
    "orderedList": {"listItem"},
    "listItem": _LIST_ITEM,
    "blockquote": _QUOTE,
    "table": {"tableRow"},
    "tableRow": {"tableHeader", "tableCell"},
    "tableHeader": _CELL,
    "tableCell": _CELL,
    "rule": set(),
    "hardBreak": set(),
}
_NONEMPTY = {"bulletList", "orderedList", "listItem", "blockquote", "table", "tableRow",
             "tableHeader", "tableCell"}


def validate_adf(adf: Any) -> list[str]:
    """Check the subset of ADF that md_to_adf emits against Jira's rules. [] = valid."""
    errs: list[str] = []
    if not isinstance(adf, dict) or adf.get("type") != "doc" or adf.get("version") != 1:
        return ["root must be {'type': 'doc', 'version': 1}"]

    def walk(n: Any, path: str, parent: str) -> None:
        if not isinstance(n, dict) or "type" not in n:
            errs.append(f"{path}: not a node")
            return
        t = n["type"]
        if t not in _CHILDREN and t != "text":
            errs.append(f"{path}: unsupported node {t!r}")
            return
        if parent and t not in _CHILDREN[parent]:
            errs.append(f"{path}: {t} not allowed in {parent}")
        if t == "text":
            if not isinstance(n.get("text"), str) or n["text"] == "":
                errs.append(f"{path}: empty text node")
            marks = n.get("marks", [])
            types = [m.get("type") for m in marks]
            if parent == "codeBlock" and marks:
                errs.append(f"{path}: marks in codeBlock")
            if len(set(types)) != len(types):
                errs.append(f"{path}: duplicate marks {types}")
            for m in marks:
                if m.get("type") not in _MARKS:
                    errs.append(f"{path}: unsupported mark {m.get('type')!r}")
                if m.get("type") == "link" and not (m.get("attrs") or {}).get("href"):
                    errs.append(f"{path}: link without href")
            if "code" in types and set(types) - {"code", "link"}:
                errs.append(f"{path}: code mark combined with {sorted(set(types) - {'code', 'link'})}")
            if "content" in n:
                errs.append(f"{path}: text node has content")
            return
        if "marks" in n:
            errs.append(f"{path}: marks on non-text node {t}")
        content = n.get("content")
        if t in ("rule", "hardBreak"):
            if content:
                errs.append(f"{path}: {t} has content")
            return
        if not isinstance(content, list):
            errs.append(f"{path}: content must be a list")
            return
        if t in _NONEMPTY and not content:
            errs.append(f"{path}: {t} must not be empty")
        if t == "heading" and (n.get("attrs") or {}).get("level") not in (1, 2, 3, 4, 5, 6):
            errs.append(f"{path}: heading level must be 1-6")
        if t == "listItem" and content and content[0].get("type") not in ("paragraph", "codeBlock"):
            errs.append(f"{path}: listItem must start with paragraph or codeBlock")
        if t == "orderedList" and "attrs" in n:
            order = n["attrs"].get("order")
            if not isinstance(order, int) or order < 0:
                errs.append(f"{path}: orderedList order must be an int >= 0")
        if t == "table":
            widths = {len(r.get("content") or []) for r in content if isinstance(r, dict)}
            if len(widths) > 1:
                errs.append(f"{path}: table rows have different cell counts {sorted(widths)}")
        for i, c in enumerate(content):
            walk(c, f"{path}.{t}[{i}]", t)

    for i, c in enumerate(adf.get("content") or []):
        walk(c, f"doc[{i}]", "doc")
    if not isinstance(adf.get("content"), list):
        errs.append("doc: content must be a list")
    return errs
