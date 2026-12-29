"""Ratios for reports under Turkish rules (TFRS). They are not the same as the US ratios:

  * Growth is after inflation when the report restates last year (TMS 29).
  * Debt includes leases, because TFRS puts nearly all leases on the balance sheet. So free cash flow is
    counted after lease payments.
  * EBITDA follows Turkish practice: gross profit less marketing, administration and research costs, plus
    depreciation. The printed operating profit is not used, because it holds currency gains on trade debts.
"""

from ..ratios import Ratio, Values, _over, _positive


def _ebitda(v):
    costs = sum(v.get(k) or 0 for k in ("marketing_expenses", "admin_expenses", "rnd_expenses"))
    return v["gross_profit"] - costs + v["depreciation_amortization"]


def _fcf(v):
    return v["operating_cash_flow"] - v["capex"] - (v.get("lease_payments") or 0)


def _net_debt(v):
    return (v.get("long_term_debt") or 0) + (v.get("short_term_debt") or 0) - v["cash"] - (
        v.get("short_term_investments") or 0)


EBITDA = ("gross_profit", "depreciation_amortization")
COSTS = ("marketing_expenses", "admin_expenses", "rnd_expenses")
DEBT = ("long_term_debt", "short_term_debt", "short_term_investments")
CASH = ("operating_cash_flow", "capex")

RATIOS = [
    Ratio("growth", "Revenue growth", "percent", "Revenue / last year's revenue in the same report - 1",
          ("revenue", "revenue_prior"), lambda v: _over(v["revenue"], v["revenue_prior"]) - 1),
    Ratio("gross_margin", "Gross margin", "percent", "Gross profit / revenue", ("gross_profit", "revenue"),
          lambda v: v["gross_profit"] / v["revenue"]),
    Ratio("operating_margin", "Operating margin", "percent", "Operating profit / revenue",
          ("operating_income", "revenue"), lambda v: v["operating_income"] / v["revenue"]),
    Ratio("net_margin", "Net margin", "percent", "Net profit / revenue", ("net_income", "revenue"),
          lambda v: v["net_income"] / v["revenue"]),
    Ratio("ebitda", "EBITDA", "money",
          "Gross profit - marketing - administration - research costs + depreciation and amortization",
          EBITDA, _ebitda, COSTS),
    Ratio("ebitda_margin", "EBITDA margin", "percent", "EBITDA / revenue", (*EBITDA, "revenue"),
          lambda v: _ebitda(v) / v["revenue"], COSTS),
    Ratio("inflation_share", "Inflation gain / revenue", "percent",
          "Inflation gain or loss / revenue. Next to the net margin, it shows how much profit is an inflation effect",
          ("monetary_gain", "revenue"), lambda v: v["monetary_gain"] / v["revenue"]),
    Ratio("fcf", "Free cash flow after leases", "money", "Operating cash flow - capital expenditure - lease payments",
          CASH, _fcf, ("lease_payments",)),
    Ratio("roe", "Return on equity", "percent", "Net profit / year-end equity", ("net_income", "equity"),
          lambda v: _over(v["net_income"], _positive(v["equity"]))),
    Ratio("current_ratio", "Current ratio", "times", "Current assets / current liabilities",
          ("current_assets", "current_liabilities"), lambda v: v["current_assets"] / v["current_liabilities"]),
    Ratio("net_debt", "Net debt with leases", "money",
          "Debt due within a year + long-term debt - cash - short-term investments", ("cash",), _net_debt, DEBT),
    Ratio("leverage", "Net debt / EBITDA", "times", "Net debt / EBITDA. Below zero means more cash than debt",
          ("cash", *EBITDA), lambda v: _over(_net_debt(v), _positive(_ebitda(v))), (*DEBT, *COSTS)),
    Ratio("inventory_days", "Inventory days", "days", "Inventory / cost of sales x 365",
          ("inventory", "cost_of_revenue"), lambda v: _over(v["inventory"] * 365, v["cost_of_revenue"])),
    Ratio("payout", "Cash returned / free cash flow", "percent", "(Dividends + buybacks) / free cash flow after leases",
          CASH, lambda v: _over((v.get("dividends_paid") or 0) + (v.get("buybacks") or 0), _positive(_fcf(v))),
          ("lease_payments", "dividends_paid", "buybacks")),
]


def compute(current: Values, prior: Values | None = None) -> dict[str, float | None]:
    v = {**current, "revenue_prior": (prior or {}).get("revenue")}
    out = {}
    for r in RATIOS:
        try:
            out[r.key] = r.compute(v) if all(v.get(n) is not None for n in r.needs) else None
        except (ZeroDivisionError, TypeError):
            out[r.key] = None
    return out
