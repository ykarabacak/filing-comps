"""What a company filed last, in plain words."""

from . import facts as F

NAMES = {
    "10-K": "annual report",
    "10-KT": "transition report, annual",
    "10-Q": "quarterly report",
    "10-QT": "transition report, quarterly",
    "20-F": "annual report, foreign issuer",
    "40-F": "annual report, Canadian issuer",
    "8-K": "current report",
    "6-K": "current report, foreign issuer",
    "NT 10-K": "notice of late annual report",
    "NT 10-Q": "notice of late quarterly report",
    "DEF 14A": "proxy statement",
    "DEFA14A": "additional proxy materials",
    "PRE 14A": "preliminary proxy statement",
    "ARS": "annual report to shareholders",
    "11-K": "annual report, employee savings plan",
    "SD": "specialized disclosure report",
    "8-A12B": "registration of listed securities",
    "IRANNOTICE": "notice of Iran-related disclosure",
    "S-8": "registration of employee share plans",
    "15-12G": "termination of registration",
    "15-12B": "termination of registration",
    "25": "delisting notice",
    "25-NSE": "delisting notice",
}
OFFERS = ("424B", "FWP", "S-1", "S-3", "S-4", "F-1", "F-3", "F-4")
# Filed by owners, managers, other people or the SEC itself, but listed under the company.
BY_OTHERS = ("SC 13", "SCHEDULE 13", "UPLOAD", "EFFECT", "CT ORDER", "CERT", "PX14A6", "DFAN14A", "SC TO", "SC 14D9")
INSIDERS = ("3", "4", "5", "144")


def plain(form: str) -> str:
    base = form.split("/")[0]
    name = NAMES.get(base) or ("securities offering document" if base.startswith(OFFERS) else "")
    return f"{name}, amended" if name and form.endswith("/A") else name


def _rows(recent: dict) -> list[dict]:
    """The SEC lists the newest first."""
    columns = (recent[k] for k in ("accessionNumber", "form", "filingDate"))
    return [{"accession": a, "form": f, "filed": d, "name": plain(f)} for a, f, d in zip(*columns, strict=True)]


def _own(recent: dict) -> list[dict]:
    rows = _rows(recent)
    return [r for r in rows if r["form"].split("/")[0] not in INSIDERS and not r["form"].startswith(BY_OTHERS)]


def last(recent: dict) -> dict | None:
    """The last thing the company itself filed."""
    return next(iter(_own(recent)), None)


def latest(recent: dict, count: int = 6) -> list[dict]:
    """The newest filings of the company itself."""
    return _own(recent)[:count]


def last_report(recent: dict) -> dict | None:
    """The last yearly or quarterly report, or its correction."""
    return next((r for r in _rows(recent) if r["form"].split("/")[0] in F.ANNUAL + F.QUARTERLY), None)
