"""Turn what a reader copied into comparable numbers, each with its source cell. Plain code, no AI."""

import re
from dataclasses import dataclass

from . import metrics
from .finder import Found
from .report import parse_number

SCALE = {"ones": 1, "thousands": 1e3, "millions": 1e6, "billions": 1e9}


@dataclass
class Reading:
    metric: str
    year: str
    value: float | None
    printed: str | None = None
    table: str | None = None
    row: str | None = None
    column: str | None = None
    label: str | None = None
    page: int | None = None
    anchor: str | None = None
    grounded: bool | None = None  # True: the copied text is exactly what the cited cell says


def heading_units(found: Found) -> tuple[str | None, str | None]:
    """Read '(In millions, except shares in thousands)' with a rule, to check the model's answer."""
    first = found.tables[0]
    text = " ".join(first.heading + list(first.columns.values())).lower()
    units = re.findall(r"thousands|millions|billions", text)
    if not units:
        return None, None
    shares = re.search(r"shares?[^.;]*?(thousands|millions|billions)", text)
    return units[0], shares.group(1) if shares else None


def _row_id(value) -> str | None:
    match = re.search(r"\d+", str(value)) if value is not None else None
    return f"R{match.group(0)}" if match else None


def _letter(value) -> str | None:
    match = re.search(r"\b([A-Z])\b", str(value or "").strip().upper())
    return match.group(1) if match else None


def readings(statement: str, answer: dict | None, found: Found) -> list[Reading]:
    out = []
    answer = answer or {}
    rows = found.rows()
    columns = {"current": _letter(answer.get("current_column")), "prior": _letter(answer.get("prior_column"))}
    for m in metrics.of(statement):
        item = answer.get(m.key)
        item = item if isinstance(item, dict) else {}
        for year in ("current", "prior"):
            printed = item.get(year)
            number = parse_number(printed)
            if number is None:
                out.append(Reading(m.key, year, None))
                continue
            unit = {"money": answer.get("units"), "shares": answer.get("share_units"), "per_share": "ones"}[m.kind]
            value = number * SCALE.get(unit, 1)
            if m.sign == "abs":
                value = abs(value)
            reading = Reading(m.key, year, value, str(printed), column=columns[year], grounded=False)
            pair = rows.get(_row_id(item.get("row")) or "")
            if pair:
                table, row = pair
                reading.table, reading.row, reading.label, reading.page = table.id, row.id, row.label, table.page
                cell = row.cells.get(columns[year] or "")
                if cell and parse_number(cell.text) == number:
                    reading.grounded, reading.anchor = True, cell.anchor
            out.append(reading)
    return _tax_sign(out) if statement == "income" else out


def _tax_sign(items: list[Reading]) -> list[Reading]:
    """Some companies print tax as (1,234) meaning a cost. Pick the sign that leads from pre-tax to net income."""
    by = {(r.metric, r.year): r for r in items}
    for year in ("current", "prior"):
        tax, pre, net = (by[(k, year)] for k in ("income_tax", "pretax_income", "net_income"))
        if None not in (tax.value, pre.value, net.value):
            size = abs(tax.value)
            tax.value = min((size, -size), key=lambda s: abs(pre.value - s - net.value))
    return items


def table_of(items: list[Reading]) -> dict[tuple[str, str], Reading]:
    """Readings by (metric, year), with the two short-term debt lines also summed into one figure."""
    out = {(r.metric, r.year): r for r in items}
    for year in ("current", "prior"):
        parts = [out.get((p, year)) for p in metrics.PARTS]
        present = [p for p in parts if p and p.value is not None]
        # The same cell cited for both lines is one debt, not two.
        if len(present) == 2 and present[0].row and present[0].row == present[1].row:
            present = present[:1]
        total = Reading("short_term_debt", year, None)
        if present:
            lead = max(present, key=lambda p: p.value)
            total = Reading("short_term_debt", year, sum(p.value for p in present),
                            " + ".join(p.printed for p in present), lead.table, lead.row, lead.column,
                            " + ".join(p.label or "?" for p in present), lead.page, lead.anchor,
                            all(p.grounded for p in present))
        out[("short_term_debt", year)] = total
    return out
