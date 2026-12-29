import pytest

from filing_comps import finder
from filing_comps.report import parse_number


@pytest.mark.parametrize("text,value", [
    ("1,234.5", 1234.5), ("$ 9.61", 9.61), ("(1,234)", -1234), ("$(0.45)", -0.45), ("—", 0), ("$—", 0), ("-5", -5),
    (".5", 0.5), ("", None), (None, None), ("n/a", None), ("Note 7", None), ("1,2.3.4", None),
])
def test_parse_number(text, value):
    assert parse_number(text) == value


def test_pages_columns_and_split_cells(small_report):
    income = next(t for t in small_report.tables if "STATEMENTS OF INCOME" in " ".join(t.heading))
    assert income.page == 3
    assert income.columns == {"A": "2025", "B": "2024"}
    assert {k: c.text for k, c in income.rows[0].cells.items()} == {"A": "$1,000", "B": "$800"}


def test_finder_prefers_statements_to_commentary(small_report):
    found = finder.find(small_report)
    assert {k: [t.page for t in f.tables] for k, f in found.items()} == {"income": [3], "balance": [4], "cashflow": [5]}


def test_model_input_has_no_answers_in_it(small_report):
    for f in finder.find(small_report).values():
        text = finder.render(f)
        assert "us-gaap" not in text and "ix:" not in text and "Revenues" not in text
        assert not any(fact.anchor in text for t in f.tables for facts in t.facts.values() for fact in facts)


def test_negative_brackets_survive(small_report):
    assert "Purchases of property and equipment | $(80) | $(70)" in finder.render(finder.find(small_report)["cashflow"])
