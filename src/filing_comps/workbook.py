"""The Excel file: figures link to their source cell in the filing, ratios are live formulas."""

import re
import zipfile
from html import escape
from pathlib import Path

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from . import extra_lines, pipeline, score, study
from .metrics import scored

INK, INPUT_BLUE, GREY = "111111", "0000FF", "6B6B6B"
HEAD = PatternFill("solid", fgColor="111111")
BAND = PatternFill("solid", fgColor="F0F0EC")
MARK = PatternFill("solid", fgColor="FFE45C")
FLAG = PatternFill("solid", fgColor="FFD9B8")
WRONG = "C3221B"
FONT = "Arial"
LINE = Border(bottom=Side(style="hair", color="BBBBBB"))
SECTIONS = {"income": "Income statement", "balance": "Balance sheet", "cashflow": "Cash flow"}
FORMATS = {"percent": "0.0%", "times": '0.0"x"', "money": "#,##0;(#,##0)", "days": "0"}

# {x} is this year's cell of a figure, {x_prior} last year's.
FORMULAS = {
    "growth": "{revenue}/{revenue_prior}-1",
    "gross_margin": "IF(ISNUMBER({gross_profit}),{gross_profit},{revenue}-{cost_of_revenue})/{revenue}",
    "operating_margin": "{operating_income}/{revenue}",
    "net_margin": "{net_income}/{revenue}",
    "ebitda": "{operating_income}+{depreciation_amortization}+SUM({other_amortization})",
    "fcf": "{operating_cash_flow}-{capex}",
    "fcf_margin": "({operating_cash_flow}-{capex})/{revenue}",
    "roe": 'IF({equity}>0,{net_income}/{equity},"n.m.")',
    "roic": "IF({pretax_income}>0,IF(({income_tax}>=0)*({income_tax}<=0.5*{pretax_income})*({net_debt}+{equity}>0)>0,"
            '{operating_income}*(1-{income_tax}/{pretax_income})/({net_debt}+{equity}),"n.m."),"n.m.")',
    "current_ratio": "{current_assets}/{current_liabilities}",
    "net_debt": "{long_term_debt}+SUM({short_term_debt})-{cash}-SUM({short_term_investments})",
    "leverage": 'IF({ebitda}>0,{net_debt}/{ebitda},"n.m.")',
    "coverage": 'IF({operating_income}>0,IF({interest_expense}>0,{operating_income}/{interest_expense},"n.m."),"n.m.")',
    "inventory_days": "{inventory}/{cost_of_revenue}*365",
    "payout": "IF({operating_cash_flow}-{capex}>0,SUM({dividends_paid},{buybacks})/({operating_cash_flow}-{capex}),"
              '"n.m.")',
    "sbc_share": "{stock_compensation}/{revenue}",
}


def _put(ws: Worksheet, ref: str, value, bold=False, color=INK, fmt=None, fill=None, size=10, align=None):
    cell = ws[ref]
    cell.value = value
    cell.font = Font(name=FONT, bold=bold, color=color, size=size)
    if fmt:
        cell.number_format = fmt
    if fill:
        cell.fill = fill
    if align:
        cell.alignment = Alignment(horizontal=align, vertical="center", wrap_text=align == "left")
    return cell


