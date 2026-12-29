"""Financial ratios. Each one is a formula over extracted figures, so each can show its working."""

from collections.abc import Callable
from dataclasses import dataclass

Values = dict[str, float | None]


@dataclass(frozen=True)
class Ratio:
    key: str
    label: str
    kind: str  # percent, times, money, days
    formula: str
    needs: tuple[str, ...]
    compute: Callable[[Values], float | None]
    optional: tuple[str, ...] = ()  # counted as zero when the company does not print the line


def _gross(v):
    if v.get("gross_profit") is not None:
        return v["gross_profit"]
    return v["revenue"] - v["cost_of_revenue"]


def _debt(v):
    return v["long_term_debt"] + (v.get("short_term_debt") or 0)


def _ebitda(v):
    return v["operating_income"] + v["depreciation_amortization"] + (v.get("other_amortization") or 0)


def _net_debt(v):
    return _debt(v) - v["cash"] - (v.get("short_term_investments") or 0)


def _roic(v):
    """Empty when the tax rate is negative or above 50%: a one-off tax item would distort the answer."""
    if not _positive(v["pretax_income"]) or not 0 <= v["income_tax"] / v["pretax_income"] <= 0.5:
        return None
    after_tax = v["operating_income"] * (1 - v["income_tax"] / v["pretax_income"])
    return _over(after_tax, _positive(_net_debt(v) + v["equity"]))


def _positive(value):
    """Ratios on a negative base (Home Depot style negative equity) mean nothing, so show nothing."""
    return value if value and value > 0 else None


def _over(top, bottom):
    return None if bottom in (None, 0) else top / bottom


RATIOS: list[Ratio] = [
    Ratio("growth", "Revenue growth", "percent", "Revenue / last year's revenue - 1", ("revenue", "revenue_prior"),
          lambda v: v["revenue"] / v["revenue_prior"] - 1),
    Ratio("gross_margin", "Gross margin", "percent", "(Revenue - cost of revenue) / revenue",
          ("revenue", "cost_of_revenue"), lambda v: _gross(v) / v["revenue"], ("gross_profit",)),
    Ratio("operating_margin", "Operating margin", "percent", "Operating income / revenue",
          ("operating_income", "revenue"), lambda v: v["operating_income"] / v["revenue"]),
    Ratio("net_margin", "Net margin", "percent", "Net income / revenue", ("net_income", "revenue"),
          lambda v: v["net_income"] / v["revenue"]),
    Ratio("ebitda", "EBITDA", "money", "Operating income + depreciation and amortization",
          ("operating_income", "depreciation_amortization"), _ebitda, ("other_amortization",)),
    Ratio("fcf", "Free cash flow", "money", "Operating cash flow - capital expenditure",
          ("operating_cash_flow", "capex"), lambda v: v["operating_cash_flow"] - v["capex"]),
    Ratio("fcf_margin", "Free cash flow margin", "percent", "Free cash flow / revenue",
          ("operating_cash_flow", "capex", "revenue"),
          lambda v: (v["operating_cash_flow"] - v["capex"]) / v["revenue"]),
    Ratio("roe", "Return on equity", "percent", "Net income / year-end equity", ("net_income", "equity"),
          lambda v: _over(v["net_income"], _positive(v["equity"]))),
    Ratio("roic", "Return on invested capital", "percent",
          "Operating income x (1 - tax / pre-tax income) / (net debt + equity), at year end",
          ("operating_income", "income_tax", "pretax_income", "long_term_debt", "equity", "cash"),
          _roic, ("short_term_debt", "short_term_investments")),
    Ratio("current_ratio", "Current ratio", "times", "Current assets / current liabilities",
          ("current_assets", "current_liabilities"), lambda v: v["current_assets"] / v["current_liabilities"]),
    Ratio("net_debt", "Net debt", "money", "Long-term debt + debt due within a year - cash - short-term investments",
          ("long_term_debt", "cash"), _net_debt, ("short_term_debt", "short_term_investments")),
    Ratio("leverage", "Net debt / EBITDA", "times", "Net debt / EBITDA. Below zero means more cash than debt",
          ("long_term_debt", "cash", "operating_income", "depreciation_amortization"),
          lambda v: _over(_net_debt(v), _positive(_ebitda(v))),
          ("short_term_debt", "short_term_investments", "other_amortization")),
    Ratio("coverage", "Interest cover", "times",
          "Operating income / interest expense, or net interest if only that is printed",
          ("operating_income", "interest_expense"),
          lambda v: _over(_positive(v["operating_income"]), _positive(v["interest_expense"]))
          if _positive(v["operating_income"]) else None),
    Ratio("inventory_days", "Inventory days", "days", "Inventory / cost of revenue x 365",
          ("inventory", "cost_of_revenue"), lambda v: _over(v["inventory"] * 365, v["cost_of_revenue"])),
    Ratio("payout", "Cash returned / free cash flow", "percent", "(Dividends + buybacks) / free cash flow",
          ("operating_cash_flow", "capex"),
          lambda v: _over((v.get("dividends_paid") or 0) + (v.get("buybacks") or 0),
                          _positive(v["operating_cash_flow"] - v["capex"])), ("dividends_paid", "buybacks")),
    Ratio("sbc_share", "Stock compensation / revenue", "percent", "Stock compensation / revenue",
          ("stock_compensation", "revenue"), lambda v: v["stock_compensation"] / v["revenue"]),
]


def compute(current: Values, prior: Values | None = None) -> dict[str, float | None]:
    v = dict(current)
    v["revenue_prior"] = (prior or {}).get("revenue")
    out = {}
    for r in RATIOS:
        ready = all(v.get(n) is not None for n in r.needs)
        try:
            out[r.key] = r.compute(v) if ready else None
        except ZeroDivisionError:
            out[r.key] = None
    return out
