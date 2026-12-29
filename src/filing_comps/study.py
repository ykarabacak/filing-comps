"""Measure every reader on the same filings, and gather everything the website and workbook need."""

import copy
import json
import random
import re
from collections import defaultdict

import httpx

from . import extra_lines, extract, pipeline, ratios, score
from .finder import Found
from .metrics import BY_KEY, METRICS, scored
from .report import parse_number
from .values import Reading

YEARS = ("current", "prior")
SIZES_GB = {"qwen3.5:9b": 6.6, "gemma4:12b": 8.0, "granite4.2:8b": 5.4, "ministral-3:8b": 6.0, "qwen3.5:4b": 3.3}


def measure(model: str, split: str) -> dict | None:
    """All headline numbers for one reader on one split. None if any company has no finished run."""
    group = pipeline.companies(split)
    results = {c.ticker: pipeline.saved(model, c) for c in group}
    if any(r is None for r in results.values()):
        return None
    marks = {t: r.marks for t, r in results.items()}
    out = score.summary(marks)

    by_metric: dict[str, list[bool]] = defaultdict(list)
    flagged_wrong = flagged_right = wrong = 0
    cited = cited_right = 0
    for c in group:
        r, key = results[c.ticker], pipeline.prepare(c).key
        for (metric, year), verdict in r.marks.items():
            good, flagged = verdict == score.CORRECT, (metric, year) in r.flags
            by_metric[metric].append(good)
            wrong += not good
            flagged_wrong += flagged and not good
            flagged_right += flagged and good
            reading, truth = r.values[(metric, year)], key[(metric, year)]
            if good and reading.value is not None and truth.cell:
                cited += 1
                cited_right += (reading.row, reading.column) == truth.cell and bool(reading.grounded)
    total = out["n"]
    left = total - flagged_wrong - flagged_right
    out.update(
        by_metric={k: sum(v) / len(v) for k, v in by_metric.items()},
        flagged=flagged_wrong + flagged_right, errors_flagged=flagged_wrong, errors=wrong,
        unflagged=left, unflagged_accuracy=1 - (wrong - flagged_wrong) / left if left else None,
        citation_accuracy=cited_right / cited if cited else None,
        seconds_per_report=sum(r.seconds for r in results.values()) / len(group),
    )
    return out


def compare(a: str, b: str, split: str, rounds: int = 4000) -> dict:
    """Difference in accuracy between two readers on the same companies, with a 95% range."""
    diffs = []
    for c in pipeline.companies(split):
        x, y = pipeline.saved(a, c).marks, pipeline.saved(b, c).marks
        diffs.append([(x[k] == score.CORRECT) - (y[k] == score.CORRECT) for k in x])
    rng, results = random.Random(1), []
    for _ in range(rounds):
        sample = [rng.choice(diffs) for _ in diffs]
        results.append(sum(map(sum, sample)) / sum(map(len, sample)))
    results.sort()
    return {"a": a, "b": b, "difference": sum(map(sum, diffs)) / sum(map(len, diffs)),
            "low": results[int(0.025 * rounds)], "high": results[int(0.975 * rounds)]}


# ---------- Is the model reading, or remembering? ----------

def scramble(found: dict[str, Found], seed: str) -> dict[str, Found]:
    """Same page, same layout, every digit replaced. A model that recites from memory will now be wrong."""
    rng, out = random.Random(seed), {}
    for name, f in found.items():
        new = copy.deepcopy(f)
        for table in new.tables:
            for row in table.rows:
                for cell in row.cells.values():
                    first = [True]

                    def digit(_m, first=first):
                        low, first[0] = (1 if first[0] else 0), False
                        return str(rng.randint(low, 9))

                    cell.text = re.sub(r"\d", digit, cell.text)
        out[name] = new
    return out


def memory_test(model: str, client: httpx.Client | None, split: str = "test") -> dict | None:
    """Run (or load, when client is None) the scrambled test."""
    correct = recited = total = 0
    for c in pipeline.companies(split):
        p = pipeline.prepare(c)
        fake = scramble(p.found, c.ticker)
        path = extract.folder(model, "_scrambled") / f"{c.ticker}.json"
        if client is None and not path.exists():
            return None
        run = extract.run(model, c.ticker, fake, client, tag="_scrambled")
        if run["fingerprint"] != extract.fingerprint():
            return None
        got = pipeline.read_values({k: s["answer"] for k, s in run["statements"].items()}, fake)
        rows = {r.id: r for f in fake.values() for t in f.tables for r in t.rows}
        for m in METRICS:
            for year in YEARS:
                truth, reading = p.key[(m.key, year)], got[(m.key, year)]
                if not truth.value or truth.cell is None or truth.cell[0] not in rows:
                    continue
                shown = parse_number(rows[truth.cell[0]].cells[truth.cell[1]].text)
                said = parse_number(reading.printed)
                total += 1
                if said is not None and abs(abs(said) - abs(shown)) < 1e-9:
                    correct += 1
                elif reading.value and abs(abs(reading.value) / abs(truth.value) - 1) <= 1e-6:
                    recited += 1
    return {"model": model, "n": total, "read_the_page": correct / total, "recited": recited}


