"""Run on the real reports when they have been downloaded. Skipped on a fresh clone."""

import json

import pytest

from filing_comps import answer_key, pipeline, sec
from filing_comps.companies import COMPANIES

HAVE = [c for c in COMPANIES if (sec.RAW / c.ticker / "report.htm").exists()]


@pytest.mark.skipif(not HAVE, reason="run filing-comps fetch first")
@pytest.mark.parametrize("company", HAVE, ids=lambda c: c.ticker)
def test_pages_and_answer_key(company):
    p = pipeline.prepare(company)
    for name, f in p.found.items():
        true_tables = {t.id for t in answer_key.statement_tables(p.report, name)}
        assert true_tables <= {t.id for t in f.tables}, f"{name} not found"
    facts = json.loads((sec.RAW / company.ticker / "companyfacts.json").read_text())
    agree, total, _ = answer_key.cross_check(answer_key.build(p.report), facts, p.filing.accession)
    assert total >= 38 and agree >= total - 1  # Adobe rounds one share count on the statement
