"""Two lines the ratios need and the AI was not asked for. Read by a fixed rule, and never scored.

  * Some companies print amortization apart from depreciation. Without it, EBITDA is too low.
  * Many companies hold spare cash in short-term investments. Without them, net debt is too high.

The rules were written by looking at the companies in the study, so they may miss a line at a new one.
"""

import re
from dataclasses import dataclass

from .finder import Found
from .report import parse_number
from .values import SCALE, heading_units


@dataclass(frozen=True)
class Rule:
    key: str
    label: str
    statement: str
    match: str
    skip: str = r"^$"


RULES = [
    Rule("other_amortization", "Amortization printed separately", "cashflow", r"amortization",
         # Sales commissions, leases and debt costs are running or financing costs, not EBITDA add-backs.
         r"depreciation|commission|revenue contract|lease|right-of-use|debt|discount|premium"),
    Rule("short_term_investments", "Short-term investments", "balance",
         r"^(short-term investments|marketable securities)\b"),
]


@dataclass
class Line:
    value: float
    label: str
    page: int


def read(found: dict[str, Found], columns: dict[str, dict]) -> dict[tuple[str, str], Line]:
    """{(key, year): Line}, with matching lines added together. `columns` is the keyword reader's answer."""
    out = {}
    for rule in RULES:
        statement = found[rule.statement]
        unit = SCALE[heading_units(statement)[0] or "millions"]
        for year in ("current", "prior"):
            column = columns[rule.statement][f"{year}_column"]
            hits = [(t, r, parse_number(r.cells[column].text)) for t, r in statement.rows().values()
                    if column in r.cells and re.search(rule.match, r.label, re.I)
                    and not re.search(rule.skip, r.label, re.I)]
            hits = [h for h in hits if h[2]]
            if hits:
                out[(rule.key, year)] = Line(sum(h[2] for h in hits) * unit,
                                             " + ".join(h[1].label for h in hits), hits[0][0].page)
    return out
