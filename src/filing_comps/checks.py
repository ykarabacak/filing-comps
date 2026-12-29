"""Decide which numbers a person should look at, without knowing the right answer.

These checks run on any filing, including one with no answer key. The study then measures how many real
mistakes they catch.
"""

from .finder import Found
from .values import Reading, heading_units

Values = dict[tuple[str, str], Reading]


def _close(a: float, b: float, tolerance: float) -> bool:
    return abs(a - b) <= tolerance * max(abs(a), abs(b), 1e-9)


def run(values: Values, second: Values, found: dict[str, Found], answers: dict[str, dict | None]) -> dict:
    """Return {(metric, year): [reasons]} for every number that needs a look."""
    flags: dict[tuple[str, str], list[str]] = {k: [] for k in values}

    def flag(keys, year, reason):
        for k in keys:
            if (k, year) in flags:
                flags[(k, year)].append(reason)

    for (metric, year), r in values.items():
        if r.value is not None and not r.grounded:
            flag([metric], year, "The copied value does not match the cell it cites")
        other = second.get((metric, year))
        if other is not None:
            if r.value is None and other.value:
                flag([metric], year, f"Marked as not printed, but the keyword reader found “{other.label}”")
            elif r.value and other.value and not _close(r.value, other.value, 1e-6):
                flag([metric], year, f"The keyword reader picked a different line, “{other.label}”")

    for name, f in found.items():
        units, _ = heading_units(f)
        said = (answers.get(name) or {}).get("units")
        if units and said and units != said:
            for metric, year in values:
                if _statement(metric) == name:
                    flag([metric], year, f"The heading says {units}, the model said {said}")

    for year in ("current", "prior"):
        v = {m: r.value for (m, y), r in values.items() if y == year}

        def have(*names, v=v):
            return all(v.get(n) is not None for n in names)

        if have("revenue", "cost_of_revenue", "gross_profit") and not _close(
            v["revenue"] - v["cost_of_revenue"], v["gross_profit"], 0.005
        ):
            flag(["revenue", "cost_of_revenue", "gross_profit"], year, "Revenue less cost is not gross profit")
        if have("pretax_income", "income_tax", "net_income") and not _close(
            v["pretax_income"] - v["income_tax"], v["net_income"], 0.15
        ):
            flag(["pretax_income", "income_tax", "net_income"], year, "Pre-tax income less tax is far from net income")
        if have("net_income", "shares_diluted", "eps_diluted") and v["shares_diluted"] and abs(
            v["net_income"] / v["shares_diluted"] - v["eps_diluted"]
        ) > max(0.02, 0.02 * abs(v["eps_diluted"])):
            flag(["net_income", "shares_diluted", "eps_diluted"], year, "Net income per share is not diluted EPS")
        if have("total_assets", "total_liabilities", "equity") and not _close(
            v["total_liabilities"] + v["equity"], v["total_assets"], 0.03
        ):
            flag(["total_assets", "total_liabilities", "equity"], year, "Liabilities plus equity do not match assets")
        for part, whole in (("cash", "current_assets"), ("inventory", "current_assets"),
                            ("current_assets", "total_assets"), ("short_term_debt", "current_liabilities"),
                            ("operating_income", "revenue"), ("gross_profit", "revenue")):
            if have(part, whole) and v[part] > v[whole] * 1.001:
                flag([part, whole], year, f"{part} is larger than {whole}")
    return {k: list(dict.fromkeys(reasons)) for k, reasons in flags.items() if reasons}


def _statement(metric: str) -> str:
    from .metrics import BY_KEY

    return BY_KEY[metric].statement
