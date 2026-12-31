"""The local website. It listens only on this computer, and other websites cannot talk to it."""

import os
import re
import signal
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import unquote

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ..sec import ROOT
from . import excel, history, intake, portfolio, prices, search, store, trace, vault
from .company import Company
from .lines import BY_KEY as LINE
from .lines import FIRST, GROUPS, LINES
from .ratios import BY_KEY as RATIO
from .ratios import RATIOS

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])


def newest_change() -> str:
    """When the program or its pages last changed. `open` uses it to replace an older copy that still runs."""
    files = [*Path(__file__).parent.glob("*.py"), ROOT / "web" / "dist" / "index.html"]
    return datetime.fromtimestamp(max(f.stat().st_mtime for f in files if f.exists())).isoformat(timespec="seconds")


VERSION = newest_change()  # of the running copy
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

_companies: OrderedDict[int, Company] = OrderedDict()
_lock = threading.Lock()
_uploads: OrderedDict[int, dict] = OrderedDict()


def company(cik: int, refresh: bool = False) -> Company:
    with _lock:
        found = _companies.get(cik)
    if refresh or found is None or not found.fresh():  # each opening looks for new filings, at most every 5 minutes
        found = Company(cik, refresh)
        with _lock:
            _companies[cik] = found
            while len(_companies) > 60:
                _companies.popitem(last=False)
    return found


@app.middleware("http")
async def only_this_page(request: Request, call_next):
    """A page from another site may not change anything here."""
    origin = request.headers.get("origin")
    if request.method != "GET" and origin and origin != str(request.base_url).rstrip("/"):
        return JSONResponse({"detail": "Not allowed from another site."}, 403)
    answer = await call_next(request)
    if request.url.path.startswith("/api/"):
        answer.headers["Cache-Control"] = "no-store"
    elif not request.url.path.startswith("/assets/"):
        answer.headers["Cache-Control"] = "no-cache"  # so that a reload always shows the newest pages
    return answer


@app.exception_handler(store.MissingContact)
def _no_contact(_, e):
    return JSONResponse({"detail": str(e), "need": "contact"}, 428)


@app.exception_handler(store.NoData)
def _no_data(_, e):
    return JSONResponse(
        {
            "detail": "This registrant has no structured financial data with the SEC. Examples are funds and "
            "companies that stopped filing before 2009."
        },
        404,
    )


@app.exception_handler(store.Unreachable)
def _offline(_, e):
    return JSONResponse({"detail": str(e)}, 503)


@app.exception_handler(vault.NotSet)
def _not_protected(_, e):
    return JSONResponse({"detail": str(e), "need": "protect"}, 409)


@app.exception_handler(vault.Locked)
def _locked(_, e):
    return JSONResponse({"detail": str(e), "need": "unlock"}, 423)


@app.exception_handler(vault.WrongPassword)
def _wrong_password(_, e):
    return JSONResponse({"detail": str(e)}, 400)


@app.exception_handler(vault.Damaged)
def _damaged(_, e):
    return JSONResponse({"detail": str(e)}, 422)


@app.exception_handler(excel.BadFile)
def _bad_file(_, e):
    return JSONResponse({"detail": str(e)}, 400)


# ---- pages of the site ---------------------------------------------------------------------------------------


class Contact(BaseModel):
    email: str = Field(max_length=200)


@app.get("/api/version")
def version() -> dict:
    return {"program": "filing-comps", "version": VERSION}


@app.post("/api/stop")
def stop() -> dict:
    """Used by a newer copy that wants to take over."""
    threading.Timer(0.2, os.kill, [os.getpid(), signal.SIGINT]).start()
    return {"stopping": True}


@app.get("/api/start")
def start() -> dict:
    return {
        "version": VERSION,
        "contact": bool(store.contact()),
        "groups": GROUPS,
        "first": sorted(FIRST),
        "lines": [
            {
                "key": x.key,
                "label": x.label,
                "group": x.group,
                "kind": x.kind,
                "explain": x.explain,
                "statement": x.statement,
            }
            for x in LINES
        ],
        "ratios": [
            {
                "key": r.key,
                "label": r.label,
                "group": r.group,
                "kind": r.kind,
                "explain": r.explain,
                "formula": r.formula,
                "pattern": r.excel,
                "source": {"name": r.source.name, "url": r.source.url},
                "note": r.note,
            }
            for r in RATIOS
        ],
    }


@app.post("/api/contact")
def save_contact(body: Contact) -> dict:
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", body.email.strip()):
        raise HTTPException(400, "Please type a full email address.")
    store.write_private("settings.json", {**store.read_private("settings.json", {}), "sec_contact": body.email.strip()})
    return {"contact": True}


