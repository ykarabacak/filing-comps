"""Command line entry point."""

import time

import httpx
import typer
from rich.console import Console
from rich.table import Table

from . import extract, pipeline, score, sec, study, workbook
from .companies import BY_TICKER, COMPANIES, Company
from .metrics import scored
from .pdf.cli import app as pdf_app

app = typer.Typer(help="Annual reports to a sourced comparison table, with local AI.", no_args_is_help=True)
app.add_typer(pdf_app, name="pdf")
console = Console()
SITE = sec.ROOT / "web" / "public" / "data"


def _pick(tickers: list[str] | None) -> list[Company]:
    return [BY_TICKER[t.upper()] for t in tickers] if tickers else COMPANIES


def _fetch(company: Company, metadata_only: bool = False) -> sec.Filing:
    filing = sec.fetch_metadata(company)
    if not metadata_only:
        try:
            sec.fetch_document(filing)
        except sec.MissingContact as e:
            console.print(f"[red]{e}[/red]")
            raise typer.Exit(1) from None
    return filing


@app.command()
def fetch(tickers: list[str] = typer.Argument(None), metadata_only: bool = False):
    """Download the latest annual reports and XBRL facts from the SEC, once."""
    for c in _pick(tickers):
        filing = _fetch(c, metadata_only)
        console.print(f"{c.ticker:5} fiscal year ended {filing.period_end}  {filing.document}")


@app.command()
def read(ticker: str, model: str = pipeline.DEFAULT,
         cik: int = typer.Option(None, help="For a company not in the study"),
         fresh: bool = typer.Option(False, help="Ask the model again. The saved run is kept")):
    """Read one company now and show every figure with its source. This is the live demo."""
    ticker = ticker.upper()
    company = BY_TICKER.get(ticker) or (Company(ticker, ticker, cik, "Other", "none") if cik else None)
    if company is None:
        console.print(f"[red]{ticker} is not in the study. Add --cik with its SEC number.[/red]")
        raise typer.Exit(1)
    _fetch(company)
    p = pipeline.prepare(company)
    console.print(f"\n[bold]{company.name}[/bold], year ended {p.filing.period_end}: {p.report.pages} pages")
    for name, f in p.found.items():
        console.print(f"  {extract.NAMES[name]} found on page {', '.join(str(t.page) for t in f.tables)}")
    with console.status(f"{model} is reading 3 statements on this machine"), httpx.Client(timeout=900) as client:
        r = pipeline.read(model, company, client, fresh)
    table = Table(box=None, header_style="bold")
    for name, side in (("Figure", "left"), ("This year", "right"), ("Last year", "right"), ("Page", "right"),
                       ("Line in the report", "left"), ("Check", "left")):
        table.add_column(name, justify=side)
    for m in scored():
        now, before = r.values[(m.key, "current")], r.values[(m.key, "prior")]
        flags = r.flags.get((m.key, "current"), []) + r.flags.get((m.key, "prior"), [])
        note = "[yellow]look: " + flags[0] + "[/yellow]" if flags else "[green]ok[/green]"
        table.add_row(m.label, _show(now.value, m.kind), _show(before.value, m.kind), str(now.page or ""),
                      (now.label or "")[:44], note)
    console.print(table)
    right = sum(v == score.CORRECT for v in r.marks.values())
    console.print(f"\nMarked against the company's XBRL data: [bold]{right} of {len(r.marks)} right[/bold]. "
                  f"{r.seconds:.0f} seconds of model time, nothing sent to the cloud.\n")


def _show(value: float | None, kind: str) -> str:
    if value is None:
        return "[dim]not printed[/dim]"
    return f"{value:,.2f}" if kind == "per_share" else f"{value / 1e6:,.1f}m"


@app.command()
def run(models: list[str] = typer.Option(pipeline.MODELS, "--model"), split: str = "test"):
    """Run models over a split. Finished runs are reused, so this can be stopped and restarted."""
    with httpx.Client(timeout=900) as client:
        for model in models:
            for c in pipeline.companies(split):
                r = pipeline.read(model, c, client)
                right = sum(v == score.CORRECT for v in r.marks.values())
                print(f"{model:16} {c.ticker:5} {right}/{len(r.marks)} right, {r.seconds:.0f}s", flush=True)


