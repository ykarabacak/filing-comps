"""Find the three statements in a PDF and turn them into tables, without AI.

A PDF has no tables. It only says "draw this word at this place". So we rebuild them from positions:
  1. Read the text of every page quickly and keep the few pages that look like a statement.
  2. On those pages, cut the sheet in two if two report pages are printed side by side.
  3. Words at the same height are one row. Amounts that end at the same place are one column.
Every cell remembers its place on the page, so the website can mark it on a picture of the page.
"""

import ctypes
import re
from dataclasses import dataclass
from pathlib import Path

import pypdfium2
import pypdfium2.raw as pdfium_c

from ..finder import Found
from ..report import Cell, Row, Table
from .turkish import AMOUNT, DASH, ENGLISH, TURKISH, fold, parse_number, squeeze

# Titles are matched without spaces, because designers' fonts often break or drop them.
STATEMENTS = {
    "income": {
        "title": r"karveyazarar|(?<!kapsamli)gelirtablosu",
        "lines": [r"^(toplam )?hasilat", r"satislarin maliyeti", r"^brut kar", r"genel yonetim gider", r"pazarlama",
                  r"faaliyet (kar|zarar)", r"finansman gider", r"vergi oncesi", r"donem (net )?kar", r"pay basina"],
    },
    "balance": {
        "title": r"finansaldurumtablo|bilanco",
        "lines": [r"nakit ve nakit benzer", r"ticari alacak", r"^stoklar", r"donen varlik", r"duran varlik",
                  r"toplam varlik", r"ticari borc", r"kisa vadeli yukumluluk", r"uzun vadeli yukumluluk",
                  r"odenmis sermaye", r"ozkaynak", r"toplam (kaynak|yukumluluk)"],
    },
    "cashflow": {
        "title": r"nakitaki[sm]tablo",
        "lines": [r"donem (net )?kar", r"amortisman", r"isletme (faaliyet|sermaye)", r"stoklarda", r"vergi odeme",
                  r"yatirim faaliyet", r"duran varlik\w* al", r"finansman faaliyet", r"temettu", r"donem (basi|sonu)"],
    },
}
OTHER_TITLES = r"ozkaynaklar?degisim|iliskin(aciklayici)?(dip)?not"
MIN_LINES = 5  # a real statement has at least this many of the usual lines


class CannotRead(RuntimeError):
    """The PDF is a scan, or the statements are not in it. Always say which, never guess."""


@dataclass
class PdfReport:
    pages: int
    found: dict[str, Found]
    doubts: dict[str, str]  # statement: why it may be incomplete


@dataclass
class Word:
    text: str
    x0: float
    x1: float
    top: float
    bottom: float

    @property
    def middle(self) -> float:
        return (self.top + self.bottom) / 2


def load_bytes(path: Path) -> bytes:
    """The disclosure platform KAP puts a few extra bytes before some PDFs. Start where the PDF starts."""
    data = path.read_bytes()
    start = data.find(b"%PDF")
    if start < 0:
        raise CannotRead(f"{path.name} is not a PDF.")
    return data[start:]


# ---------- 1. Which pages? ----------

def page_texts(data: bytes) -> list[str]:
    pdf = pypdfium2.PdfDocument(data)
    try:
        return [pdf[i].get_textpage().get_text_range() for i in range(len(pdf))]
    finally:
        pdf.close()


def likely_pages(texts: list[str]) -> list[int]:
    """Page indexes worth a closer look: the best few per statement, and their neighbours."""
    keep: set[int] = set()
    for spec in STATEMENTS.values():
        scored = []
        for i, text in enumerate(texts):
            amounts = len(re.findall(r"\d{1,3}(?:[.,]\d{3})+", text))
            if amounts < 15:
                continue
            lines = [fold(line) for line in text.splitlines()]
            hits = sum(any(re.search(p, line) for line in lines) for p in spec["lines"])
            title = re.search(spec["title"], squeeze(text)) is not None
            scored.append((hits + 3 * title, i))
        for score, i in sorted(scored, key=lambda s: (-s[0], s[1]))[:5]:
            if score >= 4:
                keep |= {i - 1, i, i + 1}
    return sorted(i for i in keep if 0 <= i < len(texts))


