"""The tool, tested without internet: a small invented company is saved as if the SEC had sent it."""

import io
import json
import os
import time
from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from filing_comps.tool import excel, history, intake, portfolio, prices, search, server, statement, store, trace, vault
from filing_comps.tool.company import Company
from filing_comps.tool.facts import Period, same
from filing_comps.tool.lines import BY_KEY
from filing_comps.tool.ratios import RATIOS

CIK = 42
YEARLY, OLD, CORRECTED = "0000000042-26-000001", "0000000042-25-000001", "0000000042-25-000009"
PASSWORD = "ABCDE-FGHJK-MNPQR-STVWX-01234"
QUARTERS = {1: "0000000042-25-000002", 2: "0000000042-25-000003", 3: "0000000042-25-000004"}


def row(label, tag, *cells, prefix="us-gaap"):
    link = f"<a class='a' onclick=\"Show.showAR( this, 'defref_{prefix}_{tag}', window );\">{label}</a>"
    return f"<tr><td class='pl'>{link}</td>" + "".join(f"<td class='nump'>{c}</td>" for c in cells) + "</tr>"


def member(name):
    link = f"<a class='a' onclick=\"Show.showAR( this, 'defref_us-gaap_Axis=x', window );\">{name}</a>"
    return f"<tr class='rh'><td class='pl'>{link}</td><td></td></tr>"


def page(title, dates, rows, months=None):
    wide = f"<th class='th' colspan='{len(dates)}'>{months} Months Ended</th></tr><tr>" if months else ""
    high = 2 if months else 1
    head = f"<tr><th class='tl' rowspan='{high}'>{title}</th>{wide}{''.join(f'<th>{d}</th>' for d in dates)}</tr>"
    return f"<html><body><table class='report'>{head}{''.join(rows)}</table></body></html>".encode()


NOW, BEFORE = "Dec. 31, 2025", "Dec. 31, 2024"
BALANCE = [
    row("Cash and cash equivalents", "CashAndCashEquivalentsAtCarryingValue", "$ 50", "$ 40"),
    row("Total current assets", "AssetsCurrent", "120", "100"),
    row("Total assets", "Assets", "500", "450"),
    row("Total current liabilities", "LiabilitiesCurrent", "60", "50"),
    row("Long-term debt", "LongTermDebtNoncurrent", "90", "80"),
    row("Bank loan", "MyBankLoan", "10", "", prefix="abc"),
    row("Total equity", "StockholdersEquity", "300", "280"),
    row("Total liabilities and equity", "LiabilitiesAndStockholdersEquity", "500", "450"),
]
INCOME = [
    row("Net sales", "Revenues", "$ 1,000", "$ 800"),
    row("Operating income", "OperatingIncomeLoss", "100", "80"),
    row("Interest and other", "MyInterest", "(9)", "(8)", prefix="abc"),
    row("Net income", "NetIncomeLoss", "70", "60"),
    row("Diluted earnings per share", "EarningsPerShareDiluted", "0.70", "0.60"),
]
CASH = [
    row("Net cash from operating activities", "NetCashProvidedByUsedInOperatingActivities", "110", "90"),
    row("Net income", "NetIncomeLoss", "70", "60"),
]


def fact(value, end, accession, form="10-K", start=None, filed="2026-02-10"):
    out = {"end": end, "val": value, "accn": accession, "form": form, "filed": filed, "fy": 2025, "fp": "FY"}
    return out | ({"start": start} if start else {})


def flows(year_now, year_before, quarters, changed=None):
    """A year, the year before, and the totals since January that quarterly reports print."""
    out = [
        fact(year_now, "2025-12-31", YEARLY, start="2025-01-01"),
        fact(year_before, "2024-12-31", OLD, start="2024-01-01", filed="2025-02-10"),
    ]
    total = 0
    for n, (value, end) in enumerate(zip(quarters, ("2025-03-31", "2025-06-30", "2025-09-30"), strict=True), 1):
        total += value
        out.append(fact(total, end, QUARTERS[n], "10-Q", "2025-01-01", f"2025-{n * 3 + 2:02}-05"))
    if changed:
        out.append(fact(changed, "2024-12-31", YEARLY, start="2024-01-01"))
    return out


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "HOME", tmp_path)
    monkeypatch.delenv("SEC_CONTACT", raising=False)

    def no_internet(url, tries=4):
        raise store.Unreachable(url)

    monkeypatch.setattr(store, "download", no_internet)

    def save(name, content):
        path = tmp_path / "downloads" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else json.dumps(content).encode())

    dollars, shares = (lambda rows: {"units": {"USD": rows}}), (lambda rows: {"units": {"USD/shares": rows}})
    ends = [("2025-03-31", 1), ("2025-06-30", 2), ("2025-09-30", 3)]
    assets = [fact(500e6, "2025-12-31", YEARLY), fact(450e6, "2024-12-31", OLD, filed="2025-02-10")]
    assets += [fact(460e6, e, QUARTERS[n], "10-Q", filed=f"2025-{n * 3 + 2:02}-05") for e, n in ends]
    save(
        f"facts/{CIK}.json",
        {
            "entityName": "Test Mills Inc",
            "facts": {
                "us-gaap": {
                    "Revenues": dollars(flows(1000e6, 800e6, (200e6, 250e6, 240e6), changed=790e6)),
                    "NetIncomeLoss": dollars(flows(70e6, 60e6, (10e6, 20e6, 15e6))),
                    "OperatingIncomeLoss": dollars(flows(100e6, 80e6, (20e6, 25e6, 25e6))),
                    "NetCashProvidedByUsedInOperatingActivities": dollars(flows(110e6, 90e6, (20e6, 30e6, 25e6))),
                    "Assets": dollars(assets),
                    "AssetsCurrent": dollars([fact(120e6, "2025-12-31", YEARLY)]),
                    "LiabilitiesCurrent": dollars([fact(60e6, "2025-12-31", YEARLY)]),
                    "CashAndCashEquivalentsAtCarryingValue": dollars([fact(50e6, "2025-12-31", YEARLY)]),
                    "StockholdersEquity": dollars(
                        [fact(300e6, "2025-12-31", YEARLY), fact(280e6, "2024-12-31", YEARLY)]
                    ),
                    "EarningsPerShareDiluted": shares([fact(0.7, "2025-12-31", YEARLY, start="2025-01-01")]),
                }
            },
        },
    )
    filings = [
        (YEARLY, "10-K", "2026-02-10", "2025-12-31"),
        (QUARTERS[3], "10-Q", "2025-11-05", "2025-09-30"),
        (QUARTERS[2], "10-Q", "2025-08-05", "2025-06-30"),
        (QUARTERS[1], "10-Q", "2025-05-05", "2025-03-31"),
        (OLD, "10-K", "2025-02-10", "2024-12-31"),
    ]
    save(
        f"about/{CIK}.json",
        {
            "name": "TEST MILLS INC",
            "tickers": ["TMIL"],
            "exchanges": ["NYSE"],
            "sic": "2000",
            "sicDescription": "Mills",
            "filings": {
                "recent": {
                    "accessionNumber": [f[0] for f in filings],
                    "form": [f[1] for f in filings],
                    "filingDate": [f[2] for f in filings],
                    "reportDate": [f[3] for f in filings],
                    "primaryDocument": ["report.htm"] * 5,
                    "isXBRL": [1] * 5,
                }
            },
        },
    )
    reports = "".join(
        f"<Report><LongName>0{n} - Statement - {t}</LongName><ShortName>{t}</ShortName>"
        f"<HtmlFileName>R{n}.htm</HtmlFileName></Report>"
        for n, t in ((2, "Balance Sheets"), (3, "Statements of Income"), (4, "Statements of Cash Flows"))
    )
    summary = f"<S><Report><LongName>01 - Cover</LongName><HtmlFileName>R1.htm</HtmlFileName></Report>{reports}</S>"
    units = " - USD ($) $ in Millions"
    for accession in (YEARLY, OLD, *QUARTERS.values()):
        save(f"filings/{accession}/summary.xml", summary.encode())
        save(
            f"filings/{accession}/R1.htm",
            page("Cover", [NOW], [row("Key", "EntityCentralIndexKey", "0000000042", prefix="dei")]),
        )
        save(f"filings/{accession}/R2.htm", page("Balance Sheets" + units, [NOW, BEFORE], BALANCE))
        save(f"filings/{accession}/R3.htm", page("Statements of Income" + units, [NOW, BEFORE], INCOME, 12))
        save(f"filings/{accession}/R4.htm", page("Statements of Cash Flows" + units, [NOW, BEFORE], CASH, 12))
    save(
        "index/tickers.json",
        {
            "data": [
                [42, "Test Mills Inc", "TMIL", "NYSE"],
                [43, "Ford Motor Co", "F", "NYSE"],
                [44, "Forward Industries", "FORD", "Nasdaq"],
                [45, "Delta One Inc", "DONE", "NYSE"],
                [46, "Delta Two Inc", "DTWO", "NYSE"],
            ]
        },
    )
    monkeypatch.setattr(search, "FRAMES", "no")
    monkeypatch.setattr(search, "_index", None)
    monkeypatch.setattr(store, "get", _none_for("index/20", store.get))
    server._companies.clear()
    return save


