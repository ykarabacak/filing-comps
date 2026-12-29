"""The statement pages of one filing, as the SEC publishes them (files named R2.htm, R4.htm and so on).

They hold the same lines the company printed, each with its tag. We use them for three things: to show you
the line a number came from, to learn which tag a company prints as its total, and to be able to say
"this statement has no such line" instead of only "we did not find it".
"""

import itertools
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime

from lxml import etree, html

from . import store

ARCHIVE = "https://www.sec.gov/Archives/edgar/data"
MARKS = {  # tags that only appear on one kind of statement
    "balance": {"Assets", "LiabilitiesAndStockholdersEquity", "EquityAndLiabilities"},
    "cashflow": {
        "NetCashProvidedByUsedInOperatingActivities",
        "CashFlowsFromUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
        "NetCashProvidedByUsedInFinancingActivities",
        "CashFlowsFromUsedInFinancingActivities",
    },
    "income": {
        "NetIncomeLoss",
        "ProfitLoss",
        "IncomeTaxExpenseBenefit",
        "OperatingIncomeLoss",
        "Revenues",
        "EarningsPerShareBasic",
        "EarningsPerShareDiluted",
        "EarningsPerShareBasicAndDiluted",
        "Revenue",
        "BasicEarningsLossPerShare",
        "ProfitLossBeforeTax",
        "NetIncomeLossAvailableToCommonStockholdersBasic",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
    },
}
LEAVE_OUT = re.compile(r"parenthetical|equity|deficit|deficiency|capital|detail|policies", re.I)
KEEP = re.compile(
    r"operations|(statements?|income) of (income|earnings)|balance|condition|position|cash flow|profit or loss"
    r"|net (income|loss)",
    re.I,
)
SCALE = {"billions": 1e9, "millions": 1e6, "thousands": 1e3, "hundreds": 1e2}


@dataclass
class Row:
    label: str
    tag: str  # without its prefix
    standard: bool  # False: the company invented this tag
    cells: list[str]
    values: list[float | None]
    part: bool = False  # the line is for one share class or one unit, not the whole company


@dataclass
class Statement:
    title: str
    url: str
    columns: list[dict]  # {"end": "2025-12-31", "months": 12, "text": "12 months, Dec. 31, 2025"}
    rows: list[Row]
    kinds: set[str] = field(default_factory=set)
    currency: str = ""
    money: float = 1.0  # the unit of the printed amounts: 1e6 means millions
    shares: float = 1.0
    heads: dict[int, str] = field(default_factory=dict)  # row number -> the part it opens, such as "Class A"
    odd_scale: bool = False  # another statement in the same filing prints the same number 1,000 times larger or smaller

    def column(self, end: str, days: int | None, currency: str) -> int | None:
        """The column for a period. `days` is None for a balance sheet date."""
        for i, c in enumerate(self.columns):
            if c["currency"] not in (None, currency):
                continue  # some foreign companies print a second column, translated to dollars
            near = c["end"] and abs((datetime.fromisoformat(c["end"]) - datetime.fromisoformat(end)).days) <= 4
            if near and (days is None or c["months"] is None or abs(c["months"] * 30.4 - days) <= 25):
                return i
        return None


def folder(cik: int, accession: str) -> str:
    return f"{ARCHIVE}/{cik}/{accession.replace('-', '')}"


def _text(node) -> str:
    return " ".join("".join(node.itertext()).replace("\xa0", " ").split())


def _number(text: str) -> float | None:
    clean = re.sub(r"[^\d.()\-]", "", re.sub(r"\[\d+\]", "", text))
    if not re.search(r"\d", clean):
        return None
    try:
        size = float(clean.strip("()-") or "x")
    except ValueError:
        return None
    return -size if "(" in clean or clean.startswith("-") else size


def _date(text: str) -> str | None:
    found = re.search(r"([A-Z][a-z]{2})[a-z]*\.? (\d{1,2}), (\d{4})", text)
    return datetime.strptime(" ".join(found.groups()), "%b %d %Y").date().isoformat() if found else None


def _columns(table) -> list[dict]:
    """The heading has dates, and for flows a wider cell above them with "12 Months Ended".

    Lay the heading cells on a grid, so each column gets every text that stands above it."""
    above: dict[int, list[str]] = {}
    starts: dict[int, bool] = {}
    taken: set[tuple[int, int]] = set()
    heads = [r for r in table.iter("tr") if r.find("th") is not None][:2]
    for y, r in enumerate(heads):
        x = 0
        for th in r.findall("th"):
            wide, high = int(th.get("colspan") or 1), int(th.get("rowspan") or 1)
            title = "tl" in (th.get("class") or "")
            while (y, x) in taken:
                x += 1
            for i in range(wide):
                taken |= {(y + j, x + i) for j in range(high)}
                if not title:
                    above.setdefault(x + i, []).append(_text(th))
                    starts[x + i] = starts.get(x + i, False) or (i == 0 and _date(_text(th)) is not None)
            x += wide
    out = []
    for x in sorted(above):
        texts = above[x]
        text = next((t for t in texts if _date(t)), "")
        if not starts[x]:
            if any(texts) and not any(_date(t) for t in texts):
                out.append({"end": None, "months": None, "text": " ".join(texts), "currency": None})
            continue  # the extra places under a wide date are for footnote marks
        ended = next((m for t in texts if (m := re.match(r"(\d+) Months? Ended", t))), None)
        months = int(ended[1]) if ended else None
        money = re.search(r"\d{4} ([A-Z]{3}) \(", text)
        out.append(
            {
                "end": _date(text),
                "months": months,
                "text": (f"{months} months to " if months else "") + text,
                "currency": money[1] if money else None,
            }
        )
    return out