# ---------- 2. Words, and two pages on one sheet ----------

PIECE = re.compile(r"^[\d.,()]+$")  # part of a number
DATE_WORD = re.compile(r"^(\d{1,2}|20\d\d|ocak|mart|haziran|eylul|aralik)$")

def _is_shown(piece) -> bool:
    """False for text outside its own clip window. Turkish Airlines' PDF carries a second, invisible copy of its
    statements this way, one of them under the wrong page."""
    path = pdfium_c.FPDFPageObj_GetClipPath(piece)
    box = [ctypes.c_float() for _ in range(4)]
    if not path or not pdfium_c.FPDFPageObj_GetBounds(piece, *box):
        return True
    left, bottom, right, top = (v.value for v in box)
    x, y = (left + right) / 2, (bottom + top) / 2
    for i in range(max(0, pdfium_c.FPDFClipPath_CountPaths(path))):
        xs, ys = [], []
        for j in range(pdfium_c.FPDFClipPath_CountPathSegments(path, i)):
            px, py = ctypes.c_float(), ctypes.c_float()
            pdfium_c.FPDFPathSegment_GetPoint(pdfium_c.FPDFClipPath_GetPathSegment(path, i, j), px, py)
            xs.append(px.value)
            ys.append(py.value)
        if xs and not (min(xs) - 1 <= x <= max(xs) + 1 and min(ys) - 1 <= y <= max(ys) + 1):
            return False
    return True


def _characters(page) -> list[Word]:
    """Every upright, visible character with its place."""
    text, height, out, shown = page.get_textpage(), page.get_height(), [], {}
    for i in range(text.count_chars()):
        code = pdfium_c.FPDFText_GetUnicode(text, i)
        # Spaces that pdfium guessed are ignored: the distance between letters is a better sign.
        if code < 32 or pdfium_c.FPDFText_IsGenerated(text, i) == 1 or pdfium_c.FPDFText_GetCharAngle(text, i) > 0.1:
            continue
        piece = pdfium_c.FPDFText_GetTextObject(text, i)
        address = ctypes.cast(piece, ctypes.c_void_p).value
        if address not in shown:
            shown[address] = _is_shown(piece)
        if shown[address]:
            left, bottom, right, top = text.get_charbox(i, loose=True)
            out.append(Word(chr(code), left, right, height - top, height - bottom))
    return out


def _words(page) -> list[Word]:
    """Characters to words. Pieces of one number are joined: some PDFs write '5 7.264' or '( 1.126)' or '9,69 Kr'."""
    words: list[Word] = []
    fresh = True
    for c in _characters(page):
        last = words[-1] if words else None
        if c.text.isspace():
            fresh = True
        elif fresh or abs(last.middle - c.middle) > 2 or not -2 < c.x0 - last.x1 < 0.25 * (c.bottom - c.top):
            words.append(c)
            fresh = False
        else:
            words[-1] = Word(last.text + c.text, last.x0, max(last.x1, c.x1), last.top, last.bottom)
    out: list[Word] = []
    for w in words:
        last = out[-1] if out else None
        if last and abs(last.middle - w.middle) < 2 and w.x0 >= last.x1 - 1:
            gap = (w.x0 - last.x1) / (w.bottom - w.top)
            kurus = gap < 1 and re.fullmatch(r"kr\.?", w.text, re.I) and AMOUNT.match(last.text)
            if kurus or (last.text == "(" and gap < 1.5 and re.match(r"\d", w.text)) or (
                    gap < 0.4 and PIECE.match(last.text) and PIECE.match(w.text)):
                out[-1] = Word(last.text + (" " if kurus else "") + w.text, last.x0, w.x1, last.top, w.bottom)
                continue
        out.append(w)
    return out


def _is_big(text: str) -> bool:
    digits = text.strip("()-")
    return bool(TURKISH.match(digits) or ENGLISH.match(digits))