def _none_for(start, real):
    def get(url, name, max_age=None):
        if name.startswith(start):
            raise store.NoData(name)
        return real(url, name, max_age)

    return get


@pytest.fixture
def year(home):
    return Company(CIK).table("year", 1)[0]["figures"]


# ---- the five states -----------------------------------------------------------------------------------------


def test_a_filed_number_links_to_its_page(year):
    f = year["operating_income"]
    assert (f["state"], f["value"]) == ("reported", 100e6)
    assert f["url"].endswith("/000000004226000001/R3.htm") and f["form"] == "10-K"


def test_no_such_line_is_not_the_same_as_unsure(year):
    assert year["buybacks"]["state"] == "not_reported"
    assert year["interest_expense"]["state"] == "unconfirmed" and year["interest_expense"]["value"] is None
    assert year["interest_expense"]["closest"][0]["label"] == "Interest and other"


def test_without_the_pages_we_do_not_claim_a_line_is_missing(home):
    home(f"filings/{YEARLY}/summary.xml", b"<S/>")
    figures = Company(CIK).table("year", 1)[0]["figures"]
    assert figures["buybacks"]["state"] == "not_found"


def test_debt_adds_the_lines_on_the_balance_sheet(year):
    f = year["debt"]
    assert (f["state"], f["value"]) == ("calculated", 100e6)
    assert [p["label"] for p in f["parts"]] == ["Long-term debt", "Bank loan"]


def test_a_changed_number_shows_both_versions(home):
    older = Company(CIK).table("year", 2)[1]["figures"]["revenue"]
    assert older["value"] == 790e6 and [c["value"] for c in older["changes"]] == [800e6, 790e6]


def test_ratios_show_their_parts_and_refuse_when_one_is_unsure(year):
    assert year["net_debt"]["value"] == 50e6  # no short-term investments on the balance sheet, so zero
    assert year["growth"]["value"] == pytest.approx(1000 / 790 - 1)
    assert year["interest_cover"]["state"] == "unconfirmed" and year["interest_cover"]["value"] is None


def test_return_on_equity_uses_the_average_as_the_textbook_does(year):
    roe = year["return_on_equity"]
    assert roe["value"] == pytest.approx(70 / ((300 + 280) / 2))
    assert [p["line"] for p in roe["parts"]] == ["net_income", "equity", "equity_before"]


def test_excel_shows_the_digits_of_the_filing():
    shown = [excel._format(v, "money").split(";")[0] for v in (47_941_000_000, 1_686_700_000, 8_293_457_000, 12_345, 0)]
    assert shown == ["#,##0", "#,##0.0", "#,##0.000", "#,##0.000000", "#,##0"]
    assert excel._format(0.1234, "percent") == "0.00%"


def test_the_owners_net_income_is_not_replaced_by_the_total(home):
    """Constellation Brands prints the total, the outside part and the owners' part. The last one is right."""
    whole = "IncomeLossFromContinuingOperationsIncludingPortionAttributableToNoncontrollingInterest"
    rows = [
        *INCOME[:3],
        row("Net income", whole, "$ 75", "$ 64"),
        row("Net income of outside owners", "NetIncomeLossAttributableToNoncontrollingInterest", "(5)", "(4)"),
        row("Net income attributable to Test Mills", "NetIncomeLoss", "70", "60"),
        INCOME[4],
    ]
    title = "Statements of Income - USD ($) $ in Millions"
    home(f"filings/{YEARLY}/R3.htm", page(title, [NOW, BEFORE], rows, 12))
    figure = Company(CIK).table("year", 1)[0]["figures"]["net_income"]
    assert figure["value"] == 70e6 and figure["tag"] == "NetIncomeLoss"


