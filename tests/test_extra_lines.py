"""Figures typed by hand from the filings on sec.gov, so a change in the rules cannot pass unseen."""

import pytest

from filing_comps import extra_lines, pipeline, sec
from filing_comps.companies import BY_TICKER


def test_adds_matching_lines_and_skips_the_others(small_report):
    from filing_comps import baseline, finder

    found = finder.find(small_report)
    rows = found["cashflow"].tables[0].rows
    rows[2].label, rows[3].label = "Amortization of intangibles", "Amortization of deferred commissions"
    got = extra_lines.read(found, {n: baseline.answer(n, f) for n, f in found.items()})
    assert got[("other_amortization", "current")].value == 230e6
    assert ("short_term_investments", "current") not in got


@pytest.mark.skipif(not (sec.RAW / "AMD" / "report.htm").exists(), reason="run filing-comps fetch first")
@pytest.mark.parametrize("ticker,key,millions", [
    ("AMD", "other_amortization", 2254), ("INTC", "other_amortization", 949), ("KDP", "other_amortization", 138 + 160),
    ("HD", "other_amortization", 607), ("ORCL", "other_amortization", 1671), ("CRM", "other_amortization", None),
    ("PEP", "other_amortization", None), ("NVDA", "short_term_investments", 51951),
    ("KO", "short_term_investments", 3602 + 1934), ("MNST", "short_term_investments", 677.084),
    ("WMT", "short_term_investments", None),
])
def test_against_the_filings(ticker, key, millions):
    line = pipeline.prepare(BY_TICKER[ticker]).extras.get((key, "current"))
    assert (line and line.value / 1e6) == (millions and pytest.approx(millions))