def split_sheet(words: list[Word], width: float) -> list[list[Word]]:
    """Cut at an empty vertical band if a second column of line names starts right after it."""
    best = None
    for step in range(20, 80):
        x = width * step / 100
        crossing = sum(w.x0 < x < w.x1 for w in words)
        left, right = [w for w in words if w.x1 <= x], [w for w in words if w.x0 >= x]
        if crossing > 2 or len(left) < 10 or not right:
            continue
        first: dict[int, Word] = {}  # the first word of each line right of the band
        for w in sorted((w for w in right if not DASH.match(w.text)), key=lambda w: w.x0):
            first.setdefault(round(w.middle / 4), w)
        names = [w for w in first.values() if re.match(r"[-(]?[^\W\d]", w.text) and len(w.text) > 2]
        edge = min(w.x0 for w in right)
        aligned = [w for w in names if w.x0 - edge < width * 0.03]
        amounts = max(sum(_is_big(w.text) for w in side) for side in (left, right))
        if len(aligned) >= 8 and len(names) >= 0.6 * len(first) and amounts >= 10:
            gap = edge - max(w.x1 for w in left)
            if best is None or gap > best[0]:
                best = (gap, x)
    if best is None:
        return [words]
    x = best[1]
    return [[w for w in words if w.x0 < x], *split_sheet([w for w in words if w.x0 >= x], width)]


# ---------- 3. Rows and columns ----------

def _lines(words: list[Word]) -> list[list[Word]]:
    lines: list[list[Word]] = []
    for w in sorted(words, key=lambda w: w.middle):
        if lines and w.middle - sum(x.middle for x in lines[-1]) / len(lines[-1]) < 0.35 * (w.bottom - w.top):
            lines[-1].append(w)
        else:
            lines.append([w])
    return [sorted(line, key=lambda w: w.x0) for line in lines]