@pytest.mark.parametrize(
    "kind, end, name",
    [
        ("year", "2025-12-31", "2025"),
        ("year", "2026-01-31", "2025"),
        ("year", "2026-06-30", "2026"),
        ("quarter", "2025-12-31", "Q4 2025"),
        ("quarter", "2026-10-25", "Q3 2026"),
        ("quarter", "2026-01-25", "Q4 2025"),
    ],
)
def test_periods_are_compared_under_an_exact_year_or_quarter(kind, end, name):
    day = date.fromisoformat(end)
    assert server._name(Period(kind, day, day, None)) == name


def test_the_prior_year_is_named_by_its_date(year):
    assert year["growth"]["parts"][1]["label"] == "Revenue, 31 Dec 2024"


def test_every_ratio_names_its_source():
    assert all(r.source.name and r.source.url.startswith("https://") for r in RATIOS)


def test_a_filed_number_carries_its_official_definition(home):
    path = store.HOME / "downloads" / f"facts/{CIK}.json"
    data = json.loads(path.read_text())
    data["facts"]["us-gaap"]["Revenues"] |= {"label": "Revenues", "description": "Amount of revenue."}
    home(f"facts/{CIK}.json", data)
    figures = Company(CIK).table("year", 1)[0]["figures"]
    assert figures["revenue"]["definition"] == {
        "label": "Revenues",
        "text": "Amount of revenue.",
        "source": "US GAAP Taxonomy (FASB)",
    }
    assert "definition" not in figures["debt"]  # our own sum has no official text


# ---- quarters ------------------------------------------------------------------------------------------------


def test_the_fourth_quarter_is_the_year_minus_nine_months(home):
    f = Company(CIK).table("quarter", 1)[0]["figures"]
    assert f["revenue"]["state"] == "calculated" and f["revenue"]["value"] == 310e6
    assert f["revenue"]["formula"] == "full year - first 3 quarters"
    assert f["eps_diluted"]["state"] == "not_reported"  # earnings per share cannot be subtracted


def test_no_subtraction_after_the_company_changed_the_earlier_part(home):
    path = store.HOME / "downloads" / f"facts/{CIK}.json"
    data = json.loads(path.read_text())
    data["facts"]["us-gaap"]["Revenues"]["units"]["USD"].append(
        fact(600e6, "2025-09-30", "0000000042-26-000005", "10-Q", "2025-01-01", "2026-11-05")
    )
    home(f"facts/{CIK}.json", data)
    f = Company(CIK).table("quarter", 1)[0]["figures"]["revenue"]
    assert f["state"] == "unconfirmed" and "revised the earlier" in f["why"]


# ---- statement pages -----------------------------------------------------------------------------------------


def test_reading_a_page_brackets_units_and_parts():
    got = statement.parse(
        page(
            "Income - USD ($) $ in Thousands",
            [NOW],
            [row("Net loss", "NetIncomeLoss", "$ (1,234)"), member("Class A"), row("Revenue", "Revenues", "5")],
            12,
        ),
        "u",
    )
    assert got.rows[0].values == [-1234e3] and got.columns[0]["months"] == 12
    assert not got.rows[0].part and got.rows[1].part  # a line for one share class is never the company's total


def test_a_page_with_a_wrong_unit_gives_no_numbers(home):
    wrong = page("Balance Sheets - USD ($) $ in Billions", [NOW, BEFORE], BALANCE)
    home(f"filings/{YEARLY}/R2.htm", wrong)
    home(
        f"filings/{YEARLY}/R4.htm",
        page(
            "Statements of Cash Flows - USD ($) $ in Millions",
            [NOW, BEFORE],
            [*CASH, row("Cash at end", "CashAndCashEquivalentsAtCarryingValue", "50", "40")],
            12,
        ),
    )
    f = Company(CIK).table("year", 1)[0]["figures"]
    assert f["total_assets"]["state"] == "unconfirmed" and "applied the wrong unit" in f["total_assets"]["why"]
    assert f["net_income"]["value"] == 70e6


def test_a_filing_of_another_company_is_not_used(home):
    home(
        f"filings/{YEARLY}/R1.htm",
        page("Cover", [NOW], [row("Key", "EntityCentralIndexKey", "0000000099", prefix="dei")]),
    )
    assert statement.pages(CIK, YEARLY) == []


@pytest.mark.parametrize(
    "a, b, answer",
    [
        (1234567, 1235000, True),
        (1234567, 1240000, False),
        (44.0e6, 44.229e6, False),
        (0.7, 0.70, True),
        (100, -100, False),
        (0, 5, False),
    ],
)
def test_same_number_after_rounding(a, b, answer):
    assert same(a, b) is answer


# ---- search and lists ----------------------------------------------------------------------------------------


def test_search_by_name_and_ticker(home):
    assert search.search("tmil")[0].cik == 42 and search.search("test mi")[0].cik == 42
    assert search.search("nothing like this") == []


@pytest.mark.parametrize(
    "text, status",
    [("TMIL", "one"), ("Test Mills, Inc.", "one"), ("Ford", "ask"), ("Delta", "ask"), ("Zebra", "none"), ("", "none")],
)
def test_an_unclear_name_is_a_question(home, text, status):
    assert search.match(text)["status"] == status


def test_an_inexact_ticker_asks_for_confirmation(home, monkeypatch):
    home(
        "index/tickers.json",
        {
            "data": [
                [42, "Test Mills Inc", "TMIL", "NYSE"],
                [47, "ACME United Corp", "ACU", "NYSE"],
            ]
        },
    )
    monkeypatch.setattr(search, "_index", None)
    inexact = search.match("ACME")
    exact = search.match("ACU")
    assert inexact["status"] == "ask" and [o["ticker"] for o in inexact["options"]] == ["ACU"]
    assert exact["status"] == "one" and exact["options"][0]["ticker"] == "ACU"


