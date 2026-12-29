"""The PDF part. The first tests need nothing. The last ones need the Turkish reports (pdf fetch)."""

import json

import pypdfium2
import pytest

from filing_comps.finder import Found
from filing_comps.pdf import pages, ratios, reader, study
from filing_comps.pdf.turkish import fold, is_restated, parse_number, unit_of
from filing_comps.report import Cell, Row, Table


@pytest.mark.parametrize(("text", "value"), [
    ("1.234.567", 1234567), ("(1.234)", -1234), ("31,12", 31.12), ("0,050293", 0.050293), ("9,69 Kr", 9.69),
    ("1,234,567", 1234567), ("(13,730)", -13.73), ("-", 0), ("--", 0), ("85,60", 85.6), ("12", 12), ("Hasılat", None),
    (None, None), ("", None)])
def test_turkish_numbers(text, value):
    # "13,730" is 13.73 in a Turkish report, so the English reading needs two commas or a dot to win.
    assert parse_number(text) == value


def test_turkish_letters():
    assert fold("FAALİYET KÂRI  IŞIK") == "faaliyet kari isik"


def test_units_and_inflation():
    assert unit_of("(Tutarlar aksi belirtilmedikçe bin Türk Lirası (“TL”) olarak ifade edilmiştir)") == "thousands"
    assert unit_of("(Tüm tutarlar, aksi belirtilmedikçe Milyon TL olarak gösterilmiştir)") == "millions"
    assert unit_of("(Tutarlar Türk Lirası (TL) olarak ifade edilmiştir)") == "ones"
    assert is_restated("31 Aralık 2025 tarihi itibarıyla satın alma gücü esasına göre")
    assert not is_restated("31 Aralık 2025 tarihi itibarıyla")


def statement(name, lines):
    rows = [Row(f"P1R{i}", label, {c: Cell(v, "1,1,2,2,0") for c, v in zip("AB", cells, strict=False)})
            for i, (label, *cells) in enumerate(lines, 1)]
    heading = ["(Tutarlar bin Türk Lirası olarak ifade edilmiştir)"]
    return Found(name, [Table("P1", 1, heading, {"A": "2025", "B": "2024"}, rows)], 10)


def answer(**figures):
    return {"current_column": "A", "prior_column": "B", "units": "thousands",
            **{k: [{"row": r, "current": a, "prior": b} for r, a, b in v] for k, v in figures.items()}}


INCOME = statement("income", [
    ("Hasılat", "1.000", "900"), ("Vergi öncesi kar", "200", "100"), ("Dönem vergi gideri", "(30)", "(40)"),
    ("Ertelenmiş vergi geliri", "10", "-"), ("Dönem karı", "180", "60")])


def test_code_adds_the_parts_and_sets_the_sign():
    got = reader.readings("income", answer(income_tax=[("R3", "(30)", "(40)"), ("R4", "10", "-")]), INCOME)
    assert got[("income_tax", "current")].value == 20_000  # a cost of 20 thousand
    assert got[("income_tax", "prior")].value == 40_000
    assert [s.row for s in got[("income_tax", "current")].sources] == ["P1R3", "P1R4"]
    assert all(s.ok for s in got[("income_tax", "current")].sources)


def test_a_total_and_its_parts_are_not_added_together():
    income = statement("income", [("Vergi", "(484)", "434"), ("Vergi", "(1.139)", "(1.540)"),
                                  ("Vergi", "655", "1.974")])
    got = reader.readings("income", answer(income_tax=[("R1", "(484)", "434"), ("R2", "(1.139)", "(1.540)"),
                                                       ("R3", "655", "1.974")]), income)
    assert got[("income_tax", "current")].value == 484_000
    assert got[("income_tax", "prior")].value == -434_000
    assert [s.row for s in got[("income_tax", "current")].sources] == ["P1R1"]


def test_the_same_row_counts_once():
    got = reader.readings("income", answer(income_tax=[("R3", "(30)", "(40)")] * 2), INCOME)
    assert got[("income_tax", "current")].value == 30_000


