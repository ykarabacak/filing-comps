"""The ratios. Each one is a short formula over the lines, so it can show its working.

`terms` lists the lines a formula needs. Most of them must be known. For a line in `zero_if_none`, a company
that has no such line simply has none of it (no short-term investments, no debt), so it counts as zero. That
only happens after we read the balance sheet and saw that the line is not there. "Not found" is never zero.

The formulas are not ours. Each one follows the textbook or authority named in `source`, and `note` says where
there is no single standard. Checked against those pages on 28 December 2026.
"""

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Ratio:
    key: str
    label: str
    group: str
    explain: str
    formula: str
    terms: tuple[str, ...]
    compute: Callable[..., float | None]
    excel: str  # the same formula for the Excel file
    source: "Source"
    note: str = ""  # said when books disagree, or when there is no official definition
    kind: str = "percent"  # percent, times, money
    zero_if_none: tuple[str, ...] = ()
    quarters: bool = True
    not_for_banks: bool = False
    empty_when: str = ""  # why compute() can return nothing


@dataclass(frozen=True)
class Source:
    name: str
    url: str


OPENSTAX = "https://openstax.org/books/principles-finance/pages/"
OPENSTAX_ACCOUNTING = Source(
    "OpenStax, Principles of Financial Accounting, appendix A",
    "https://openstax.org/books/principles-financial-accounting/pages/a-financial-statement-analysis",
)
LIQUIDITY = Source("OpenStax, Principles of Finance, 6.3", OPENSTAX + "6-3-liquidity-ratios")
PROFITABILITY = Source(
    "OpenStax, Principles of Finance, 6.6", OPENSTAX + "6-6-profitability-ratios-and-the-dupont-method"
)
DAMODARAN = Source(
    "Aswath Damodaran, NYU Stern, definitions",
    "https://pages.stern.nyu.edu/~adamodar/New_Home_Page/definitions.html",
)
SEC_STAFF = Source(
    "SEC staff, Non-GAAP Financial Measures, question 102.07",
    "https://www.sec.gov/rules-regulations/staff-guidance/corporation-finance-interpretations/non-gaap-financial-measures",
)
CFI = Source(
    "Corporate Finance Institute, Net debt", "https://corporatefinanceinstitute.com/resources/valuation/net-debt/"
)

# Lines of an earlier period that a formula needs, and the line they repeat.
EARLIER = {
    "revenue_before": ("revenue", "Revenue, prior year"),
    "equity_before": ("equity", "Shareholders' equity, prior year"),
}


def _on_average(profit, now, before):
    """Return on average equity. With negative equity at either end the answer would have no meaning."""
    return profit / ((now + before) / 2) if now > 0 and before > 0 else None


def _share(top, bottom):
    return top / bottom if bottom and bottom > 0 else None


RATIOS: list[Ratio] = [
    Ratio(
        "growth",
        "Revenue growth",
        "profit",
        "Change in revenue from the same period of the prior year.",
        "Revenue / prior-year revenue - 1",
        ("revenue", "revenue_before"),
        lambda r, b: None if b <= 0 else r / b - 1,
        "{revenue}/{revenue_before}-1",
        OPENSTAX_ACCOUNTING,
        empty_when="Prior-year revenue is zero or negative.",
    ),
    Ratio(
        "gross_margin",
        "Gross margin",
        "profit",
        "Gross profit as a percentage of revenue.",
        "Gross profit / revenue",
        ("gross_profit", "revenue"),
        _share,
        "{gross_profit}/{revenue}",
        DAMODARAN,
        empty_when="No revenue in the period.",
    ),
    Ratio(
        "operating_margin",
        "Operating margin",
        "profit",
        "Operating income as a percentage of revenue.",
        "Operating income / revenue",
        ("operating_income", "revenue"),
        _share,
        "{operating_income}/{revenue}",
        DAMODARAN,
        empty_when="No revenue in the period.",
    ),
    Ratio(
        "net_margin",
        "Net margin",
        "profit",
        "Net income as a percentage of revenue.",
        "Net income / revenue",
        ("net_income", "revenue"),
        _share,
        "{net_income}/{revenue}",
        PROFITABILITY,
        empty_when="No revenue in the period.",
    ),
    Ratio(
        "interest_cover",
        "Interest coverage",
        "profit",
        "Number of times operating income covers interest expense.",
        "Operating income / interest expense",
        ("operating_income", "interest_expense"),
        _share,
        "{operating_income}/{interest_expense}",
        DAMODARAN,
        "The source uses EBIT, earnings before interest and tax. Reported operating income is used here. "
        "Some definitions of EBIT also include non-operating income.",
        kind="times",
        not_for_banks=True,
        empty_when="Interest expense is zero or negative.",
    ),
    Ratio(
        "free_cash_flow",
        "Free cash flow",
        "cash",
        "Operating cash flow after capital expenditure. Debt service and other mandatory payments are not deducted.",
        "Operating cash flow - capital expenditure",
        ("operating_cash_flow", "capex"),
        lambda o, c: o - c,
        "{operating_cash_flow}-{capex}",
        SEC_STAFF,
        "The SEC staff describe this as the typical calculation and note that there is no uniform definition.",
        kind="money",
        zero_if_none=("capex",),
    ),
    Ratio(
        "net_debt",
        "Net debt",
        "owns",
        "Total debt less cash and short-term investments. A negative amount is a net cash position.",
        "Total debt - cash and cash equivalents - short-term investments",
        ("debt", "cash", "short_term_investments"),
        lambda d, c, s: d - c - s,
        "{debt}-{cash}-{short_term_investments}",
        CFI,
        "There is no official definition. The source also counts lease obligations as debt. They are excluded here.",
        kind="money",
        zero_if_none=("debt", "short_term_investments"),
        not_for_banks=True,
    ),
    Ratio(
        "current_ratio",
        "Current ratio",
        "owns",
        "Current assets relative to current liabilities, a measure of short-term liquidity.",
        "Current assets / current liabilities",
        ("current_assets", "current_liabilities"),
        _share,
        "{current_assets}/{current_liabilities}",
        LIQUIDITY,
        kind="times",
        empty_when="Current liabilities are zero.",
    ),
    Ratio(
        "return_on_equity",
        "Return on equity",
        "owns",
        "Net income as a percentage of average shareholders' equity.",
        "Net income / average of opening and closing shareholders' equity",
        ("net_income", "equity", "equity_before"),
        _on_average,
        "{net_income}/AVERAGE({equity},{equity_before})",
        PROFITABILITY,
        "Some data providers divide by closing equity, so their figure can differ.",
        quarters=False,
        empty_when="Opening or closing equity is zero or negative, so the ratio is not meaningful.",
    ),
]
BY_KEY = {r.key: r for r in RATIOS}
