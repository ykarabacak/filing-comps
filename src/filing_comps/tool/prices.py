"""Share prices from Finnhub. Only ticker symbols are sent, never how many shares you hold.

You need your own free key. It is kept encrypted and never shown by the pages.
"""

import os
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor

import httpx

from . import vault

URL = "https://finnhub.io/api/v1/quote"
FILE = "prices.json"  # the last answer for each ticker, so there is something to show without internet
FRESH = 55  # seconds. The page asks once a minute
PER_MINUTE = 50  # the free plan allows 60

_lock = threading.Lock()
_calls: deque[float] = deque()
_pause = 0.0


class BadKey(RuntimeError):
    """Finnhub does not accept the key."""


class Busy(RuntimeError):
    """No answer now: no internet, or too many requests."""


def key() -> str:
    return os.environ.get("FINNHUB_KEY", "").strip() or vault.read("key.json", {}).get("finnhub", "")


def ask(ticker: str, token: str) -> dict:
    """One request. Kept small, so that the tests can replace it."""
    try:
        answer = httpx.get(
            URL, params={"symbol": ticker.replace("-", ".")}, headers={"X-Finnhub-Token": token}, timeout=10
        )
    except httpx.TransportError:
        raise Busy("No connection to the price service.") from None
    if answer.status_code == 401:
        raise BadKey("Finnhub did not accept the key.")
    if answer.status_code == 403:
        return {}  # this share is not part of the free plan
    if answer.status_code != 200:
        raise Busy("The price service is busy. The next attempt is in one minute.")
    return answer.json()


def _quote(raw: dict) -> dict | None:
    """Finnhub answers an unknown ticker with zeros. That is not a price."""
    if not raw.get("c") or not raw.get("t"):
        return None
    names = {"price": "c", "previous": "pc", "open": "o", "high": "h", "low": "l"}
    return {name: raw.get(short) or None for name, short in names.items()} | {"at": raw["t"], "asked": time.time()}


def _may_ask() -> bool:
    with _lock:
        now = time.monotonic()
        while _calls and now - _calls[0] > 60:
            _calls.popleft()
        if now < _pause or len(_calls) >= PER_MINUTE:
            return False
        _calls.append(now)
        return True


def quotes(tickers: list[str]) -> dict:
    """The newest price of each ticker. `saved` marks one that could not be refreshed now."""
    global _pause
    token, saved = key(), vault.read(FILE, {})
    if not token:
        return {"connected": False, "message": "", "quotes": {}}
    old = [t for t in dict.fromkeys(tickers) if time.time() - saved.get(t, {}).get("asked", 0) > FRESH]
    old.sort(key=lambda t: saved.get(t, {}).get("asked", 0))  # with many holdings, the oldest prices go first
    problems: list[Exception] = []
    failed: set[str] = set()

    def load(ticker: str):
        if problems or not _may_ask():
            failed.add(ticker)
            return None
        try:
            got = _quote(ask(ticker, token))
        except (BadKey, Busy) as e:
            problems.append(e)
            failed.add(ticker)
            return None
        if got is None:
            failed.add(ticker)
        return got

    with ThreadPoolExecutor(6) as pool:
        new = {t: q for t, q in zip(old, pool.map(load, old), strict=True) if q}
    if any(isinstance(p, Busy) for p in problems):
        _pause = time.monotonic() + 30
    if new:
        with _lock:
            vault.write(FILE, {**vault.read(FILE, {}), **new})
    every = {**saved, **new}
    return {
        "connected": not any(isinstance(p, BadKey) for p in problems),
        "message": str(problems[0]) if problems else "",
        "quotes": {t: {**every[t], "saved": t in failed} for t in tickers if t in every},
    }


def connect(token: str) -> None:
    """Try the key once, then keep it."""
    global _pause
    if not _quote(ask("AAPL", token)):
        raise Busy("The price service gave no price for a test share. Try again in a minute.")
    _pause = 0.0
    vault.write("key.json", {"finnhub": token})
