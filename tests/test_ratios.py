import re

import openpyxl
import pytest

from filing_comps import ratios, sec, workbook

V = {"revenue": 1000.0, "cost_of_revenue": 600.0, "gross_profit": None, "operating_income": 200.0,
     "interest_expense": 10.0, "pretax_income": 190.0, "income_tax": 38.0, "net_income": 152.0, "cash": 50.0,
     "inventory": 60.0, "current_assets": 300.0, "current_liabilities": 200.0, "long_term_debt": 250.0,
     "short_term_debt": 50.0, "equity": 400.0, "operating_cash_flow": 230.0, "capex": 80.0,
     "depreciation_amortization": 50.0, "stock_compensation": 20.0, "dividends_paid": 30.0, "buybacks": None,
     "other_amortization": 10.0, "short_term_investments": 25.0}
EXPECTED = {"growth": 0.25, "gross_margin": 0.4, "operating_margin": 0.2, "net_margin": 0.152, "ebitda": 260,
            "fcf": 150, "fcf_margin": 0.15, "roe": 0.38, "roic": 160 / 625, "current_ratio": 1.5, "net_debt": 225,
            "leverage": 225 / 260, "coverage": 20, "inventory_days": 36.5, "payout": 0.2, "sbc_share": 0.02}


def test_against_hand_calculation():
    got = ratios.compute(V, {"revenue": 800.0})
    assert set(got) == set(EXPECTED)
    for key, value in EXPECTED.items():
        assert got[key] == pytest.approx(value), key


def test_no_answer_rather_than_a_misleading_one():
    assert ratios.compute({**V, "equity": -100.0})["roe"] is None  # negative equity
    assert ratios.compute({**V, "revenue": None})["net_margin"] is None
    assert ratios.compute(V)["growth"] is None
    assert ratios.compute({**V, "income_tax": -40.0})["roic"] is None  # a tax gain, as at Qualcomm in 2026
    assert ratios.compute({**V, "operating_income": -5.0})["coverage"] is None


def test_lines_that_are_not_printed_count_as_zero():
    got = ratios.compute({**V, "other_amortization": None, "short_term_investments": None})
    assert got["ebitda"] == 250 and got["net_debt"] == 250


def test_excel_formulas_agree_with_python():
    names = {**V, "revenue_prior": 800.0, "ebitda": 260, "net_debt": 225}
    excel = {"IF": lambda c, a, b: a if c else b, "ISNUMBER": lambda x: x is not None,
             "SUM": lambda *xs: sum(x or 0 for x in xs)}
    for key, formula in workbook.FORMULAS.items():
        code = re.sub(r"\{(\w+)\}", r"v['\1']", formula)
        assert eval(code, excel, {"v": names}) == pytest.approx(EXPECTED[key]), key


@pytest.mark.parametrize("change,key", [({"equity": -100.0}, "roe"), ({"pretax_income": -5.0}, "roic"),
                                        ({"income_tax": -40.0}, "roic"),
                                        ({"operating_income": -5.0}, "coverage"),
                                        ({"operating_income": -90.0}, "leverage"), ({"capex": 500.0}, "payout")])
def test_excel_also_refuses_misleading_ratios(change, key):
    v = {**V, **change}
    v |= {k: ratios.compute(v)[k] for k in ("ebitda", "net_debt")}
    excel = {"IF": lambda c, a, b: a if c else b, "SUM": lambda *xs: sum(x or 0 for x in xs)}
    code = re.sub(r"\{(\w+)\}", r"v['\1']", workbook.FORMULAS[key])
    assert eval(code, excel, {"v": v}) == "n.m."
    assert ratios.compute(v)[key] is None


def test_downloaded_workbook_has_results_saved_beside_its_formulas():
    """Mail and phone previews do not calculate, so a missing result would be shown as zero."""
    path = sec.ROOT / "web" / "public" / "filing-comps.xlsx"
    formulas, results = openpyxl.load_workbook(path), openpyxl.load_workbook(path, data_only=True)
    count = 0
    for ws in formulas:
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and cell.value.startswith("=") and "ISNUMBER" not in cell.value[:14]:
                    count += 1
                    assert results[ws.title][cell.coordinate].value is not None, (ws.title, cell.coordinate)
    assert count > 500
