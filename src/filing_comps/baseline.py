"""The no-AI competitor: match line names with fixed patterns. If AI cannot beat this, AI is not worth it."""

import re

from . import metrics
from .finder import Found
from .report import parse_number
from .values import heading_units


def answer(statement: str, found: Found) -> dict:
    """Same output shape as a model, so it goes through the same scoring."""
    columns = [k for k, v in found.tables[0].columns.items() if "%" not in v]
    current, prior = (columns + ["A", "B"])[:2]
    units, share_units = heading_units(found)
    units = units or "millions"
    out = {"current_column": current, "prior_column": prior, "units": units, "share_units": share_units or units}
    for m in metrics.of(statement):
        out[m.key] = {"row": None, "current": None, "prior": None}
        for row_id, (_, row) in found.rows().items():
            if current not in row.cells or not re.search(m.baseline, row.label, re.I):
                continue
            size = abs(parse_number(row.cells[current].text) or 0)
            if (m.kind == "per_share" and size > 100) or (m.kind == "shares" and size < 100):
                continue
            out[m.key] = {"row": row_id, "current": row.cells[current].text,
                          "prior": row.cells[prior].text if prior in row.cells else None}
            break
    return out