@app.command()
def memory(model: str = pipeline.DEFAULT):
    """Run the scrambled-numbers test: does the model read the page or recite what it remembers?"""
    with httpx.Client(timeout=900) as client:
        print(study.memory_test(model, client))


@app.command()
def results(split: str = "test"):
    """Show the accuracy table from saved runs."""
    table = Table(box=None, header_style="bold")
    for h in ("Reader", "Right", "95% range", "Wrong", "Missed", "Made up", "Errors flagged", "Unflagged right",
              "Right cell", "Seconds"):
        table.add_column(h, justify="left" if h == "Reader" else "right")
    for m in [*pipeline.MODELS, pipeline.BASELINE]:
        s = study.measure(m, split)
        if s is None:
            table.add_row(m, "not finished")
            continue
        table.add_row(m, f"{s['accuracy']:.1%}", f"{s['low']:.1%} to {s['high']:.1%}", str(s["wrong"]),
                      str(s["missed"]), str(s["made_up"]), f"{s['errors_flagged']} of {s['errors']}",
                      f"{s['unflagged_accuracy']:.1%}", f"{s['citation_accuracy']:.1%}",
                      f"{s['seconds_per_report']:.0f}")
    console.print(table)


@app.command()
def export():
    """Write the website data and the Excel workbook from saved runs."""
    data = study.write_site(pipeline.MODELS, SITE)
    path = SITE.parent / "filing-comps.xlsx"
    workbook.build(data, path)
    console.print(f"Wrote {SITE}/site.json and {path.name}. Table shown by default: {data['default']}")


@app.command("open")
def open_tool(port: int = 8321, browser: bool = True):
    """Open the tool: search, company pages, compare, Excel lists and your portfolio."""
    import socket
    import threading
    import webbrowser

    import uvicorn

    address = f"http://localhost:{port}"
    if not (sec.ROOT / "web" / "dist" / "index.html").exists():
        console.print("[red]Build the pages first: cd web && npm install && npm run build[/red]")
        raise typer.Exit(1)

    def running() -> bool:
        with socket.socket() as s:
            return s.connect_ex(("127.0.0.1", port)) == 0

    if running():
        from .tool.server import newest_change

        try:
            other = httpx.get(f"{address}/api/version", timeout=5).json()
        except (httpx.HTTPError, ValueError):
            other = {}
        if other.get("program") != "filing-comps":
            console.print("[red]An older copy is still open. Close its Terminal window, then open this again.[/red]")
            raise typer.Exit(1)
        if other["version"] == newest_change():
            console.print("The tool is already open.")
            if browser:
                webbrowser.open(address)
            return
        console.print("Replacing the older copy.")
        httpx.post(f"{address}/api/stop", timeout=5)
        for _ in range(50):
            if not running():
                break
            time.sleep(0.2)
    console.print(f"[bold]{address}[/bold]  Keep this window open. Close it, or press Ctrl+C, to stop.")
    if browser:
        threading.Timer(1.5, webbrowser.open, [address]).start()
    uvicorn.run("filing_comps.tool.server:app", host="127.0.0.1", port=port, log_level="warning")


@app.command()
def site(port: int = 8080):
    """Open the test of the PDF reader, the first part of this project. Works without internet."""
    import functools
    import http.server
    import webbrowser

    folder = sec.ROOT / "web" / "dist"
    if not (folder / "proof.html").exists():
        console.print("[red]Build it first: cd web && npm install && npm run build[/red]")
        raise typer.Exit(1)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(folder))
    with http.server.ThreadingHTTPServer(("127.0.0.1", port), handler) as server:
        console.print(f"http://localhost:{port}/proof.html  (Ctrl+C to stop)")
        webbrowser.open(f"http://localhost:{port}/proof.html")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def main():
    """Show the problems a new user will meet as one line, not as a stack trace."""
    try:
        app()
    except sec.NotDownloaded as e:
        console.print(f"[red]{e}[/red]")
    except httpx.ConnectError:
        console.print("[red]No connection. For a model run, start Ollama. For a download, check the internet.[/red]")
    except httpx.HTTPStatusError as e:
        hint = " Is the model downloaded? Try: ollama pull gemma4:12b" if "11434" in str(e.request.url) else ""
        console.print(f"[red]{e.request.url} answered {e.response.status_code}.{hint}[/red]")
    else:
        return
    raise SystemExit(1)


if __name__ == "__main__":
    main()