@app.get("/api/search")
def find(q: str) -> list[dict]:
    return [e.as_dict() for e in search.search(q[:100])]


@app.get("/api/company/{cik}")
def one(cik: int, kind: str = "year", count: int = 5, check: bool = True, refresh: bool = False) -> dict:
    c = company(cik, refresh)
    return {
        "about": c.about(),
        "columns": c.table("quarter" if kind == "quarter" else "year", max(1, min(count, 80)), check),
    }


def _name(p) -> str:
    """The year or quarter a period is compared under, such as 2025 or Q3 2026.

    Fiscal years that end from January to May count as the year before, because most of the year lies there.
    A quarter counts as the calendar quarter that holds its middle.
    """
    if p.kind == "year":
        return str(p.end.year - (p.end.month <= 5))
    middle = p.end - timedelta(days=45)
    return f"Q{(middle.month - 1) // 3 + 1} {middle.year}"


def _order(name: str) -> tuple:
    return tuple(reversed(name.split()))


@app.get("/api/compare")
def compare(ciks: str, kind: str = "year", period: str = "") -> dict:
    """The same year or quarter of several companies. Without a choice: the newest one that all of them have."""
    kind = "quarter" if kind == "quarter" else "year"

    def load(cik: int):
        try:
            c = company(cik)
        except store.NoData:
            return cik, None, {}
        except store.Unreachable:
            return cik, None, None
        named = {}
        for p in c.periods(kind):
            named.setdefault(_name(p), p)
        return cik, c, named

    loaded = _each(load, _ciks(ciks))
    if loaded and all(named is None for _, _, named in loaded):
        raise store.Unreachable("No companies could be loaded.")
    sets = [set(named) for _, _, named in loaded if named]
    names = sorted(set().union(*sets), key=_order, reverse=True)
    if period not in names:
        shared = set.intersection(*sets) if sets else set()
        period = max(shared or names, key=_order, default="")

    def side(item) -> dict:
        cik, c, named = item
        if named is None:
            return {"about": {"cik": cik}, "column": None, "error": "Could not be loaded."}
        if c is None:
            return {"about": {"cik": cik}, "column": None, "error": "No structured financial data."}
        if not named:
            text = "No quarterly reports as structured data." if kind == "quarter" else "No full fiscal year yet."
            return {"about": c.about(), "column": None, "error": text}
        if period not in named:
            return {"about": c.about(), "column": None, "error": f"No data for {period}."}
        p = named[period]
        c.prefetch([q for q in (p, c._year_before(p)) if q])
        return {"about": c.about(), "column": c.column(p)}

    return {"periods": names, "period": period, "sides": _each(side, loaded)}


@app.get("/api/trace")
def where(cik: int, period: str, key: str) -> dict:
    """The formula of one number, and the lines of the filed statements it stands on."""
    c = company(cik)
    found = next((p for kind in ("year", "quarter") for p in c.periods(kind) if p.id == period), None)
    if not found or (key not in LINE and key not in RATIO):
        raise HTTPException(404, "There is no such figure.")
    return trace.Trace(c, found, key).run()


# ---- Excel ---------------------------------------------------------------------------------------------------


@app.post("/api/list")
async def read_list(request: Request) -> dict:
    content = await request.body()
    if len(content) > 5_000_000:
        raise HTTPException(400, "This file is larger than 5 MB. Please send only the list.")
    return await _run(lambda: _match_list(excel.read_list(content, request.headers.get("x-name", ""))))


async def _run(work):
    from starlette.concurrency import run_in_threadpool

    return await run_in_threadpool(work)


def _match_list(got: dict) -> dict:
    rows = [
        {
            "row": r["row"],
            "text": " / ".join(x for x in (r["ticker"], r["name"]) if x),
            **intake.identify(r["ticker"], r["name"]),
        }
        for r in got["rows"]
    ]
    with _lock:
        number = max(_uploads, default=0) + 1
        _uploads[number] = got
        while len(_uploads) > 5:
            _uploads.popitem(last=False)
    return {"id": number, "rows": rows}


class Chosen(BaseModel):
    id: int
    rows: dict[int, int | None]  # row in the file -> company number, or None to leave it empty


