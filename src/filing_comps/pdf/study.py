"""The test on Turkish reports: the answer key, saved runs and the score. Separate from the US study."""

import csv
import hashlib
import json
import time
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import httpx

from .. import score
from ..sec import ROOT
from . import pages, reader
from .turkish import BY_KEY, FIGURES, SCALE, parse_number

DATA = ROOT / "data" / "pdf"
PDFS = ROOT / "data" / "raw" / "pdf"
RUNS = DATA / "runs"
KEY = DATA / "answer_key.csv"
DEFAULT = "gemma4:12b"


@dataclass
class Truth:
    value: float | None
    printed: str
    page: int | None
    line: str


@dataclass
class Result:
    values: dict
    flags: dict
    marks: dict
    seconds: float


def reports(split: str | None = None) -> list[dict]:
    return [r for r in json.loads((DATA / "reports.json").read_text()) if split in (None, r["split"])]


@lru_cache
def parsed(ticker: str) -> pages.PdfReport:
    path = PDFS / f"{ticker}.pdf"
    if not path.exists():
        raise pages.CannotRead(f"{ticker}.pdf is not here yet. Run: uv run filing-comps pdf-fetch")
    return pages.read(path)


@lru_cache
def key() -> dict[str, dict]:
    """{ticker: {(figure, year): Truth}}. The file holds the amounts as printed, so a person can check it."""
    out: dict[str, dict] = defaultdict(dict)
    unit = {r["ticker"]: SCALE[r["units"]] for r in reports()}
    with KEY.open(encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter=";"):
            figure = BY_KEY[row["figure"]]
            for year, column in (("current", "2025"), ("prior", "2024")):
                text, value = row[column].strip(), None
                if text:
                    scale = 1 if figure.kind == "per_share" else unit[row["company"]]
                    value = reader.signed(figure, scale * sum(parse_number(p) for p in text.split(" + ")))
                out[row["company"]][(figure.key, year)] = Truth(
                    value, text, int(row["page"]) if row["page"] else None, row["line in the report"])
    return dict(out)


def key_hash() -> str:
    return hashlib.sha256(KEY.read_bytes()).hexdigest()[:12]


def run_file(model: str, ticker: str) -> Path:
    return RUNS / model.replace(":", "_").replace("/", "_") / f"{ticker}.json"


def run(model: str, ticker: str, client: httpx.Client) -> dict:
    """Read one report, or reuse the saved run if the model would receive exactly the same text."""
    report, path = parsed(ticker), run_file(model, ticker)
    mark = reader.fingerprint(report)
    if path.exists():
        saved = json.loads(path.read_text())
        if saved["fingerprint"] == mark:
            return saved
    out = {"model": model, "ticker": ticker, "fingerprint": mark, "answer_key": key_hash(),
           "read_at": time.strftime("%Y-%m-%d %H:%M"), "statements": reader.ask_all(model, report, client)}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1, ensure_ascii=False))
    return out


def result(model: str, ticker: str) -> Result | None:
    """Values, flags and marks from a saved run. None if there is no run that fits the current code."""
    report, seconds = parsed(ticker), 0.0
    if model == reader.RULES:
        answers = {s: reader.by_rules(s, report.found[s]) for s in reader.STATEMENTS}
    else:
        path = run_file(model, ticker)
        saved = json.loads(path.read_text()) if path.exists() else {}
        if saved.get("fingerprint") != reader.fingerprint(report):
            return None
        answers = {s: x["answer"] for s, x in saved["statements"].items()}
        seconds = sum(x["seconds"] for x in saved["statements"].values())
    values = reader.read_values(answers, report)
    truth = key()[ticker]
    marks = {k: score.verdict(values[k], truth[k]) for k in truth}
    return Result(values, reader.check(values, answers, report), marks, seconds)


def measure(model: str, split: str) -> dict | None:
    results = {r["ticker"]: result(model, r["ticker"]) for r in reports(split)}
    if None in results.values():
        return None
    out = score.summary({t: r.marks for t, r in results.items()})
    wrong = [(t, k) for t, r in results.items() for k, v in r.marks.items() if v != score.CORRECT]
    flagged = [(t, k) for t, r in results.items() for k in r.flags]
    given = [(t, k) for t, r in results.items() for k, v in r.marks.items()
             if v == score.CORRECT and r.values[k].sources and key()[t][k].page]
    # Right page and an exact copy: the click leads to the right place.
    cited = sum(all(s.ok for s in results[t].values[k].sources)
                and key()[t][k].page in {s.page for s in results[t].values[k].sources} for t, k in given)
    clean = out["n"] - len(flagged)
    out.update(errors=len(wrong), errors_flagged=len(set(wrong) & set(flagged)), flagged=len(flagged),
               unflagged_accuracy=1 - len(set(wrong) - set(flagged)) / clean if clean else None,
               citation_accuracy=cited / len(given) if given else None,
               seconds_per_report=sum(r.seconds for r in results.values()) / len(results),
               by_figure={f.key: sum(r.marks[(f.key, y)] == score.CORRECT for r in results.values()
                                     for y in reader.YEARS) / (2 * len(results)) for f in FIGURES})
    return out
