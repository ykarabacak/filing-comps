"""Turn a 10-K (HTML with hidden XBRL tags) into pages, plain-text headings and clean tables.

Two outputs are kept strictly apart:
  * Table / Row / Cell: what a person sees on the page. This is all the AI ever gets.
  * Table.facts: the company's own XBRL tag for a cell. Only the answer key reads it.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

from lxml import html

BLANK = dict.fromkeys(map(ord, "\u200b\u200c\u200d\ufeff\u2060"), None)
NUMBER = re.compile(r"^\$?\s*\(?\s*\$?\s*(\d[\d,]*\.?\d*|\.\d+)\s*\)?\s*%?$")
DASH = re.compile(r"^\$?\s*[—–-]+\s*%?$")
YEAR = re.compile(r"^(19|20)\d\d$")
BREAK = re.compile(r"(?:page-)?break-(after|before)\s*:\s*(?:always|page)", re.I)
BLOCKS = {"div", "p", "table", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "hr", "section"}


def clean(text: str) -> str:
    return " ".join(text.translate(BLANK).split())


@dataclass
class Fact:
    concept: str
    value: float
    start: str | None
    end: str
    dimensional: bool
    anchor: str


@dataclass
class Cell:
    text: str
    anchor: str | None = None


@dataclass
class Row:
    id: str
    label: str
    cells: dict[str, Cell]


@dataclass
class Table:
    id: str
    page: int
    heading: list[str]
    columns: dict[str, str]
    rows: list[Row]
    facts: dict[tuple[str, str], list[Fact]] = field(default_factory=dict)

    def row(self, row_id: str) -> Row | None:
        return next((r for r in self.rows if r.id == row_id), None)


@dataclass
class Report:
    pages: int
    words: int
    characters: int
    tables: list[Table]
    page_text: dict[int, str]


def parse_number(text: str | None) -> float | None:
    """'(1,234.5)' -> -1234.5, a dash -> 0, anything that is not a number -> None."""
    if text is None:
        return None
    t = clean(str(text))
    if not t:
        return None
    if DASH.match(t):
        return 0.0
    negative = "(" in t or bool(re.match(r"^\$?\s*[-−–]\s*\$?\s*[\d.]", t))
    digits = re.sub(r"[^\d.]", "", t)
    if not re.fullmatch(r"\d+\.?\d*|\.\d+", digits) or re.search(r"[A-Za-z]", t):
        return None
    return -float(digits) if negative else float(digits)


# ---------- XBRL (answer key only) ----------

def _contexts(root) -> dict[str, dict]:
    out = {}
    for ctx in root.iter("xbrli:context"):
        info = {"start": None, "end": None, "dimensional": False}
        for el in ctx.iter():
            if not isinstance(el.tag, str):
                continue
            tag = el.tag.split(":")[-1]
            if tag == "startdate":
                info["start"] = clean(el.text or "")
            elif tag in ("enddate", "instant"):
                info["end"] = clean(el.text or "")
            elif tag in ("explicitmember", "typedmember"):
                info["dimensional"] = True
        out[ctx.get("id")] = info
    return out


def _facts(cell, contexts) -> list[Fact]:
    out = []
    for el in cell.iter("ix:nonfraction"):
        ctx = contexts.get(el.get("contextref"))
        if ctx is None or not ctx["end"]:
            continue
        zero = "zero" in (el.get("format") or "") or "dash" in (el.get("format") or "")
        raw = 0.0 if zero else parse_number(clean(el.text_content()))
        if raw is None:
            continue
        value = abs(raw) * 10 ** int(el.get("scale") or 0)
        if el.get("sign") == "-":
            value = -value
        out.append(Fact(el.get("name"), value, ctx["start"], ctx["end"], ctx["dimensional"], el.get("id")))
    return out


# ---------- Tables ----------

def _raw_rows(table) -> list[list[tuple[int, int, str, object]]]:
    rows, taken = [], {}  # taken: column -> rows still covered by a rowspan from above
    for tr in table.iter("tr"):
        position, row, covered = 0, [], dict(taken)
        for td in tr:
            if td.tag not in ("td", "th"):
                continue
            while covered.get(position, 0) > 0:
                position += 1
            span, down = _span(td, "colspan"), _span(td, "rowspan")
            row.append((position, position + span, clean(td.text_content()), td))
            if down > 1:
                taken.update({c: down for c in range(position, position + span)})
            position += span
        taken = {c: n - 1 for c, n in taken.items() if n > 1}
        rows.append(row)
    return rows


def _span(td, name: str) -> int:
    value = td.get(name) or "1"
    return max(1, int(value)) if value.isdigit() else 1


def _split_row(raw):
    """Join '$', '(' and ')' cells to their number. Returns label text, numbers and loose text cells."""
    label, numbers, texts, prefix, left = [], [], [], "", None
    for start, end, text, td in raw:
        if not text:
            continue
        if text in ("$", "(", "$("):
            prefix += text
            left = start if left is None else left
        elif re.fullmatch(r"\)?\s*%?", text) and numbers:
            numbers[-1]["text"] += text
        elif NUMBER.match(text) or DASH.match(text):
            begin = start if left is None else left
            numbers.append({"start": begin, "end": end, "text": prefix + text, "td": td})
            prefix, left = "", None
        else:
            texts.append((start, end, text))
            if not numbers:
                label.append(text)
    return " ".join(label), numbers, texts


def _table(element, table_id: str, page: int, heading: list[str], contexts) -> Table | None:
    parsed = [(raw, *_split_row(raw)) for raw in _raw_rows(element)]
    first = None
    for i, (_, label, numbers, _t) in enumerate(parsed):
        if numbers and label and not all(YEAR.match(n["text"]) for n in numbers):
            first = i
            break
    if first is None:
        return None
    # Section titles directly above the first number ("Net sales:") are rows, not headers.
    while first > 0:
        _, label, numbers, texts = parsed[first - 1]
        if label and not numbers and len(texts) == 1 and texts[0][0] == 0 and not re.search(
            r"\b(19|20)\d\d\b|million|thousand|ended|statements? of|balance sheet", label, re.I
        ):
            first -= 1
        else:
            break

    edges: dict[int, int] = {}
    for _, _, numbers, _ in parsed[first:]:
        for n in numbers:
            edges[n["end"]] = edges.get(n["end"], 0) + 1
    columns: list[list[int]] = []  # neighbouring right edges are one printed column
    for edge in sorted(edges):
        if columns and edge - columns[-1][-1] <= 1 and not _both_used(parsed[first:], columns[-1], edge):
            columns[-1].append(edge)
        else:
            columns.append([edge])
    if len(columns) > 26:
        return None
    letters = {edge: chr(65 + i) for i, group in enumerate(columns) for edge in group}

    starts: dict[str, int] = {}
    for _, _, numbers, _ in parsed[first:]:
        for n in numbers:
            letter = letters[n["end"]]
            starts[letter] = min(starts.get(letter, n["start"]), n["start"])

    headers, notes = {}, []
    label_end = min((n["start"] for p in parsed[first:] for n in p[2]), default=1)
    for i, group in enumerate(columns):
        low, high = starts[chr(65 + i)], group[-1]
        words = []
        for raw, *_ in parsed[:first]:
            for start, end, text, _td in raw:
                if text and start < high and end > low and end > label_end and text not in words:
                    words.append(text)
        headers[chr(65 + i)] = " ".join(words)
    for raw, *_ in parsed[:first]:
        for _start, end, text, _td in raw:
            if text and end <= label_end and text not in notes:
                notes.append(text)

    rows, facts = [], {}
    for _, label, numbers, _ in parsed[first:]:
        if not label and not numbers:
            continue
        row_id = f"{table_id}R{len(rows) + 1}"
        cells = {}
        for n in numbers:
            letter = letters[n["end"]]
            tagged = _facts(n["td"], contexts)
            cells[letter] = Cell(n["text"], tagged[0].anchor if tagged else None)
            if tagged:
                facts[(row_id, letter)] = tagged
        rows.append(Row(row_id, label, cells))
    return Table(table_id, page, heading + notes, headers, rows, facts)


def _both_used(parsed, group, edge) -> bool:
    return any({n["end"] for n in numbers} & set(group) and edge in {n["end"] for n in numbers}
               for _, _, numbers, _ in parsed)


# ---------- Whole report ----------

def load(path: Path) -> Report:
    root = html.fromstring(path.read_bytes())
    contexts = _contexts(root)
    body = root.body
    has_breaks = any(BREAK.search(el.get("style") or "") for el in body.iter() if isinstance(el.tag, str))
    state = {"page": 1}
    stream: list[tuple[int, str, object]] = []

    def walk(el, top=False):
        if not isinstance(el.tag, str) or el.tag in ("ix:header", "script", "style"):
            return
        style = el.get("style") or ""
        if re.search(r"display\s*:\s*none", style):
            return
        rule = BREAK.search(style)
        if rule and rule.group(1).lower() == "before":
            state["page"] += 1
        if el.tag == "table":
            stream.append((state["page"], "table", el))
        elif any(isinstance(d.tag, str) and d.tag in BLOCKS for d in el.iterdescendants()):
            if clean(el.text or ""):
                stream.append((state["page"], "text", clean(el.text)))
            for child in el:
                walk(child)
                if clean(child.tail or ""):
                    stream.append((state["page"], "text", clean(child.tail)))
        else:
            text = clean(el.text_content())
            if text:
                stream.append((state["page"], "text", text))
        if rule and rule.group(1).lower() == "after":
            state["page"] += 1

    for child in body:
        walk(child)
        if not has_breaks:  # some tools write one top-level element per page instead
            state["page"] += 1

    tables, recent, page_text, number = [], [], {}, 0
    for page, kind, item in stream:
        text = item if kind == "text" else clean(item.text_content())
        page_text[page] = page_text.get(page, "") + " " + text
        if kind == "text":
            recent = (recent + [(page, text)])[-6:]
            continue
        heading = [t for p, t in recent if p == page and len(t) < 200]
        table = _table(item, f"T{number + 1}", page, heading, contexts)
        if table and sum(bool(r.cells) for r in table.rows) >= 3:  # skip page footers
            tables.append(table)
            number += 1
            recent = []
        elif len(text) < 200:  # a title laid out as a table
            recent = (recent + [(page, text)])[-6:]
    full = " ".join(page_text.values())
    return Report(state["page"], len(full.split()), len(full), tables, page_text)
