"""The value of the portfolio over time. Recorded from now on, never worked out for the past.

One record for each day on which the page was open and every holding had a price. A later look on the same day
replaces it. The holdings and prices of that day are kept in the record, so a change can be explained.
"""

import time
from datetime import date, datetime

from . import vault

FILE = "history.json"
RECENT = 900  # seconds. Prices asked longer ago do not count as today's look


def record(holdings: list[dict], quotes: dict, today: date | None = None) -> str:
    """Save today's value. Returns why it was not saved, or nothing."""
    lines = []
    held = [h for h in holdings if h["shares"] > 0]
    if not held:
        return "Enter the number of shares to start the record."
    for h in held:
        q = quotes.get(h["ticker"])
        if q and time.time() - q["asked"] <= RECENT:
            price, day = q["price"], datetime.fromtimestamp(q["at"]).date().isoformat()
        elif not q and h["price"]:
            price, day = h["price"], h["priced"]
        else:
            return "Today is not recorded yet: at least one holding has no current price."
        lines.append({"ticker": h["ticker"], "cik": h["cik"], "shares": h["shares"], "price": price, "priced": day})
    now = {
        "day": (today or date.today()).isoformat(),
        "currency": "USD",  # every price is that of the US-listed share
        "value": round(sum(x["shares"] * x["price"] for x in lines), 2),
        "lines": lines,
    }
    days = vault.read(FILE, [])
    if days and days[-1] == now:
        return ""
    if days and days[-1]["day"] > now["day"]:
        return "The clock of this Mac is behind the last record, so today is not recorded."
    vault.write(FILE, [d for d in days if d["day"] != now["day"]] + [now])
    return ""


def shown() -> list[dict]:
    """For the chart. `changed` marks a day on which the number of shares differs from the record before."""
    out, before = [], None
    for d in vault.read(FILE, []):
        held = {(x["cik"], x["ticker"]): x["shares"] for x in d["lines"]}
        dates = [x["priced"] for x in d["lines"] if x["priced"]]
        out.append(
            {
                "day": d["day"],
                "value": d["value"],
                "currency": d["currency"],
                "holdings": len(held),
                "changed": before is not None and held != before,
                "oldest": min(dates, default=""),
            }
        )
        before = held
    return out