def _group_sheet(wb: Workbook, group: str, companies, model: str, ratio_values: dict) -> dict[str, float | str]:
    """Write one industry. Returns the result of every formula, for programs that show a file without calculating."""
    from .ratios import RATIOS

    results: dict[str, float | str] = {}
    ws = wb.create_sheet(group)
    ws.sheet_view.showGridLines = False
    ws.freeze_panes = "B5"
    ws.column_dimensions["A"].width = 34
    _put(ws, "A1", f"{group}: figures read by {model}", bold=True, size=14)
    _put(ws, "A2", "USD millions, except per share. Click a blue figure to open it in the filing. "
                   "Red: the AI was wrong. Orange: the checks ask for a look. Both have a note.", color=GREY, size=9)
    _put(ws, "A4", "Fiscal year ended", bold=True, color="FFFFFF", fill=HEAD)
    _put(ws, "A3", None, fill=HEAD)
    columns = {}
    for i, c in enumerate(companies):
        p = pipeline.prepare(c)
        now, before = get_column_letter(2 + 2 * i), get_column_letter(3 + 2 * i)
        columns[c.ticker] = (now, before)
        ws.merge_cells(f"{now}3:{before}3")
        _put(ws, f"{now}3", f"{c.name} ({c.ticker})", bold=True, color="FFFFFF", fill=HEAD, align="center")
        _put(ws, f"{now}4", p.filing.period_end, color="FFFFFF", fill=HEAD, align="right")
        _put(ws, f"{before}4", "Year before", color="FFFFFF", fill=HEAD, align="right")
        ws.column_dimensions[now].width = ws.column_dimensions[before].width = 13

    row, where, section = 5, {}, None

    def extra_rows(statement):
        nonlocal row
        for rule in extra_lines.RULES:
            if rule.statement != statement:
                continue
            where[rule.key] = row
            _put(ws, f"A{row}", f"{rule.label} (rule, not AI)").border = LINE
            for c in companies:
                for letter, year in zip(columns[c.ticker], study.YEARS, strict=True):
                    line, ref = pipeline.prepare(c).extras.get((rule.key, year)), f"{letter}{row}"
                    if line is None:
                        _put(ws, ref, "not printed", color=GREY, size=8, align="right")
                    else:
                        _put(ws, ref, line.value / 1e6, fmt="#,##0")
                        ws[ref].comment = Comment(f"Page {line.page}: {line.label}", "filing-comps")
                    ws[ref].border = LINE
            row += 1

    for m in scored():
        if m.statement != section:
            extra_rows(section)
            section = m.statement
            for col in range(1, 2 + 2 * len(companies)):
                ws.cell(row, col).fill = BAND
            _put(ws, f"A{row}", SECTIONS[section], bold=True, fill=BAND)
            row += 1
        where[m.key] = row
        _put(ws, f"A{row}", m.label + (", millions" if m.kind == "shares" else "")).border = LINE
        for c in companies:
            result, url = pipeline.saved(model, c), pipeline.prepare(c).filing.url
            for letter, year in zip(columns[c.ticker], study.YEARS, strict=True):
                r, flags = result.values[(m.key, year)], result.flags.get((m.key, year))
                ref = f"{letter}{row}"
                if r.value is None:
                    missed = result.marks[(m.key, year)] == score.MISSED
                    _put(ws, ref, "missed" if missed else "not printed", color=GREY, size=8, align="right")
                elif m.kind == "per_share":
                    _put(ws, ref, r.value, color=INPUT_BLUE, fmt="0.00;(0.00)")
                else:
                    _put(ws, ref, r.value / 1e6, color=INPUT_BLUE, fmt="#,##0;(#,##0);0")
                if r.value is not None and r.grounded:
                    ws[ref].hyperlink = url + (f"#{r.anchor}" if r.anchor else "")
                    ws[ref].font = Font(name=FONT, color=INPUT_BLUE, size=10)
                ws[ref].border = LINE
                notes = ["Check this: " + ". ".join(flags)] if flags else []
                if flags:
                    ws[ref].fill = FLAG
                if result.marks[(m.key, year)] != score.CORRECT:
                    want = pipeline.prepare(c).key[(m.key, year)].value
                    unit, places = (1, 2) if m.kind == "per_share" else (1e6, 0)
                    right = ("the statement does not print this line" if want is None
                             else f"the filing says {want / unit:,.{places}f}")
                    notes.insert(0, f"AI mistake: {right}.")
                    ws[ref].font = Font(name=FONT, color=WRONG, size=10, bold=True)
                if notes:
                    ws[ref].comment = Comment("\n".join(notes), "filing-comps")
        row += 1
    extra_rows(section)

    def refs(letter, before):
        return {**{k: f"{letter}{r}" for k, r in where.items()}, "revenue_prior": f"{before}{where['revenue']}"}

    for col in range(1, 2 + 2 * len(companies)):
        ws.cell(row, col).fill = BAND
    _put(ws, f"A{row}", "Ratios (live formulas)", bold=True, fill=BAND)
    row += 1
    where.update({r.key: row + i for i, r in enumerate(RATIOS)})
    for r in RATIOS:
        _put(ws, f"A{row}", r.label).border = LINE
        for c in companies:
            now, before = columns[c.ticker]
            for letter, is_now in ((now, True), (before, False)):
                if r.key == "growth" and not is_now:
                    _put(ws, f"{letter}{row}", "n.a.", color=GREY, size=8, align="right")
                    continue
                formula = FORMULAS[r.key].format(**refs(letter, before))
                _put(ws, f"{letter}{row}", f'=IFERROR({formula},"n.a.")', fmt=FORMATS[r.kind], align="right")
                ws[f"{letter}{row}"].border = LINE
                value = ratio_values[c.ticker]["current" if is_now else "prior"][r.key]
                if value is None:
                    readable = all(isinstance(ws[f"{letter}{where[n]}"].value, int | float) for n in r.needs)
                    results[f"{letter}{row}"] = "n.m." if readable and "n.m." in FORMULAS[r.key] else "n.a."
                else:
                    results[f"{letter}{row}"] = value / 1e6 if r.kind == "money" else value
        row += 1

    for col in range(1, 2 + 2 * len(companies)):
        ws.cell(row, col).fill = BAND
    _put(ws, f"A{row}", "Valuation (type a share price in the yellow cells)", bold=True, fill=BAND)
    price = row + 1
    lines = [
        ("Share price, USD", None, "0.00"),
        ("Market value, millions", "{p}*{shares_diluted}", "#,##0"),
        ("Enterprise value, millions", "{p}*{shares_diluted}+{net_debt}", "#,##0;(#,##0)"),
        ("EV / EBITDA", 'IF({ebitda}>0,({p}*{shares_diluted}+{net_debt})/{ebitda},"n.m.")', '0.0"x"'),
        ("Price / earnings", 'IF({eps_diluted}>0,{p}/{eps_diluted},"n.m.")', '0.0"x"'),
        ("Free cash flow yield", "{fcf}/({p}*{shares_diluted})", "0.0%"),
    ]
    for i, (label, formula, fmt) in enumerate(lines):
        _put(ws, f"A{price + i}", label).border = LINE
        for c in companies:
            now, before = columns[c.ticker]
            ref = f"{now}{price + i}"
            if formula is None:
                _put(ws, ref, None, color=INPUT_BLUE, fmt=fmt, fill=MARK)
                continue
            body = formula.format(p=f"{now}{price}", **refs(now, before))
            _put(ws, ref, f'=IF(ISNUMBER({now}{price}),IFERROR({body},"n.a."),"")', fmt=fmt, align="right")
            ws[ref].border = LINE
            results[ref] = ""  # blank until somebody types a price
    return results