def test_a_list_comes_back_filled_with_live_formulas(home):
    book = Workbook()
    for values in (["My list"], ["No", "Company", "My own sum"], [1, "Test Mills", "=A3*2"], [2, "Zebra", None]):
        book.active.append(values)
    raw = io.BytesIO()
    book.save(raw)
    got = excel.read_list(raw.getvalue(), "list.xlsx")
    assert got["header"] == 2 and [r["name"] for r in got["rows"]] == ["Test Mills", "Zebra"]
    c = Company(CIK)
    out = excel.fill_list(got["book"], got["header"], {3: (c, c.table("year", 1)[0]), 4: "no company chosen"})
    formulas, shown = (
        load_workbook(io.BytesIO(out)).worksheets[0],
        load_workbook(io.BytesIO(out), data_only=True).worksheets[0],
    )
    heads = {cell.value: cell.column for cell in formulas[2]}
    assert formulas["C3"].value == "=A3*2"  # your own formula is untouched
    revenue, margin = heads["Revenue, millions"], heads["Net margin"]
    assert formulas.cell(3, revenue).value == 1000 and "sec.gov" in formulas.cell(3, revenue).hyperlink.target
    assert formulas.cell(3, margin).value.startswith("=") and shown.cell(3, margin).value == pytest.approx(0.07)
    roe = formulas.cell(3, heads["Return on equity"])
    assert "AVERAGE(" in roe.value and roe.number_format == "0.00%"
    assert shown.cell(3, heads["Return on equity"]).value == pytest.approx(70 / 290)
    assert formulas.cell(3, heads["Interest expense, millions"]).value == "not confirmed"
    assert formulas.cell(4, 4).value == "no company chosen"


@pytest.mark.parametrize("content, name", [(b"not a workbook", "a.xlsx"), (b"", "a.csv"), (b"Company\n", "a.csv")])
def test_a_bad_file_gives_a_clear_message(content, name):
    with pytest.raises(excel.BadFile):
        excel.read_list(content, name)


def test_csv_text_is_never_run_as_a_formula():
    got = excel.read_list("Company;Note\n=1+1;x\nŞişecam;y".encode("cp1254"), "a.csv")
    assert got["rows"][1]["name"] == "Şişecam" and got["book"].active["A2"].data_type == "s"


# ---- portfolio and the local website -------------------------------------------------------------------------


def test_portfolio_sums(home):
    c = Company(CIK)
    got = portfolio.facts(c, c.table("year", 1)[0], 10, 14)
    assert got["value"]["value"] == 140 and got["your_profit"]["value"] == pytest.approx(7)
    assert got["price_earnings"]["value"] == pytest.approx(20)


@pytest.fixture
def keychain(monkeypatch):
    """The macOS Keychain, replaced by a dictionary. The tests never touch the real one."""
    kept = {}
    monkeypatch.setattr(vault.keyring, "get_password", lambda service, name: kept.get(name))
    monkeypatch.setattr(vault.keyring, "set_password", lambda service, name, value: kept.update({name: value}))
    monkeypatch.setattr(vault, "COST", 2**14)  # the lowest one we accept, so that the tests are quick
    monkeypatch.setattr(vault, "_keys", {})
    return kept


@pytest.fixture
def web(home, keychain):
    return TestClient(server.app, base_url="http://localhost")


@pytest.fixture
def safe(web):
    """The site after the protection was set up."""
    vault.set_up(PASSWORD)
    return web


def test_the_site_needs_a_contact_first_and_keeps_it_private(web):
    assert web.get("/api/start").json()["contact"] is False
    assert web.post("/api/contact", json={"email": "not an address"}).status_code == 400
    assert web.post("/api/contact", json={"email": "me@example.org"}).status_code == 200
    assert store.contact() == "me@example.org" and (store.HOME / "settings.json").stat().st_mode & 0o077 == 0


def test_other_websites_cannot_reach_it(safe):
    web = safe
    body = [{"cik": 42, "shares": 1, "price": 2}]
    assert web.put("/api/portfolio", json=body, headers={"origin": "http://bad.example"}).status_code == 403
    assert web.get("/api/portfolio", headers={"host": "bad.example"}).status_code == 400
    assert web.put("/api/portfolio", json=body, headers={"origin": "http://localhost"}).status_code == 200
    assert web.get("/api/portfolio").json()["holdings"][0]["about"]["name"] == "TEST MILLS INC"


def test_the_pages_of_the_site(web):
    assert web.get("/api/company/42").json()["about"]["ticker"] == "TMIL"
    assert web.get("/api/compare?ciks=42,42").json()["sides"][0]["column"]["end"] == "2025-12-31"
    assert web.get("/api/company/7").status_code == 503  # not saved, and there is no internet here
    assert web.get("/api/compare.xlsx?ciks=42").content[:2] == b"PK"


def test_search_and_company_periods_are_available_through_the_site(web):
    found = web.get("/api/search", params={"q": "tmil"})
    assert found.status_code == 200 and found.json()[0]["cik"] == 42
    assert web.get("/api/search", params={"q": "no such company"}).json() == []

    years = web.get("/api/company/42", params={"kind": "year", "count": 2}).json()["columns"]
    quarters = web.get("/api/company/42", params={"kind": "quarter", "count": 1}).json()["columns"]
    assert [column["end"] for column in years] == ["2025-12-31", "2024-12-31"]
    assert quarters[0]["end"] == "2025-12-31"


def test_comparison_keeps_the_requested_period_and_reports_missing_company_data(web):
    answer = web.get("/api/compare", params={"ciks": "42,7", "kind": "quarter", "period": "Q4 2025"})
    assert answer.status_code == 200
    body = answer.json()
    assert body["period"] == "Q4 2025"
    assert body["sides"][0]["column"]["end"] == "2025-12-31"
    assert body["sides"][1]["column"] is None and body["sides"][1]["error"]


def test_comparison_marks_an_unreachable_company_without_hiding_the_other(web, monkeypatch):
    original = server.company

    def partly_unreachable(cik, refresh=False):
        if cik == 7:
            raise store.Unreachable("SEC unavailable")
        return original(cik, refresh)

    monkeypatch.setattr(server, "company", partly_unreachable)
    answer = web.get("/api/compare", params={"ciks": "42,7"})

    assert answer.status_code == 200
    sides = answer.json()["sides"]
    assert sides[0]["column"] is not None
    assert sides[1]["column"] is None and sides[1]["error"] == "Could not be loaded."
    assert sides[1]["error"] != "No structured financial data."


def test_comparison_returns_503_when_every_company_is_unreachable(web, monkeypatch):
    def unreachable(cik, refresh=False):
        raise store.Unreachable(f"SEC unavailable for {cik}")

    monkeypatch.setattr(server, "company", unreachable)
    answer = web.get("/api/compare", params={"ciks": "7,8"})

    assert answer.status_code == 503


def test_excel_list_upload_requires_a_valid_file_and_returns_a_filled_workbook(web):
    bad = web.post("/api/list", content=b"not a workbook", headers={"x-name": "list.xlsx"})
    assert bad.status_code == 400

    content = _sheet(["Ticker"], ["TMIL"])
    uploaded = web.post("/api/list", content=content, headers={"x-name": "list.xlsx"})
    assert uploaded.status_code == 200 and uploaded.json()["rows"][0]["status"] == "one"
    result = web.post("/api/list/excel", json={"id": uploaded.json()["id"], "rows": {"2": 42}})
    assert result.status_code == 200 and result.content[:2] == b"PK"


