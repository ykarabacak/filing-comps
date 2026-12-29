import pytest

from filing_comps import report

NS = "us-gaap:"


def fact(concept, text, end, start=None, scale=6, sign=None, dim=False, ident="f-1"):
    ctx = f"{'d' if start else 'i'}-{end}{'-dim' if dim else ''}"
    s = ' sign="-"' if sign else ""
    return (f'<ix:nonFraction name="{NS}{concept}" contextRef="{ctx}" scale="{scale}"{s} id="{ident}" '
            f'format="ixt:num-dot-decimal">{text}</ix:nonFraction>')


def contexts():
    out = ""
    for end, start in (("2025-12-31", "2025-01-01"), ("2024-12-31", "2024-01-01")):
        out += (f'<xbrli:context id="d-{end}"><xbrli:period><xbrli:startDate>{start}</xbrli:startDate>'
                f"<xbrli:endDate>{end}</xbrli:endDate></xbrli:period></xbrli:context>")
        out += (f'<xbrli:context id="i-{end}"><xbrli:period><xbrli:instant>{end}</xbrli:instant>'
                "</xbrli:period></xbrli:context>")
    return f'<div style="display:none"><ix:header>{out}</ix:header></div>'


def line(label, concept, now, before, instant=False, scale=6):
    cells = ""
    for value, end, start in ((now, "2025-12-31", "2025-01-01"), (before, "2024-12-31", "2024-01-01")):
        negative = value.startswith("(")
        body = value.strip("()")
        inner = fact(concept, body, end, None if instant else start, scale, negative, ident=f"{concept}-{end}")
        cells += f"<td>$</td><td>{'(' if negative else ''}{inner}</td><td>{')' if negative else ''}</td>"
    return f"<tr><td>{label}</td>{cells}</tr>"


def table(title, rows):
    head = '<tr><td></td><td colspan="3">2025</td><td colspan="3">2024</td></tr>'
    return f"<p>{title}</p><p>(In millions, except per share data; shares in thousands)</p><table>{head}{rows}</table>"


PAGE = '<div style="page-break-after:always"></div>'


@pytest.fixture
def small_report(tmp_path):
    """A made-up company with the same structure as a real filing."""
    income = table("CONSOLIDATED STATEMENTS OF INCOME", "".join([
        line("Total revenue", "Revenues", "1,000", "800"), line("Cost of sales", "CostOfRevenue", "600", "500"),
        line("Gross profit", "GrossProfit", "400", "300"),
        line("Operating income", "OperatingIncomeLoss", "200", "150"),
        line("Income before income taxes", "IncomeLossFromContinuingOperationsBeforeIncomeTaxes", "190", "140"),
        line("Provision for income taxes", "IncomeTaxExpenseBenefit", "40", "30"),
        line("Net income", "NetIncomeLoss", "150", "110"),
        line("Diluted earnings per share", "EarningsPerShareDiluted", "1.50", "1.10", scale=0),
        line("Diluted shares", "WeightedAverageNumberOfDilutedSharesOutstanding", "100,000", "100,000", scale=3)]))
    balance = table("CONSOLIDATED BALANCE SHEETS", "".join([
        line("Cash and cash equivalents", "CashAndCashEquivalentsAtCarryingValue", "50", "40", True),
        line("Total current assets", "AssetsCurrent", "300", "250", True),
        line("Total assets", "Assets", "900", "800", True),
        line("Commercial paper", "CommercialPaper", "20", "10", True),
        line("Current portion of long-term debt", "LongTermDebtCurrent", "30", "—", True),
        line("Total current liabilities", "LiabilitiesCurrent", "200", "180", True),
        line("Long-term debt", "LongTermDebtNoncurrent", "250", "240", True),
        line("Total liabilities", "Liabilities", "500", "460", True),
        line("Total shareholders' equity", "StockholdersEquity", "400", "340", True)]))
    cash = table("CONSOLIDATED STATEMENTS OF CASH FLOWS", "".join([
        line("Net income", "NetIncomeLoss", "150", "110"),
        line("Depreciation and amortization", "DepreciationDepletionAndAmortization", "60", "55"),
        line("Net cash provided by operating activities", "NetCashProvidedByUsedInOperatingActivities", "230", "170"),
        line("Purchases of property and equipment", "PaymentsToAcquirePropertyPlantAndEquipment", "(80)", "(70)"),
        line("Net cash used in investing activities", "NetCashProvidedByUsedInInvestingActivities", "(80)", "(70)"),
        line("Net cash used in financing activities", "NetCashProvidedByUsedInFinancingActivities", "(90)", "(60)")]))
    decoy = ("<p>Results of operations</p><table><tr><td></td><td>2025</td><td>2024</td><td>Change</td></tr>"
             + "".join(f"<tr><td>{n}</td><td>{a}</td><td>{b}</td><td>9%</td></tr>" for n, a, b in
                       (("Revenue", "1,000", "800"), ("Cost of sales", "600", "500"), ("Gross profit", "400", "300"),
                        ("Operating income", "200", "150"), ("Net income", "150", "110"))) + "</table>")
    path = tmp_path / "report.htm"
    path.write_text(f"<html><body>{contexts()}<p>Cover</p>{PAGE}{decoy}{PAGE}{income}{PAGE}{balance}{PAGE}{cash}"
                    "</body></html>")
    return report.load(path)
