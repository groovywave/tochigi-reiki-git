"""HTML parser for Gyosei Reiki-Base (g-reiki.net) static XHTML/HTML pages."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Iterator
from urllib.parse import urljoin

from .era import parse_japanese_date

VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)

IGNORED_TEXT_CLASSES = frozenset(
    {
        "fixed-colspec",
        "hidehistoryTable",
        "divided-hide-p",
        "erased-hide-p",
    }
)


@dataclass
class Node:
    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list[Node | str] = field(default_factory=list)
    parent: Node | None = field(default=None, repr=False)

    @property
    def classes(self) -> set[str]:
        cls = self.attrs.get("class", "")
        return set(cls.split()) if cls else set()

    def has_class(self, name: str) -> bool:
        return name in self.classes

    @property
    def id(self) -> str:
        return self.attrs.get("id", "")

    def iter_nodes(self) -> Iterator[Node]:
        yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.iter_nodes()

    def find(
        self,
        tag: str | None = None,
        *,
        id: str | None = None,
        class_name: str | None = None,
    ) -> Node | None:
        for node in self.iter_nodes():
            if tag is not None and node.tag != tag:
                continue
            if id is not None and node.id != id:
                continue
            if class_name is not None and not node.has_class(class_name):
                continue
            return node
        return None

    def find_all(
        self,
        tag: str | None = None,
        *,
        class_name: str | None = None,
    ) -> list[Node]:
        results: list[Node] = []
        for node in self.iter_nodes():
            if tag is not None and node.tag != tag:
                continue
            if class_name is not None and not node.has_class(class_name):
                continue
            results.append(node)
        return results

    def text(self, *, preserve_breaks: bool = False) -> str:
        parts: list[str] = []
        self._collect_text(parts, preserve_breaks=preserve_breaks)
        joined = "".join(parts)
        return _clean_inline_whitespace(joined, preserve_breaks=preserve_breaks)

    def _collect_text(self, parts: list[str], *, preserve_breaks: bool) -> None:
        if self.tag in ("script", "style", "rp"):
            return
        if self.classes & IGNORED_TEXT_CLASSES:
            return
        if self.tag == "br":
            parts.append("\n" if preserve_breaks else " ")
            return
        if self.tag == "ruby":
            base_parts: list[str] = []
            rt_parts: list[str] = []
            for child in self.children:
                if isinstance(child, str):
                    base_parts.append(child)
                elif child.tag == "rt":
                    child._collect_text(rt_parts, preserve_breaks=False)
                elif child.tag != "rp":
                    child._collect_text(base_parts, preserve_breaks=False)
            base = "".join(base_parts).strip()
            rt = "".join(rt_parts).strip()
            parts.append(f"{base}（{rt}）" if rt else base)
            return

        for child in self.children:
            if isinstance(child, str):
                parts.append(child)
            else:
                child._collect_text(parts, preserve_breaks=preserve_breaks)


class _DOMBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node(tag="document")
        self._stack: list[Node] = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_lower = tag.lower()
        attr_map = {k.lower(): (v if v is not None else "") for k, v in attrs}
        node = Node(tag=tag_lower, attrs=attr_map, parent=self._stack[-1])
        self._stack[-1].children.append(node)
        if tag_lower not in VOID_TAGS:
            self._stack.append(node)

    def handle_startendtag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        tag_lower = tag.lower()
        attr_map = {k.lower(): (v if v is not None else "") for k, v in attrs}
        node = Node(tag=tag_lower, attrs=attr_map, parent=self._stack[-1])
        self._stack[-1].children.append(node)

    def handle_endtag(self, tag: str) -> None:
        tag_lower = tag.lower()
        for idx in range(len(self._stack) - 1, 0, -1):
            if self._stack[idx].tag == tag_lower:
                del self._stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        if data:
            self._stack[-1].children.append(data)


def parse_html(html: str) -> Node:
    builder = _DOMBuilder()
    builder.feed(html)
    builder.close()
    return builder.root


def _clean_inline_whitespace(text: str, *, preserve_breaks: bool = False) -> str:
    text = text.replace("\xa0", " ").replace("\r\n", "\n").replace("\r", "\n")
    if preserve_breaks:
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
        return "\n".join(line for line in lines if line)
    return re.sub(r"[ \t\n]+", " ", text).strip()


# ---------------------------------------------------------------------------
# Menu & Kana Index parsing
# ---------------------------------------------------------------------------

_AS_OF_RE = re.compile(r"内容現在\s*([^\s）)<>]+)")


@dataclass(frozen=True)
class IndexEntry:
    law_id: str
    title: str
    enactment_date_jp: str
    enactment_date: str | None
    number: str
    category: str
    url: str


def parse_as_of_date(html: str) -> tuple[str | None, str | None]:
    """Extract (iso_date, jp_date) from reiki_menu.html or kana_default.html."""
    match = _AS_OF_RE.search(html)
    if not match:
        return None, None
    jp_date = match.group(1).strip()
    return parse_japanese_date(jp_date), jp_date


def parse_kana_index_links(kana_default_html: str, base_url: str) -> list[str]:
    """Extract all r_50_*.html URLs from reiki_kana/kana_default.html."""
    doc = parse_html(kana_default_html)
    urls: list[str] = []
    seen: set[str] = set()
    for link in doc.find_all("a"):
        href = link.attrs.get("href", "").strip()
        if re.match(r"^r_50_[a-z]+\.html$", href):
            full_url = urljoin(base_url, href)
            if full_url not in seen:
                seen.add(full_url)
                urls.append(full_url)
    return urls


def classify_category(number_text: str) -> str:
    """Derive a stable directory category from official enactment number text."""
    text = number_text.strip()
    if "条例" in text:
        return "jorei"
    if "規則" in text:
        return "kisoku"
    if "訓令" in text:
        return "kunrei"
    if "規程" in text:
        return "kitei"
    if "告示" in text:
        return "kokuji"
    if "公告" in text:
        return "kokoku"
    return "other"


def parse_kana_page_entries(kana_html: str, page_url: str) -> list[IndexEntry]:
    """Extract all ordinance entries from a reiki_kana/r_50_*.html page."""
    doc = parse_html(kana_html)
    table = doc.find("table", id="scrollable01")
    if table is None:
        return []
    tbody = table.find("tbody") or table
    entries: list[IndexEntry] = []
    for row in tbody.children:
        if not isinstance(row, Node) or row.tag != "tr":
            continue
        cells = [c for c in row.children if isinstance(c, Node) and c.tag == "td"]
        if len(cells) < 3:
            continue
        link = cells[0].find("a")
        if link is None:
            continue
        href = link.attrs.get("href", "").strip()
        if not href:
            continue
        full_url = urljoin(page_url, href)
        law_id_match = re.search(r"/([^/]+)\.html$", full_url)
        if not law_id_match:
            continue
        law_id = law_id_match.group(1)
        title = link.text()
        enactment_date_jp = cells[1].text().lstrip("◆◇ \u3000").strip()
        number = cells[2].text()
        entries.append(
            IndexEntry(
                law_id=law_id,
                title=title,
                enactment_date_jp=enactment_date_jp,
                enactment_date=parse_japanese_date(enactment_date_jp),
                number=number,
                category=classify_category(number),
                url=full_url,
            )
        )
    return entries


# ---------------------------------------------------------------------------
# Individual ordinance (reiki_honbun/*.html) parsing
# ---------------------------------------------------------------------------

_DOWNLOAD_RE = re.compile(r"fileDownloadAction\d*\(\s*'([^']+)'\s*\)")


@dataclass(frozen=True)
class AmendmentRecord:
    date: str | None
    date_jp: str
    number: str


@dataclass(frozen=True)
class ParsedLaw:
    law_id: str
    title: str
    category: str
    number: str
    enactment_date: str | None
    enactment_date_jp: str
    enforcement_date: str | None
    enforcement_date_jp: str | None
    source_url: str
    amendments: list[AmendmentRecord]
    doc: Node


def parse_law_html(html: str, law_id: str, source_url: str) -> ParsedLaw:
    """Parse an individual reiki_honbun HTML page into structured metadata + DOM."""
    doc = parse_html(html)

    title = ""
    enactment_date_jp = ""
    number = ""
    enforcement_date_jp: str | None = None

    # Primary head metadata (official promulgation header)
    primary = doc.find("div", id="primary")
    if primary is not None:
        for head in primary.find_all("div", class_name="head"):
            for p in head.find_all("p"):
                if p.has_class("title-irregular") or p.has_class("title"):
                    if not title:
                        title = p.text().lstrip("○〇 ").strip()
                elif p.has_class("date") and not enactment_date_jp:
                    enactment_date_jp = p.text()
                elif p.has_class("number") and not number:
                    number = p.text()

    # Secondary sidebar metadata (fallback + enforcement date + amendment history)
    secondary = doc.find("div", id="secondary")
    amendments: list[AmendmentRecord] = []
    if secondary is not None:
        if not title:
            h2 = secondary.find("h2", class_name="heading-lv2A")
            if h2 is not None:
                title = h2.text()
        for p in secondary.find_all("p", class_name="datenumber-area"):
            txt = p.text()
            m_enf = re.search(r"\(([^()]*?施行)\)", txt)
            if m_enf:
                enforcement_date_jp = m_enf.group(1).replace("施行", "").strip()
            elif not enactment_date_jp or not number:
                parts = re.split(r"[\u3000\s]+", txt, maxsplit=1)
                if parts and not enactment_date_jp:
                    enactment_date_jp = parts[0]
                if len(parts) > 1 and not number:
                    number = parts[1]

        shoshi = secondary.find("div", id="shoshi-inf")
        if shoshi is not None:
            for tr in shoshi.find_all("tr"):
                tds = [c for c in tr.children if isinstance(c, Node) and c.tag == "td"]
                if len(tds) < 3:
                    continue
                icon = tds[0].text()
                d_jp = tds[1].text()
                num = tds[2].text()
                if icon == "◇":
                    amendments.append(
                        AmendmentRecord(
                            date=parse_japanese_date(d_jp),
                            date_jp=d_jp,
                            number=num,
                        )
                    )
                elif icon == "◆":
                    if not enactment_date_jp:
                        enactment_date_jp = d_jp
                    if not number:
                        number = num

    if not title:
        title_node = doc.find("title")
        if title_node is not None:
            title = title_node.text()

    return ParsedLaw(
        law_id=law_id,
        title=title,
        category=classify_category(number),
        number=number,
        enactment_date=parse_japanese_date(enactment_date_jp),
        enactment_date_jp=enactment_date_jp,
        enforcement_date=(
            parse_japanese_date(enforcement_date_jp) if enforcement_date_jp else None
        ),
        enforcement_date_jp=enforcement_date_jp,
        source_url=source_url,
        amendments=amendments,
        doc=doc,
    )


def extract_download_href(node: Node, base_url: str) -> str | None:
    """Extract RTF/PDF download URL from Reiki-Base form_section onclick links."""
    for a in node.find_all("a"):
        onclick = a.attrs.get("onclick", "")
        m = _DOWNLOAD_RE.search(onclick)
        if m:
            return urljoin(base_url, m.group(1))
        href = a.attrs.get("href", "").strip()
        if href and not href.startswith("#") and not href.startswith("javascript:"):
            return urljoin(base_url, href)
    return None
