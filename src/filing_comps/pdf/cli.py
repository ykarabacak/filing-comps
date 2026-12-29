"""Commands for PDF reports: uv run filing-comps pdf ..."""

import hashlib
import json
from pathlib import Path

import httpx
import typer
from rich.console import Console
from rich.table import Table

from .. import score
from ..extract import NAMES
from . import pages, reader, site, study
from .turkish import FIGURES

app = typer.Typer(help="Read annual reports as PDFs. Made for Turkish companies.", no_args_is_help=True)
console = Console()


def _stop(message: str):
    console.print(f"[red]{message}[/red]")
    raise typer.Exit(1)


def _numbers(text: str) -> list[int]:
    """'130-133,140' -> [130, 131, 132, 133, 140]"""
    out = []
    for part in text.split(","):
        first, _, last = part.partition("-")
        out += range(int(first), int(last or first) + 1)
    return out


@app.command()
def add(file: Path, name: str = typer.Option(None, help="Company name for the table"),
        pages_: str = typer.Option(None, "--pages", help="Where the statements are, such as 130-135"),
        model: str = typer.Option(study.DEFAULT, help="A model in Ollama, or 'rules' for no AI")):
    """Read one PDF, show every figure with its page and line, and put it on your local website."""
    if not file.exists():
        _stop(f"There is no file {file}")
    try:
        report = pages.read(file, _numbers(pages_) if pages_ else None)
    except pages.CannotRead as e:
        _stop(str(e))
    for s, found in report.found.items():
        where = ", ".join(str(p) for p in dict.fromkeys(t.page for t in found.tables))
        console.print(f"  {NAMES[s]} found on page {where}")
    if model == reader.RULES:
        answers = {s: reader.by_rules(s, report.found[s]) for s in reader.STATEMENTS}
    else:
        waiting = f"{model} is reading on this machine, about 3 minutes"
        with console.status(waiting), httpx.Client(timeout=900) as client:
            answers = {s: x["answer"] for s, x in reader.ask_all(model, report, client).items()}
    name = name or file.stem
    values, flags = site.add(file, name, model, report, answers)
    info = site.about(report)
    _show(values, flags)
    if info["restated"]:
        console.print("\nBoth years are in the money of the latest year end (TMS 29), so growth is after inflation.")
    console.print("There is no answer key for this report. Check the figures you use. To click through them:\n"
                  "  uv run filing-comps site, then open PDF reports\n")


def _show(values: dict, flags: dict):
    table = Table(box=None, header_style="bold")
    for title, side in (("Figure, millions", "left"), ("This year", "right"), ("Last year", "right"),
                        ("Page", "right"), ("Line in the report", "left"), ("Check", "left")):
        table.add_column(title, justify=side)
    for f in FIGURES:
        now, before = values[(f.key, "current")], values[(f.key, "prior")]
        reasons = flags.get((f.key, "current"), []) + flags.get((f.key, "prior"), [])

        def text(r, f=f):
            return "[dim]not printed[/dim]" if r.value is None else (
                f"{r.value:,.4g}" if f.kind == "per_share" else f"{r.value / 1e6:,.1f}")

        lines = now.sources or before.sources
        table.add_row(f.label, text(now), text(before), str(lines[0].page or "") if lines else "",
                      " + ".join((s.label or "?")[:44] for s in lines),
                      f"[yellow]look: {reasons[0]}[/yellow]" if reasons else "[green]ok[/green]")
    console.print(table)


@app.command()
def fetch():
    """Download the Turkish reports of the test, and check that they are the same files."""
    study.PDFS.mkdir(parents=True, exist_ok=True)
    for r in study.reports():
        path = study.PDFS / f"{r['ticker']}.pdf"
        if not path.exists():
            answer = httpx.get(r["url"], follow_redirects=True, timeout=300, headers={"User-Agent": "Mozilla/5.0"})
            answer.raise_for_status()
            path.write_bytes(answer.content)
        same = hashlib.sha256(path.read_bytes()).hexdigest() == r["sha256"]
        verdict = "ok" if same else "[red]not the file that was tested[/red]"
        console.print(f"{r['ticker']:6} {r['name']:18} {verdict}")


@app.command()
def run(tickers: list[str] = typer.Argument(None), model: str = study.DEFAULT):
    """Read test reports one at a time, about 3 minutes each. Finished runs are reused."""
    with httpx.Client(timeout=900) as client:
        for ticker in tickers or [r["ticker"] for r in study.reports()]:
            study.run(model, ticker, client)
            r = study.result(model, ticker)
            right = sum(v == score.CORRECT for v in r.marks.values())
            print(f"{ticker:6} {right}/{len(r.marks)} right, {r.seconds:.0f}s", flush=True)


@app.command()
def results():
    """The score on the Turkish reports, from saved runs."""
    table = Table(box=None, header_style="bold")
    for h in ("Reports", "Reader", "Right", "Wrong", "Missed", "Made up", "Flagged", "Caught", "Right page",
              "Time"):
        table.add_column(h, justify="left" if h in ("Reports", "Reader") else "right")
    for split in ("test", "practice"):
        for model in (study.DEFAULT, reader.RULES):
            s = study.measure(model, split)
            if s is None:
                table.add_row(split, model, "not finished")
                continue
            table.add_row(split, model, f"{s['correct']} of {s['n']}", str(s["wrong"]), str(s["missed"]),
                          str(s["made_up"]), str(s["flagged"]), f"{s['errors_flagged']} of {s['errors']}",
                          f"{s['citation_accuracy']:.1%}", f"{s['seconds_per_report']:.0f}s")
    console.print(table)


@app.command()
def export():
    """Write the data for the PDF reports page of the website."""
    data = site.export()
    console.print(json.dumps({"companies": [c["name"] for c in data["companies"]]}, ensure_ascii=False))
