"""Deterministic Markdown renderer for parsed Tochigi Prefecture ordinances."""

from __future__ import annotations

import re
from urllib.parse import urljoin

from .parser import Node, ParsedLaw, extract_download_href


def render_law_markdown(
    law: ParsedLaw,
    *,
    include_revise_records: bool = False,
) -> str:
    """Render a ParsedLaw into deterministic Markdown with YAML frontmatter."""
    frontmatter = _render_frontmatter(law)
    body = _render_body(law, include_revise_records=include_revise_records)
    return f"{frontmatter}\n\n{body}\n"


def _yaml_scalar(value: str | None) -> str:
    if value is None or value == "":
        return "null"
    # Quote strings containing special YAML characters or leading/trailing spaces
    needs_quote = (
        value != value.strip()
        or any(ch in value for ch in (":", "#", "[", "]", "{", "}", ",", "&", "*", "!", "|", ">", "'", '"', "%", "@", "`", "\n"))
        or value in ("true", "false", "null", "yes", "no", "on", "off")
    )
    if needs_quote:
        escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
        return f'"{escaped}"'
    return value


def _render_frontmatter(law: ParsedLaw) -> str:
    lines = [
        "---",
        f"id: {_yaml_scalar(law.law_id)}",
        f"title: {_yaml_scalar(law.title)}",
        f"category: {_yaml_scalar(law.category)}",
        f"number: {_yaml_scalar(law.number)}",
        f"enactment_date: {_yaml_scalar(law.enactment_date)}",
        f"enactment_date_jp: {_yaml_scalar(law.enactment_date_jp)}",
    ]
    if law.enforcement_date_jp:
        lines.append(f"enforcement_date: {_yaml_scalar(law.enforcement_date)}")
        lines.append(f"enforcement_date_jp: {_yaml_scalar(law.enforcement_date_jp)}")
    lines.append(f"source_url: {_yaml_scalar(law.source_url)}")
    if law.amendments:
        lines.append("amendments:")
        for am in law.amendments:
            lines.append(f"  - date: {_yaml_scalar(am.date)}")
            lines.append(f"    date_jp: {_yaml_scalar(am.date_jp)}")
            lines.append(f"    number: {_yaml_scalar(am.number)}")
    else:
        lines.append("amendments: []")
    lines.append("---")
    return "\n".join(lines)


def _render_body(law: ParsedLaw, *, include_revise_records: bool) -> str:
    blocks: list[str] = []

    # Top title + promulgation metadata line
    blocks.append(f"# {law.title}")
    meta_parts = [p for p in (law.enactment_date_jp, law.number) if p]
    if meta_parts:
        blocks.append(" ".join(meta_parts))

    primary = law.doc.find("div", id="primary")
    if primary is None:
        return "\n\n".join(blocks)

    elines = primary.find_all("div", class_name="eline")
    has_seen_part = False
    has_seen_supplement = False

    for eline in elines:
        rendered = _render_eline(
            eline,
            law=law,
            include_revise_records=include_revise_records,
            has_seen_part=has_seen_part,
            has_seen_supplement=has_seen_supplement,
        )
        if rendered is None:
            continue
        kind, text = rendered
        if kind == "part":
            has_seen_part = True
        elif kind == "supplement_root":
            has_seen_supplement = True
        if text:
            blocks.append(text)

    # Collapse consecutive list items cleanly without blank lines between them,
    # while keeping blank lines between normal blocks.
    output_lines: list[str] = []
    prev_is_list = False
    for block in blocks:
        is_list = block.startswith("- ") or block.startswith("  ")
        if output_lines:
            if not (prev_is_list and is_list):
                output_lines.append("")
        output_lines.append(block)
        prev_is_list = is_list

    return "\n".join(output_lines).strip()


def _direct_child_elements(node: Node) -> list[Node]:
    return [c for c in node.children if isinstance(c, Node)]


