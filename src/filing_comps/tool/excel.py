"""Excel in and out. Every filed number is a link to its filing, every calculation is a live formula."""

import csv
import io
import re
import zipfile
from html import escape

from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .company import KNOWN, Company
from .lines import LINES
from .ratios import EARLIER, RATIOS

LINK, INK, GREY = "0B4FA8", "141414", "6B6B6B"
HEAD, CHANGED = PatternFill("solid", fgColor="141414"), PatternFill("solid", fgColor="FFE9A8")
RATIO = PatternFill("solid", fgColor="E8EEF9")
EMPTY = {
    "not_reported": "not reported",
    "unconfirmed": "not confirmed",
    "not_found": "not found",
    "not_shown": "not shown",
}
FORMATS = {"percent": "0.00%", "times": '0.00"x"', "per_share": "0.00##"}
ROWS = 300


class BadFile(ValueError):
    pass


# ---- in ------------------------------------------------------------------------------------------------------


def read_list(content: bytes, name: str) -> dict:
    """Find the company column in a user's file. Returns the rows and where they were."""
    if name.lower().endswith((".csv", ".txt")):
        book = _from_csv(content)
    else:
        try:
            book = load_workbook(io.BytesIO(content))
        except Exception as e:
            raise BadFile("This file could not be opened. Please use .xlsx or .csv.") from e
    sheet = book.active
    heads, header_row = {}, 0
    for row in sheet.iter_rows(min_row=1, max_row=min(sheet.max_row, 15)):
        for cell in row:
            text = str(cell.value or "").strip().lower()
            if re.fullmatch(r"(stock |share )?(ticker|symbol)s?( symbol)?", text):
                heads.setdefault("ticker", cell.column)
            elif re.fullmatch(r"(company|companies|firm|issuer|name|şirket)( name| adı)?s?", text):
                heads.setdefault("name", cell.column)
        if heads:
            header_row = row[0].row
            break
    if not heads:  # no heading: take the first column with text in it
        first = next(
            (c.column for r in sheet.iter_rows() for c in r if isinstance(c.value, str) and c.value.strip()), None
        )
        if first is None:
            raise BadFile("There are no company names or tickers in the first sheet.")
        heads["name"] = first
    rows = []
    for r in range(header_row + 1, sheet.max_row + 1):
        got = {k: " ".join(str(sheet.cell(r, c).value or "").split()) for k, c in heads.items()}
        if any(got.values()):
            rows.append({"row": r, "ticker": got.get("ticker", ""), "name": got.get("name", "")})
    if not rows:
        raise BadFile("There are no company names or tickers below the heading.")
    if len(rows) > ROWS:
        raise BadFile(f"This list has {len(rows)} rows. Please use at most {ROWS} at a time.")
    return {"book": book, "header": header_row, "rows": rows}


def _from_csv(content: bytes) -> Workbook:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1254", "replace")  # the Windows encoding for Turkish and Western letters
    split = ";" if text.count(";") > text.count(",") else ","
    book = Workbook()
    for r, row in enumerate(csv.reader(io.StringIO(text), delimiter=split), 1):
        for c, value in enumerate(row, 1):
            cell = book.active.cell(r, c, value)
            cell.data_type = "s"  # text stays text, also if it starts with =
    return book


# ---- out -----------------------------------------------------------------------------------------------------


def _items():
    """The order on every sheet: each group with its lines, then its ratios."""
    out = []
    for group in dict.fromkeys(x.group for x in LINES):
        for x in LINES:
            if x.group == group:
                out.append((x.key, x.label, x.kind, None))
                out += [(key, label, "money", None) for key, (line, label) in EARLIER.items() if line == x.key]
        out += [(r.key, r.label, r.kind, r) for r in RATIOS if r.group == group]
    return out


def _scaled(value: float, kind: str) -> float:
    return value / 1e6 if kind in ("money", "shares") else value


def _format(value: float, kind: str) -> str:
    if kind in FORMATS:
        return FORMATS[kind]
    # As many decimals as the filing has, so 47,941 stays 47,941 and 12,345 dollars become 0.012345 million.
    places = next((n for n in range(6) if round(abs(value)) % 10 ** (6 - n) == 0), 6)
    digits = "#,##0" + ("." + "0" * places if places else "")
    return f"{digits};({digits})"