def test_portfolio_rejects_invalid_holding_values_before_saving(safe):
    invalid = [{"cik": 42, "ticker": "TMIL", "shares": -1}]
    assert safe.put("/api/portfolio", json=invalid).status_code == 422
    assert safe.get("/api/portfolio").json()["holdings"] == []


def test_without_a_contact_nothing_is_sent(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "HOME", tmp_path)
    monkeypatch.delenv("SEC_CONTACT", raising=False)
    with pytest.raises(store.MissingContact):
        store.download("https://www.sec.gov/x")


def test_every_line_has_a_plain_explanation():
    assert all(x.explain.endswith(".") and len(x.explain) < 130 for x in BY_KEY.values())


def _add_revenue(home, **new):
    path = store.HOME / "downloads" / f"facts/{CIK}.json"
    data = json.loads(path.read_text())
    data["facts"]["us-gaap"]["Revenues"]["units"]["USD"].append(new)
    home(f"facts/{CIK}.json", data)
    return Company(CIK).table("year", 1)[0]["figures"]["revenue"]


def test_a_letter_to_shareholders_does_not_replace_the_report(home):
    f = _add_revenue(home, **fact(1010e6, "2025-12-31", "0000000042-26-000007", "DEF 14A", "2025-01-01", "2026-04-01"))
    assert f["value"] == 1000e6 and "changes" not in f


def test_a_number_repeated_in_the_wrong_unit_is_not_shown_as_a_change(home):
    f = _add_revenue(home, **fact(1000e9, "2025-12-31", "0000000042-27-000001", "10-K", "2025-01-01", "2027-02-10"))
    assert f["state"] == "unconfirmed" and "wrong unit" in f["why"]


@pytest.mark.parametrize(
    "printed, accepted",
    [((60, 40), True), ((-60, -40), True), ((60, 41), False), ((140, -40), False), ((100,), False)],
)
def test_a_total_is_accepted_only_when_all_its_printed_parts_add_up(printed, accepted):
    assert Company._adds_up(100, [(None, v) for v in printed]) is accepted


# ---- new filings and no internet ------------------------------------------------------------------------------


def make_old(home_folder, days):
    for path in (home_folder / "downloads").glob("*/42.json"):
        then = time.time() - days * 86400
        os.utime(path, (then, then))


def test_without_internet_the_saved_numbers_show_and_say_how_old_they_are(home, tmp_path):
    make_old(tmp_path, 3)
    company = Company(CIK)
    assert "3 days ago" in company.about()["offline"]
    assert company.table("year", 1)[0]["figures"]["revenue"]["value"] == 1000e6
    note = load_workbook(io.BytesIO(excel.comparison([(company, company.table("year", 1))])))["TMIL"]["A3"].value
    assert "3 days ago" in note


def test_without_internet_a_page_that_was_never_opened_does_not_stop_the_rest(home, tmp_path):
    for path in (tmp_path / "downloads" / "filings" / YEARLY).iterdir():
        path.unlink()
    company = Company(CIK)
    figures = company.table("year", 1)[0]["figures"]
    assert figures["revenue"]["value"] == 1000e6
    assert company.about()["offline"]
    assert not [k for k, f in figures.items() if f["state"] == "not_reported"]  # we did not look, so we cannot say


def test_a_new_report_is_found_when_the_company_is_opened(home, tmp_path, monkeypatch):
    new = "0000000042-26-000007"
    saved = {p.name: json.loads(p.read_text()) for p in [tmp_path / "downloads" / "about" / "42.json"]}["42.json"]
    recent = saved["filings"]["recent"]
    first = {"form": ["4", "8-K", "10-Q"], "filingDate": ["2026-05-08", "2026-05-07", "2026-05-05"]}
    first |= {"accessionNumber": ["x-3", "0000000042-26-000008", new], "reportDate": ["", "", "2026-03-31"]}
    first |= {"primaryDocument": ["a.htm"] * 3, "isXBRL": [0, 0, 1]}
    answer = json.loads(json.dumps(saved))
    answer["filings"]["recent"] = {k: first[k] + recent[k] for k in recent}
    numbers = json.loads((tmp_path / "downloads" / "facts" / "42.json").read_text())
    sales = numbers["facts"]["us-gaap"]["Revenues"]["units"]["USD"]
    sales.append(fact(300e6, "2026-03-31", new, "10-Q", "2026-01-01", "2026-05-05"))
    asked = []

    def sec(url, tries=4):
        asked.append(url)
        if "submissions" in url:
            return json.dumps(answer).encode()
        if "companyfacts" in url:
            return json.dumps(numbers).encode()
        raise store.NoData(url)

    monkeypatch.setattr(store, "download", sec)
    make_old(tmp_path, 0.01)  # about 15 minutes: too old for the list of filings, not for the numbers
    company = Company(CIK)
    about = company.about()
    assert about["new_report"]["form"] == "10-Q" and about["new_report"]["added"]
    assert (about["last_filing"]["form"], about["last_filing"]["filed"]) == ("8-K", "2026-05-07")  # not the insider's
    assert company.table("quarter", 1)[0]["figures"]["revenue"]["value"] == 300e6
    asked.clear()
    assert Company(CIK).about()["new_report"] is None and not asked  # looked a moment ago


def test_after_a_failure_the_next_requests_do_not_wait(tmp_path, monkeypatch):
    calls = []

    class Down:
        def get(self, *a, **k):
            calls.append(1)
            raise httpx.ConnectError("no internet")

    monkeypatch.setattr(store, "HOME", tmp_path)
    monkeypatch.setenv("SEC_CONTACT", "a@b.co")
    monkeypatch.setattr(store, "_client", Down())
    monkeypatch.setattr(store, "_pause", 0.0)
    monkeypatch.setattr(store.time, "sleep", lambda s: None)
    for _ in range(3):
        with pytest.raises(store.Unreachable):
            store.download("https://www.sec.gov/x")
    assert len(calls) == 4


# ---- share prices --------------------------------------------------------------------------------------------


