"""Read the figures from the tables of a PDF report, with a local model or with keyword rules.

The model names rows and copies text. Plain code does the rest: it adds parts, sets signs and units,
checks that every copied amount really stands in the named cell, and looks for sums that do not close.
"""

import hashlib
import json
import re
import time
from dataclasses import dataclass, field

import httpx

from ..extract import NAMES, OLLAMA, _parse
from ..finder import Found, render
from .pages import PdfReport
from .turkish import BY_KEY, FIGURES, SCALE, Figure, fold, is_restated, of, parse_number, unit_of

YEARS = ("current", "prior")
STATEMENTS = ("income", "balance", "cashflow")
RULES = "rules"
OPTIONS = {"temperature": 0, "seed": 7, "num_ctx": 12288, "num_predict": 2400}

PROMPT = """You read one {name} from a Turkish company's annual report and copy figures from it.

Each line is: ROW | LINE | value in column A | value in column B | ...

Find these figures:
{asks}

Rules:
- "current_column" is the column of the most recent year. "prior_column" is the year before it.
- For each figure give a list of lines. For each line give the row id, and copy the value from the current and the \
prior column exactly as printed, with any brackets, dots and commas.
- Give one line for each figure. Only {several} may have more than one line.
- Copy only. Never add, subtract or estimate.
- If the statement has no line for a figure, give an empty list. Several figures may be missing. \
Do not use a similar line instead.
- "units" is the unit of the money amounts: "bin" means thousands, "milyon" means millions, neither means ones.

{statement}"""


@dataclass
class Source:
    """One printed amount and its place."""
    printed: str
    table: str | None = None
    row: str | None = None
    column: str | None = None
    label: str | None = None
    page: int | None = None
    anchor: str | None = None
    ok: bool = False  # the copied text is exactly what the cited cell says


@dataclass
class Reading:
    key: str
    year: str
    value: float | None = None  # in full lira, or lira per share
    sources: list[Source] = field(default_factory=list)


# ---------- The model ----------

def prompt(statement: str, found: Found) -> str:
    figures = of(statement)
    several = " and ".join(f.key for f in figures if f.parts)
    return PROMPT.format(name=NAMES[statement], asks="\n".join(f"- {f.key}: {f.ask}" for f in figures),
                         several=several, statement=render(found))


def schema(statement: str) -> dict:
    text = {"type": "string"}
    line = {"type": "object", "properties": {"row": text, "current": text, "prior": text},
            "required": ["row", "current", "prior"]}
    props = {"current_column": text, "prior_column": text, "units": {"type": "string", "enum": list(SCALE)},
             **{f.key: {"type": "array", "items": line, "maxItems": 8 if f.parts else 1} for f in of(statement)}}
    return {"type": "object", "properties": props, "required": list(props)}


def fingerprint(report: PdfReport) -> str:
    """One hash over exactly what the model receives. A saved run with another hash is never reused."""
    sent = [[prompt(s, report.found[s]), schema(s)] for s in STATEMENTS]
    return hashlib.sha256(json.dumps([sent, OPTIONS]).encode()).hexdigest()[:12]


def ask(model: str, statement: str, found: Found, client: httpx.Client) -> dict:
    body = {"model": model, "stream": False, "think": False, "format": schema(statement), "options": OPTIONS,
            "keep_alive": "10m", "messages": [{"role": "user", "content": prompt(statement, found)}]}
    started = time.time()
    r = client.post(f"{OLLAMA}/api/chat", json=body)
    r.raise_for_status()
    data = r.json()
    text = data["message"]["content"]
    return {"answer": _parse(text), "raw": text, "seconds": round(time.time() - started, 2),
            "tokens_in": data.get("prompt_eval_count", 0), "tokens_out": data.get("eval_count", 0)}


def ask_all(model: str, report: PdfReport, client: httpx.Client) -> dict:
    return {s: ask(model, s, report.found[s], client) for s in STATEMENTS}


# ---------- The keyword rules, for comparison ----------

def by_rules(statement: str, found: Found) -> dict:
    """The same answer format as the model, from the patterns in turkish.py."""
    columns = list(found.tables[0].columns)[:2]
    rows = [(i, fold(r.label), [r.cells[c].text if c in r.cells else None for c in columns])
            for i, (_, r) in found.rows().items()]
    answer: dict = {"current_column": columns[0], "prior_column": columns[1], "units": None}
    for f in of(statement):
        part = rows
        if f.after:
            part = part[next((i for i, r in enumerate(part) if re.search(f.after, r[1])), len(part)):]
        if f.before:
            part = part[:next((i for i, r in enumerate(part) if i and re.search(f.before, r[1])), len(part))]
        hits, rule = [], f.rule
        if f.fallback and not any(re.search(rule, r[1]) and any(r[2]) for r in part):
            rule = f.fallback
        for n, row in enumerate(part):
            if not re.search(rule, row[1]):
                continue
            if any(row[2]):
                hits.append(row)
            elif f.parts:  # a heading without amounts: take the lines with a dash below it
                for below in part[n + 1:]:
                    if not re.match(r"[-–−•]", below[1]):
                        break
                    hits.append(below)
        hits = hits if f.parts else hits[:1]
        answer[f.key] = [{"row": i, "current": v[0] or "", "prior": v[1] or ""} for i, _, v in hits]
    return answer


# ---------- From copied text to numbers ----------