class Table:
    """Writes companies or years to a sheet. `at(key, n)` says which cell belongs to a line and a column of data."""

    def __init__(self, sheet, at):
        self.sheet, self.at = sheet, at
        self.results: dict[str, float | str] = {}  # what each formula gives, for previews that do not calculate

    def write(self, n: int, column: dict) -> None:
        figures = dict(column["figures"])
        for ratio in RATIOS:
            figures |= {p["line"]: p for p in figures[ratio.key].get("parts", []) if p["line"] in EARLIER}
        unused = {"state": "not_shown", "value": None, "why": "Applies to full years only."}
        for key, _, kind, ratio in _items():
            self._cell(self.at(key, n), figures.get(key, unused), kind, ratio, n)

    def _cell(self, cell, f: dict, kind: str, ratio, n: int) -> None:
        cell.alignment = Alignment(horizontal="right")
        if f["state"] not in KNOWN:
            cell.value = EMPTY[f["state"]]
            cell.font = Font(name="Arial", size=9, italic=True, color=GREY)
            note = f.get("why", "")
            for c in f.get("closest", []):
                note += f"\n{c['label']}: {c['value']:,.10g}"
            if f.get("url"):
                cell.hyperlink = f["url"]
            if note:
                cell.comment = Comment(note, "filing-comps", width=320, height=140)
            return
        value = _scaled(f["value"], kind)
        cell.number_format = _format(f["value"], kind)
        cell.font = Font(name="Arial", size=10, color=INK)
        if ratio:
            cell.fill = RATIO
            zero = {p["line"] for p in f["parts"] if p["state"] == "zero"}
            refs = {t: "0" if t in zero else self.at(t, n).coordinate for t in ratio.terms}
            cell.value = "=" + ratio.excel.format(**refs)
        elif f["state"] == "calculated" and f.get("parts"):
            sign = (
                "-"
                if " - " in f["formula"]
                and len(f["parts"]) > 1
                and f["parts"][0]["label"].startswith(("Full year", "First"))
                else "+"
            )
            cell.value = "=" + sign.join(_plain(_scaled(p["value"], kind)) for p in f["parts"])
        else:
            cell.value = value
        if isinstance(cell.value, str):
            self.results[cell.coordinate] = value
        if f.get("url") and not ratio:
            cell.hyperlink = f["url"]
            cell.font = Font(name="Arial", size=10, color=LINK, underline="single")
        note = [f"Calculated: {f['formula']}"] if f["state"] == "calculated" and f.get("formula") else []
        note += [f["why"]] if f.get("why") else []
        if f.get("changes"):
            cell.fill = CHANGED
            note += ["Revised figure:"]
            note += [f"{_scaled(c['value'], kind):,.10g} in the {c['form']} of {c['filed']}" for c in f["changes"]]
        if note:
            cell.comment = Comment("\n".join(note), "filing-comps", width=320, height=140)


def _plain(value: float) -> str:
    text = f"{value:.10f}".rstrip("0").rstrip(".")
    return f"({text})" if value < 0 else text


def _notes(about: dict) -> str:
    return " ".join(x for x in (about["offline"], about["outdated"]) if x)


def _title(cell, text: str) -> None:
    cell.value = text
    cell.fill = HEAD
    cell.font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
    cell.alignment = Alignment(wrap_text=True, vertical="center")


def _label(label: str, kind: str) -> str:
    return label + {"money": ", millions", "shares": ", millions"}.get(kind, "")


