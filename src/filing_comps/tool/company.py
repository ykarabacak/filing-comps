"""One company, ready to show: every number with its state, its source and its working.

The states a number can have:
  reported       the company filed it. We link the filing.
  calculated     we worked it out from filed numbers. We show the formula and the parts.
  not_reported   we read the statement and it has no such line, and no number was filed under this name.
  unconfirmed    there is something that may be it, but we cannot be sure. We show what we saw, and no number.
  not_shown      a ratio that would mislead here, for example interest cover of a bank. We say why.
  not_found      we have no statement to check, so we cannot say if it exists.
"""

import itertools
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta

from . import facts as F
from . import filings, statement, store
from .lines import BY_KEY, DEBT, DEBT_TAG, LINES, NOT_DEBT_TAG, PLAIN_DEBT, Line
from .ratios import EARLIER, RATIOS, Ratio

NAMES = {"income": "income statement", "balance": "balance sheet", "cashflow": "cash flow statement"}
DEBT_IN_NOTES = (
    "LongTermDebt",
    "LongTermDebtNoncurrent",
    "LongTermDebtCurrent",
    "ShortTermBorrowings",
    "DebtCurrent",
    "DebtInstrumentCarryingAmount",
    "LineOfCredit",
    "NotesPayable",
    "ConvertibleNotesPayable",
)
KNOWN = ("reported", "calculated")
OWNERS = ("ProfitLossAttributableToOwnersOfParent",)  # by definition already the owners' part
WHOLE = re.compile(r"^ProfitLoss$|IncludingPortionAttributableToNoncontrollingInterest")  # never the owners' part
LOOK = 300  # seconds. Opening a company asks the SEC for new filings, but not more often than this


@dataclass
class Figure:
    state: str
    value: float | None = None
    why: str = ""  # one plain sentence: what we did, or why there is no number
    tag: str = ""
    accession: str = ""
    form: str = ""
    filed: str = ""
    start: str | None = None
    end: str = ""
    url: str = ""
    formula: str = ""
    parts: list[dict] = field(default_factory=list)  # the numbers inside a calculation
    changes: list[dict] = field(default_factory=list)  # every version the company filed, oldest first
    closest: list[dict] = field(default_factory=list)  # lines that may be it

    def as_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v not in ("", [], None) or k == "value"}


