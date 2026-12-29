"""Mark a reader against the answer key.

correct            right value, or right to say the line is not printed
wrong value        a different number
missed             the line is printed, the reader said it is not
made up            the line is not printed, the reader gave a number anyway
"""

import random
from collections import Counter

from . import metrics
from .answer_key import Answer
from .values import Reading

CORRECT, WRONG, MISSED, MADE_UP = "correct", "wrong", "missed", "made_up"


def key_table(answers: list[Answer]) -> dict[tuple[str, str], Answer]:
    out = {(a.metric, a.year): a for a in answers}
    for year in ("current", "prior"):
        parts = [out[(p, year)] for p in metrics.PARTS]
        lead = next((p for p in parts if p.value), parts[0])
        out[("short_term_debt", year)] = Answer(
            "short_term_debt", year, metrics.add_parts({p.metric: p.value for p in parts}),
            lead.concept, lead.anchor, lead.cell)
    return out


def verdict(reading: Reading, truth: Answer) -> str:
    got, want = reading.value, truth.value
    if want is None:
        # A dash or zero on a line that does not exist changes nothing in the table.
        return CORRECT if not got else MADE_UP
    if got is None:
        return CORRECT if want == 0 else MISSED
    return CORRECT if abs(got - want) <= 1e-6 * max(1.0, abs(want)) else WRONG


def mark(values: dict, key: dict) -> dict[tuple[str, str], str]:
    return {(m.key, y): verdict(values[(m.key, y)], key[(m.key, y)])
            for m in metrics.scored() for y in ("current", "prior")}


def interval(by_company: dict[str, list[bool]], rounds: int = 4000) -> tuple[float, float]:
    """95% range from resampling companies, because numbers from one filing fail together."""
    names, rng, results = list(by_company), random.Random(1), []
    for _ in range(rounds):
        sample = [by_company[rng.choice(names)] for _ in names]
        results.append(sum(map(sum, sample)) / sum(map(len, sample)))
    results.sort()
    return results[int(0.025 * rounds)], results[int(0.975 * rounds)]


def summary(marks: dict[str, dict]) -> dict:
    """marks: {ticker: {(metric, year): verdict}}"""
    flat = [v for m in marks.values() for v in m.values()]
    counts = Counter(flat)
    low, high = interval({t: [v == CORRECT for v in m.values()] for t, m in marks.items()})
    return {"n": len(flat), "accuracy": counts[CORRECT] / len(flat), "low": low, "high": high,
            **{k: counts[k] for k in (CORRECT, WRONG, MISSED, MADE_UP)}}