def _render_eline(
    eline: Node,
    *,
    law: ParsedLaw,
    include_revise_records: bool,
    has_seen_part: bool,
    has_seen_supplement: bool,
) -> tuple[str, str] | None:
    children = _direct_child_elements(eline)
    if not children:
        txt = eline.text()
        return ("p", txt) if txt else None

    first = children[0]

    # Skip official header lines already emitted under H1
    if first.tag == "div" and first.has_class("head"):
        return None

    # Front block: skip duplicate title, keep notes
    if first.tag == "div" and first.has_class("front"):
        notes = [p.text() for p in first.find_all("p", class_name="note") if p.text()]
        return ("note", "\n".join(notes)) if notes else None

    # Revise record annotations (editorial notes like "(令元条例22・一部改正)")
    if first.tag == "p" and first.has_class("revise_record"):
        if not include_revise_records:
            return None
        txt = first.text()
        return ("revise_record", f"*{txt}*") if txt else None

    # Structural headings: part / chapter / section / subsection / sub-subsection
    if first.tag == "div":
        if first.has_class("part"):
            return ("part", f"## {first.text()}")
        if first.has_class("chapter"):
            level = "###" if has_seen_part else "##"
            return ("chapter", f"{level} {first.text()}")
        if first.has_class("section"):
            level = "####" if has_seen_part else "###"
            return ("section", f"{level} {first.text()}")
        if first.has_class("subsection"):
            level = "#####" if has_seen_part else "####"
            return ("subsection", f"{level} {first.text()}")
        if first.has_class("sub-subsection"):
            level = "######" if has_seen_part else "#####"
            return ("sub-subsection", f"{level} {first.text()}")

        # Article (条)
        if first.has_class("article"):
            return ("article", _render_article(first))

        # Clause (項)
        if first.has_class("clause"):
            return ("clause", _render_clause(first))

        # Item (号)
        if first.has_class("item"):
            return ("item", _render_list_item(first, indent_level=0))

        # Sub-items (li1..li7)
        for level in range(1, 8):
            if first.has_class(f"li{level}"):
                return (f"li{level}", _render_list_item(first, indent_level=level))

        # Appended tables / forms
        if first.has_class("table_section"):
            txt = first.text()
            return ("table_section", f"## {txt}") if txt else None

        if first.has_class("form_section"):
            txt = first.text()
            href = extract_download_href(first, law.source_url)
            if href:
                return ("form_section", f"## {txt}\n\n- 様式ファイル: {href}")
            return ("form_section", f"## {txt}") if txt else None

        if first.has_class("table_frame"):
            table_node = first.find("table")
            if table_node is not None:
                return ("table", _render_table(table_node))
            return None

        if first.has_class("xref_frame"):
            imgs = [
                urljoin(law.source_url, img.attrs["src"])
                for img in first.find_all("img")
                if img.attrs.get("src")
            ]
            if imgs:
                return (
                    "xref",
                    "\n".join(f"- 様式画像: {url}" for url in imgs),
                )
            return None

        # Ordinance internal TOC
        if first.has_class("toc"):
            txt = first.text()
            return ("toc", f"## {txt}" if txt == "目次" else txt)

        # Announcement / enactment / sign / from-to
        if first.classes & {"announcement", "enactment", "sign", "from-to"}:
            txt = first.text()
            return ("p", txt) if txt else None

    # Supplement / amendment clause header (附則 / 改正文)
    if first.tag == "p" and first.has_class("s-head"):
        txt = first.text()
        if not has_seen_supplement and not re.search(r"[（(]", txt):
            return ("supplement_root", f"## {txt}")
        return ("supplement", f"### {txt}")

    # Figure frame
    if first.tag == "p" and first.has_class("figure_frame"):
        imgs = [
            urljoin(law.source_url, img.attrs["src"])
            for img in first.find_all("img")
            if img.attrs.get("src")
        ]
        if imgs:
            return ("figure", "\n".join(f"- 図表: {url}" for url in imgs))
        return None

    # Generic paragraphs (preamble, notes, TOC items, etc.)
    txt = eline.text()
    return ("p", txt) if txt else None


def _render_article(node: Node) -> str:
    caption = ""
    num_p: Node | None = None
    extra_ps: list[Node] = []

    for child in _direct_child_elements(node):
        if child.tag == "p" and child.has_class("title"):
            caption = child.text()
        elif child.tag == "p" and child.has_class("num"):
            num_p = child
        elif child.tag == "p":
            extra_ps.append(child)

    if num_p is None:
        return node.text()

    num_str, body_str = _split_num_and_body(num_p)
    heading = f"### {num_str}{caption}" if caption else f"### {num_str}"
    parts = [heading]
    if body_str:
        parts.append(body_str)
    for p in extra_ps:
        t = p.text()
        if t:
            parts.append(t)
    return "\n\n".join(parts)