def _store_results(path, results: dict[str, dict[str, float | str]], order: list[str]) -> None:
    """Save each formula's result beside it. openpyxl cannot, and mail and phone previews would show zeros."""
    path = Path(path)
    with zipfile.ZipFile(path) as z:
        parts = [(i, z.read(i.filename)) for i in z.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for info, body in parts:
            found = re.fullmatch(r"xl/worksheets/sheet(\d+)\.xml", info.filename)
            known = results.get(order[int(found[1]) - 1]) if found else None
            if known:
                def fill(m, known=known):
                    value = known[m[1]]
                    kind = ' t="str"' if isinstance(value, str) else ""
                    return f'<c r="{m[1]}"{m[2]}{kind}>{m[3]}<v>{escape(str(value))}</v></c>'

                pattern = r'<c r="([A-Z]+\d+)"((?: s="\d+")?)>(<f>[^<]*</f>)<v ?(?:/>|></v>)</c>'
                body = re.sub(pattern, fill, body.decode()).encode()
            z.writestr(info.filename, body)


def _accuracy_sheet(wb: Workbook, data: dict) -> None:
    ws = wb.create_sheet("Accuracy")
    ws.sheet_view.showGridLines = False
    _put(ws, "A1", "How often each reader was right, on 20 companies it was not tuned on", bold=True, size=14)
    heads = ["Reader", "Correct", "95% range, low", "95% range, high", "Wrong value", "Missed", "Made up",
             "Seconds per report"]
    for i, h in enumerate(heads):
        _put(ws, f"{get_column_letter(i + 1)}3", h, bold=True, color="FFFFFF", fill=HEAD, align="left")
        ws.column_dimensions[get_column_letter(i + 1)].width = 17
    for n, m in enumerate(data["models"]):
        t = m["test"]
        row = [m["id"], t["accuracy"], t["low"], t["high"], t["wrong"], t["missed"], t["made_up"],
               t["seconds_per_report"]]
        for i, value in enumerate(row):
            fmt = "0.0%" if i in (1, 2, 3) else "0" if i else None
            _put(ws, f"{get_column_letter(i + 1)}{4 + n}", value, fmt=fmt)
    start = 6 + len(data["models"])
    _put(ws, f"A{start}", f"Every mistake in this workbook ({data['default']})", bold=True, size=12)
    heads = ["Company", "Figure", "Year", "AI said, millions", "Filing says, millions", "Kind", "Flagged by checks?"]
    for i, h in enumerate(heads):
        _put(ws, f"{get_column_letter(i + 1)}{start + 1}", h, bold=True, color="FFFFFF", fill=HEAD, align="left")
    row = start + 2
    for c in pipeline.companies("test"):
        result, key = pipeline.saved(data["default"], c), pipeline.prepare(c).key
        for m in scored():
            for year in study.YEARS:
                verdict = result.marks[(m.key, year)]
                if verdict == score.CORRECT:
                    continue
                unit = 1 if m.kind == "per_share" else 1e6
                got, want = result.values[(m.key, year)].value, key[(m.key, year)].value
                cells = [c.name, m.label, year, "not printed" if got is None else got / unit,
                         "not printed" if want is None else want / unit, verdict.replace("_", " "),
                         "yes" if (m.key, year) in result.flags else "no"]
                for i, value in enumerate(cells):
                    _put(ws, f"{get_column_letter(i + 1)}{row}", value, fmt="#,##0.##", align="left")
                row += 1


def build(data: dict, path) -> None:
    model = data["default"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Read me"
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 100
    best = next(m for m in data["models"] if m["id"] == model)["test"]
    lines = [
        ("filing-comps", True), ("A comparison table read from annual reports by an AI model on a laptop.", False),
        ("", False),
        (f"The figures were read by {model}, running locally. It was right on {best['accuracy']:.1%} of "
         f"{best['n']} figures when marked against the companies' own XBRL data.", False),
        ("Mistakes are left in. The Accuracy sheet lists every one of them.", False), ("", False),
        ("Blue figures were read from a filing. Click one to open that exact number on sec.gov.", False),
        ("Red figures are AI mistakes. Orange cells were flagged by checks. Yellow cells are yours to fill.", False),
        ("Black figures are formulas, or one of the two lines read by a rule and not by the AI.", False),
        ("Enterprise value here leaves out minority interests and preferred shares. Add them for Intel, Walmart, "
         "Coca-Cola and Oracle before you compare multiples.", False),
        ("“not printed” means the company does not show that line on the statement.", False),
        ("Source: SEC EDGAR, latest 10-K of each company. Research demo, not investment advice.", False),
    ]
    for i, (text, bold) in enumerate(lines):
        _put(ws, f"A{i + 1}", text, bold=bold, size=16 if bold else 11, align="left")
    groups: dict[str, list] = {}
    results: dict[str, dict[str, float | str]] = {}
    for c in pipeline.companies("test"):
        groups.setdefault(c.group, []).append(c)
    for group, companies in groups.items():
        results[group] = _group_sheet(wb, group, companies, model, data["ratioValues"][model])
    _accuracy_sheet(wb, data)
    wb.save(path)
    _store_results(path, results, wb.sheetnames)
