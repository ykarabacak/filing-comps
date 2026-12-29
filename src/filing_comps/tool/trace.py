"""Where a number comes from: the exact line and column of the company's own statement.

A place counts as certain only when three things agree: an official name of this line (tag), the period, and the value.
If one of them does not, we show no highlight and say why.
"""

import re
from datetime import date

from . import statement
from .company import KNOWN, Company
from .facts import ANNUAL, QUARTERLY, Period, same, when
from .lines import BY_KEY
from .ratios import BY_KEY as RATIO
from .ratios import EARLIER

TOTALS = ("Full year", "First")  # a quarter is a longer total minus the quarters before it
COLOURS = 4  # each input of a formula has its own colour. With more inputs than colours, all share the first one


def _day(text: str | None) -> date | None:
    return date.fromisoformat(text) if text else None


class Trace:
    def __init__(self, company: Company, period: Period, key: str):
        self.company, self.period, self.key = company, period, key
        self.figures = company.column(period)["figures"]
        self.sources: dict[tuple[str, str], dict] = {}  # (filing, page) -> what the screen shows

    def run(self) -> dict:
        f = self.figures[self.key]
        if self.key in RATIO:
            pattern, terms = RATIO[self.key].excel, [self._input(p) for p in f.get("parts", [])]
        elif f["state"] == "calculated" and f.get("parts"):
            line = BY_KEY[self.key]
            minus = " - " in f["formula"] and f["parts"][0]["label"].startswith(TOTALS)
            terms = [
                self._term(str(i), p["label"], line, p["value"], [p], p.get("start"), p["end"])
                for i, p in enumerate(f["parts"])
            ]
            pattern = ("-" if minus else "+").join(f"{{{t['id']}}}" for t in terms)
        elif f["state"] in KNOWN:
            line = BY_KEY[self.key]
            terms = [self._term(self.key, line.label, line, f["value"], [f], f.get("start"), f["end"], self.period.id)]
            pattern = ""
        else:
            terms, pattern = [], ""
        for i, t in enumerate(terms):
            t["colour"] = i + 1 if len(terms) <= COLOURS else 1
        for t in terms:
            self._locate(t)
        if not self.sources:
            self._show_only()
        return {
            "key": self.key,
            "period": self.period.id,
            "when": when(self.period.start, self.period.end),
            "pattern": pattern,
            "terms": [{k: v for k, v in t.items() if k != "leaves"} for t in terms],
            "sources": list(self.sources.values()),
        }

    # ---- the inputs --------------------------------------------------------------------------------------

    def _term(self, ident, label, line, value, leaves, start, end, period="") -> dict:
        start = None if line.statement == "balance" else start
        minus = len(leaves) > 1 and leaves[0]["label"].startswith(TOTALS)
        return {
            "id": ident,
            "label": label,
            "line": line.key,
            "period": period,
            "when": when(_day(start), _day(end), self.period.kind),
            "value": value,
            "kind": line.kind,
            "state": "reported",
            "missing": [],
            "leaves": leaves,
            "minus": minus,
            "parts": [
                {
                    "value": x["value"],
                    # A sum has parts, a subtraction has periods.
                    "note": when(_day(x.get("start")), _day(x["end"])) if minus else f"part {n} of {len(leaves)}",
                }
                for n, x in enumerate(leaves, 1)
            ]
            if len(leaves) > 1
            else [],
        }

    def _input(self, part: dict) -> dict:
        """One number inside a ratio. It can itself be a sum, such as debt. Then every line of the sum is a leaf."""
        base = EARLIER[part["line"]][0] if part["line"] in EARLIER else part["line"]
        line, period = BY_KEY[base], self.period
        if part["line"] in EARLIER:
            period = self.company._year_before(self.period)
            f = self.company.figure(line, period).as_dict() if period else {}
        else:
            f = self.figures[base]
        end = part["end"] or self.period.end.isoformat()
        start = period.start.isoformat() if period else None
        known = part["state"] in KNOWN
        leaves = (f.get("parts") or [f]) if known else []
        t = self._term(part["line"], line.label, line, part["value"], leaves, start, end, period.id if period else "")
        return t | {"state": part["state"]}

    # ---- the place on the page ---------------------------------------------------------------------------

    def _pages(self, accession: str) -> list[statement.Statement]:
        c = self.company
        return c._pages[accession] if accession in c._pages else c._open(accession)

    def _filings(self, leaf: dict, line) -> list[str]:
        """Where to look, best first: a filing already on the screen, the one named as the source, then others
        that repeat the same number for the same period."""
        start = None if line.statement == "balance" else _day(leaf.get("start"))
        again = [
            f.accession
            for f in reversed(self.company.facts.find(leaf.get("tag", ""), start, _day(leaf["end"])))
            if same(f.value, leaf["value"]) and f.form.split("/")[0] in ANNUAL + QUARTERLY
        ]
        own = [self.period.report.accession] if self.period.report else []
        order = [a for a, _ in self.sources] + [leaf.get("accession", "")] + own + again
        return [a for a in dict.fromkeys(order) if a][:5]

    def _locate(self, term: dict) -> None:
        line, count = BY_KEY[term["line"]], len(term["leaves"])
        for n, leaf in enumerate(term["leaves"], 1):
            opened, printed, twin = False, False, ""
            for accession in self._filings(leaf, line):
                pages = self._pages(accession)
                opened = opened or bool(pages)
                first = statement.pick(pages, line.statement)
                for page in [first, *(p for p in pages if p is not first)] if first else pages:
                    rows, column, named = self._place(page, leaf, line)
                    printed = printed or named
                    twin = twin or self._twin(page, leaf, line)
                    if rows:
                        source = self._source(accession, page)
                        source["hits"] += [
                            {
                                "row": r,
                                "column": column,
                                "term": term["id"],
                                "note": term["parts"][n - 1]["note"] if count > 1 else "",
                                "value": leaf["value"],
                            }
                            for r in rows
                        ]
                        break
                else:
                    continue
                break
            else:
                term["missing"].append(
                    {
                        "label": leaf.get("label") or term["label"],
                        "why": "The statement pages of this filing could not be opened, so the line cannot be shown."
                        if not opened
                        else "The statement has this line, but its amount or period does not match exactly."
                        if printed
                        else f'The statement prints the same amount as "{twin}", but the company filed that line under '
                        "another official name. So it is not certain that both are the same number."
                        if twin
                        else "This number is in the data the company filed, but the main statements do not print it as "
                        "one line. It may come from the notes.",
                    }
                )
                self._show_only(line.statement)

    def _place(self, page: statement.Statement, leaf: dict, line) -> tuple[list[int], int, bool]:
        """The rows and the column of one number on one page, and if the page has this line at all."""
        tag, value = leaf.get("tag"), leaf["value"]
        rows = [(i, r) for i, r in enumerate(page.rows) if tag and r.tag == tag]
        column = self._column(page, leaf, line)
        if column is None or page.odd_scale:
            return [], 0, bool(rows)

        def fits(r) -> bool:
            v = r.values[column] if column < len(r.values) else None
            return v is not None and same(abs(v), abs(value))

        whole = [i for i, r in rows if not r.part and fits(r)]
        if whole:
            return whole[:1], column, True
        # The same line under another official name that means it, with the same period and amount.
        other = [i for i, r in enumerate(page.rows) if r.standard and r.tag in line.tags and not r.part and fits(r)]
        if other and leaf["value"]:
            return other[:1], column, True
        parts = [(i, r) for i, r in rows if r.part and column < len(r.values) and r.values[column] is not None]
        if line.kind == "per_share" and parts and all(fits(r) for _, r in parts):
            return [i for i, _ in parts], column, True  # the same amount for every share class
        return [], 0, bool(rows)

    def _column(self, page: statement.Statement, leaf: dict, line) -> int | None:
        start, end = _day(leaf.get("start")), leaf["end"]
        if line.statement != "balance" and start is None:  # a quarter or year without its own first day
            start = self.period.start
        days = None if line.statement == "balance" else (date.fromisoformat(end) - start).days + 1
        return page.column(end, days, self.company.facts.currency)

    def _twin(self, page: statement.Statement, leaf: dict, line) -> str:
        """The words of a line with exactly this amount and period, but with a name that means something else."""
        column = self._column(page, leaf, line)
        if column is None or page.odd_scale or not leaf["value"] or page is not statement.pick([page], line.statement):
            return ""
        return next(
            (r.label for r in page.rows if not r.part and column < len(r.values) and r.values[column] == leaf["value"]),
            "",
        )

    # ---- what the screen shows ---------------------------------------------------------------------------

    def _source(self, accession: str, page: statement.Statement) -> dict:
        if (accession, page.url) not in self.sources:
            c = self.company
            report = next((r for r in c.facts.reports if r.accession == accession), None)
            title = re.split(r"\s+(?:- )?\S+ in (?:Billions|Millions|Thousands|Hundreds)", page.title)[0].strip()
            loud = sum(x.isupper() for x in title) > sum(x.islower() for x in title)
            self.sources[accession, page.url] = {
                "form": report.form if report else "",
                "filed": report.filed if report else "",
                "filing": c.link(accession),
                "url": page.url,
                "title": title.capitalize() if loud else title,
                "currency": page.currency or c.facts.currency,
                "money": page.money,
                "shares": page.shares,
                "columns": [{k: x[k] for k in ("end", "months", "text", "currency")} for x in page.columns],
                "rows": [
                    {"label": r.label, "cells": r.cells, **({"head": page.heads[i]} if i in page.heads else {})}
                    for i, r in enumerate(page.rows)
                ],
                "hits": [],
            }
        return self.sources[accession, page.url]

    def _show_only(self, kind: str = "") -> None:
        """No certain place: show the statement where the line would be, without a highlight."""
        kind = kind or (BY_KEY[self.key].statement if self.key in BY_KEY else "")
        report = self.period.report
        page = statement.pick(self._pages(report.accession), kind) if kind and report else None
        if page:
            self._source(report.accession, page)
