"""Download filings from SEC EDGAR, once, into data/raw. Everything after this step works offline.

The SEC asks automated clients to declare a contact in the User-Agent and to stay under 10 requests a
second. We send the contact you set in SEC_CONTACT, never store it, and make about 4 requests a second.
"""

import json
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import httpx

from .companies import Company

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
PINS = ROOT / "data" / "filings.json"  # the exact filings of the study, so a later 10-K cannot slip in


@dataclass
class Filing:
    ticker: str
    name: str
    cik: int
    group: str
    split: str
    accession: str
    document: str
    period_end: str
    filed: str
    url: str


class MissingContact(RuntimeError):
    pass


class NotDownloaded(RuntimeError):
    pass


def _client(need_contact: bool) -> httpx.Client:
    contact = os.environ.get("SEC_CONTACT", "").strip()
    if need_contact and not contact:
        raise MissingContact(
            "www.sec.gov needs a contact address. Run: SEC_CONTACT=you@example.com filing-comps fetch"
        )
    agent = f"filing-comps {contact}" if need_contact else "filing-comps research tool"
    return httpx.Client(headers={"User-Agent": agent}, timeout=60, follow_redirects=True)


def _get(client: httpx.Client, url: str) -> bytes:
    for attempt in range(4):
        time.sleep(0.25)
        r = client.get(url)
        if r.status_code in (429, 500, 502, 503):
            time.sleep(5 * (attempt + 1))
            continue
        r.raise_for_status()
        return r.content
    raise RuntimeError(f"The SEC did not answer after 4 tries: {url}")


def latest_10k(company: Company, client: httpx.Client) -> Filing:
    data = json.loads(_get(client, f"https://data.sec.gov/submissions/CIK{company.cik:010d}.json"))
    recent = data["filings"]["recent"]
    for i, form in enumerate(recent["form"]):
        if form == "10-K":  # not 10-K/A: amendments often leave the statements out
            acc, doc = recent["accessionNumber"][i], recent["primaryDocument"][i]
            url = f"https://www.sec.gov/Archives/edgar/data/{company.cik}/{acc.replace('-', '')}/{doc}"
            return Filing(
                **asdict(company), accession=acc, document=doc,
                period_end=recent["reportDate"][i], filed=recent["filingDate"][i], url=url,
            )
    raise LookupError(f"No 10-K found for {company.ticker}")


def fetch_metadata(company: Company) -> Filing:
    """Choose the filing and save the company's XBRL facts. No contact needed.

    A company in the study always gets the filing the study used. Any other gets its latest 10-K."""
    folder = RAW / company.ticker
    folder.mkdir(parents=True, exist_ok=True)
    with _client(need_contact=False) as client:
        try:
            filing = load_filing(company.ticker)
        except FileNotFoundError:
            filing = latest_10k(company, client)
            (folder / "filing.json").write_text(json.dumps(asdict(filing), indent=2))
        facts = folder / "companyfacts.json"
        if not facts.exists():
            url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{company.cik:010d}.json"
            facts.write_bytes(_get(client, url))
    return filing


def fetch_document(filing: Filing) -> Path:
    """Download the annual report itself. Needs SEC_CONTACT."""
    path = RAW / filing.ticker / "report.htm"
    if not path.exists():
        with _client(need_contact=True) as client:
            path.write_bytes(_get(client, filing.url))
    return path


def load_filing(ticker: str) -> Filing:
    pinned = json.loads(PINS.read_text())
    return Filing(**(pinned.get(ticker) or json.loads((RAW / ticker / "filing.json").read_text())))
