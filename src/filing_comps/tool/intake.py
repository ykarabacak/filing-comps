"""A portfolio from your own Excel file. We say what we understood, and save nothing before you confirm it.

Two steps: `read` finds the columns and the rows, `plan` works out what would change. A number that can be read in
two ways, such as "1.250", is a question and never a silent guess.
"""

import io
import re
from datetime import date, datetime

from openpyxl import load_workbook

from . import search
from .excel import ROWS, BadFile, _from_csv

HEADS = {
    "ticker": r"(stock |share |exchange )?(ticker|symbol)s?( symbol)?|sembol|kod",
    "name": r"(company|companies|firm|issuer|name|security|stock|holding|description|instrument|şirket|hisse)( name| adı)?s?",
    "shares": r"(number |no\.? |nr\.? |# ?)?(of )?(shares?|units?)( held| owned)?|quantity|qty\.?|amount of shares|position|adet|lot|miktar",
    "cost": r"(average|avg\.?|mean|unit)( purchase| buy| share)? ?(cost|price)( per share| / share)?|cost( price| per share)?|(purchase|buy|bought|entry)( price| at)?|ort(alama|\.)? ?(maliyet|fiyat)|maliyet",
    "total": r"(total |book )(cost|paid)|cost basis|(amount )?invested|toplam maliyet",
    "currency": r"currency|ccy|cur\.?|para birimi|döviz",
}
SIGNS = {"$": "USD", "US$": "USD", "€": "EUR", "£": "GBP", "₺": "TRY", "TL": "TRY", "¥": "JPY"}
CODES = {"USD", "EUR", "GBP", "TRY", "CHF", "JPY", "CAD", "AUD", "SEK", "NOK", "DKK", "TWD", "HKD", "INR", "CNY", "PLN"}
NOT_A_HOLDING = re.compile(r"(grand |sub-?)?total\b.*|sum|toplam|cash( balance| account)?|nakit", re.I)


# ---- cells -----------------------------------------------------------------------------------------------------


def _text(value) -> str:
    return " ".join(str(value).split()) if value is not None else ""


def _currency(text: str) -> str:
    for code in re.findall(r"[A-Z]{3}", text.upper()):
        if code in CODES:
            return code
    found = re.search(r"US\$|[$€£₺¥]|\bTL\b", text)
    return SIGNS[found[0]] if found else ""


def number(value) -> tuple[float | None, str]:
    """The number in a cell, and a doubt in plain words if there is one."""
    if value is None or _text(value) in ("", "-", "–", "n/a", "N/A"):
        return None, ""
    if isinstance(value, bool | date | datetime):
        return None, f"“{value:%d %b %Y}” is a date, not a number" if not isinstance(value, bool) else "not a number"
    if isinstance(value, int | float):
        return float(value), ""
    text = _text(value)
    bare = re.sub(r"US\$|[$€£₺¥]|\b[A-Za-z]{2,3}\b\.?|\b(shares?|units?|adet|lots?)\b", "", text, flags=re.I)
    bare = re.sub(r"[\s'’]", "", bare)
    if not re.fullmatch(r"[+\-−]?\(?\d[\d.,]*\)?", bare):
        return None, f"“{text}” is not a number"
    minus = bare[0] in "-−" or bare.startswith("(")
    bare = bare.strip("+-−()")
    doubt = ""
    dots, commas = bare.count("."), bare.count(",")
    if dots and commas:  # the last one is the decimal sign
        last = max(bare.rfind("."), bare.rfind(","))
        whole, part = re.sub(r"[.,]", "", bare[:last]), bare[last + 1 :]
        if not re.fullmatch(r"\d{1,3}([.,]\d{3})+", bare[:last]) or not part:
            return None, f"“{text}” is not a clear number"
        bare = f"{whole}.{part}"
    elif dots + commas > 1:
        if not re.fullmatch(r"\d{1,3}([.,]\d{3})+", bare):
            return None, f"“{text}” is not a clear number"
        bare = re.sub(r"[.,]", "", bare)
    elif dots + commas == 1:
        whole, part = re.split(r"[.,]", bare)
        if len(part) == 3 and 1 <= len(whole) <= 3 and whole != "0":
            doubt = f"“{text}” can mean {int(whole + part):,} or {whole}.{part}"
            bare = whole + part
        else:
            bare = f"{whole}.{part or 0}"
    return -float(bare) if minus else float(bare), doubt