@app.post("/api/list/excel")
def fill(body: Chosen) -> Response:
    with _lock:
        got = _uploads.pop(body.id, None)
    if not got:
        raise HTTPException(410, "Please choose the file again.")

    def load(cik: int):
        try:
            c = company(cik)
            columns = c.table("year", 1)
            return (c, columns[0]) if columns else "no full fiscal year available"
        except store.NoData:
            return "no structured financial data"

    ciks = list({c for c in body.rows.values() if c})
    done = dict(zip(ciks, _each(load, ciks), strict=True))
    rows = {r["row"]: done[c] if (c := body.rows.get(r["row"])) else "no company selected" for r in got["rows"]}
    return _file(excel.fill_list(got["book"], got["header"], rows), "companies completed")


@app.get("/api/compare.xlsx")
def compare_file(ciks: str, kind: str = "year", period: str = "", count: int = 5) -> Response:
    kind = "quarter" if kind == "quarter" else "year"

    def load(cik: int):
        try:
            c = company(cik)
            back = next((i for i, p in enumerate(c.periods(kind)) if _name(p) == period), None) if period else 0
            return back is not None and (c, c.table(kind, back + max(1, min(count, 20)))[back:])
        except store.NoData:
            return None

    items = [x for x in _each(load, _ciks(ciks)) if x and x[1]]
    if not items:
        raise HTTPException(404, "No data is available for this selection.")
    names = " ".join(c.tickers[0] if c.tickers else str(c.cik) for c, _ in items[:4])
    return _file(excel.comparison(items), names)