def unit(statement: str, answer: dict | None, found: Found) -> tuple[str | None, str | None]:
    """The unit by rule from the heading, and by the model. The rule wins, the model fills in."""
    said = (answer or {}).get("units")
    rule = next((u for t in found.tables if (u := unit_of(" ".join(t.heading)))), None)
    return rule or said, said


def signed(figure: Figure, value: float) -> float:
    return abs(value) if figure.sign == "abs" else (-value or 0.0) if figure.sign == "flip" else value


def total_line(numbers: list[float]) -> int | None:
    """If one of three or more lines is the sum of the others, it is their total, and adding it would count twice."""
    if len(numbers) < 3:
        return None
    return next((i for i, n in enumerate(numbers) if n and abs(sum(numbers) - 2 * n) <= 2), None)


def readings(statement: str, answer: dict | None, found: Found) -> dict[tuple[str, str], Reading]:
    out, rows, answer = {}, found.rows(), answer or {}
    scale = SCALE.get(unit(statement, answer, found)[0] or "ones")
    columns = {y: (re.findall(r"\b[A-D]\b", str(answer.get(f"{y}_column", "")).upper()) or [None])[0] for y in YEARS}
    for f in of(statement):
        lines = {str(x.get("row")): x for x in answer.get(f.key) or [] if isinstance(x, dict)}  # a row counts once
        for year in YEARS:
            reading, numbers = Reading(f.key, year), []
            for name, line in lines.items():
                number = parse_number(line.get(year))
                if number is None:
                    continue
                numbers.append(number)
                source = Source(str(line[year]), column=columns[year])
                match = re.search(r"\d+", name)
                table, row = rows.get(f"R{match.group(0)}" if match else "", (None, None))
                if row:
                    source.table, source.row, source.label, source.page = table.id, row.id, row.label, table.page
                    cell = row.cells.get(columns[year] or "")
                    if cell and parse_number(cell.text) == number:
                        source.ok, source.anchor = True, cell.anchor
                reading.sources.append(source)
            whole = total_line(numbers)
            if whole is not None:
                numbers, reading.sources = [numbers[whole]], [reading.sources[whole]]
            if numbers:
                reading.value = signed(f, sum(numbers) * (1 if f.kind == "per_share" else scale))
            out[(f.key, year)] = reading
    return out


def read_values(answers: dict[str, dict | None], report: PdfReport) -> dict[tuple[str, str], Reading]:
    return {k: r for s in STATEMENTS for k, r in readings(s, answers.get(s), report.found[s]).items()}


# ---------- Checks that need no answer key ----------

def restated(report: PdfReport) -> bool:
    return any(is_restated(" ".join(t.heading)) for f in report.found.values() for t in f.tables)


def check(values: dict, answers: dict, report: PdfReport) -> dict[tuple[str, str], list[str]]:
    """Reasons to look at a figure again. A flag is a doubt, not a correction."""
    flags: dict[tuple[str, str], list[str]] = {}

    def flag(keys, year, text):
        for k in keys:
            if text not in flags.setdefault((k, year), []):
                flags[(k, year)].append(text)

    rules = read_values({s: by_rules(s, report.found[s]) for s in STATEMENTS}, report)
    for (key, year), r in values.items():
        if any(not s.ok for s in r.sources):
            flag([key], year, "The copied amount is not in the cited cell")
        other = rules[(key, year)].value
        if (r.value or 0) != (other or 0) and abs((r.value or 0) - (other or 0)) > 1e-6 * abs(other or 0):
            flag([key], year, "The keyword rules read something else")
        assets = values[("total_assets", year)].value
        if BY_KEY[key].kind == "money" and r.value and assets and abs(r.value) < 1e-6 * assets:
            flag([key], year, "Very small next to the other amounts. A number may be cut")

    for s in STATEMENTS:
        keys, found = [f.key for f in of(s)], report.found[s]
        by_heading, said = unit(s, answers.get(s), found)
        for year in YEARS:
            if s in report.doubts:
                flag(keys, year, report.doubts[s])
            if by_heading is None or (said and said != by_heading):
                flag(keys, year, "The unit is not certain")
        years = [re.findall(r"20\d\d", h) for h in list(found.tables[0].columns.values())[:2]]
        picked = [str((answers.get(s) or {}).get(f"{y}_column", "")) for y in YEARS]
        if all(years) and max(years[0]) < max(years[1]) and "A" in picked[0].upper():
            flag(keys, "current", "The older year may be in the first column")

    # Sums that must close. A gap is fine if that very amount is printed on the page, as with minority shares.
    def closes(statement, year, keys, gap):
        have = [values[(k, year)].value for k in keys]
        if None in have:
            return
        rest, size = gap(*have), max(abs(v) for v in have)
        scale = SCALE.get(unit(statement, answers.get(statement), report.found[statement])[0] or "ones")
        printed = [abs(parse_number(c.text) or 0) * scale for t in report.found[statement].tables
                   for r in t.rows for c in r.cells.values()]
        close = 3 * scale
        if abs(rest) > close and not any(abs(abs(rest) - p) <= close for p in printed) and size:
            flag(keys, year, "These lines do not add up: " + ", ".join(BY_KEY[k].label.lower() for k in keys))

    for y in YEARS:
        closes("income", y, ("revenue", "cost_of_revenue", "gross_profit"), lambda r, c, g: r - c - g)
        closes("income", y, ("pretax_income", "income_tax", "net_income"), lambda p, t, n: p - t - n)
        closes("balance", y, ("total_assets", "current_liabilities", "noncurrent_liabilities", "equity"),
               lambda a, c, n, e: a - c - n - e)
    return flags


KEYS = [f.key for f in FIGURES]