def test_a_number_that_is_not_in_the_cell_is_not_ok():
    got = reader.readings("income", answer(revenue=[("R1", "1.001", "900")]), INCOME)
    assert not got[("revenue", "current")].sources[0].ok
    assert got[("revenue", "prior")].sources[0].ok


def test_rules_take_the_lines_below_an_empty_debt_heading():
    balance = statement("balance", [
        ("Dönen varlıklar", "5", "5"), ("Kısa vadeli borçlanmalar",), ("- Banka kredileri", "100", "80"),
        ("- Kiralama yükümlülükleri", "20", "10"), ("Ticari borçlar", "7", "7"),
        ("Uzun vadeli yükümlülükler", "9", "9")])
    got = reader.by_rules("balance", balance)
    assert [x["current"] for x in got["short_term_debt"]] == ["100", "20"]


def test_half_a_balance_sheet_is_noticed():
    empty = Found("income", [Table("P1", 1, [], {}, [])], 0)
    half = statement("balance", [("Dönen varlıklar", "5.000", "4.000"), ("Stoklar", "1.000", "900")])
    whole = statement("balance", [("Toplam varlıklar", "5.000", "4.000"), ("Toplam kaynaklar", "5.000", "4.000")])
    assert "balance" in pages.doubts({"income": empty, "cashflow": empty, "balance": half})
    assert "balance" not in pages.doubts({"income": empty, "cashflow": empty, "balance": whole})


def test_ebitda_and_cash_flow_after_leases():
    v = {"revenue": 100, "gross_profit": 40, "marketing_expenses": 10, "admin_expenses": 5, "rnd_expenses": None,
         "depreciation_amortization": 8, "operating_cash_flow": 30, "capex": 12, "lease_payments": 6}
    got = ratios.compute(v)
    assert got["ebitda"] == 33 and got["fcf"] == 12
    assert got["growth"] is None and got["net_debt"] is None


def test_a_scan_is_refused(tmp_path):
    pdf = pypdfium2.PdfDocument.new()
    for _ in range(3):
        pdf.new_page(595, 842)
    pdf.save(tmp_path / "scan.pdf")
    with pytest.raises(pages.CannotRead, match="is a scan"):
        pages.read(tmp_path / "scan.pdf")


def test_not_a_pdf(tmp_path):
    (tmp_path / "x.pdf").write_text("hello")
    with pytest.raises(pages.CannotRead, match="not a PDF"):
        pages.read(tmp_path / "x.pdf")


REPORTS = json.loads((study.DATA / "reports.json").read_text())


@pytest.mark.parametrize("report", REPORTS, ids=lambda r: r["ticker"])
def test_every_answer_is_on_its_page(report):
    """The answer key was typed from the PDF. Every amount in it must stand in a table cell on the page it names."""
    if not (study.PDFS / f"{report['ticker']}.pdf").exists():
        pytest.skip("run: uv run filing-comps pdf fetch")
    got = study.parsed(report["ticker"])
    assert not got.doubts
    cells = {(t.page, parse_number(c.text)) for f in got.found.values() for t in f.tables for r in t.rows
             for c in r.cells.values()}
    missing = [(key, part) for key, truth in study.key()[report["ticker"]].items() if truth.printed
               for part in truth.printed.split(" + ") if (truth.page, parse_number(part)) not in cells]
    assert not missing
    assert site_units(got) == report["units"]


def site_units(got):
    return unit_of(" ".join(h for f in got.found.values() for t in f.tables for h in t.heading))


@pytest.mark.parametrize("report", REPORTS, ids=lambda r: r["ticker"])
def test_saved_runs_used_this_answer_key(report):
    """The key was fixed before any model read a report. Changing it later must not go unnoticed."""
    path = study.run_file(study.DEFAULT, report["ticker"])
    if not path.exists():
        pytest.skip("not read yet")
    assert json.loads(path.read_text())["answer_key"] == study.key_hash()