def _file(content: bytes, name: str) -> Response:
    name = re.sub(r"[^\w -]", "", name)
    return Response(content, media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'})


# ---- portfolio -----------------------------------------------------------------------------------------------


class Holding(BaseModel):
    cik: int
    ticker: str = Field("", max_length=12)  # one company can have several shares, such as GOOG and GOOGL
    shares: float = Field(ge=0, le=1e12)
    cost: float = Field(0, ge=0, le=1e9)  # average purchase price of one share, if you want to see the gain
    cost_currency: str = Field("USD", pattern=r"^[A-Z]{3}$")  # share prices are in USD. Other costs are kept, not mixed
    price: float = Field(0, ge=0, le=1e9)  # typed by hand, used only when there is no price from the internet
    priced: str = Field("", max_length=10)  # the day you typed the price


def _held() -> list[dict]:
    """The saved holdings. Older files have no ticker for a company with only one, so it is filled in."""
    out = [Holding(**h).model_dump() for h in vault.read(portfolio.FILE, [])]
    if any(not h["ticker"] for h in out):
        try:
            tickers = {e.cik: e.tickers for e in search.index()}
        except (store.Unreachable, store.MissingContact):
            tickers = {}
        for h in out:
            h["ticker"] = h["ticker"] or next(iter(tickers.get(h["cik"], ())), "")
    return out


@app.get("/api/portfolio")
def holdings() -> dict:
    def load(h: dict) -> dict:
        try:
            c = company(h["cik"])
        except (store.NoData, store.Unreachable) as e:
            name = next((x.name for x in search.index() if x.cik == h["cik"]), "")
            text = "No company accounts with the SEC, for example a fund" if isinstance(e, store.NoData) else str(e)
            return {**h, "name": name, "problem": text, "about": None, "sums": None}
        columns = c.table("year", 1)
        return {
            **h,
            "name": c.name,
            "problem": "",
            "about": c.about(),
            "sums": portfolio.facts(c, columns[0], h["shares"], h["price"]) if columns else None,
        }

    before = vault.read(portfolio.BEFORE, None)
    return {"holdings": _each(load, _held()), "undo": before and before["when"]}


@app.put("/api/portfolio")
def save_holdings(body: list[Holding]) -> dict:
    vault.write(portfolio.FILE, [h.model_dump() for h in body[: excel.ROWS]])
    return {"saved": len(body[: excel.ROWS])}


@app.post("/api/portfolio/read")
async def read_portfolio(request: Request) -> dict:
    """Step 1: what the file says. Nothing is saved."""
    content = await request.body()
    if len(content) > 5_000_000:
        raise HTTPException(400, "This file is larger than 5 MB. Please send only the list of holdings.")

    def work() -> dict:
        got = intake.read(content, unquote(request.headers.get("x-name", "")))
        return got | {"rows": [r | {"match": intake.identify(r["ticker"], r["name"])} for r in got["rows"]]}

    return await _run(work)


class Imported(BaseModel):
    rows: list[Holding] = Field(max_length=excel.ROWS)
    replace: bool = False


def _plan(body: Imported) -> dict:
    out = intake.plan(_held(), [r.model_dump() for r in body.rows], body.replace)
    names = {e.cik: e.name for e in search.index()}
    return out | {"changes": [c | {"name": names.get(c["cik"], "")} for c in out["changes"]]}


@app.post("/api/portfolio/plan")
def plan_import(body: Imported) -> dict:
    """Step 2: what would change. Nothing is saved."""
    return _plan(body)


@app.post("/api/portfolio/import")
def run_import(body: Imported) -> dict:
    """Step 3, after the confirmation. The portfolio of before is kept, for the undo button."""
    if any(not r.shares for r in body.rows):
        raise HTTPException(400, "Every holding needs a number of shares.")
    after = _plan(body)["holdings"]
    vault.write(portfolio.BEFORE, {"when": datetime.now().isoformat(timespec="minutes"), "holdings": _held()})
    vault.write(portfolio.FILE, after)
    return {"saved": len(after)}


@app.post("/api/portfolio/undo")
def undo_import() -> dict:
    before = vault.read(portfolio.BEFORE, None)
    if not before:
        raise HTTPException(404, "There is no import to undo.")
    vault.write(portfolio.FILE, before["holdings"])
    vault.write(portfolio.BEFORE, None)
    return {"saved": len(before["holdings"])}


SAMPLES = {"sample": "Sample portfolio.xlsx", "messy": "Messy portfolio.xlsx"}


@app.get("/api/sample/{which}")
def sample(which: str) -> Response:
    if which not in SAMPLES:
        raise HTTPException(404, "There is no such file.")
    return _file((ROOT / "samples" / SAMPLES[which]).read_bytes(), SAMPLES[which].removesuffix(".xlsx"))


@app.get("/api/history")
def value_over_time() -> list[dict]:
    return history.shown()


# ---- protection ----------------------------------------------------------------------------------------------

_offered = ""  # the recovery password on the screen, until you prove that you have it


class Password(BaseModel):
    password: str = Field(max_length=100)


@app.get("/api/protection")
def protection() -> dict:
    state = vault.state()
    if state == "open":
        vault.move_old_files()  # finishes a move that was interrupted
    old = any((store.HOME / name).exists() for name in vault.PRIVATE)
    return {"state": state, "old": old or "finnhub_key" in store.read_private("settings.json", {})}


@app.post("/api/protection/password")
def offer_password() -> dict:
    global _offered
    _offered = vault.new_password()
    return {"password": _offered}


@app.post("/api/protection")
def protect(body: Password) -> dict:
    """Starts only after the recovery password was typed back, so that it is certainly written down."""
    global _offered
    if not _offered or vault._clean(body.password) != vault._clean(_offered):
        raise HTTPException(400, "This is not the password shown above. Please check every group of letters.")
    if vault.state() == "none":
        moved = vault.set_up(_offered)
    else:
        moved = []
        vault.change_password(_offered)
    _offered = ""
    return {"state": vault.state(), "moved": moved}


@app.post("/api/protection/unlock")
def unlock(body: Password) -> dict:
    vault.unlock(body.password)
    return {"state": vault.state()}


@app.get("/api/backup")
def save_backup() -> Response:
    name = f"filing-comps backup {datetime.now():%Y-%m-%d}.zip"
    return Response(
        vault.backup(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@app.post("/api/backup")
async def open_backup(request: Request) -> dict:
    content = await request.body()
    if len(content) > 50_000_000:
        raise HTTPException(400, "This file is too large to be a backup.")
    return await _run(lambda: vault.restore(content, request.headers.get("x-password", "")))


class Key(BaseModel):
    key: str = Field(min_length=8, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")


@app.post("/api/prices/key")
def save_key(body: Key) -> dict:
    try:
        prices.connect(body.key)
    except prices.BadKey as e:
        raise HTTPException(400, str(e)) from None
    except prices.Busy as e:
        raise HTTPException(503, str(e)) from None
    return {"connected": True}


@app.get("/api/prices")
def share_prices(tickers: str = "") -> dict:
    asked = [t for t in tickers.upper().split(",") if re.fullmatch(r"[A-Z0-9.-]{1,12}", t)]
    got = prices.quotes(asked[: excel.ROWS])
    return got | {"record": history.record(_held(), got["quotes"])}


# ---- helpers -------------------------------------------------------------------------------------------------


def _ciks(text: str) -> list[int]:
    return list(dict.fromkeys(int(x) for x in text.split(",") if x.strip().isdigit()))[:12]


def _each(work, items: list) -> list:
    """Several companies at the same time. The speed limit for the SEC is in store.py."""
    with ThreadPoolExecutor(4) as pool:
        return list(pool.map(work, items))


if (ROOT / "web" / "dist").exists():
    app.mount("/", StaticFiles(directory=ROOT / "web" / "dist", html=True))