def _render_clause(node: Node) -> str:
    parts: list[str] = []
    for child in _direct_child_elements(node):
        if child.tag == "p" and child.has_class("title"):
            t = child.text()
            if t:
                parts.append(f"**{t}**")
        elif child.tag == "p" and child.has_class("num"):
            num_str, body_str = _split_num_and_body(child)
            if num_str and body_str:
                parts.append(f"{num_str}　{body_str}")
            else:
                parts.append(child.text())
        elif child.tag == "p":
            t = child.text()
            if t:
                parts.append(t)
    return "\n\n".join(parts) if parts else node.text()


def _render_list_item(node: Node, *, indent_level: int) -> str:
    indent = "  " * indent_level
    num_p = node.find("p", class_name="num")
    if num_p is not None:
        num_str, body_str = _split_num_and_body(num_p)
        if num_str and body_str:
            return f"{indent}- {num_str} {body_str}"
    txt = node.text()
    return f"{indent}- {txt}" if txt else ""


def _split_num_and_body(num_p: Node) -> tuple[str, str]:
    """Split a <p class='num'> into (number_label, body_text)."""
    num_span: Node | None = None
    for child in num_p.children:
        if isinstance(child, Node) and child.tag == "span" and child.has_class("num"):
            num_span = child
            break

    if num_span is None:
        full = num_p.text()
        m = re.match(r"^([^\s\u3000]+)[\s\u3000]+(.*)$", full)
        if m:
            return m.group(1), m.group(2)
        return full, ""

    num_str = num_span.text()
    body_parts: list[str] = []
    seen_num = False
    for child in num_p.children:
        if child is num_span:
            seen_num = True
            continue
        if not seen_num:
            continue
        if isinstance(child, str):
            body_parts.append(child)
        else:
            body_parts.append(child.text())

    body_str = "".join(body_parts).lstrip(" \t\u3000").strip()
    return num_str, body_str


def _render_table(table: Node) -> str:
    """Convert an HTML table (handling fixed-colspec, rowspan, colspan) to GFM."""
    raw_rows: list[list[Node]] = []
    for tr in table.find_all("tr"):
        if tr.has_class("fixed-colspec"):
            continue
        cells = [
            c for c in tr.children if isinstance(c, Node) and c.tag in ("td", "th")
        ]
        if cells:
            raw_rows.append(cells)

    if not raw_rows:
        return ""

    # Expand rowspan / colspan onto a 2D grid
    grid: list[list[str | None]] = []
    for r_idx, cells in enumerate(raw_rows):
        while len(grid) <= r_idx:
            grid.append([])
        c_idx = 0
        for cell in cells:
            while c_idx < len(grid[r_idx]) and grid[r_idx][c_idx] is not None:
                c_idx += 1
            rowspan = _parse_span(cell.attrs.get("rowspan"))
            colspan = _parse_span(cell.attrs.get("colspan"))
            cell_text = _escape_md_cell(cell.text(preserve_breaks=True))
            for dr in range(rowspan):
                while len(grid) <= r_idx + dr:
                    grid.append([])
                row = grid[r_idx + dr]
                while len(row) < c_idx + colspan:
                    row.append(None)
                for dc in range(colspan):
                    # Put text in top-left cell; leave spanned slots blank for clean diffs
                    row[c_idx + dc] = cell_text if (dr == 0 and dc == 0) else ""
            c_idx += colspan

    max_cols = max((len(row) for row in grid), default=0)
    if max_cols == 0:
        return ""

    normalized_rows = [
        [(row[i] if i < len(row) and row[i] is not None else "") for i in range(max_cols)]
        for row in grid
    ]

    # Treat row 0 as a header if it uses <th> or centered header styling (Reiki-Base convention).
    # Otherwise emit an empty GFM header row so data row 0 is not rendered bold as a header.
    first_row_is_header = any(
        cell.tag == "th"
        or any(
            "text-align:center" in p.attrs.get("style", "").replace(" ", "").lower()
            for p in cell.find_all("p")
        )
        for cell in raw_rows[0]
    )

    if first_row_is_header:
        header = normalized_rows[0]
        body_rows = normalized_rows[1:]
    else:
        header = ["" for _ in range(max_cols)]
        body_rows = normalized_rows

    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join("---" for _ in range(max_cols)) + " |",
    ]
    for row in body_rows:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def _parse_span(value: str | None) -> int:
    if not value:
        return 1
    try:
        parsed = int(value)
        return max(1, min(parsed, 100))
    except ValueError:
        return 1


def _escape_md_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", "<br>")