@pytest.fixture
def finnhub(safe, monkeypatch):
    """Finnhub without the internet. `asked` collects what was sent."""
    web = safe
    asked = []
    monkeypatch.delenv("FINNHUB_KEY", raising=False)
    monkeypatch.setattr(prices, "_pause", 0.0)
    prices._calls.clear()

    def ask(ticker, token):
        asked.append(ticker)
        if token != "good-key-1":
            raise prices.BadKey("Finnhub did not accept the key.")
        if ticker == "NONE":
            return {"c": 0, "d": None, "dp": None, "h": 0, "l": 0, "o": 0, "pc": 0, "t": 0}
        return {"c": 70.5, "d": 0.5, "dp": 0.71, "h": 71, "l": 69, "o": 70, "pc": 70, "t": 1798500000}

    monkeypatch.setattr(prices, "ask", ask)
    web.asked = asked
    return web


def test_prices_need_a_key_that_works(finnhub):
    assert finnhub.get("/api/prices?tickers=KO").json()["connected"] is False
    assert finnhub.post("/api/prices/key", json={"key": "wrong-key-1"}).status_code == 400 and not prices.key()
    assert finnhub.post("/api/prices/key", json={"key": "good-key-1"}).json() == {"connected": True}
    assert not any(b"good-key-1" in p.read_bytes() for p in store.HOME.glob("*.*"))
    assert "good-key-1" not in finnhub.get("/api/start").text + finnhub.get("/api/prices?tickers=KO").text


def test_a_price_is_asked_once_a_minute_and_a_zero_is_not_a_price(finnhub):
    vault.write("key.json", {"finnhub": "good-key-1"})
    got = finnhub.get("/api/prices?tickers=KO,NONE,KO").json()["quotes"]
    assert got["KO"]["price"] == 70.5 and got["KO"]["previous"] == 70 and got["KO"]["saved"] is False
    assert "NONE" not in got
    finnhub.get("/api/prices?tickers=KO")
    assert finnhub.asked.count("KO") == 1


def test_without_internet_the_saved_price_is_marked(finnhub, monkeypatch):
    vault.write("key.json", {"finnhub": "good-key-1"})
    vault.write(prices.FILE, {"KO": {"price": 60, "previous": 59, "at": 1, "asked": 1}})

    def offline(ticker, token):
        raise prices.Busy("No connection to the price service.")

    monkeypatch.setattr(prices, "ask", offline)
    got = finnhub.get("/api/prices?tickers=KO").json()
    assert got["quotes"]["KO"]["price"] == 60 and got["quotes"]["KO"]["saved"] and "No connection" in got["message"]


def test_no_more_requests_than_the_free_plan_allows(finnhub):
    vault.write("key.json", {"finnhub": "good-key-1"})
    names = ",".join(f"T{n}" for n in range(80))
    assert len(finnhub.get(f"/api/prices?tickers={names}").json()["quotes"]) == prices.PER_MINUTE


def test_an_older_portfolio_file_still_opens(safe):
    vault.write(portfolio.FILE, [{"cik": 42, "shares": 1, "price": 2, "priced": ""}])
    row = safe.get("/api/portfolio").json()["holdings"][0]
    assert row["ticker"] == "TMIL" and row["cost_currency"] == "USD"
    assert row["sums"]["eps"]["value"] == pytest.approx(0.7) and row["about"]["filings"] and row["about"]["tickers"]


def test_the_page_can_tell_which_copy_is_running(web):
    assert web.get("/api/version").json() == {"program": "filing-comps", "version": server.VERSION}
    assert web.get("/api/start").json()["version"] == server.VERSION
    assert web.post("/api/stop", headers={"origin": "http://bad.example"}).status_code == 403


# ---- where a number comes from -------------------------------------------------------------------------------


def _where(key, kind="year", n=0):
    c = Company(CIK)
    return trace.Trace(c, c.periods(kind)[n], key).run()


def _marked(got):
    """What a reader sees: the words of the company, the marked amount, and whose number it is."""
    return [
        (s["rows"][h["row"]]["label"], s["rows"][h["row"]]["cells"][h["column"]], h["term"])
        for s in got["sources"]
        for h in s["hits"]
    ]


def test_a_filed_number_is_marked_in_the_statement(home):
    got = _where("revenue")
    assert _marked(got) == [("Net sales", "$ 1,000", "revenue")]
    assert (got["terms"][0]["when"], got["sources"][0]["currency"], got["sources"][0]["money"]) == ("2025", "USD", 1e6)
    assert got["sources"][0]["filing"].endswith("/000000004226000001/report.htm")


def test_a_ratio_marks_every_number_in_it(home):
    got = _where("operating_margin")
    assert got["pattern"] == "{operating_income}/{revenue}"
    assert sorted(_marked(got)) == [
        ("Net sales", "$ 1,000", "revenue"),
        ("Operating income", "100", "operating_income"),
    ]
    assert [t["colour"] for t in got["terms"]] == [1, 2]


def test_a_ratio_over_two_statements_and_two_years(home):
    got = _where("return_on_equity")
    assert sorted(_marked(got)) == [
        ("Net income", "70", "net_income"),
        ("Total equity", "280", "equity_before"),
        ("Total equity", "300", "equity"),
    ]
    assert len(got["sources"]) == 2 and got["terms"][2]["when"] == "2024"


def test_every_line_of_a_sum_is_marked(home):
    got = _where("net_debt")
    debt = [x for x in _marked(got) if x[2] == "debt"]
    assert debt == [("Long-term debt", "90", "debt"), ("Bank loan", "10", "debt")]
    assert next(t for t in got["terms"] if t["id"] == "short_term_investments")["state"] == "zero"


def test_a_number_that_does_not_match_the_statement_is_not_marked(home):
    """The company later changed 800 to 790, and no statement here prints 790."""
    got = _where("revenue", n=1)
    assert _marked(got) == [] and "does not match exactly" in got["terms"][0]["missing"][0]["why"]


def test_a_number_from_the_notes_is_said_to_be_from_the_notes(home):
    rows = [r for r in INCOME if "EarningsPerShare" not in r]
    home(f"filings/{YEARLY}/R3.htm", page("Income - USD ($) $ in Millions", [NOW, BEFORE], rows, 12))
    got = _where("eps_diluted")
    assert _marked(got) == [] and "may come from the notes" in got["terms"][0]["missing"][0]["why"]


def test_the_same_line_under_a_sister_name_is_marked(home):
    """JPMorgan files revenue under two official names, and prints only one of them."""
    rows = [row("Total net revenue", "RevenuesNetOfInterestExpense", "1,000", "800"), *INCOME[1:]]
    home(f"filings/{YEARLY}/R3.htm", page("Income - USD ($) $ in Millions", [NOW, BEFORE], rows, 12))
    assert _marked(_where("revenue")) == [("Total net revenue", "1,000", "revenue")]