# ---- the file --------------------------------------------------------------------------------------------------


def _headings(sheet) -> tuple[dict[str, int], int]:
    """The row that names a company column and a shares column, among the first 30."""
    for row in sheet.iter_rows(min_row=1, max_row=min(sheet.max_row, 30)):
        heads: dict[str, int] = {}
        for cell in row:
            text = re.sub(r"\s*[(\[].*?[)\]]\s*|\s+(in )?(usd|eur|gbp|try)$|[:*]", "", _text(cell.value), flags=re.I)
            for key, pattern in HEADS.items():
                if text and key not in heads and re.fullmatch(pattern, text.strip().lower()):
                    heads[key] = cell.column
                    break
        if "shares" in heads and ("ticker" in heads or "name" in heads):
            return heads, row[0].row
    return {}, 0


def read(content: bytes, name: str) -> dict:
    """What the file says, row by row. Rows that are not holdings are listed with the reason."""
    if name.lower().endswith((".csv", ".txt")):
        book = plain = _from_csv(content)
    else:
        try:
            book = load_workbook(io.BytesIO(content), data_only=True)
            plain = load_workbook(io.BytesIO(content))
        except Exception as e:
            raise BadFile("This file could not be opened. Please use .xlsx or .csv.") from e
    for sheet in sorted(book.worksheets, key=lambda s: s.title != book.active.title):
        heads, top = _headings(sheet)
        if heads:
            break
    else:
        raise BadFile(
            "No table of holdings was found. One row must name the columns, for example: Ticker, Shares, Average cost."
        )
    if sheet.max_row - top > 5000:
        raise BadFile("This sheet has more than 5,000 rows. Please send only the holdings.")
    titles = {k: _text(sheet.cell(top, c).value) for k, c in heads.items()}
    whole_file = _currency(titles.get("cost", "") + " " + titles.get("total", ""))
    rows, ignored = [], []
    for r in range(top + 1, sheet.max_row + 1):
        cells = {k: sheet.cell(r, c) for k, c in heads.items()}
        said = {k: _text(c.value) for k, c in cells.items()}
        ticker, company = said.get("ticker", ""), said.get("name", "")
        if not any(_text(c.value) for c in sheet[r]):
            continue
        line = " | ".join(_text(c.value) for c in sheet[r] if _text(c.value))[:120]
        if not (ticker or company):
            ignored.append({"row": r, "text": line, "why": "no company or ticker"})
            continue
        if NOT_A_HOLDING.fullmatch(ticker or company) or NOT_A_HOLDING.fullmatch(company or ticker):
            ignored.append({"row": r, "text": line, "why": "a total or cash, not a share"})
            continue
        if any(re.fullmatch(HEADS[k], said[k].lower()) for k in ("shares",) if said[k]):
            ignored.append({"row": r, "text": line, "why": "a repeated heading"})
            continue
        doubts = []
        found = {}
        for key, label in (("shares", "Shares"), ("cost", "Average cost"), ("total", "Total cost")):
            if key not in cells:
                continue
            if cells[key].value is None and str(plain[sheet.title].cell(r, heads[key]).value or "").startswith("="):
                found[key] = None
                doubts.append(
                    f"{label}: the cell has a formula without a saved result. Open the file in Excel, save it, and upload it again, or type the number"
                )
                continue
            found[key], doubt = number(cells[key].value)
            if doubt:
                doubts.append(f"{label}: {doubt}")
        shares, cost = found.get("shares"), found.get("cost")
        if shares is None and not any(d.startswith("Shares") for d in doubts):
            doubts.append("Shares: the cell is empty")
        elif shares is not None and shares <= 0:
            doubts.append("Shares: must be more than zero. Short positions cannot be kept here")
            shares = None
        if cost is None and found.get("total") and shares and not any(d.startswith("Average") for d in doubts):
            cost = found["total"] / shares
            doubts.append(f"Average cost: total cost {found['total']:,.2f} divided by {shares:,g} shares")
        if cost is not None and cost < 0:
            doubts.append("Average cost: cannot be negative")
            cost = None
        paid = cells.get("cost") if said.get("cost") else cells.get("total")
        currency = (
            _currency(said.get("currency", ""))
            or (_currency(f"{_text(paid.value)} {re.sub(r'[^$€£₺¥A-Z]', ' ', paid.number_format)}") if paid else "")
            or whole_file
        )
        rows.append(
            {
                "row": r,
                "ticker": ticker,
                "name": company,
                "text": line,
                "shares": shares,
                "cost": cost,
                "currency": currency,
                "doubts": doubts,
            }
        )
    if not rows:
        raise BadFile("The table has headings but no holdings below them.")
    if len(rows) > ROWS:
        raise BadFile(f"This file has {len(rows)} holdings. Please use at most {ROWS}.")
    return {"sheet": sheet.title, "columns": titles, "rows": rows, "ignored": ignored}


