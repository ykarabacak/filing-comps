"""Everything that touches the internet or the private folder.

The private folder is ~/.filing-comps. It holds your contact address, the downloads and, encrypted, your
portfolio (see vault.py).
It is outside the project on purpose, so it can never end up in git or in a shared copy.
"""

import json
import os
import tempfile
import threading
import time
from pathlib import Path

import httpx

HOME = Path(os.environ.get("FILING_COMPS_HOME", Path.home() / ".filing-comps"))
DAY = 86400
HOUR = 3600
FOREVER = None  # a filing never changes once it is filed

_lock = threading.Lock()
_last = 0.0
_pause = 0.0  # after a failure, do not try again before this moment
_client: httpx.Client | None = None


class MissingContact(RuntimeError):
    """The SEC refuses automated downloads without a contact address."""


class NoData(RuntimeError):
    """The SEC answered that this file does not exist."""


class Unreachable(RuntimeError):
    """No internet, or the SEC did not answer."""


class Broken(Unreachable):
    """The SEC answers, but cannot deliver this one file. It happens with some pages."""


def read_private(name: str, default):
    path = HOME / name
    return json.loads(path.read_text()) if path.exists() else default


def write_private(name: str, data) -> None:
    write_bytes(name, json.dumps(data, indent=1).encode())


def write_bytes(name: str, content: bytes) -> None:
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Different requests can save the same file at once. A shared `.new` path lets
    # one writer replace another's temporary file before either reaches the rename.
    fd, temporary_name = tempfile.mkstemp(prefix=f".{name}.", suffix=".new", dir=HOME)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
        temporary.replace(HOME / name)  # all or nothing, so a crash cannot leave half a file
    finally:
        temporary.unlink(missing_ok=True)


def contact() -> str:
    return os.environ.get("SEC_CONTACT", "").strip() or read_private("settings.json", {}).get("sec_contact", "")


def _stop(seconds: float, message: str) -> Unreachable:
    """Without internet, or when the SEC asks us to slow down, the next requests fail at once instead of waiting."""
    global _pause
    _pause = time.monotonic() + seconds
    return Unreachable(message)


def download(url: str, tries: int = 4) -> bytes:
    """One polite request: the SEC allows 10 a second, we stay under 8."""
    global _last, _client
    if not contact():
        raise MissingContact("The SEC asks for a contact address before automated downloads.")
    if time.monotonic() < _pause:
        raise Unreachable(
            "No answer from the SEC, and no saved copy here. Check the internet connection, then try again."
        )
    broken = False
    for attempt in range(tries):
        with _lock:
            time.sleep(max(0.0, _last + 0.13 - time.monotonic()))
            _last = time.monotonic()
            _client = _client or httpx.Client(timeout=httpx.Timeout(30, connect=5), follow_redirects=True)
        try:
            answer = _client.get(url, headers={"User-Agent": f"filing-comps {contact()}"})
        except httpx.TransportError:
            time.sleep(attempt + 1)
            continue
        if answer.status_code == 404:
            raise NoData(url)
        if answer.status_code == 429:
            raise _stop(60, "The SEC asks us to slow down. Wait ten minutes and try again.")
        if answer.status_code == 503:
            time.sleep(3 * (attempt + 1))
            continue
        if answer.status_code in (500, 502, 504):
            if broken:
                raise Broken(f"The SEC cannot deliver this page now: {url}")
            broken = True
            time.sleep(1)
            continue
        if answer.status_code == 403:
            raise _stop(60, "The SEC refused the download. Check the contact address, or wait ten minutes.")
        answer.raise_for_status()
        return answer.content
    raise _stop(10, "No answer from the SEC, and no saved copy here. Check the internet connection, then try again.")


def get(url: str, name: str, max_age: float | None = FOREVER) -> bytes:
    """Download once, then read the saved copy until it is older than max_age seconds."""
    path = HOME / "downloads" / name
    if path.exists() and path.stat().st_size == 0:
        max_age = DAY / 24  # a page the SEC could not deliver. Try again after an hour
    if path.exists() and (max_age is None or time.time() - path.stat().st_mtime < max_age):
        return path.read_bytes()
    try:
        content = download(url, tries=1 if path.exists() else 4)
    except Broken:
        content = b""
    except Unreachable:
        if path.exists():
            return path.read_bytes()  # an older copy is better than nothing when offline
        raise
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{threading.get_ident()}.new")
    temporary.write_bytes(content)
    temporary.replace(path)
    return content


def saved_at(name: str) -> float:
    """When this file was last downloaded, or 0."""
    path = HOME / "downloads" / name
    return path.stat().st_mtime if path.exists() else 0.0
