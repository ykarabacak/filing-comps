"""Build the answer key from the XBRL tags the company itself filed.

Rules:
  * Only facts printed on the primary statement count. If a number is only in the notes, the right
    answer for that statement is "not on this page" and a model that invents one is wrong.
  * The key locates the statements by their tags, not with our page finder, so the finder can fail.
"""

from dataclasses import dataclass
from datetime import date

from .metrics import METRICS, Metric
from .report import Report, Table, parse_number

SIGNATURE = {
    "income": {"EarningsPerShareDiluted", "EarningsPerShareBasic", "NetIncomeLoss",
               "IncomeTaxExpenseBenefit", "OperatingIncomeLoss",
               "WeightedAverageNumberOfDilutedSharesOutstanding"},
    "balance": {"Assets", "LiabilitiesAndStockholdersEquity", "StockholdersEquity",
                "AssetsCurrent", "LiabilitiesCurrent"},
    "cashflow": {"NetCashProvidedByUsedInOperatingActivities",
                 "NetCashProvidedByUsedInInvestingActivities",
                 "NetCashProvidedByUsedInFinancingActivities"},
}


@dataclass
class Answer:
    metric: str
    year: str  # current or prior
    value: float | None  # None: the company does not print this line
    concept: str | None = None
    anchor: str | None = None
    cell: tuple[str, str] | None = None  # table row id, column letter


def _local(concept: str) -> str:
    return concept.split(":")[-1]


def _plain(table: Table, dimensional: bool = False):
    for cell, facts in table.facts.items():
        for f in facts:
            if dimensional or not f.dimensional:
                yield cell, f


def statement_tables(report: Report, statement: str) -> list[Table]:
    """The table with most of the statement's signature tags, plus a same-page or next-page remainder."""
    want = SIGNATURE[statement]
    counts = [len({_local(f.concept) for _, f in _plain(t)} & want) for t in report.tables]
    best = max(range(len(counts)), key=lambda i: (counts[i], -i))
    out = [report.tables[best]]
    for near in (best - 1, best + 1):
        if 0 <= near < len(counts) and counts[near] and counts[near] < len(want):
            t = report.tables[near]
            new = ({_local(f.concept) for _, f in _plain(t)} & want) - {_local(f.concept) for _, f in _plain(out[0])}
            if new and abs(t.page - out[0].page) <= 1:
                out.append(t)
    return sorted(out, key=lambda t: report.tables.index(t))


def _days(f) -> int | None:
    return (date.fromisoformat(f.end) - date.fromisoformat(f.start)).days if f.start else None


def _ends(tables: list[Table]) -> list[str]:
    ends: dict[str, int] = {}
    for t in tables:
        for _, f in _plain(t):
            if f.start is None or 340 <= _days(f) <= 380:
                ends[f.end] = ends.get(f.end, 0) + 1
    common = [e for e, n in ends.items() if n >= 5]
    return sorted(common, reverse=True)[:2]


def _lookup(tables: list[Table], metric: Metric, end: str):
    # Per-share figures may be tagged by share class even when only one class is printed.
    for dimensional in (False, True) if metric.kind != "money" else (False,):
        for concept in metric.concepts:
            for t in tables:
                for cell, f in _plain(t, dimensional):
                    annual = f.start is None or 340 <= _days(f) <= 380
                    if _local(f.concept) == concept and f.end == end and annual:
                        return f, cell
    return None, None


def _dash_in_row(tables: list[Table], other: tuple[str, str] | None) -> bool:
    """The other year has a number and this year's cell is an untagged dash: that means zero."""
    if other is None:
        return False
    row = next(r for t in tables for r in t.rows if r.id == other[0])
    return any(parse_number(c.text) == 0 for k, c in row.cells.items() if k != other[1])


def build(report: Report) -> list[Answer]:
    out = []
    located = {s: statement_tables(report, s) for s in SIGNATURE}
    for m in METRICS:
        tables = located[m.statement]
        found = [_lookup(tables, m, end) for end in _ends(tables)]
        for i, year in enumerate(("current", "prior")):
            fact, cell = found[i]
            if fact is None and _dash_in_row(tables, found[1 - i][1]):
                out.append(Answer(m.key, year, 0.0))
            elif fact is None:
                out.append(Answer(m.key, year, None))
            else:
                value = abs(fact.value) if m.sign == "abs" else fact.value
                out.append(Answer(m.key, year, value, fact.concept, fact.anchor, cell))
    return out


def cross_check(answers: list[Answer], companyfacts: dict, accession: str) -> tuple[int, int, list[str]]:
    """Compare our key with the SEC's own processed XBRL for the same filing."""
    agree, total, problems = 0, 0, []
    facts = companyfacts["facts"]
    for a in answers:
        if a.value is None or a.concept is None:
            continue
        taxonomy, name = a.concept.split(":")
        units = facts.get(taxonomy, {}).get(name, {}).get("units", {})
        values = {abs(x["val"]) for rows in units.values() for x in rows if x["accn"] == accession}
        if not values:
            continue
        total += 1
        if any(abs(v - abs(a.value)) < 1e-6 * max(1, v) for v in values):
            agree += 1
        else:
            problems.append(f"{a.metric} {a.year} {a.concept} {a.value}")
    return agree, total, problems