# ---- the companies ---------------------------------------------------------------------------------------------


def identify(ticker: str, name: str) -> dict:
    """One sure company, a question, or nothing. When ticker and name disagree, it is a question."""
    ticker = re.sub(r"^(NYSE|NASDAQ|AMEX|NYSEARCA)\s*:\s*|\s+(US|UN|UW|UQ)( EQUITY)?$", "", ticker.strip(), flags=re.I)
    answer = search.match(ticker or name)
    if ticker and name:
        by_name = search.match(name)
        first, second = answer["options"][:1], by_name["options"]
        if first and second and first[0]["cik"] not in {o["cik"] for o in second}:
            options = {o["cik"]: o for o in [*first, *second]}
            answer = {"status": "ask", "options": list(options.values())[:8]}
        elif not first:
            answer = by_name
        elif (
            answer["status"] == "ask" and by_name["status"] == "one" and by_name["options"][0]["cik"] == first[0]["cik"]
        ):
            answer = by_name
    if ticker:  # one company can have several shares, such as GOOG and GOOGL. Keep the one in the file
        wanted = search._ticker(ticker)
        options = [{**o, "ticker": wanted} if wanted in _tickers(o["cik"]) else o for o in answer["options"]]
        answer = {**answer, "options": options}
    return answer


def _tickers(cik: int) -> tuple[str, ...]:
    return next((e.tickers for e in search.index() if e.cik == cik), ())


# ---- what would change -----------------------------------------------------------------------------------------


def plan(now: list[dict], chosen: list[dict], replace: bool) -> dict:
    """The portfolio after the import, and every difference from today. Changes nothing."""
    new: dict[tuple, dict] = {}
    for c in chosen:
        key = (c["cik"], c["ticker"])
        if key not in new:
            new[key] = {**c, "rows": 1}
            continue
        # The same share on two rows, bought at two times: add the shares and weigh the cost.
        old = new[key]
        shares = old["shares"] + c["shares"]
        same = old["cost"] and c["cost"] and old["cost_currency"] == c["cost_currency"]
        cost = (old["cost"] * old["shares"] + c["cost"] * c["shares"]) / shares if same else 0
        new[key] = {**old, "shares": shares, "cost": cost, "rows": old["rows"] + 1, "lost_cost": not same}
    before = {(h["cik"], h["ticker"]): h for h in now}
    after, changes = [], []
    for key, h in before.items():
        if key in new:
            n = new[key]
            keep = {} if n["cost"] else {"cost": h["cost"], "cost_currency": h["cost_currency"]}
            merged = {**h, "shares": n["shares"], "cost": n["cost"], "cost_currency": n["cost_currency"], **keep}
            what = "same" if all(merged[k] == h[k] for k in ("shares", "cost", "cost_currency")) else "changed"
            after.append(merged)
            changes.append(_change(what, merged, h, n))
        elif replace:
            changes.append(_change("removed", h, h, {}))
        else:
            after.append(h)
            changes.append(_change("kept", h, h, {}))
    for key, n in new.items():
        if key not in before:
            h = {k: n[k] for k in ("cik", "ticker", "shares", "cost", "cost_currency")} | {"price": 0, "priced": ""}
            after.append(h)
            changes.append(_change("new", h, None, n))
    return {"holdings": after, "changes": changes}


def _change(what: str, h: dict, before: dict | None, n: dict) -> dict:
    short = ("shares", "cost", "cost_currency")
    return {
        "what": what,
        "cik": h["cik"],
        "ticker": h["ticker"],
        "after": None if what == "removed" else {k: h[k] for k in short},
        "before": before and {k: before[k] for k in short},
        "rows": n.get("rows", 0),
        "lost_cost": n.get("lost_cost", False),
    }