def test_the_same_amount_under_another_name_is_named_but_not_marked(home):
    """Costco files its income before tax under a name that means something else."""
    rows = [row("Net revenue", "Revenue_Other", "1,000", "800"), *INCOME[1:]]
    home(f"filings/{YEARLY}/R3.htm", page("Income - USD ($) $ in Millions", [NOW, BEFORE], rows, 12))
    got = _where("revenue")
    assert _marked(got) == [] and '"Net revenue"' in got["terms"][0]["missing"][0]["why"]


def test_a_line_of_one_part_of_the_company_is_never_marked_as_the_whole(home):
    rows = [member("Products"), row("Net sales", "Revenues", "1,000", "800"), *INCOME[1:]]
    home(f"filings/{YEARLY}/R3.htm", page("Income - USD ($) $ in Millions", [NOW, BEFORE], rows, 12))
    assert _marked(_where("revenue")) == []


def test_the_address_of_the_source(web):
    good = web.get("/api/trace?cik=42&period=Y2025-12-31&key=revenue")
    assert good.json()["sources"][0]["hits"]
    assert web.get("/api/trace?cik=42&period=Y1999-12-31&key=revenue").status_code == 404
    assert web.get("/api/trace?cik=42&period=Y2025-12-31&key=nothing").status_code == 404


# ---- a portfolio from Excel ----------------------------------------------------------------------------------


def _sheet(*rows, title="Sheet"):
    book = Workbook()
    book.active.title = title
    for values in rows:
        book.active.append(values)
    raw = io.BytesIO()
    book.save(raw)
    return raw.getvalue()


@pytest.mark.parametrize(
    "text, value, doubt",
    [
        ("1,250.5", 1250.5, False),
        ("1.250,50", 1250.5, False),
        ("1.250", 1250, True),
        ("0.125", 0.125, False),
        ("$ 45.30", 45.3, False),
        ("12 shares", 12, False),
        ("(5)", -5, False),
        ("10k", None, True),
        ("", None, False),
        (7, 7, False),
        (date(2026, 1, 2), None, True),
    ],
)
def test_numbers_as_people_type_them(text, value, doubt):
    got, why = intake.number(text)
    assert got == value and bool(why) is doubt


def test_a_portfolio_file_is_understood_row_by_row(home):
    content = _sheet(
        ["My shares"],
        [],
        ["Symbol", "Security", "Qty", "Avg. price"],
        ["NYSE:TMIL", None, "1.250", "€ 14.00"],
        [None, "Delta", 3, None],
        [None, "Total", 9, None],
    )
    got = intake.read(content, "a.xlsx")
    first, second = got["rows"]
    assert (first["shares"], first["cost"], first["currency"]) == (1250, 14, "EUR") and "can mean" in first["doubts"][0]
    assert intake.identify(first["ticker"], first["name"])["options"][0]["cik"] == 42
    assert intake.identify(second["ticker"], second["name"])["status"] == "ask"
    assert got["ignored"][0]["why"].startswith("a total")


def test_total_cost_becomes_an_average_and_says_so(home):
    row = intake.read(_sheet(["Ticker", "Shares", "Cost basis"], ["TMIL", 10, 145]), "a.xlsx")["rows"][0]
    assert row["cost"] == 14.5 and "divided by 10 shares" in row["doubts"][0]


def test_a_file_without_a_shares_column_is_refused(home):
    with pytest.raises(excel.BadFile, match="Ticker, Shares, Average cost"):
        intake.read(_sheet(["Ticker", "Colour"], ["TMIL", "red"]), "a.xlsx")


def _one(cik, ticker, shares, cost=0.0, currency="USD"):
    return {
        "cik": cik,
        "ticker": ticker,
        "shares": shares,
        "cost": cost,
        "cost_currency": currency,
        "price": 0,
        "priced": "",
    }


def test_the_plan_adds_updates_keeps_and_merges():
    now = [_one(1, "A", 10, 5), _one(2, "B", 1, 9)]
    got = intake.plan(now, [_one(1, "A", 20), _one(3, "C", 10, 300), _one(3, "C", 5, 420)], replace=False)
    assert [c["what"] for c in got["changes"]] == ["changed", "kept", "new"]
    a, b, c = got["holdings"]
    assert (a["shares"], a["cost"]) == (20, 5)  # the file has no cost, so the known one stays
    assert b == now[1] and (c["shares"], c["cost"]) == (15, 340)
    assert [c["what"] for c in intake.plan(now, [_one(3, "C", 1)], replace=True)["changes"]] == [
        "removed",
        "removed",
        "new",
    ]


def test_costs_in_two_currencies_are_never_averaged():
    got = intake.plan([], [_one(3, "C", 10, 300, "USD"), _one(3, "C", 5, 420, "EUR")], replace=False)
    assert got["holdings"][0]["cost"] == 0 and got["changes"][0]["lost_cost"]


def test_nothing_changes_before_the_confirmation_and_an_import_can_be_undone(safe):
    vault.write(portfolio.FILE, [_one(42, "TMIL", 1)])
    content = _sheet(["Ticker", "Shares"], ["TMIL", 5])
    got = safe.post("/api/portfolio/read", content=content, headers={"x-name": "a.xlsx"}).json()
    body = {"rows": [_one(got["rows"][0]["match"]["options"][0]["cik"], "TMIL", got["rows"][0]["shares"])]}
    assert safe.post("/api/portfolio/plan", json=body).json()["changes"][0]["what"] == "changed"
    assert vault.read(portfolio.FILE, [])[0]["shares"] == 1
    assert safe.post("/api/portfolio/import", json=body).json() == {"saved": 1}
    assert vault.read(portfolio.FILE, [])[0]["shares"] == 5
    assert safe.post("/api/portfolio/undo").json() == {"saved": 1}
    assert vault.read(portfolio.FILE, [])[0]["shares"] == 1 and safe.post("/api/portfolio/undo").status_code == 404


@pytest.mark.parametrize("which, rows", [("sample", 6), ("messy", 10)])
def test_the_sample_files_can_be_read(safe, which, rows):
    content = safe.get(f"/api/sample/{which}").content
    assert len(intake.read(content, "a.xlsx")["rows"]) == rows


# ---- value over time -----------------------------------------------------------------------------------------


def _quoted(price):
    return {"TMIL": {"price": price, "at": time.time(), "asked": time.time()}}