def parse(page: bytes, url: str) -> Statement | None:
    if not page.strip():
        return None
    root = html.fromstring(page)
    table = next(iter(root.xpath("//table[contains(@class,'report')]")), None)
    if table is None:
        return None
    title = _text(next(table.iter("th")))
    money = next((v for k, v in SCALE.items() if re.search(rf"[^\w\s]\s*in {k}|(?<!shares )in {k}", title, re.I)), 1.0)
    shares = next((v for k, v in SCALE.items() if re.search(rf"shares in {k}", title, re.I)), 1.0)
    if re.search(r"^[^$€£¥]*shares in \w+[^$€£¥]*$", title, re.I) and not re.search(r"[A-Z$€£¥]+[^\w]* in ", title):
        money = 1.0
    types = {}
    for box in root.xpath("//table[starts-with(@id,'defref_')]"):
        words = _text(box)
        types[box.get("id")] = (
            "share"
            if "sharesItemType" in words
            else "each"
            if re.search(r"perShareItemType|pureItemType|decimalItemType", words)
            else "money"
        )
    columns, rows, part, heads = _columns(table), [], False, {}
    for tr in table.iter("tr"):
        link = tr.find("td/a")
        cells = tr.findall("td")
        if link is None or not cells:
            continue
        ident = re.search(r"defref_([^']+)'", link.get("onclick") or "")
        prefix, _, tag = (ident[1] if ident else "").partition("_")
        if "=" in tag or (tr.get("class") or "").startswith("rh"):
            part = True  # from here on the lines belong to one member, such as "Class A"
            heads[len(rows)] = _text(link)
            continue
        texts = [_text(c) for c in cells[1:] if not {"fn", "th"} & set((c.get("class") or "").split())]
        scale = {"money": money, "share": shares, "each": 1.0}[types.get(f"defref_{prefix}_{tag}", "money")]
        values = [None if (n := _number(t)) is None else n * scale for t in texts]
        rows.append(Row(_text(link), tag, prefix in ("us-gaap", "ifrs-full", "dei", "srt"), texts, values, part))
    if not rows:
        return None
    out = Statement(re.sub(r" - USD.*", "", title), url, columns, rows)
    out.money, out.shares, out.heads = money, shares, heads
    named = re.search(r" - ([A-Z]{3}) \(", title)
    out.currency = named[1] if named else ""
    tags = {r.tag for r in rows}
    out.kinds = {k for k, marks in MARKS.items() if tags & marks}
    return out


def pages(cik: int, accession: str) -> list[Statement]:
    """The balance sheet, income statement and cash flow statement. Empty if the filing has no such pages.

    Some filings cover several companies, for example a parent and its partnership. The main pages then belong to
    one of them, and the cover page says which. For the others we return nothing, so numbers are never mixed up."""
    base, name = folder(cik, accession), f"filings/{accession}"
    try:
        summary = etree.fromstring(store.get(f"{base}/FilingSummary.xml", f"{name}/summary.xml"))
    except (store.NoData, etree.XMLSyntaxError):
        return []
    wanted, cover = [], None
    for report in summary.iter("Report"):
        long, short, file = (report.findtext(k) or "" for k in ("LongName", "ShortName", "HtmlFileName"))
        cover = cover or (file if file.endswith(".htm") else None)
        is_statement = " - Statement - " in long or report.findtext("MenuCategory") == "Statements"
        if (
            is_statement
            and file.endswith(".htm")
            and (KEEP.search(short) or not LEAVE_OUT.search(short))
            and "parenthetical" not in short.lower()
        ):
            wanted.append(file)
    if not wanted:
        return []
    with ThreadPoolExecutor(4) as pool:
        first, *got = pool.map(
            lambda f: parse(store.get(f"{base}/{f}", f"{name}/{f}"), f"{base}/{f}"), [cover, *wanted[:9]]
        )
    owner = next(
        (
            c
            for r in (first.rows if first else ())
            if r.tag == "EntityCentralIndexKey" and not r.part
            for c in r.cells
            if c.isdigit()
        ),
        None,
    )
    if owner and int(owner) != cik:
        return []
    return _check_scale([page for page in got if page and page.kinds])


def _check_scale(found: list[Statement]) -> list[Statement]:
    """Cash stands on two statements, and so does net profit. If they differ by exactly 1,000 or a million, the
    company marked one of them wrongly as "in thousands". Flag the statement that agrees with no other."""
    agree, differ = set(), set()
    for a, b in itertools.combinations(range(len(found)), 2):
        mine = _by_period(found[a])
        for key, value in _by_period(found[b]).items():
            other = mine.get(key)
            if value and other:
                ratio = max(abs(value / other), abs(other / value))
                if abs(ratio - 1) < 1e-6:
                    agree |= {a, b}
                elif min(abs(ratio / 1e3 - 1), abs(ratio / 1e6 - 1)) < 1e-6:
                    differ |= {a, b}
    for i in differ - agree or differ:
        found[i].odd_scale = True
    return found


def _by_period(page: Statement) -> dict:
    """Every number with its tag and day. A balance sheet day and the last day of a year count as the same."""
    return {
        (r.tag, c["end"], c["currency"] or page.currency or "USD"): v
        for r in page.rows
        if r.standard and not r.part
        for c, v in zip(page.columns, r.values, strict=False)
        if v and c["end"]
    }


def pick(found: list[Statement], kind: str) -> Statement | None:
    """The first page of one kind. A cash flow page also contains net income, so it is never the income statement."""
    fits = [s for s in found if kind in s.kinds and (kind != "income" or not s.kinds & {"balance", "cashflow"})]
    if kind == "income":  # a separate page of "comprehensive income" repeats net profit, the real one has more
        return max(fits, key=lambda s: len(MARKS[kind] & {r.tag for r in s.rows}), default=None)
    return fits[0] if fits else None