# ---------- Export for the website ----------

def _reading(r: Reading, verdict: str | None, truth, flags: list[str]) -> dict:
    out = {"v": r.value, "p": r.printed, "t": r.table, "r": r.row, "c": r.column, "g": r.page, "a": r.anchor,
           "l": r.label, "ok": r.grounded, "f": flags, "m": verdict, "k": truth.value, "ka": truth.anchor,
           "kc": truth.cell}
    return {k: v for k, v in out.items() if v not in (None, [], "")}


def plain(values: dict, year: str) -> dict[str, float | None]:
    return {m.key: values[(m.key, year)].value for m in scored()}


def ratio_table(values: dict, extras: dict) -> dict[str, dict[str, float | None]]:
    now, before = ({**plain(values, y), **{k: x.value for (k, year), x in extras.items() if year == y}} for y in YEARS)
    return {"current": ratios.compute(now, before), "prior": ratios.compute(before)}


def site_data(models: list[str]) -> tuple[dict, dict[str, dict]]:
    group = pipeline.companies("test")
    readers = [m for m in models if measure(m, "test")] + [pipeline.BASELINE]
    order = sorted(readers, key=lambda m: -measure(m, "test")["accuracy"])
    default = max((m for m in readers if m != pipeline.BASELINE),
                  key=lambda m: ((measure(m, "dev") or {"accuracy": 0})["accuracy"]))
    companies, readings, ratio_values, tables = [], defaultdict(dict), defaultdict(dict), {}
    for c in group:
        p = pipeline.prepare(c)
        companies.append({
            "ticker": c.ticker, "name": c.name, "group": c.group, "period_end": p.filing.period_end,
            "filed": p.filing.filed, "url": p.filing.url, "pages": p.report.pages,
            "found": {n: [t.page for t in f.tables] for n, f in p.found.items()},
            "extras": {y: {k: {"v": x.value, "l": x.label, "g": x.page}
                           for (k, year), x in p.extras.items() if year == y} for y in YEARS},
        })
        used = {t.id: t for f in p.found.values() for t in f.tables}
        tables[c.ticker] = {
            t.id: {"page": t.page, "heading": t.heading, "columns": t.columns,
                   "rows": [{"id": r.id, "label": r.label, "cells": {k: x.text for k, x in r.cells.items()}}
                            for r in t.rows]} for t in used.values()}
        for m in readers:
            r = pipeline.saved(m, c)
            readings[m][c.ticker] = {
                y: {q.key: _reading(r.values[(q.key, y)], r.marks[(q.key, y)], p.key[(q.key, y)],
                                    r.flags.get((q.key, y), [])) for q in scored()} for y in YEARS}
            ratio_values[m][c.ticker] = ratio_table(r.values, p.extras)
    data = {
        "fingerprint": extract.fingerprint(), "default": default, "baseline": pipeline.BASELINE,
        "models": [{"id": m, "size_gb": SIZES_GB.get(m), "test": measure(m, "test"), "dev": measure(m, "dev")}
                   for m in order],
        "versus_baseline": [compare(m, pipeline.BASELINE, "test") for m in order if m != pipeline.BASELINE],
        "memory": memory_test(default, None),
        "metrics": [{"key": m.key, "label": m.label, "statement": m.statement, "kind": m.kind} for m in scored()],
        "ratios": [{"key": r.key, "label": r.label, "kind": r.kind, "formula": r.formula,
                    "needs": [n for n in r.needs + r.optional if n in BY_KEY],
                    "extras": [e.key for e in extra_lines.RULES if e.key in r.optional]} for r in ratios.RATIOS],
        "extraLabels": {e.key: e.label for e in extra_lines.RULES},
        "companies": companies, "readings": readings, "ratioValues": ratio_values,
    }
    return data, tables


def write_site(models: list[str], folder) -> dict:
    data, tables = site_data(models)
    (folder / "tables").mkdir(parents=True, exist_ok=True)
    (folder / "site.json").write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False))
    for ticker, t in tables.items():
        (folder / "tables" / f"{ticker}.json").write_text(json.dumps(t, separators=(",", ":"), ensure_ascii=False))
    return data
