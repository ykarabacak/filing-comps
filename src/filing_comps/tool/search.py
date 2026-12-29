"""Find a company by name or ticker, among everyone who files accounts with the SEC."""

import json
import re
import threading
import unicodedata
from dataclasses import dataclass
from datetime import date

from . import store

TICKERS = "https://www.sec.gov/files/company_tickers_exchange.json"
FRAMES = "https://data.sec.gov/api/xbrl/frames/us-gaap/Assets/USD/CY{year}Q{quarter}I.json"
ENDINGS = set(
    "inc corp co ltd plc llc lp corporation company incorporated limited sa nv ag se the de new holdings holding "
    "group com adr trust as a s n v".split()
)
KNOWN_AS = {
    "google": "alphabet",
    "youtube": "alphabet",
    "facebook": "meta platforms",
    "instagram": "meta platforms",
    "whatsapp": "meta platforms",
    "tsmc": "taiwan semiconductor",
}


@dataclass(frozen=True)
class Entry:
    cik: int
    name: str
    tickers: tuple[str, ...]
    exchange: str
    words: tuple[str, ...]
    core: str  # the name without endings such as Inc
    rank: int  # the SEC lists large companies first

    def as_dict(self) -> dict:
        return {
            "cik": self.cik,
            "name": self.name,
            "ticker": self.tickers[0] if self.tickers else "",
            "exchange": self.exchange,
        }


def words(text: str) -> tuple[str, ...]:
    plain = unicodedata.normalize("NFKD", text.replace("ı", "i")).encode("ascii", "ignore").decode().lower()
    return tuple(re.findall(r"[a-z0-9]+", plain.replace("'", "").replace(".", "")))


def core(parts: tuple[str, ...]) -> str:
    kept = [w for w in parts if w not in ENDINGS]
    return " ".join(kept or parts)


_index: list[Entry] | None = None
_lock = threading.Lock()


def index() -> list[Entry]:
    """Listed companies from the SEC's ticker file, then everyone else who filed a balance sheet since 2009."""
    global _index
    with _lock:
        if _index is None:
            _index = _build()
        return _index


def _build() -> list[Entry]:
    found: dict[int, list] = {}
    for cik, name, ticker, exchange in json.loads(store.get(TICKERS, "index/tickers.json", 7 * store.DAY))["data"]:
        found.setdefault(cik, [name, [], exchange or ""])[1].append(ticker)
    today = date.today()
    for year in range(today.year, 2008, -1):
        for quarter in (4, 2):
            if date(year, quarter * 3, 28) > today:
                continue
            age = 7 * store.DAY if year >= today.year - 1 else store.FOREVER
            try:
                url = FRAMES.format(year=year, quarter=quarter)
                rows = json.loads(store.get(url, f"index/{year}Q{quarter}.json", age))["data"]
            except store.NoData:
                continue
            for row in rows:
                found.setdefault(row["cik"], [row["entityName"], [], ""])
    out = []
    for rank, (cik, (name, tickers, exchange)) in enumerate(found.items()):
        parts = words(name)
        out.append(Entry(cik, name, tuple(tickers), exchange, parts, core(parts), rank))
    return out


def _ticker(text: str) -> str:
    return text.strip().upper().replace(".", "-").replace("/", "-")


def search(text: str, limit: int = 12) -> list[Entry]:
    asked = words(text)
    if not asked:
        return []
    ticker, name = _ticker(text), core(asked)
    name = KNOWN_AS.get(name, name)
    wanted = name.split()
    joined = name.replace(" ", "")  # so that "jp morgan" finds JPMORGAN
    scored = []
    for e in index():
        if ticker in e.tickers:
            score = 0
        elif e.core == name:
            score = 1
        elif e.core.startswith(name + " "):
            score = 2
        elif len(joined) > 3 and "".join(e.words).startswith(joined):
            score = 2
        elif all(any(w.startswith(q) for w in e.words) for q in wanted):
            score = 3 if e.words and e.words[0].startswith(wanted[0]) else 4
        elif any(t.startswith(ticker) for t in e.tickers):
            score = 5
        else:
            continue
        scored.append((score, not e.tickers, e.rank, e))
    if not scored and len(wanted) > 1:
        return search(wanted[0], limit)  # "tesla motors" is now Tesla, Inc.
    return [e for *_, e in sorted(scored, key=lambda x: x[:3])[:limit]]


def match(text: str) -> dict:
    """For a list from a file: one sure answer, a question for the user, or nothing found. Never a silent guess."""
    text = " ".join(str(text).split())
    asked = words(text)
    if not asked:
        return {"status": "none", "options": []}
    name = KNOWN_AS.get(core(asked), core(asked))
    by_ticker = [e for e in index() if _ticker(text) in e.tickers]
    listed = [e for e in index() if e.tickers and (e.core == name or e.core.startswith(name + " "))]
    if by_ticker:
        # Only a larger company with a real name match makes a ticker doubtful.
        rivals = [e for e in listed if e.cik != by_ticker[0].cik and e.rank < by_ticker[0].rank and len(name) > 2]
        if by_ticker[0].core.startswith(name) or not rivals:
            return {"status": "one", "how": "ticker", "options": [by_ticker[0].as_dict()]}
        # "Ford" is the ticker of Forward Industries, but probably means Ford Motor. So ask.
        return {"status": "ask", "options": [e.as_dict() for e in [*rivals[:6], by_ticker[0]]]}
    exact = [e for e in index() if e.core == name]
    exact = [e for e in exact if e.tickers] or exact
    if len(exact) == 1:
        return {"status": "one", "how": "name", "options": [exact[0].as_dict()]}
    if not exact and len(listed) == 1:
        return {"status": "one", "how": "name starts the same", "options": [listed[0].as_dict()]}
    options = exact or search(text, 8)
    return {"status": "ask" if options else "none", "options": [e.as_dict() for e in options[:8]]}
