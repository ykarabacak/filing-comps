"""The SEC's data file for one company, turned into fiscal years, quarters and values.

One entry in the file says: this tag, for this period, had this value, in this filing. The same period often
appears in several filings, because each report repeats earlier years. That is how we see a changed number.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

ANNUAL = ("10-K", "10-KT", "20-F", "40-F", "10-K405")
QUARTERLY = ("10-Q", "10-QT")
ANCHORS = (
    "NetIncomeLoss",
    "ProfitLoss",
    "NetCashProvidedByUsedInOperatingActivities",
    "OperatingIncomeLoss",
    "CashFlowsFromUsedInOperatingActivities",
    "ProfitLossBeforeTax",
    "IncomeTaxExpenseBenefit",
    "Revenues",
    "NetIncomeLossAvailableToCommonStockholdersBasic",
    "NetCashProvidedByUsedInFinancingActivities",
    "StockIssuedDuringPeriodValueNewIssues",
    "EarningsPerShareBasicAndDiluted",
    "EarningsPerShareBasic",
)
CLOSE = 4  # days. Some companies write 31 January for a year that ended on 29 January


@dataclass(frozen=True)
class Fact:
    start: date | None
    end: date
    value: float
    accession: str
    form: str
    filed: str

    @property
    def days(self) -> int | None:
        return (self.end - self.start).days + 1 if self.start else None


@dataclass(frozen=True)
class Report:
    accession: str
    form: str
    filed: str
    end: date


@dataclass(frozen=True)
class Period:
    kind: str  # year or quarter
    start: date
    end: date
    report: Report | None  # the filing that first covered it, or its full correction
    number: int = 0  # 1 to 4 for quarters
    before: "Period | None" = None  # the quarter before, in the same fiscal year
    year_start: date | None = None
    complete: bool = True  # False when an earlier quarter of the year has no report

    @property
    def id(self) -> str:
        return f"{'Q' if self.kind == 'quarter' else 'Y'}{self.end.isoformat()}"

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1


def near(a: date | None, b: date | None) -> bool:
    return a is not None and b is not None and abs((a - b).days) <= CLOSE


def same(a: float, b: float) -> bool:
    """Equal, or equal after rounding: 1,234,567 and 1,235,000 are the same number printed twice."""
    if a == b:
        return True
    step = 1.0
    for x in (a, b):
        if x and x == int(x):
            digits = str(abs(int(x)))
            step = max(step, 10.0 ** (len(digits) - len(digits.rstrip("0"))))
        elif x:
            step = min(step, 0.0051)
    return abs(a - b) <= step * 0.51 and abs(a - b) <= 0.005 * max(abs(a), abs(b), 1.0)


def when(start: date | None, end: date, kind: str = "year") -> str:
    """The short name of a period: 2026, or "year to Jan 2026" when the year is mostly the one before."""
    if start is None:
        return _year(end) if kind == "year" else f"{end.day} {end:%b %Y}"
    days = (end - start).days + 1
    if days >= 340:
        return _year(end)
    return f"quarter to {end:%b %Y}" if days <= 130 else f"{round(days / 30.4)} months to {end:%b %Y}"


def _year(end: date) -> str:
    return str(end.year) if end.month > 5 else f"year to {end:%b %Y}"


@dataclass
class Facts:
    name: str
    currency: str
    tags: dict[str, list[Fact]] = field(default_factory=dict)
    reports: list[Report] = field(default_factory=list)
    years: list[Period] = field(default_factory=list)
    quarters: list[Period] = field(default_factory=list)

    def find(self, tag: str, start: date | None, end: date, by: str = "9999") -> list[Fact]:
        """Every filed value of one tag for one period, oldest filing first."""
        out = [
            f
            for f in self.tags.get(tag, ())
            if near(f.end, end) and f.filed <= by and (near(f.start, start) if start else f.start is None)
        ]
        exact = [f for f in out if f.end == end]
        return sorted(exact or out, key=lambda f: (f.filed, f.accession))


def _currency(raw: dict) -> str:
    """The currency of the accounts. Some foreign companies add a dollar translation, so take the most used one."""
    count: Counter = Counter()
    for tag in ("Assets", "Equity", "StockholdersEquity", "ProfitLoss", "NetIncomeLoss"):
        for taxonomy in ("us-gaap", "ifrs-full"):
            for unit, rows in raw.get(taxonomy, {}).get(tag, {}).get("units", {}).items():
                if len(unit) == 3:
                    recent = [r for r in rows if r["form"].split("/")[0] in ANNUAL + QUARTERLY]
                    count[unit] += len(recent)
    return count.most_common(1)[0][0] if count else "USD"


def load(data: dict) -> Facts:
    raw = data.get("facts", {})
    out = Facts(data.get("entityName") or "", _currency(raw))
    units = {out.currency, f"{out.currency}/shares", "shares"}
    for taxonomy in ("us-gaap", "ifrs-full"):
        for tag, body in raw.get(taxonomy, {}).items():
            rows = out.tags.setdefault(tag, [])
            for unit, items in body["units"].items():
                if unit in units:
                    rows += [
                        Fact(
                            date.fromisoformat(r["start"]) if r.get("start") else None,
                            date.fromisoformat(r["end"]),
                            r["val"],
                            r["accn"],
                            r["form"],
                            r["filed"],
                        )
                        for r in items
                        if "14" not in r["form"]
                    ]  # a letter to shareholders (14A) is no report
    arrange(out)
    return out


def arrange(facts: Facts) -> None:
    """Work out the reports, years and quarters. Run again after facts are added."""
    facts.reports = _reports(facts)
    facts.years = _years(facts)
    facts.quarters = _quarters(facts)


def _reports(facts: Facts) -> list[Report]:
    """Each annual and quarterly report, with the last day it covers."""
    ends: dict[str, Counter] = defaultdict(Counter)
    about = {}
    for tag in (*ANCHORS, "Assets", "StockholdersEquity", "Equity"):
        for f in facts.tags.get(tag, ()):
            if f.form.split("/")[0] in ANNUAL + QUARTERLY and f.end.isoformat() <= f.filed:
                ends[f.accession][f.end] += 1
                about[f.accession] = (f.form, f.filed)
    out = []
    for accession, seen in ends.items():
        form, filed = about[accession]
        solid = [e for e, n in seen.items() if n >= 2] or list(seen)  # one stray date must not move the period
        out.append(Report(accession, form, filed, max(solid)))
    return sorted(out, key=lambda r: (r.filed, r.accession))


def _spans(facts: Facts, accession: str | None, end: date, low: int, high: int) -> list[date]:
    """Start dates of the periods that end on this day."""
    starts = Counter(
        f.start
        for tag in ANCHORS
        for f in facts.tags.get(tag, ())
        if f.start and near(f.end, end) and low <= f.days <= high and (accession is None or f.accession == accession)
    )
    return [s for s, _ in starts.most_common()]


def _whole(facts: Facts, r: Report, start: date | None) -> bool:
    """Does a corrected report hold full statements? Many only fix one page and have no numbers."""
    return any(f.accession == r.accession and near(f.end, r.end) for f in facts.tags.get("Assets", ())) and any(
        f.accession == r.accession and f.start and near(f.end, r.end) and (start is None or near(f.start, start))
        for tag in ANCHORS
        for f in facts.tags.get(tag, ())
    )


def _years(facts: Facts) -> list[Period]:
    found: dict[date, Period] = {}
    annual = [r for r in facts.reports if r.form.split("/")[0] in ANNUAL]

    def add(end: date, report: Report | None, accession: str) -> bool:
        if any(near(end, e) for e in found):
            return True
        full = _spans(facts, accession, end, 340, 385)
        # A first year can be short: the company did not exist for the whole year.
        starts = full or (_spans(facts, accession, end, 20, 339) if report else [])
        if starts:
            start = starts[0] if full else min(starts)
            found[end] = Period("year", start, end, report)
        return bool(starts)

    for r in annual:
        add(r.end, r, r.accession)
        old = next((e for e in found if near(e, r.end)), None)
        if old and r.form.endswith("/A") and _whole(facts, r, found[old].start):
            found[old] = replace(found[old], report=r)  # a corrected report takes the place of the first one
    for r in annual:  # the first reports also give one or two years before them
        for back in (1, 2):
            target = r.end - timedelta(days=round(365.25 * back))
            ends = {
                f.end
                for tag in ANCHORS
                for f in facts.tags.get(tag, ())
                if f.accession == r.accession and f.start and 340 <= f.days <= 385 and abs((f.end - target).days) <= 10
            }
            for end in ends:
                add(end, None, r.accession)
    return sorted(found.values(), key=lambda p: p.end)


def _quarters(facts: Facts) -> list[Period]:
    """Q1 to Q3 come from quarterly reports. Q4 is what remains of the year, and has no report of its own."""
    ends: dict[date, Report] = {}
    for r in facts.reports:
        if r.form.split("/")[0] in QUARTERLY and not any(near(r.end, e) for e in ends):
            ends[r.end] = r
        elif r.form in ("10-Q/A", "10-QT/A") and _whole(facts, r, None):
            ends[next(e for e in ends if near(r.end, e))] = r
    out = []
    years = [(y.start, y.end, y.report) for y in facts.years]
    if years:
        years.append((years[-1][1] + timedelta(days=1), None, None))  # the year now running
    elif ends:
        first = min(ends)
        starts = _spans(facts, None, first, 60, 130)
        years = [(starts[0], None, None)] if starts else []
    for start, end, report in years:
        limit = end - timedelta(days=45) if end else start + timedelta(days=330)
        inside = sorted(e for e in ends if start + timedelta(days=45) < e < limit)
        before, begin = None, start
        complete = True
        for number, e in enumerate(inside, 1):
            if not 60 <= (e - begin).days <= 130:  # a report is missing in between
                complete = False
                break
            before = Period("quarter", begin, e, ends[e], number, before, start)
            out.append(before)
            begin = e + timedelta(days=1)
        if end and complete and len(inside) == 3 and 60 <= (end - begin).days <= 130:
            out.append(Period("quarter", begin, end, report, 4, before, start))
    return sorted(out, key=lambda p: p.end)