def fill_list(book: Workbook, header: int, chosen: dict[int, tuple[Company, dict] | str]) -> bytes:
    """Add our columns to the right of the user's own list. `chosen` maps a row to a company, or to a reason."""
    sheet = book.active
    if header == 0:  # no heading in the file, so make room for ours
        sheet.insert_rows(1)
        header, chosen = 1, {r + 1: v for r, v in chosen.items()}
    first = sheet.max_column + 1
    fixed = ["SEC registrant", "Ticker", "Fiscal year ended", "Currency", "Notes"]
    where = {}
    for i, text in enumerate(fixed):
        _title(sheet.cell(header, first + i), text)
        sheet.column_dimensions[get_column_letter(first + i)].width = 30 if i == 0 else 13
    for i, (key, label, kind, _) in enumerate(_items()):
        where[key] = first + len(fixed) + i
        _title(sheet.cell(header, where[key]), _label(label, kind))
        sheet.column_dimensions[get_column_letter(where[key])].width = 15
    sheet.row_dimensions[header].height = 44
    table = Table(sheet, lambda key, row: sheet.cell(row, where[key]))
    for row, item in chosen.items():
        if isinstance(item, str):
            sheet.cell(row, first, item).font = Font(name="Arial", size=9, italic=True, color=GREY)
            continue
        company, column = item
        about = company.about()
        for i, text in enumerate((about["name"], about["ticker"], column["end"], about["currency"], _notes(about))):
            sheet.cell(row, first + i, text).font = Font(name="Arial", size=10)
        table.write(row, column)
    sheet.freeze_panes = sheet.cell(header + 1, min(first + 1, 6))
    done = [v for v in chosen.values() if not isinstance(v, str)]
    _sources(book, [(c, [col]) for c, col in {c.cik: (c, col) for c, col in done}.values()])
    _guide(book)
    return _save(book, {sheet.title: table.results})


def comparison(items: list[tuple[Company, list[dict]]]) -> bytes:
    """One sheet with the companies side by side, then one sheet for each company with its periods."""
    book = Workbook()
    sheet = book.active
    sheet.title = "Compare"
    results = {}
    if len(items) > 1:
        results["Compare"] = _down(sheet, [(c.name, cols[0], c) for c, cols in items])
    else:
        book.remove(sheet)
    for company, columns in items:
        name = re.sub(r"[\[\]:*?/\\']", " ", company.tickers[0] if company.tickers else company.name)[:28].strip()
        name = name if name not in book.sheetnames else f"{name} {company.cik}"[:31]
        results[name] = _down(book.create_sheet(name), [(None, col, company) for col in columns])
    _sources(book, items)
    _guide(book)
    return _save(book, results)


def _down(sheet, columns: list[tuple[str | None, dict, Company]]) -> dict:
    """Lines go down, companies or periods go across."""
    items = _items()
    top = 4
    rows = {key: top + 1 + i for i, (key, *_) in enumerate(items)}
    company = columns[0][2]
    title = "Company comparison" if columns[0][0] else company.name
    sheet["A1"] = title
    sheet["A1"].font = Font(name="Arial", size=14, bold=True)
    sheet["A2"] = (
        "Blue: reported, linked to the filing. Black: calculated by formula. Yellow: revised in a later filing. Shaded: ratio."
    )
    sheet["A2"].font = Font(name="Arial", size=9, color=GREY)
    notes = {c.cik: _notes(c.about()) for _, _, c in columns}
    sheet["A3"] = " ".join(f"{c.name}: {notes.pop(c.cik)}" for _, _, c in columns if notes.get(c.cik))
    sheet["A3"].font = Font(name="Arial", size=9, bold=True)
    _title(sheet.cell(top, 1), "")
    sheet.column_dimensions["A"].width = 34
    for key, label, kind, ratio in items:
        cell = sheet.cell(rows[key], 1, _label(label, kind))
        cell.font = Font(name="Arial", size=10, bold=bool(ratio))
        if ratio:
            cell.fill = RATIO
    table = Table(sheet, lambda key, n: sheet.cell(rows[key], n + 2))
    for n, (name, column, c) in enumerate(columns):
        when = ("Quarter ended " if column["kind"] == "quarter" else "Year ended ") + column["end"]
        _title(sheet.cell(top, n + 2), f"{name}\n{when}\n{c.facts.currency}" if name else f"{when}\n{c.facts.currency}")
        sheet.column_dimensions[get_column_letter(n + 2)].width = 19
        table.write(n, column)
    sheet.row_dimensions[top].height = 56
    sheet.freeze_panes = "B5"
    return table.results