def test_the_value_is_recorded_once_a_day_and_never_for_the_past(safe):
    held = [_one(42, "TMIL", 10)]
    assert history.shown() == []
    assert history.record(held, _quoted(5), date(2026, 12, 29)) == ""
    history.record(held, _quoted(6), date(2026, 12, 29))
    history.record([_one(42, "TMIL", 20)], _quoted(6), date(2026, 12, 31))
    days = history.shown()
    assert [(d["day"], d["value"], d["changed"]) for d in days] == [
        ("2026-12-29", 60, False),
        ("2026-12-31", 120, True),
    ]


def test_a_day_with_a_missing_or_old_price_is_not_recorded(safe):
    held = [_one(42, "TMIL", 10), _one(43, "F", 1)]
    assert "no current price" in history.record(held, _quoted(5))
    old = {"TMIL": {"price": 5, "at": 1, "asked": 1}}
    assert "no current price" in history.record(held[:1], old)
    assert history.shown() == []


# ---- encryption ----------------------------------------------------------------------------------------------


def _files():
    return {p.name: p.read_bytes() for p in store.HOME.iterdir() if p.is_file()}


def test_without_protection_nothing_private_is_saved(web):
    answer = web.put("/api/portfolio", json=[{"cik": 42, "shares": 1}])
    assert answer.status_code == 409 and answer.json()["need"] == "protect" and not _files()


def test_the_password_must_be_typed_back_before_anything_changes(web):
    store.write_private(portfolio.FILE, [_one(42, "TMIL", 7)])
    shown = web.post("/api/protection/password", json={}).json()["password"]
    assert web.post("/api/protection", json={"password": "wrong"}).status_code == 400
    assert web.get("/api/protection").json() == {"state": "none", "old": True}
    answer = web.post("/api/protection", json={"password": shown.lower().replace("-", " ")}).json()
    assert answer == {"state": "open", "moved": ["portfolio.json"]}


def test_old_files_are_moved_and_nothing_readable_stays(home, keychain):
    old = [_one(42, "TMIL", 1234567)]
    store.write_private(portfolio.FILE, old)
    store.write_private("settings.json", {"sec_contact": "me@example.org", "finnhub_key": "secret-key-1"})
    vault.set_up(PASSWORD)
    assert vault.read(portfolio.FILE, []) == old and prices.key() == "secret-key-1"
    assert store.read_private("settings.json", {}) == {"sec_contact": "me@example.org"}
    every = b"".join(_files().values())
    assert not any(
        x in every
        for x in (b"1234567", b"TMIL", b"secret-key-1", PASSWORD.encode(), *(k.encode() for k in keychain.values()))
    )
    assert all((store.HOME / name).stat().st_mode & 0o077 == 0 for name in _files())


def test_a_move_that_was_interrupted_is_finished(home, keychain):
    vault.set_up(PASSWORD)
    store.write_private(portfolio.FILE, [_one(42, "TMIL", 3)])
    assert vault.move_old_files() == ["portfolio.json"] and vault.read(portfolio.FILE, [])[0]["shares"] == 3
    store.write_private(portfolio.FILE, [_one(42, "TMIL", 9)])  # a different one is not thrown away
    assert vault.move_old_files() == [] and (store.HOME / portfolio.FILE).exists()
    assert vault.read(portfolio.FILE, [])[0]["shares"] == 3


def test_a_backup_opens_on_another_mac_with_the_password_only(safe, keychain, tmp_path, monkeypatch):
    vault.write(portfolio.FILE, [_one(42, "TMIL", 8)])
    vault.write("key.json", {"finnhub": "good-key-1"})
    content = safe.get("/api/backup").content
    keychain.clear()  # another Mac: an empty folder and an empty Keychain
    vault._keys.clear()
    monkeypatch.setattr(store, "HOME", tmp_path / "other")
    assert vault.state() == "none"
    assert safe.post("/api/backup", content=content, headers={"x-password": "WRONG"}).status_code == 400
    assert vault.state() == "none" and not keychain
    assert safe.post("/api/backup", content=content, headers={"x-password": PASSWORD}).json()["holdings"] == 1
    vault._keys.clear()  # after a restart the key comes from the Keychain
    assert vault.read(portfolio.FILE, [])[0]["shares"] == 8 and prices.key() == "good-key-1"


def test_opening_a_backup_keeps_what_was_there(safe):
    vault.write(portfolio.FILE, [_one(42, "TMIL", 1)])
    content = vault.backup()
    vault.write(portfolio.FILE, [_one(42, "TMIL", 2)])
    old = vault.restore(content, PASSWORD)["old"]
    assert vault.read(portfolio.FILE, [])[0]["shares"] == 1
    kept = (store.HOME / old / "portfolio.json.enc").read_bytes()
    assert vault._open(vault._key(), portfolio.FILE, kept)[0]["shares"] == 2


def test_a_copied_folder_asks_for_the_password_once(safe, keychain):
    vault.write(portfolio.FILE, [_one(42, "TMIL", 4)])
    keychain.clear()
    vault._keys.clear()
    assert safe.get("/api/protection").json()["state"] == "locked"
    assert safe.get("/api/portfolio").status_code == 423
    assert safe.post("/api/protection/unlock", json={"password": "nope"}).status_code == 400
    assert safe.post("/api/protection/unlock", json={"password": PASSWORD}).json() == {"state": "open"}
    assert vault.read(portfolio.FILE, [])[0]["shares"] == 4 and keychain


def test_a_changed_or_swapped_file_is_refused_and_not_overwritten(safe):
    vault.write(portfolio.FILE, [_one(42, "TMIL", 4)])
    vault.write("history.json", [])
    path = store.HOME / "portfolio.json.enc"
    good = path.read_bytes()
    path.write_bytes((store.HOME / "history.json.enc").read_bytes())
    assert safe.get("/api/portfolio").status_code == 422
    path.write_bytes(good[:-9] + b"AAAAAAAA=")
    assert safe.get("/api/portfolio").status_code == 422 and path.read_bytes() != good


def test_a_new_recovery_password_replaces_the_old_one(safe, keychain):
    vault.write(portfolio.FILE, [_one(42, "TMIL", 4)])
    vault.change_password("ZZZZZ-ZZZZZ-ZZZZZ-ZZZZZ-ZZZZZ")
    keychain.clear()
    vault._keys.clear()
    with pytest.raises(vault.WrongPassword):
        vault.unlock(PASSWORD)
    vault.unlock("zzzzz zzzzz zzzzz zzzzz zzzzz")
    assert vault.read(portfolio.FILE, [])[0]["shares"] == 4


def test_new_passwords_are_long_and_different():
    made = {vault.new_password() for _ in range(50)}
    assert len(made) == 50 and all(len(vault._clean(x)) == 25 for x in made)