def _column_edges(words: list[Word]) -> list[float]:
    """Right edges shared by many large amounts. Note numbers such as '10,17' never form a column."""
    groups: list[list[float]] = []
    for x in sorted(w.x1 for w in words if _is_big(w.text)):
        if groups and x - groups[-1][-1] < 9:
            groups[-1].append(x)
        else:
            groups.append([x])
    most = max((len(g) for g in groups), default=0)
    return [sorted(g)[len(g) // 2] for g in groups if len(g) >= max(4, 0.3 * most)]


def _anchor(words: list[Word], line: list[Word], width: float, height: float) -> str:
    """The place of a cell in percent of the page: left, top, right, bottom, and where its line starts."""
    box = (min(w.x0 for w in words) / width, min(w.top for w in words) / height,
           max(w.x1 for w in words) / width, max(w.bottom for w in words) / height, min(w.x0 for w in line) / width)
    return ",".join(f"{100 * v:.2f}" for v in box)


UNFINISHED = re.compile(r"(dan|den|tan|ten|nin|nun|larin|lerin|\bve|\bile|iliskin|diger|uygun|deger|gelire|birikmis"
                        r"|vergi)$")


def build_table(words: list[Word], page: int, width: float, height: float, heading: list[str]) -> Table | None:
    edges = _column_edges(words)
    if not 2 <= len(edges) <= 4:
        return None
    letters = [chr(65 + i) for i in range(len(edges))]

    def column(w: Word) -> str | None:
        if not (AMOUNT.match(w.text.removesuffix(" Kr").removesuffix(" kr")) or DASH.match(w.text)):
            return None
        return next((c for c, e in zip(letters, edges, strict=True) if abs(w.x1 - e) < 9), None)

    lines = _lines(words)
    split = []  # (words of the name, cells, every word)
    for line in lines:
        cells = {column(w): w for w in line if column(w)}
        left = min((w.x0 for w in cells.values()), default=1e9)
        split.append(([w for w in line if not column(w) and w.x0 < left], cells, line))
    split = _rejoin(split)

    body = [i for i, (_, cells, _line) in enumerate(split) if any(_is_big(w.text) for w in cells.values())]
    if len(body) < 6:
        return None
    start = body[0]
    # Earnings per share is a small number below the last large amount.
    end = max(i for i, (name, cells, _) in enumerate(split) if name and len(cells) >= 2 or i == body[-1])
    low = edges[0] - (edges[1] - edges[0])  # where the amount columns begin
    # Lines above the first amount that are only a line name ("Dönen varlıklar") are rows, not heading.
    def is_name(name, cells, _line) -> bool:
        text = " ".join(w.text for w in name)
        return bool(name) and not cells and len(name) <= 8 and not any(w.x1 > low for w in name) and not re.search(
            r"\d{4}|tablo", text)

    while start and is_name(*split[start - 1]):
        start -= 1

    headers = {c: [] for c in letters}
    titles = list(heading)
    for _name, _cells, line in split[:start]:
        gaps = [b.x0 - a.x1 for a, b in zip(line, line[1:], strict=False)]
        above = [w for w in line if w.x0 > low]
        if above and (len(above) == len(line) or max(gaps, default=0) > 12 or re.search(
                r"not", fold(line[0].text))):
            beside = [w.text for w in line if w.x0 <= low and not re.match(r"(dip)?not|referans", fold(w.text))]
            if beside and len(beside) < 5:
                titles.append(" ".join(beside))  # a section name on the line of the years
            for w in above:
                place = next((i for i, e in enumerate(edges) if w.x1 <= e + 9), len(edges) - 1)
                if DATE_WORD.match(fold(w.text).strip("-")):
                    headers[letters[place]].append(w.text)
        elif not re.match(r"(dip)?not(lar)?$", fold(line[0].text)):
            titles.append(" ".join(w.text for w in line))

    rows: list[Row] = []
    table_id = f"P{page}"
    waiting: list[Word] = []  # first half of a line name that runs over two lines
    for name, cells, _line in split[start:end + 1]:
        while len(name) > 1 and re.fullmatch(r"[\d.,\-–&]+", name[-1].text) and not DASH.match(name[-1].text):
            name = name[:-1]  # the note reference between the name and the amounts
        if not cells and name and UNFINISHED.search(fold(" ".join(w.text for w in name))):
            waiting += name
            continue
        label = " ".join(w.text for w in waiting + name)
        waiting = []
        if label or cells:
            rows.append(Row(f"{table_id}R{len(rows) + 1}", label,
                            {c: Cell(w.text, _anchor([w], [*name, w], width, height)) for c, w in cells.items()}))
    return Table(table_id, page, titles, {c: " ".join(headers[c]) for c in letters}, rows)


def _rejoin(split):
    """Some designs print amounts a hair above or below the name. Give them back to the nearest free name."""
    out = list(split)
    for i, (name, cells, _) in enumerate(split):
        if name or not cells:
            continue
        here = sum(w.middle for w in cells.values()) / len(cells)
        size = max(w.bottom - w.top for w in cells.values())
        near = [(abs(out[j][0][0].middle - here), j) for j in (i - 1, i + 1)
                if 0 <= j < len(out) and out[j][0] and not out[j][1]]
        if near and min(near)[0] < 0.9 * size:
            j = min(near)[1]
            out[j], out[i] = (out[j][0], cells, out[j][2] + out[i][2]), ([], {}, [])
    return [s for s in out if s[0] or s[1]]


# ---------- The whole report ----------

def tables_on(page, number: int) -> list[Table]:
    out, loose = [], []
    words = _words(page)
    width, height = page.get_size()
    parts = split_sheet(words, width) if width > height else [words]
    for side, words in enumerate(parts):
        table = build_table(words, number, width, height, [])
        if table is None:
            loose = [" ".join(w.text for w in line) for line in _lines(words)][:12]
            continue
        if "tablo" not in squeeze(" ".join(table.heading)):
            # The title stands in a panel to the left, or this is the second half of the table to the left.
            table.heading = (out[-1].heading if out else loose) + table.heading
        if len(parts) > 1:  # two tables on one sheet need different ids
            old, table.id = table.id, f"{table.id}{'ab'[min(side, 1)]}"
            for r in table.rows:
                r.id = r.id.replace(old, table.id, 1)
        out.append(table)
    return out


def _has_title(table: Table, name: str) -> bool:
    return bool(re.search(STATEMENTS[name]["title"], squeeze(" ".join(table.heading))))


def _score(tables: list[Table], name: str) -> int:
    """How many of the usual lines are there, and does the heading name this statement and no other?"""
    labels = [fold(r.label) for t in tables for r in t.rows]
    hits = sum(any(re.search(p, label) for label in labels) for p in STATEMENTS[name]["lines"])
    others = any(_has_title(t, k) for t in tables for k in STATEMENTS if k != name)
    notes = any(re.search(OTHER_TITLES, squeeze(" ".join(t.heading))) for t in tables)
    return hits + 4 * _has_title(tables[0], name) - 4 * (others or notes)


def find(tables: list[Table]) -> dict[str, Found]:
    """The best run of tables per statement. A run is neighbouring tables under the same title."""
    out = {}
    for name in STATEMENTS:
        runs: list[list[Table]] = []
        for t in tables:
            last = runs[-1][-1] if runs else None
            if last and t.page - last.page <= 1 and _has_title(last, name) and _has_title(t, name):
                runs[-1].append(t)
            else:
                runs.append([t])
        scores = [_score(run, name) for run in runs]
        if scores and max(scores) > MIN_LINES:
            best = scores.index(max(scores))
            out[name] = Found(name, runs[best], scores[best])
    return out


def doubts(found: dict[str, Found]) -> dict[str, str]:
    """A half-read statement still looks fine line by line, so check that each one is whole."""
    out = {}
    rows = {n: [(fold(r.label), [parse_number(c.text) for c in r.cells.values()]) for t in f.tables for r in t.rows]
            for n, f in found.items()}
    first = [abs(cells[0]) for _, cells in rows["balance"] if cells and cells[0] is not None]
    if not first or first.count(max(first)) < 2:
        out["balance"] = "The balance sheet may be incomplete: total assets do not appear on both sides"
    if not any("pay basina" in label for label, _ in rows["income"]):
        out["income"] = "The income statement may be incomplete: it has no earnings per share"
    parts = ("isletme faaliyet", "yatirim faaliyet", "finansman faaliyet")
    if not all(any(p in label for label, _ in rows["cashflow"]) for p in parts):
        out["cashflow"] = "The cash flow statement may be incomplete: one of its three parts is missing"
    return out


def read(path: Path, only: list[int] | None = None) -> PdfReport:
    """Read a report. `only` is a list of page numbers, for when the page finder picks the wrong ones."""
    data = load_bytes(path)
    texts = page_texts(data)
    empty = [i + 1 for i, t in enumerate(texts) if len(t.split()) < 10]
    if len(empty) > 0.8 * len(texts):
        raise CannotRead(f"{path.name} is a scan: {len(empty)} of its {len(texts)} pages are pictures without text. "
                         "This tool does not guess at pictures. Look for a version where you can select the text.")
    wanted = [p - 1 for p in only] if only else likely_pages(texts)
    pdf = pypdfium2.PdfDocument(data)
    tables = [t for i in wanted for t in tables_on(pdf[i], i + 1)]
    found = find(tables)
    missing = [n for n in STATEMENTS if n not in found]
    if missing:
        names = {"income": "income statement", "balance": "balance sheet", "cashflow": "cash flow statement"}
        hint = f" Pages without text, which may be pictures: {', '.join(map(str, empty[:12]))}." if empty else ""
        raise CannotRead(f"Could not find the {' or the '.join(names[m] for m in missing)} in {path.name} "
                         f"({len(texts)} pages). Some annual reports leave the statements out, so try the separate "
                         f"financial report.{hint} If you can see the statements, name their pages with --pages.")
    return PdfReport(len(texts), found, doubts(found))
