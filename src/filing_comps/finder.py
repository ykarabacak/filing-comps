"""Find the three financial statements in a report of 70 to 140 pages, without AI.

Each table gets a score per statement: does its title match, and how many of the usual line names does
it have? The best table wins, plus its continuation if the statement runs over two tables.
"""

import re
from dataclasses import dataclass

from .report import Report, Row, Table

STATEMENTS = {
    "income": {
        "title": r"(statements? of (consolidated |net )?(operations|income|earnings))|income statements?",
        "labels": [
            r"(net |total )?(sales|revenues?)\b", r"cost of", r"gross (profit|margin)",
            r"(operating (income|profit)|income from operations|operating \(?loss)", r"interest",
            r"before.*(tax|provision)", r"(provision|benefit|income tax)", r"net (income|earnings|\(?loss)",
            r"diluted", r"basic",
        ],
    },
    "balance": {
        "title": r"balance sheets?|statements? of financial (position|condition)",
        "labels": [
            r"cash and cash equivalents", r"receivable", r"inventor", r"total current assets", r"total assets",
            r"accounts payable", r"total current liabilities", r"long-term debt|notes payable|borrowings",
            r"retained earnings|accumulated deficit", r"total.*(equity|deficit)", r"total liabilities",
        ],
    },
    "cashflow": {
        "title": r"statements? of (consolidated )?cash flows?|cash flows? statements?",
        "labels": [
            r"net (income|earnings)", r"depreciation", r"(stock|share)-based compensation", r"operating activities",
            r"(capital expenditures|property|additions to)", r"investing activities", r"dividends",
            r"(repurchase|purchase|buyback).*(stock|shares)", r"financing activities", r"end of (the )?(year|period)",
        ],
    },
}
PENALTY = r"parent (company )?only|condensed|comprehensive|pro forma|reclassif|as a percent|quarter|segment"


OTHER = r"(shareholders|stockholders|shareowners)['’]? ?(equity|investment)|statements? of (changes in )?(equity|comprehensive)"


@dataclass
class Found:
    statement: str
    tables: list[Table]
    score: float

    def rows(self) -> dict[str, tuple[Table, Row]]:
        """Short ids R1, R2, ... in the order the model sees them."""
        flat = [(t, r) for t in self.tables for r in t.rows]
        return {f"R{i + 1}": pair for i, pair in enumerate(flat)}


def _score(table: Table, spec: dict) -> tuple[float, int]:
    heading = " ".join(table.heading[-6:])
    labels = [r.label.lower() for r in table.rows]
    hits = sum(any(re.search(p, label) for label in labels) for p in spec["labels"])
    score = float(hits)
    if re.search(spec["title"], heading, re.I):
        score += 4
    if re.search(PENALTY, heading, re.I):
        score -= 2
    cells = [c.text for r in table.rows for c in r.cells.values()]
    if cells and sum("%" in c for c in cells) / len(cells) > 0.1:
        score -= 5
    if len(table.columns) > 4:
        score -= 3
    return score, hits


def find(report: Report) -> dict[str, Found]:
    out = {}
    for name, spec in STATEMENTS.items():
        scored = [(*_score(t, spec), i) for i, t in enumerate(report.tables)]
        best, _, index = max(scored, key=lambda s: (s[0], -s[2]))
        chosen = [index]
        for near in (index - 1, index + 1):  # continuation on the same or the next page
            if 0 <= near < len(scored):
                a, b = report.tables[index], report.tables[near]
                titles = [v["title"] for k, v in STATEMENTS.items() if k != name] + [OTHER]
                foreign = any(re.search(t, " ".join(b.heading), re.I) for t in titles)
                same_shape = len(a.columns) == len(b.columns)
                if abs(a.page - b.page) <= 1 and same_shape and not foreign and scored[near][1] >= 3:
                    chosen.append(near)
        out[name] = Found(name, [report.tables[i] for i in sorted(chosen)], best)
    return out


def render(found: Found) -> str:
    """The exact text the model sees: headings, column letters, row ids, printed values. No XBRL."""
    lines, short = [], {id(r): k for k, (_, r) in found.rows().items()}
    for table in found.tables:
        lines += [h for h in table.heading if h]
        lines.append("ROW | LINE | " + " | ".join(f"{k}: {v}" for k, v in table.columns.items()))
        for r in table.rows:
            cells = " | ".join(r.cells[k].text if k in r.cells else "" for k in table.columns)
            lines.append(f"{short[id(r)]} | {r.label} | {cells}")
        lines.append("")
    return "\n".join(lines)
