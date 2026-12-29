"""Mark the tool against the expected answers.

uv run python data/tool_check/mark.py 2      (or 1, for the first sample)
"""

import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from filing_comps.tool.company import Company

HERE = Path(__file__).parent
KEYS = (
    "revenue cost_of_revenue gross_profit operating_income interest_expense pretax_income income_tax net_income "
    "operating_cash_flow capex dividends_paid buybacks cash short_term_investments current_assets current_liabilities "
    "debt total_assets total_liabilities equity eps_diluted shares_diluted dividend_per_share"
).split()
PER_SHARE = ("eps_diluted", "dividend_per_share")


def expected(sample: str) -> list[tuple[int, float, list[str]]]:
    rows = []
    for text in (HERE / f"sample_{sample}_expected.txt").read_text().splitlines():
        if text and not text.startswith("#"):
            about, values = text.split("|")
            cik, scale = about.split()
            rows.append((int(cik), float(scale), values.split()))
            assert len(rows[-1][2]) == len(KEYS), cik
    return rows


def close(value: float, answer: float, scale: float, exact: bool) -> bool:
    return abs(value - answer) <= (0.51 * scale if scale > 1 and not exact else 0.0051 * scale)


def verdict(figure: dict, answer: str, scale: float) -> str:
    """`answer` is a number, N for "no such line", * for "not judged", or two fair readings such as 5/N."""
    if answer == "*":
        return "not judged"
    options = answer.split("/")
    numbers = [float(x) * scale for x in options if x != "N"]
    value, state = figure["value"], figure["state"]
    if value is None:
        if "N" in options:
            return "right: not reported" if state == "not_reported" else "too careful: there is no line"
        return "WRONG: said not reported" if state == "not_reported" else "missing"
    if any(close(value, n, scale, "." in answer) for n in numbers):
        return "right number"
    first = figure["changes"][0]["value"] if figure.get("changes") else None
    if first is not None and any(close(first, n, scale, False) for n in numbers):
        return "a later change by the company"
    return "WRONG number" if numbers else "from the notes, not on the statement"


def main(sample: str) -> None:
    ends = {c["cik"]: c["end"] for c in json.loads((HERE / f"sample_{sample}.json").read_text())}
    rows = expected(sample)
    with ThreadPoolExecutor(3) as pool:
        companies = list(pool.map(lambda r: Company(r[0]), rows))
        columns = list(pool.map(lambda c: c.table("year", 1)[0], companies))
    count: Counter = Counter()
    for (cik, scale, answers), company, column in zip(rows, companies, columns, strict=True):
        if column["end"] != ends[cik]:
            print(f"{company.name}: shows {column['end']}, expected {ends[cik]}")
        for key, answer in zip(KEYS, answers, strict=True):
            figure = column["figures"][key]
            got = verdict(figure, answer, 1 if key in PER_SHARE else scale)
            count[got] += 1
            if not got.startswith(("right", "not judged")):
                print(f"{company.name[:26]:26} {key:22} {got}. Expected {answer}, got {figure['value']}")
    print()
    for name, n in count.most_common():
        print(f"{n:4} {name}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "2")