class Company:
    def __init__(self, cik: int, refresh: bool = False):
        self.cik = cik
        seen = self._saved_report()
        listed = f"about/{cik}.json"
        about = json.loads(
            store.get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", listed, 0 if refresh else LOOK)
        )
        self.checked = store.saved_at(listed)  # the last time the SEC told us what this company filed
        self.offline = time.time() - self.checked > LOOK
        self.name = about["name"]
        self.tickers = about.get("tickers") or []
        self.exchanges = [x for x in about.get("exchanges") or [] if x]
        self.industry = about.get("sicDescription") or ""
        code = int(about.get("sic") or 0)
        self.bank = 6000 <= code <= 6299 and code != 6221
        recent = about["filings"]["recent"]
        self.documents = dict(zip(recent["accessionNumber"], recent["primaryDocument"], strict=True))
        reports = [d for f, d in zip(recent["form"], recent["reportDate"], strict=True) if f in F.ANNUAL and d]
        self.newest_report = max(reports, default="")
        self.last_filing = filings.last(recent)
        self.latest_filings = filings.latest(recent)
        report = filings.last_report(recent)
        self.new_report = report if seen and report and report["accession"] != seen else None
        # The numbers come in one large file. Once a day is enough, except on the day of a new report.
        got = store.saved_at(f"facts/{cik}.json")
        today = report and got and report["filed"] >= date.fromtimestamp(got).isoformat()
        age = 0 if refresh or self.new_report else store.HOUR if today else store.DAY
        self._pages: dict[str, list[statement.Statement]] = {}
        try:
            raw = store.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json", f"facts/{cik}.json", age)
        except store.NoData:
            raw = b"{}"
        raw = json.loads(raw)
        self.facts = F.load(raw)
        # The official dictionary text of every tag comes with the numbers.
        self.dictionary = {
            tag: {"label": x.get("label") or tag, "text": x.get("description") or "", "book": book}
            for book in ("ifrs-full", "us-gaap")
            for tag, x in raw.get("facts", {}).get(book, {}).items()
        }
        self.added = self._add_missing_reports(recent)
        if not self.facts.years and not self.facts.quarters:
            raise store.NoData(self.name)
        annual = [y for y in self.facts.years if y.report]
        latest = annual[-1] if annual else next(iter(self.facts.quarters[-1:]), None)
        self.printed = self._tags_on(self.pages(latest)) if latest else set()

    def fresh(self) -> bool:
        return not self.offline and time.time() - self.checked < LOOK

    def _saved_report(self) -> str:
        """The newest report we knew about the last time, to see if there is a new one now."""
        path = store.HOME / "downloads" / "about" / f"{self.cik}.json"
        if not path.exists():
            return ""
        return (filings.last_report(json.loads(path.read_text())["filings"]["recent"]) or {}).get("accession", "")

    def _open(self, accession: str) -> list[statement.Statement]:
        """The statements of one report. Without internet we go on with what is saved, and say so."""
        try:
            pages = self._pages[accession] = statement.pages(self.cik, accession)
        except store.Unreachable:
            self.offline = True
            return []
        return pages

    # ---- reports the SEC's data file forgot ----------------------------------------------------------------

    def _add_missing_reports(self, recent: dict) -> list[str]:
        """The data file sometimes misses whole reports, often of foreign companies. Read their pages instead."""
        have = {r.accession for r in self.facts.reports}
        rows = zip(recent["accessionNumber"], recent["form"], recent["filingDate"], recent["isXBRL"], strict=True)
        wanted = {F.ANNUAL: [], F.QUARTERLY: []}
        for accession, form, filed, has_data in rows:
            for forms, missing in wanted.items():
                if form in forms and has_data and accession not in have and len(missing) < 8:
                    missing.append((accession, form, filed))
        reports = sorted(itertools.chain(*wanted.values()), key=lambda r: r[2])
        with ThreadPoolExecutor(4) as pool:
            got = list(pool.map(lambda r: self._open(r[0]), reports))
        added = []
        for (accession, form, filed), pages in zip(reports, got, strict=True):
            if pages:
                self._read_pages(pages, accession, form, filed)
                added.append(accession)
                F.arrange(self.facts)
        return added

    def _read_pages(self, pages, accession: str, form: str, filed: str) -> None:
        """Turn the printed columns into facts. The tag tells what a number is, the page only how it is printed."""
        if not self.facts.tags:
            found = next((c["currency"] for s in pages for c in s.columns if c["currency"]), None)
            self.facts.currency = found or next((s.currency for s in pages if s.currency), "USD")
        costs = {t for x in LINES if x.cost for t in x.tags}
        ends = [p.end for p in [*self.facts.years, *self.facts.quarters]]
        seen = set()
        for page in pages:
            for row in page.rows:
                if row.part or not row.standard:
                    continue
                facts = []
                for c, value in zip(page.columns, row.values, strict=False):
                    if value is None or not c["end"] or c["currency"] not in (None, self.facts.currency):
                        continue
                    end = date.fromisoformat(c["end"])
                    start = _start(end, c["months"], ends) if c["months"] else None
                    facts.append(F.Fact(start, end, value, accession, form, filed))
                flip = self._printed_reversed(row.tag, facts)
                if flip is None:  # no earlier year to compare with
                    if row.tag in BY_KEY["income_tax"].tags:
                        flip = _tax_reversed(page, row)
                        if flip is None:
                            continue  # a plus can be a cost or a benefit, so without proof we leave it out
                    else:
                        flip = row.tag in costs and any(f.value < 0 for f in facts)
                for f in facts:
                    if (row.tag, f.start, f.end) not in seen:
                        seen.add((row.tag, f.start, f.end))
                        self.facts.tags.setdefault(row.tag, []).append(replace(f, value=-f.value) if flip else f)

    def _printed_reversed(self, tag: str, facts: list[F.Fact]) -> bool | None:
        """Statements print some costs in brackets. An earlier year we already know shows which way round it is."""
        for f in facts:
            for known in self.facts.find(tag, f.start, f.end):
                if f.value and F.same(abs(known.value), abs(f.value)):
                    return known.value != 0 and (known.value < 0) != (f.value < 0)
        return None

    # ---- filings -----------------------------------------------------------------------------------------

    def pages(self, period: F.Period) -> list[statement.Statement]:
        if not period.report:
            return []
        name = period.report.accession
        return self._pages[name] if name in self._pages else self._open(name)

    @staticmethod
    def _tags_on(pages: list[statement.Statement]) -> set[str]:
        return {r.tag for p in pages for r in p.rows if not r.part and any(v is not None for v in r.values)}

    def link(self, accession: str, tag: str = "") -> str:
        """The statement page if we have it, else the report itself, else the filing's index page."""
        for page in self._pages.get(accession, []):
            if any(r.tag == tag for r in page.rows):
                return page.url
        base = statement.folder(self.cik, accession)
        document = self.documents.get(accession)
        return f"{base}/{document}" if document else f"{base}/{accession}-index.htm"

    def _part(self, label: str, fact: F.Fact, tag: str) -> dict:
        return {
            "label": label,
            "value": fact.value,
            "tag": tag,
            "accession": fact.accession,
            "form": fact.form,
            "filed": fact.filed,
            "start": fact.start and fact.start.isoformat(),
            "end": fact.end.isoformat(),
            "url": self.link(fact.accession, tag),
        }

    # ---- one line ----------------------------------------------------------------------------------------

    def _order(self, line: Line, pages: list[statement.Statement]) -> list[str]:
        """Exact meanings first. Among those, the tag this company prints on its statement comes first."""
        printed = self._tags_on(pages) or self.printed
        tags = list(line.tags)
        return sorted(tags, key=lambda t: (bool(line.tags[t]), t not in printed, tags.index(t)))

    def _versions(self, line: Line, tag: str, start, end, found: list[F.Fact]) -> list[F.Fact]:
        """Every different value filed for this line and period, oldest first."""
        if not line.tags.get(tag):  # an older report may use another tag with the same meaning
            others = [
                f
                for t, note in line.tags.items()
                if t != tag and not note
                for f in self.facts.find(t, start, end)
                if f.filed < found[0].filed
            ]
            found = sorted(others, key=lambda f: f.filed) + found
        out: list[F.Fact] = []
        for f in found:
            if not out or not F.same(out[-1].value, f.value):
                out.append(f)
        return out

    def _reported(self, line: Line, tag: str, start, end, page=None, report=None) -> Figure | None:
        found = self.facts.find(tag, start, end)
        if not found:
            return None
        printed = [
            v for r in (page.rows if page else ()) if r.tag == tag and not r.part for v in r.values if v is not None
        ]
        # One filing can give a tag twice, with a rounded or a different number in a note. The printed one wins.
        right = {f.accession for f in found if any(F.same(abs(f.value), abs(v)) for v in printed)}
        found = [f for f in found if f.accession not in right or any(F.same(abs(f.value), abs(v)) for v in printed)]
        alike = [f for f in reversed(found) if F.same(f.value, found[-1].value)]
        own = report.accession if report else ""
        f = max(
            alike,
            key=lambda f: (
                len(str(abs(f.value)).rstrip("0.")),  # the least rounded one,
                f.accession == own,  # then the one from this period's own report,
                f.form.split("/")[0] in F.ANNUAL + F.QUARTERLY,
            ),
        )  # then the newest report
        versions = self._versions(line, tag, start, end, found)
        sizes = [abs(a.value / b.value) for a, b in zip(versions, versions[1:], strict=False) if a.value and b.value]
        if any(F.same(x * y, 1.0) for x in sizes for y in (1e3, 1e6, 1e-3, 1e-6)):
            seen = [{"label": f"{v.form} of {v.filed}", "value": v.value} for v in versions]
            return Figure(
                "unconfirmed",
                why="Two filings report this figure at different scales (a factor of 1,000 or more). One "
                "of them uses the wrong unit, so no figure is shown",
                closest=seen,
                tag=tag,
                end=f.end.isoformat(),
                accession=f.accession,
                form=f.form,
                filed=f.filed,
                url=self.link(f.accession, tag),
            )
        changes = []
        if len(versions) > 1:
            for v in versions:
                changes.append(self._part("", v, tag))
        why = line.tags[tag]
        if changes and not line.adds_up:
            why = (why + ". " if why else "") + "Per-share figures are often restated after a share split"
        elif changes and self.facts.currency in ("TRY", "ARS"):
            why = (why + ". " if why else "") + (
                "Under hyperinflation accounting, earlier years are restated in current purchasing power. "
                "This is not a correction"
            )
        return Figure(
            "reported",
            f.value,
            why,
            tag,
            f.accession,
            f.form,
            f.filed,
            f.start and f.start.isoformat(),
            f.end.isoformat(),
            self.link(f.accession, tag),
            changes=changes,
        )

    def _subtracted(self, line: Line, tag: str, q: F.Period) -> Figure | None:
        """A quarter worked out from totals since the start of the year, all as known on the day of that report."""
        if not (q.before and q.report and line.adds_up):
            return None
        day = q.report.filed
        total = self.facts.find(tag, q.year_start, q.end, by=day)
        earlier = self.facts.find(tag, q.year_start, q.before.end, by=day)
        if not total:
            return None
        whole = "Full year" if q.number == 4 else f"First {q.number} quarters"
        if earlier:
            minus = [(f"First {q.number - 1} quarters" if q.number > 2 else "First quarter", earlier[-1])]
            spans = [(q.year_start, q.before.end)]
        else:
            minus, spans, p = [], [], q.before
            while p:
                one = self.facts.find(tag, p.start, p.end, by=day)
                if not one:
                    return None
                minus.insert(0, (f"Quarter {p.number}", one[-1]))
                spans.append((p.start, p.end))
                p = p.before
        parts = [self._part(whole, total[-1], tag)] + [self._part(n, f, tag) for n, f in minus]
        formula = " - ".join([whole.lower()] + [n.lower() for n, _ in minus])
        value = total[-1].value - sum(f.value for _, f in minus)
        base = {
            "tag": tag,
            "start": q.start.isoformat(),
            "end": q.end.isoformat(),
            "formula": formula,
            "parts": parts,
            "accession": q.report.accession,
            "form": q.report.form,
            "filed": q.report.filed,
            "url": self.link(q.report.accession, tag),
        }
        used = {f.accession for _, f in minus}
        moved = any(
            not F.same(f.value, m.value)
            for (s, e), (_, m) in zip(spans, reversed(minus), strict=True)
            for f in self.facts.find(tag, s, e)
            if f.filed > day or f.accession in used
        )
        if moved:
            return Figure(
                "unconfirmed",
                why="The company later revised the earlier quarters. Subtracting them from "
                "this total could mix two versions, so no figure is shown.",
                **base,
            )
        if line.key == "revenue" and value < 0:
            return Figure(
                "unconfirmed",
                why="The subtraction gives negative revenue, so the filed totals are inconsistent. No figure is shown.",
                **base,
            )
        why = (
            "Companies do not file a separate fourth-quarter report"
            if q.number == 4
            else "The report presents only the year-to-date total"
        )
        latest = self.facts.find(tag, q.year_start, q.end)[-1]
        if not F.same(latest.value, total[-1].value):
            why += ". Based on the totals as first filed. The company later revised the longer one"
        return Figure("calculated", value, (line.tags[tag] + ". " if line.tags[tag] else "") + why, **base)

    def figure(self, line: Line, p: F.Period, check: bool = True) -> Figure:
        pages = self.pages(p) if check else self._pages.get(p.report.accession, []) if p.report else []
        page = statement.pick(pages, line.statement)
        if page and page.odd_scale:
            return self._wrong_scale(line, p, page)
        if line is DEBT:
            return self._debt(p, pages)
        if line.key == "short_term_investments":
            added = self._savings(line, p, pages)
            if added:
                return added
        start = None if line.statement == "balance" else p.start
        days = None if start is None else p.days
        doubt = None
        for tag in self._order(line, pages):
            found = self._reported(line, tag, start, p.end, page, p.report)
            if found is None and p.kind == "quarter" and start:
                found = self._subtracted(line, tag, p)
            if found is None:
                continue
            found = self._against_total(line, found, page, p, days)
            if line.key == "net_income":
                found = self._owners_part(found, page, p, days)
            reason = self._doubt(line, found, page, p, days)
            if not reason:
                return found
            doubt = doubt or reason
        return doubt or self._gap(line, p, page, days, check)

    def _wrong_scale(self, line: Line, p: F.Period, page) -> Figure:
        days = None if line.statement == "balance" else p.days
        seen = [
            {"label": r.label, "value": v}
            for r, v in self._row_values(page, p, days)
            if (r.tag in line.tags or line.looks.search(r.label)) and not line.skips.search(r.label)
        ]
        return Figure(
            "unconfirmed",
            why=f"In this filing the {NAMES[line.statement]} differs in scale from another "
            "statement (a factor of 1,000 or more). The company applied the wrong unit to one of them, so "
            "no figure is shown.",
            closest=seen[:5],
            url=page.url,
            end=p.end.isoformat(),
            accession=p.report.accession,
            form=p.report.form,
            filed=p.report.filed,
        )

    def _row_values(self, page, p: F.Period, days):
        """The printed lines of one statement with their value for this period."""
        column = page.column(p.end.isoformat(), days, self.facts.currency) if page else None
        if column is None:
            return []
        return [(r, r.values[column]) for r in page.rows if column < len(r.values) and r.values[column] is not None]

    def _doubt(self, line: Line, found: Figure, page, p: F.Period, days) -> Figure | None:
        """Compare a filed number with the printed statement. Return the doubt, or nothing if it is fine."""
        if found.state not in KNOWN or found.tag == "":
            return None
        rows = self._row_values(page, p, days)
        printed = any(r.tag == found.tag or (v and F.same(abs(v), abs(found.value))) for r, v in rows if not r.part)
        alike = [(r, v) for r, v in rows if line.looks.search(r.label) and not line.skips.search(r.label) and v]
        unread = page is None and p.report and self._pages.get(p.report.accession)  # the others opened, this one not
        in_parts = not printed and self._adds_up(found.value, alike)
        why = ""
        if line.cost and found.value < 0:
            why = "This expense was filed with a negative sign, which is inconsistent with its definition."
        elif (
            found.state == "reported"
            and p.report
            and found.accession == p.report.accession
            and self._two_values(found, rows)
        ):
            why = "The filing contains two different figures for this line item."
        elif page is None and not found.value and line.on_statement:
            why = "A zero was filed, but no statement is available to verify it. It may be a partial amount."
        elif rows and not printed and not in_parts and line.on_statement and (alike or line.key == "revenue"):
            name = NAMES[line.statement]
            why = f"This figure appears only in the notes, not on the {name}. It may be a partial amount."
        elif unread and (not found.value or not line.on_statement and line.statement == "income"):
            why = f"The tool could not open the {NAMES[line.statement]} of this filing to verify it, so this may be a partial amount."
        elif rows and not printed and line.key == "interest_expense" and any(abs(v) > found.value for _, v in alike):
            why = f"The figure in the notes is below the one on the {NAMES[line.statement]}, so it may be a partial amount."
        if why:
            return Figure(
                "unconfirmed",
                why=why,
                accession=found.accession,
                form=found.form,
                filed=found.filed,
                url=found.url,
                end=found.end,
                closest=[
                    *({"label": r.label, "value": v} for r, v in alike[:4]),
                    {"label": f"Filed as {found.tag}", "value": found.value},
                ],
            )
        if unread and found.state == "reported":
            found.why = ". ".join(
                x
                for x in (
                    found.why,
                    f"From the company's data. The SEC could not deliver the "
                    f"{NAMES[line.statement]} page, so the figure is not verified against it",
                )
                if x
            )
        if in_parts:
            lines = " + ".join(r.label for r, _ in alike)
            text = f"The {NAMES[line.statement]} presents it as components that sum to this figure: {lines}"
            found.why = ". ".join(x for x in (found.why, text) if x)
        elif rows and not printed and found.state == "reported" and not found.changes:
            found.why = ". ".join(
                x for x in (found.why, f"Taken from the notes. It is not presented on the {NAMES[line.statement]}") if x
            )
        return None

    @staticmethod
    def _adds_up(value: float, alike) -> bool:
        """Every line that looks like this number, added together, gives exactly the filed total."""
        amounts = [v for _, v in alike]
        same_sign = all(v > 0 for v in amounts) or all(v < 0 for v in amounts)
        return len(amounts) > 1 and same_sign and abs(sum(amounts)) == abs(value)

    @staticmethod
    def _two_values(found: Figure, rows) -> bool:
        """The statement prints this very tag with another value. A plain factor of 1,000 is only a unit."""
        printed = [abs(v) for r, v in rows if r.tag == found.tag and not r.part and v]
        value = abs(found.value or 0)
        return bool(printed and value) and not any(
            F.same(v * x, value) for v in printed for x in (1, 1e3, 1e6, 1e-3, 1e-6)
        )

    def _owners_part(self, found: Figure, page, p: F.Period, days) -> Figure:
        """When outsiders own part of a subsidiary, the statement prints the whole profit, their part and the owners'.
        If the tag gave us the whole, use the printed line that equals whole minus their part."""
        rows = [(r, v) for r, v in self._row_values(page, p, days) if not r.part]
        for theirs, n in rows:
            if (
                found.tag in OWNERS
                or not n
                or not re.search(r"^(Net|Profit).*(Noncontrolling|NonControlling|Minority)", theirs.tag)
            ):
                continue
            for r, v in rows:
                if (
                    r.tag != found.tag
                    and v != found.value
                    and r is not theirs
                    and found.state == "reported"
                    and min(abs(v - found.value - n), abs(v - found.value + n)) <= abs(n) * 0.002
                    and rows.index((r, v)) > rows.index((theirs, n)) - 3
                    and not re.search("comprehensive", r.label, re.I)
                ):
                    if WHOLE.search(r.tag):
                        continue
                    versions = []
                    for f in self.facts.find(r.tag, p.start, p.end):
                        if not versions or not F.same(versions[-1].value, f.value):
                            versions.append(f)
                    changes = [self._part("", f, r.tag) for f in versions] if len(versions) > 1 else []
                    return replace(
                        found,
                        value=v,
                        tag=r.tag,
                        url=page.url,
                        accession=p.report.accession,
                        changes=changes,
                        form=p.report.form,
                        filed=p.report.filed,
                        why=f"Reported as: {r.label}. Noncontrolling interests are excluded",
                    )
        return found

    def _against_total(self, line: Line, found: Figure, page, p: F.Period, days) -> Figure:
        """If the statement prints a total under a tag we do not know, our number may be only a part of it."""
        column = page.column(p.end.isoformat(), days, self.facts.currency) if page else None
        if column is None or found.state != "reported":
            return found
        for r in page.rows:
            value = r.values[column] if column < len(r.values) else None
            if (
                value is not None
                and not r.part
                and r.tag not in line.tags
                and line.totals.search(r.label)
                and not F.same(value, found.value)
                and abs(value) > abs(found.value)
            ):
                return Figure(
                    "unconfirmed",
                    why=f"The {NAMES[line.statement]} presents a larger total under a name that cannot be matched with certainty.",
                    url=page.url,
                    accession=p.report.accession,
                    form=p.report.form,
                    filed=p.report.filed,
                    end=p.end.isoformat(),
                    closest=[
                        {"label": r.label, "value": value},
                        {"label": f"Filed as {found.tag}", "value": found.value},
                    ],
                )
        return found

    def _gap(self, line: Line, p: F.Period, page, days, check: bool) -> Figure:
        """No number. Say which kind of nothing it is."""
        base = {"end": p.end.isoformat()}
        if p.report:
            base |= {
                "accession": p.report.accession,
                "form": p.report.form,
                "filed": p.report.filed,
                "url": page.url if page else self.link(p.report.accession),
            }
        if p.number == 4 and line.statement != "balance":
            if not line.adds_up:
                return Figure(
                    "not_reported",
                    why="Companies do not file a separate fourth-quarter report, and this "
                    "figure cannot be derived by subtraction.",
                    **base,
                )
        if page is None:
            why = (
                "The filing has not been checked yet."
                if p.report and not check
                else "This period precedes the company's first structured filing, so no page is available to verify."
                if not p.report
                else f"The tool could not read the {NAMES[line.statement]} of this filing. "
                "It may not be available as structured data, or it may belong to another company in the same filing."
            )
            return Figure("not_found", why=why, **base)
        column = page.column(p.end.isoformat(), days, self.facts.currency)
        if column is None and p.kind == "quarter" and days:
            column = page.column(p.end.isoformat(), (p.end - p.year_start).days + 1, self.facts.currency)
        name, closest, empty = NAMES[line.statement], [], False
        for r in page.rows:
            value = r.values[column] if column is not None and column < len(r.values) else None
            known = r.tag in line.tags
            if known or (line.looks.search(r.label) and not line.skips.search(r.label)):
                if value is not None:
                    closest.append({"label": r.label + (" (component)" if r.part else ""), "value": value})
                elif known:
                    empty = True
        same = {c["value"] for c in closest}
        exact = [
            r
            for r in page.rows
            if r.part
            and r.tag in line.tags
            and column is not None
            and column < len(r.values)
            and r.values[column] is not None
        ]
        if line.kind == "per_share" and len(same) == 1 and exact:
            return Figure(
                "reported",
                same.pop(),
                "Reported separately for each share class, with the same amount for all",
                tag=exact[0].tag,
                **base,
            )
        if closest:
            return Figure(
                "unconfirmed",
                why=f"The {name} contains a possible match, but not under a name that can be "
                "matched with certainty. Please refer to the filing.",
                closest=closest[:5],
                **base,
            )
        if empty:
            return Figure(
                "not_reported", why=f"The {name} includes this line item but shows no amount for this period.", **base
            )
        if column is None:
            return Figure("not_found", why=f"The {name} of this filing has no column that matches this period.", **base)
        return Figure(
            "not_reported",
            why=f"The {name} in this filing has no such line item, and the company filed no figure under this name.",
            **base,
        )

    def _debt(self, p: F.Period, pages) -> Figure:
        """Add up the debt lines printed on the balance sheet. One line we cannot name stops the sum."""
        page = statement.pick(pages, "balance")
        column = page.column(p.end.isoformat(), None, self.facts.currency) if page else None
        if column is None:
            return self._gap(DEBT, p, page, None, check=bool(pages))
        base = {
            "end": p.end.isoformat(),
            "accession": p.report.accession,
            "form": p.report.form,
            "filed": p.report.filed,
            "url": page.url,
        }
        tags = [r.tag for r in page.rows]
        assets = tags.index("Assets") if "Assets" in tags else -1
        both = next(
            (i for i, t in enumerate(tags) if t in ("LiabilitiesAndStockholdersEquity", "EquityAndLiabilities")),
            len(tags),
        )
        rows = page.rows[assets + 1 : both] if both > assets else page.rows[:both]
        known, odd = {}, []
        for r in rows:
            value = r.values[column] if column < len(r.values) else None
            if not value:
                continue
            if r.part:
                continue
            named = bool(DEBT.looks.search(r.label)) and not DEBT.skips.search(r.label)
            tagged = r.standard and DEBT_TAG.search(r.tag) and not NOT_DEBT_TAG.search(r.tag)
            if tagged and (DEBT.looks.search(r.label) or not re.search(r"liabilit|payables|lease", r.label, re.I)):
                known.setdefault(r.tag, (r.label, value))
            elif named and not r.standard and PLAIN_DEBT.search(r.label):
                known.setdefault(r.tag, (r.label, value))
            elif named or tagged:
                odd.append((r.label, value))
        for r, value in self._row_values(page, p, None):  # lines for one part of the company, often printed last
            if (
                r.part
                and value
                and r.tag not in known
                and "Receivable" not in r.tag
                and re.search(r"^(?!.*affiliat).*(payable|borrowing|debt|notes)", r.label, re.I)
                and DEBT.looks.search(r.label)
                and not DEBT.skips.search(r.label)
            ):
                odd.append((r.label + " (component)", value))
        seen = [{"label": n, "value": v} for n, v in [*known.values(), *odd]]
        if odd:
            return Figure(
                "unconfirmed",
                why="At least one borrowing cannot be classified with certainty, so no total is calculated.",
                closest=seen[:8],
                **base,
            )
        if not known:
            notes = [f for t in DEBT_IN_NOTES for f in self.facts.find(t, None, p.end)[-1:] if f.value]
            if notes:
                return Figure(
                    "unconfirmed",
                    why="The balance sheet presents no borrowings, but the notes disclose debt.",
                    closest=[{"label": "In the notes", "value": f.value} for f in notes[:3]],
                    **base,
                )
            return Figure("not_reported", why="The balance sheet in this filing presents no borrowings.", **base)
        out = self._sum(known, "Borrowings presented on the balance sheet", p, page.url)
        if any("Lease" in x["tag"] for x in out.parts) or "Lease" in out.tag:
            out.why = ". ".join(
                x
                for x in (
                    out.why,
                    "Includes some lease liabilities, because the company presents them in one line item",
                )
                if x
            )
        return out

    def _savings(self, line: Line, p: F.Period, pages) -> Figure | None:
        """Short-term investments can stand on two lines. Add them, if both have a name we know."""
        page = statement.pick(pages, "balance")
        column = page.column(p.end.isoformat(), None, self.facts.currency) if page else None
        tags = [r.tag for r in page.rows] if page else []
        last = next((tags.index(t) for t in ("AssetsCurrent", "CurrentAssets") if t in tags), None)
        if column is None or last is None:
            return None
        rows = {
            r.tag: (r.label, r.values[column])
            for r in page.rows[:last]
            if (r.tag in line.tags or r.tag == "MarketableSecurities") and column < len(r.values) and r.values[column]
        }
        odd = [
            (r.label, v)
            for r, v in self._row_values(page, p, None)
            if r in page.rows[:last]
            and r.tag not in rows
            and v
            and line.looks.search(r.label)
            and not line.skips.search(r.label)
        ]
        if odd and rows:
            return Figure(
                "unconfirmed",
                why="The balance sheet has several line items that may be short-term investments. "
                "Not all can be classified with certainty, so no total is calculated.",
                url=page.url,
                end=p.end.isoformat(),
                accession=p.report.accession,
                form=p.report.form,
                filed=p.report.filed,
                closest=[{"label": n, "value": v} for n, v in [*rows.values(), *odd]],
            )
        if len(rows) < 2 and "MarketableSecurities" not in rows:
            return None
        return self._sum(rows, "Short-term investments presented on the balance sheet", p, page.url)

    def _sum(self, rows: dict[str, tuple[str, float]], what: str, p: F.Period, url: str) -> Figure:
        """Add lines from one balance sheet. With one line there is nothing to add, so it is simply reported."""
        base = {
            "end": p.end.isoformat(),
            "accession": p.report.accession,
            "form": p.report.form,
            "filed": p.report.filed,
            "url": url,
        }
        parts = [{"label": n, "value": v, "tag": t, **base} for t, (n, v) in _without_subtotals(rows).items()]
        if len(parts) == 1:
            return Figure("reported", parts[0]["value"], tag=parts[0]["tag"], **base)
        return Figure(
            "calculated",
            sum(x["value"] for x in parts),
            what + ", added",
            tag=parts[0]["tag"],
            formula=" + ".join(x["label"] for x in parts),
            parts=parts,
            **base,
        )

    # ---- ratios and tables -------------------------------------------------------------------------------

    def _year_before(self, p: F.Period) -> F.Period | None:
        periods = self.facts.years if p.kind == "year" else self.facts.quarters
        target = p.end - timedelta(days=365)
        return next((x for x in periods if abs((x.end - target).days) <= 10 and abs(x.days - p.days) <= 10), None)

    def ratio(self, r: Ratio, p: F.Period, figures: dict[str, Figure], check: bool) -> Figure:
        out = Figure("not_shown", end=p.end.isoformat(), formula=r.formula)
        if r.not_for_banks and self.bank:
            out.why = "Not meaningful for banks and brokers, because borrowing is part of their operations."
            return out
        if p.kind == "quarter" and not r.quarters:
            out.why = "Calculated for full years only."
            return out
        values, notes = [], []
        for key in r.terms:
            if key in EARLIER:
                before = self._year_before(p)
                same_line, label = EARLIER[key]
                if before:  # the exact date, so nobody has to count back
                    label = f"{BY_KEY[same_line].label}, {before.end.day} {before.end:%b %Y}"
                f = (
                    self.figure(BY_KEY[same_line], before, check)
                    if before
                    else Figure("not_found", why="No comparable prior-year period is available.")
                )
            else:
                f, label = figures[key], BY_KEY[key].label
            part = {
                "label": label,
                "value": f.value,
                "state": f.state,
                "line": key,
                "end": f.end,
                "tag": f.tag,
                "accession": f.accession,
                "form": f.form,
                "filed": f.filed,
                "url": f.url,
            }
            out.parts.append(part)
            if f.state in KNOWN:
                values.append(f.value)
                if f.changes:
                    notes.append(f"{label} was revised in a later filing. The latest figure is used")
            elif f.state == "not_reported" and key in r.zero_if_none:
                part["value"], part["state"] = 0, "zero"
                values.append(0)
                notes.append(f"{label}: no such line item, taken as zero")
            else:
                rank = ("not_shown", "not_reported", "unconfirmed", "not_found")
                out.state = max(out.state, f.state, key=rank.index) if out.why else f.state
                out.why = out.why or f"Requires {label[0].lower() + label[1:]}. {f.why}"
        if out.why:
            return out
        out.value = r.compute(*values)
        if out.value is None:
            out.why = r.empty_when
            return out
        out.state, out.why = "calculated", ". ".join(notes)
        return out

    def column(self, p: F.Period, check: bool = True) -> dict:
        """Every line and ratio for one period."""
        figures = {x.key: self.figure(x, p, check) for x in LINES}
        profit, eps = figures["net_income"], figures["eps_diluted"]
        if (profit.value or 0) < 0 < (eps.value or 0):
            figures["eps_diluted"] = replace(
                eps,
                state="unconfirmed",
                value=None,
                changes=[],
                closest=[{"label": f"Filed as {eps.tag}", "value": eps.value}],
                why="The company reported a net loss but filed this figure "
                "as positive. This appears to be a filing error.",
            )
        ratios = {r.key: self.ratio(r, p, figures, check) for r in RATIOS}
        shown = {k: f.as_dict() for k, f in {**figures, **ratios}.items()}
        for x in LINES:
            # A sum such as debt has parts with different names, so one official text would not describe it.
            if x.key != "debt" and shown[x.key]["state"] in KNOWN and (text := self.definition(shown[x.key])):
                shown[x.key]["definition"] = text
        return {
            "id": p.id,
            "name": F.when(p.start, p.end),
            "kind": p.kind,
            "start": p.start.isoformat(),
            "end": p.end.isoformat(),
            "days": p.days,
            "number": p.number,
            "short": p.kind == "year" and p.days < 340,
            "checked": bool(self.pages(p)) if check else False,
            "figures": shown,
        }

    def prefetch(self, periods: list[F.Period]) -> None:
        """Get the statement pages of several filings at the same time, to save waiting."""
        need = {p.report.accession: p for p in periods if p.report and p.report.accession not in self._pages}
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(self.pages, need.values()))

    def table(self, kind: str, count: int | None = None, check: bool = True) -> list[dict]:
        """Newest first. The year before each period is checked too, because growth needs it."""
        chosen = self.periods(kind)[:count]
        if check:
            self.prefetch([q for p in chosen for q in (p, self._year_before(p)) if q])
        return [self.column(p, check) for p in chosen]

    def periods(self, kind: str) -> list[F.Period]:
        """Newest first."""
        return list(reversed(self.facts.years if kind == "year" else self.facts.quarters))

    def outdated(self) -> str:
        """Say it when the company filed a newer yearly report whose numbers we do not have."""
        last = max((y.end for y in self.facts.years), default=None)
        if not self.newest_report or (last and date.fromisoformat(self.newest_report) - last < timedelta(days=100)):
            return ""
        day = date.fromisoformat(self.newest_report)
        return (
            f"The company filed an annual report for the year ended {day.day} {day:%b %Y}, but its figures are not "
            "available as structured data under this registrant. The figures shown are for earlier periods."
        )

    def definition(self, figure: dict) -> dict | None:
        """The official definition of a filed number, from the dictionary of its accounting rules."""
        tags = [figure.get("tag"), *(p.get("tag") for p in figure.get("parts", []))]
        found = next((self.dictionary[t] for t in tags if t and self.dictionary.get(t, {}).get("text")), None)
        if not found:
            return None
        ifrs = found["book"] == "ifrs-full"
        return {
            "label": found["label"],
            "text": found["text"],
            "source": "IFRS Accounting Taxonomy" if ifrs else "US GAAP Taxonomy (FASB)",
        }

    def saved_note(self) -> str:
        """Said when the SEC does not answer: these are saved numbers, and this is how old they are."""
        if not self.offline:
            return ""
        when = datetime.fromtimestamp(self.checked)
        hours = int((time.time() - self.checked) // 3600)
        ago = (
            "less than an hour ago"
            if hours < 1
            else _count(hours, "hour")
            if hours < 48
            else _count(hours // 24, "day")
        )
        return (
            f"The SEC cannot be reached. Showing data saved on {when.day} {when:%b %Y at %H:%M}, {ago}. "
            "Later filings are not included, and filings not opened before are missing or not verified."
        )

    def _with_link(self, filing: dict | None) -> dict | None:
        return filing and {**filing, "url": self.link(filing["accession"])}

    def about(self) -> dict:
        last = max((r.end for r in self.facts.reports), default=None)
        newest = max(self.facts.reports, key=lambda r: r.filed, default=None)
        return {
            "cik": self.cik,
            "name": self.name,
            "ticker": self.tickers[0] if self.tickers else "",
            "exchange": self.exchanges[0] if self.exchanges else "",
            "industry": self.industry,
            "bank": self.bank,
            "currency": self.facts.currency,
            "last": last and last.isoformat(),
            "outdated": self.outdated(),
            "offline": self.saved_note(),
            "checked": datetime.fromtimestamp(self.checked).isoformat(timespec="minutes"),
            "last_filing": self._with_link(self.last_filing),
            "tickers": self.tickers,
            "filings": [self._with_link(f) for f in self.latest_filings],
            "new_report": self.new_report
            and {
                **self._with_link(self.new_report),
                "added": any(r.accession == self.new_report["accession"] for r in self.facts.reports),
            },
            "newest": newest
            and {
                "form": newest.form,
                "name": filings.plain(newest.form),
                "filed": newest.filed,
                "url": self.link(newest.accession),
            },
            "years": len(self.facts.years),
            "quarters": len(self.facts.quarters),
            "us": any(r.form.startswith("10-") for r in self.facts.reports[-4:]),
            "home": f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={self.cik}&type=&dateb=&owner=exclude",
        }


def _count(number: int, word: str) -> str:
    return f"{number} {word}{'' if number == 1 else 's'} ago"


def _start(end: date, months: int, ends: list[date]) -> date:
    """The page says "9 months to 30 September". Use the exact first day if we know where the period before ended."""
    year, month = divmod(end.year * 12 + end.month - 1 - months, 12)
    last = date(year + (month + 1) // 12, (month + 1) % 12 + 1, 1) - timedelta(days=1)
    guess = last if end.day > 25 else date(year, month + 1, end.day)
    return min(
        (e for e in ends if abs((e - guess).days) <= 10), key=lambda e: abs((e - guess).days), default=guess
    ) + timedelta(days=1)


def _tax_reversed(page: statement.Statement, tax: statement.Row) -> bool | None:
    """Is tax printed as a minus? Check with the page itself: profit before tax, less tax, must give the profit."""
    after = [
        r
        for r in page.rows
        if not r.part
        and r.tag
        in (
            "ProfitLoss",
            "NetIncomeLoss",
            "ProfitLossFromContinuingOperations",
            "IncomeLossFromContinuingOperations",
            "IncomeLossFromContinuingOperationsIncludingPortionAttributableToNoncontrollingInterest",
        )
    ]
    for before in (r for r in page.rows if r.tag in BY_KEY["pretax_income"].tags and not r.part):
        for b, t, a in (
            (b, t, r.values[i])
            for r in after
            for i, (b, t) in enumerate(zip(before.values, tax.values, strict=False))
            if i < len(r.values)
        ):
            if None not in (b, t, a) and t and F.same(b - t, a) != F.same(b + t, a):
                return F.same(b + t, a)
    return None


def _without_subtotals(rows: dict[str, tuple[str, float]]) -> dict[str, tuple[str, float]]:
    """Some balance sheets print the parts and also their total. Keep the total, drop its parts."""
    kept = dict(rows)
    for tag, (_, value) in sorted(rows.items(), key=lambda x: -abs(x[1][1])):
        if tag not in kept:
            continue
        others = [t for t in kept if t != tag]
        for size in range(2, min(len(others), 6) + 1):
            hit = next(
                (
                    c
                    for c in itertools.combinations(others, size)
                    if abs(sum(kept[t][1] for t in c) - value) <= abs(value) * 1e-4
                ),
                None,
            )
            if hit:
                for t in hit:
                    del kept[t]
                break
    return kept
