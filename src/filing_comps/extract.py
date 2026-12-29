"""Ask a local model to read one statement at a time through Ollama. Nothing leaves the machine.

The model does one small job: say which row and column holds each figure, and copy it exactly as printed.
It never does arithmetic. Scaling, signs, totals and ratios are ordinary code (see values.py).
"""

import hashlib
import json
import re
import time
from pathlib import Path

import httpx

from . import finder, metrics
from .sec import ROOT

OLLAMA = "http://localhost:11434"
RUNS = ROOT / "data" / "runs"
UNITS = ["ones", "thousands", "millions", "billions"]
OPTIONS = {"temperature": 0, "seed": 7, "num_ctx": 8192, "num_predict": 1600}
NAMES = {"income": "income statement", "balance": "balance sheet", "cashflow": "cash flow statement"}

PROMPT = """You read one {name} from a company's annual report and copy figures from it.

Each line is: ROW | LINE | value in column A | value in column B | ...

Find these figures:
{asks}

Rules:
- "current_column" is the column of the most recent fiscal year. "prior_column" is the fiscal year before it. \
Ignore columns that show percentages.
- For each figure give the row id, and copy the value from the current and the prior column exactly as printed, \
with any brackets.
- Copy only. Never add, subtract or estimate.
- If the statement has no line for a figure, set row, current and prior to null. Several figures may be missing. \
Do not use a similar line instead.
- "units" is the unit of the money amounts. "share_units" is the unit of the share counts; \
it can be different, so read the heading.

{statement}"""


def schema(statement: str) -> dict:
    text = {"type": ["string", "null"]}
    item = {"type": "object", "properties": {"row": text, "current": text, "prior": text},
            "required": ["row", "current", "prior"]}
    keys = [m.key for m in metrics.of(statement)]
    props = {"current_column": {"type": "string"}, "prior_column": {"type": "string"},
             "units": {"type": "string", "enum": UNITS}, "share_units": {"type": "string", "enum": UNITS},
             **{k: item for k in keys}}
    return {"type": "object", "properties": props, "required": list(props)}


def prompt(statement: str, rendered: str) -> str:
    asks = "\n".join(f"- {m.key}: {m.ask}" for m in metrics.of(statement))
    return PROMPT.format(name=NAMES[statement], asks=asks, statement=rendered)


def fingerprint() -> str:
    """One hash over what the model sees: page code, prompt, definitions and settings. Runs with different
    hashes never mix. It does not cover the answer key or the ratios, which can change without a new run."""
    here = Path(__file__).parent
    code = "".join((here / f).read_text() for f in ("report.py", "finder.py"))
    asks = "".join(m.key + m.ask for m in metrics.METRICS)
    return hashlib.sha256((code + PROMPT + asks + json.dumps(OPTIONS)).encode()).hexdigest()[:12]


def ask(model: str, statement: str, rendered: str, client: httpx.Client) -> dict:
    body = {"model": model, "stream": False, "think": False, "format": schema(statement), "options": OPTIONS,
            "keep_alive": "10m", "messages": [{"role": "user", "content": prompt(statement, rendered)}]}
    started = time.time()
    r = client.post(f"{OLLAMA}/api/chat", json=body)
    if r.status_code == 400 and "think" in r.text:
        body.pop("think")
        r = client.post(f"{OLLAMA}/api/chat", json=body)
    r.raise_for_status()
    data = r.json()
    text = data["message"]["content"]
    return {"answer": _parse(text), "raw": text, "seconds": round(time.time() - started, 2),
            "load_seconds": round(data.get("load_duration", 0) / 1e9, 2),
            "tokens_in": data.get("prompt_eval_count", 0), "tokens_out": data.get("eval_count", 0),
            "generation_seconds": round(data.get("eval_duration", 0) / 1e9, 2)}


def _parse(text: str) -> dict | None:
    match = re.search(r"\{.*\}", text, re.S)
    try:
        return json.loads(match.group(0)) if match else None
    except json.JSONDecodeError:
        return None


def folder(model: str, tag: str = "") -> Path:
    return RUNS / (model.replace(":", "_").replace("/", "_") + tag)


def run(model: str, ticker: str, found: dict[str, finder.Found], client: httpx.Client, tag: str = "",
        fresh: bool = False) -> dict:
    """Read all three statements, or reuse a saved run made with exactly the same inputs.

    `fresh` always asks the model and saves nothing, so a demo cannot change the published results."""
    path = folder(model, tag) / f"{ticker}.json"
    mark = fingerprint()
    if path.exists() and not fresh:
        saved = json.loads(path.read_text())
        if saved["fingerprint"] == mark:
            return saved
    out = {"model": model, "ticker": ticker, "fingerprint": mark, "statements": {}}
    for name in metrics.STATEMENT_ORDER:
        out["statements"][name] = ask(model, name, finder.render(found[name]), client)
    if not fresh:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(out, indent=1, ensure_ascii=False))
    return out