def _sources(book: Workbook, items: list[tuple[Company, list[dict]]]) -> None:
    sheet = book.create_sheet(_free(book, "Sources"))
    heads = "Company|Number|Period ended|Value|Currency|State|Filed under the name|Form|Filed on|Filing|Note"
    heads = [*heads.split("|"), "Official definition"]
    for i, text in enumerate(heads, 1):
        _title(sheet.cell(1, i), text)
        sheet.column_dimensions[get_column_letter(i)].width = (30, 24, 13, 20, 9, 13, 40, 8, 12, 14, 70, 90)[i - 1]
    for company, columns in items:
        for column in columns:
            for x in LINES:
                f = column["figures"][x.key]
                note = f.get("why", "")
                if f.get("formula"):
                    note = f"{f['formula']}. {note}"
                if f.get("changes"):
                    note += " Versions: " + "; ".join(
                        f"{c['value']:,.10g} ({c['form']}, {c['filed']})" for c in f["changes"]
                    )
                values = [
                    company.name,
                    x.label,
                    column["end"],
                    f["value"],
                    company.facts.currency,
                    f["state"].replace("_", " ").replace("unconfirmed", "not confirmed"),
                    f.get("tag", ""),
                    f.get("form", ""),
                    f.get("filed", ""),
                    "Open" if f.get("url") else "",
                    note,
                    f"{d['text']} ({d['source']})" if (d := f.get("definition")) else "",
                ]
                sheet.append(values)
                for cell in sheet[sheet.max_row]:
                    cell.font = Font(name="Arial", size=9)
                sheet.cell(sheet.max_row, 4).number_format = "#,##0.00" if x.kind == "per_share" else "#,##0"
                if f.get("url"):
                    link = sheet.cell(sheet.max_row, 10)
                    link.hyperlink, link.font = f["url"], Font(name="Arial", size=9, color=LINK, underline="single")
    sheet.freeze_panes = "C2"
    sheet.auto_filter.ref = sheet.dimensions


def _guide(book: Workbook) -> None:
    sheet = book.create_sheet(_free(book, "Definitions"))
    sheet.column_dimensions["A"].width, sheet.column_dimensions["B"].width = 26, 110
    rows = [
        ("Blue figure", "Reported by the company to the SEC. The link opens the filing."),
        ("Black figure", "Calculated. The cell contains the formula."),
        ("Yellow cell", "Revised in a later filing. The cell note lists every version."),
        ("not reported", "The statement has no such line item."),
        (
            "not confirmed",
            "The filing contains a possible match that cannot be confirmed. The cell note lists the candidates.",
        ),
        ("not found", "The filing could not be checked."),
        ("not shown", "The ratio is not meaningful for this company or period. The cell note gives the reason."),
        (
            "Sources",
            "The Sources sheet gives the official definition of each reported figure. Each ratio below names its source.",
        ),
        ("", "Data from public filings. No estimates and no investment advice."),
        ("", ""),
    ]
    rows += [
        (
            label,
            f"{ratio.explain} Formula: {ratio.formula}. {ratio.note} Source: {ratio.source.name}, {ratio.source.url}"
            if ratio
            else next((x.explain for x in LINES if x.key == key), "The same line item for the prior-year period."),
        )
        for key, label, _, ratio in _items()
    ]
    for a, b in rows:
        sheet.append([a, b])
        sheet.cell(sheet.max_row, 1).font = Font(name="Arial", size=10, bold=True)
        sheet.cell(sheet.max_row, 2).font = Font(name="Arial", size=10)
        sheet.cell(sheet.max_row, 2).alignment = Alignment(wrap_text=True)


def _free(book: Workbook, name: str) -> str:
    while name in book.sheetnames:
        name += " 2"
    return name


def _save(book: Workbook, results: dict[str, dict]) -> bytes:
    """Save, and store each formula's result beside it. Phone and mail previews do not calculate."""
    raw, out = io.BytesIO(), io.BytesIO()
    names = book.sheetnames
    book.save(raw)
    with zipfile.ZipFile(raw) as source, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            body = source.read(info.filename)
            sheet = re.fullmatch(r"xl/worksheets/sheet(\d+)\.xml", info.filename)
            known = results.get(names[int(sheet[1]) - 1]) if sheet else None
            if known:

                def add(m, known=known):
                    if m[1] not in known:
                        return m[0]
                    return f'<c r="{m[1]}"{m[2]}>{m[3]}<v>{escape(repr(float(known[m[1]])))}</v></c>'

                body = re.sub(
                    r'<c r="([A-Z]+\d+)"((?: s="\d+")?)>(<f>[^<]*</f>)<v ?(?:/>|></v>)</c>', add, body.decode()
                ).encode()
            target.writestr(info.filename, body)
    return out.getvalue()
