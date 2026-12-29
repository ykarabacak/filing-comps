"""Put the steps together: report -> pages -> model -> values -> checks -> score."""

import json
from dataclasses import dataclass
from functools import cache

import httpx

from . import answer_key, baseline, checks, extra_lines, extract, finder, report, score, sec, values
from .companies import COMPANIES, Company

# Only models that finished all 20 test companies. README.md says what happened to the other three.
MODELS = ["qwen3.5:9b", "gemma4:12b"]
DEFAULT = "gemma4:12b"  # best on the practice companies, chosen before the test results were seen
BASELINE = "keyword rules"


@dataclass
class Prepared:
    company: Company
    filing: sec.Filing
    report: report.Report
    found: dict[str, finder.Found]
    key: dict
    rules: dict[str, dict]
    rule_values: dict
    extras: dict  # lines for the ratios that no reader is scored on


@dataclass
class Result:
    values: dict
    flags: dict
    marks: dict
    seconds: float


def read_values(answers: dict[str, dict | None], found: dict[str, finder.Found]) -> dict:
    return values.table_of([r for name, f in found.items() for r in values.readings(name, answers.get(name), f)])


@cache
def prepare(company: Company) -> Prepared:
    path = sec.RAW / company.ticker / "report.htm"
    if not path.exists():
        raise sec.NotDownloaded(f"The report of {company.name} is not on this machine. "
                                "Run: SEC_CONTACT=you@example.com uv run filing-comps fetch")
    doc = report.load(path)
    found = finder.find(doc)
    rules = {name: baseline.answer(name, f) for name, f in found.items()}
    return Prepared(company, sec.load_filing(company.ticker), doc, found,
                    score.key_table(answer_key.build(doc)), rules, read_values(rules, found),
                    extra_lines.read(found, rules))


def evaluate(p: Prepared, answers: dict[str, dict | None], run: dict | None = None) -> Result:
    v = read_values(answers, p.found)
    steps = list(run["statements"].values()) if run else []
    return Result(
        v, checks.run(v, p.rule_values, p.found, answers), score.mark(v, p.key),
        sum(s["seconds"] - s["load_seconds"] for s in steps),
    )


def read(model: str, company: Company, client: httpx.Client, fresh: bool = False) -> Result:
    """Run a model on one company, or load its saved run. A fresh run never replaces the saved one."""
    p = prepare(company)
    if model == BASELINE:
        return evaluate(p, p.rules)
    run = extract.run(model, company.ticker, p.found, client, fresh=fresh)
    return evaluate(p, {k: s["answer"] for k, s in run["statements"].items()}, run)


def saved(model: str, company: Company) -> Result | None:
    """A finished run with the current fingerprint, or None. Never calls a model."""
    p = prepare(company)
    if model == BASELINE:
        return evaluate(p, p.rules)
    path = extract.folder(model) / f"{company.ticker}.json"
    if not path.exists():
        return None
    run = json.loads(path.read_text())
    if run["fingerprint"] != extract.fingerprint():
        return None
    return evaluate(p, {k: s["answer"] for k, s in run["statements"].items()}, run)


def companies(split: str) -> list[Company]:
    return [c for c in COMPANIES if split in ("all", c.split)]
