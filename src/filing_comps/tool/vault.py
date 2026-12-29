"""Your holdings, their history, the saved prices and the price key, encrypted on disk.

Nothing here is our own invention. Fernet and scrypt come from the `cryptography` library, and the macOS Keychain
is reached with the `keyring` library.

  data key            random, made once. It encrypts every private file. It is kept in the macOS Keychain.
  recovery password   random, shown to you once and never saved. It encrypts a copy of the data key.
  vault.json          that encrypted copy. With the recovery password it opens a backup on another Mac.
"""

import base64
import io
import json
import re
import secrets
import threading
import time
import zipfile

import keyring
import keyring.errors
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from . import store

SERVICE = "filing-comps"
VAULT = "vault.json"
PRIVATE = ("portfolio.json", "portfolio_before.json", "history.json", "prices.json", "key.json")
LETTERS = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # without I, L, O and U, which are easy to misread
COST = 2**17  # scrypt: about 128 MB and a third of a second for each guess

_lock = threading.RLock()
_keys: dict[str, bytes] = {}  # vault id -> data key, so the Keychain is asked once


class NotSet(RuntimeError):
    """No recovery password yet, so private data cannot be saved."""


class Locked(RuntimeError):
    """The data is here, but its key is not in the Keychain of this Mac."""


class WrongPassword(ValueError):
    pass


class Damaged(RuntimeError):
    """A file does not open with the right key."""


# ---- the key ---------------------------------------------------------------------------------------------------


def _vault() -> dict | None:
    return store.read_private(VAULT, None)


def _key() -> bytes:
    info = _vault()
    if not info:
        raise NotSet("Set up the protection of your portfolio first.")
    if info["id"] not in _keys:
        try:
            saved = keyring.get_password(SERVICE, info["id"])
        except keyring.errors.KeyringError as e:
            raise Locked(f"The macOS Keychain did not give the key: {e}") from None
        if not saved:
            raise Locked("The key is not in the Keychain of this Mac. Enter the recovery password.")
        _keys[info["id"]] = saved.encode()
    return _keys[info["id"]]


def state() -> str:
    """none: not set up. locked: needs the recovery password. open: ready."""
    if not _vault():
        return "none"
    try:
        _key()
    except Locked:
        return "locked"
    return "open"


def _keep(ident: str, key: bytes) -> None:
    """Put the key in the Keychain and read it back. Without this proof nothing is encrypted."""
    try:
        keyring.set_password(SERVICE, ident, key.decode())
        kept = keyring.get_password(SERVICE, ident) == key.decode()
    except keyring.errors.KeyringError as e:
        raise Locked(f"The macOS Keychain refused the key: {e}. Nothing was changed.") from None
    if not kept:
        raise Locked("The macOS Keychain did not keep the key. Nothing was changed.")
    _keys[ident] = key


# ---- the recovery password -------------------------------------------------------------------------------------


def new_password() -> str:
    """25 random letters and digits, about 125 bits. Too many to guess, short enough to write down."""
    return "-".join("".join(secrets.choice(LETTERS) for _ in range(5)) for _ in range(5))


def _clean(password: str) -> bytes:
    text = re.sub(r"[^0-9A-Z]", "", password.upper())
    return text.translate(str.maketrans("OIL", "011")).encode()


def _from_password(password: str, salt: bytes, cost: int) -> Fernet:
    return Fernet(base64.urlsafe_b64encode(Scrypt(salt=salt, length=32, n=cost, r=8, p=1).derive(_clean(password))))


def _wrap(ident: str, key: bytes, password: str) -> dict:
    salt = secrets.token_bytes(16)
    return {
        "version": 1,
        "id": ident,
        "method": "Fernet, with the key from the recovery password by scrypt",
        "salt": base64.b64encode(salt).decode(),
        "cost": COST,
        "key": _from_password(password, salt, COST).encrypt(key).decode(),
    }


def _unwrap(info: dict, password: str) -> bytes:
    if not 2**14 <= int(info["cost"]) <= 2**20:
        raise Damaged("This backup has settings that are not ours.")
    try:
        return _from_password(password, base64.b64decode(info["salt"]), int(info["cost"])).decrypt(info["key"].encode())
    except InvalidToken:
        raise WrongPassword("This is not the recovery password of this data. Check every group of letters.") from None


# ---- files -----------------------------------------------------------------------------------------------------


def _seal(key: bytes, name: str, data) -> bytes:
    """The name goes inside, so that one encrypted file cannot take the place of another."""
    return Fernet(key).encrypt(json.dumps({"name": name, "data": data}).encode())


def _open(key: bytes, name: str, content: bytes):
    try:
        got = json.loads(Fernet(key).decrypt(content))
    except (InvalidToken, ValueError):
        raise Damaged(f"The file {name}.enc is damaged or belongs to another copy. It was not changed.") from None
    if got["name"] != name:
        raise Damaged(f"The file {name}.enc holds other data. It was not changed.")
    return got["data"]


def _save(name: str, content: bytes) -> None:
    store.write_bytes(f"{name}.enc", content)


def read(name: str, default):
    with _lock:
        path = store.HOME / f"{name}.enc"
        return _open(_key(), name, path.read_bytes()) if path.exists() else default


def write(name: str, data) -> None:
    assert name in PRIVATE
    with _lock:
        _save(name, _seal(_key(), name, data))


# ---- set up, unlock, back up -----------------------------------------------------------------------------------


def set_up(password: str) -> list[str]:
    """Make the key, then encrypt the files that are still readable. Returns their names."""
    with _lock:
        if _vault():
            raise Damaged("The protection is already set up.")
        ident, key = secrets.token_hex(8), Fernet.generate_key()
        info = _wrap(ident, key, password)
        if _unwrap(info, password) != key:  # prove the way back before anything depends on it
            raise Damaged("The recovery password could not be tested. Nothing was changed.")
        _keep(ident, key)
        store.write_private(VAULT, info)
        return move_old_files()


def move_old_files() -> list[str]:
    """Encrypt files of the older version. The readable file goes only after the encrypted one was read back.

    Safe to run again: a crash halfway leaves the readable file, and the next start finishes the work."""
    with _lock:
        settings = store.read_private("settings.json", {})
        moved = []
        if "finnhub_key" in settings:
            if read("key.json", None) is None:
                write("key.json", {"finnhub": settings["finnhub_key"]})
            if read("key.json", {}).get("finnhub") == settings["finnhub_key"]:
                store.write_private("settings.json", {k: v for k, v in settings.items() if k != "finnhub_key"})
                moved.append("price key")
        for name in PRIVATE:
            path = store.HOME / name
            if not path.exists():
                continue
            data = json.loads(path.read_text())
            if not (store.HOME / f"{name}.enc").exists():
                write(name, data)
            if read(name, None) == data:  # a different file stays: it is not ours to throw away
                path.unlink()
                moved.append(name)
        return moved


def unlock(password: str) -> None:
    """On another Mac, or after the Keychain lost the key."""
    with _lock:
        info = _vault()
        if not info:
            raise NotSet("There is no protected data here.")
        key = _unwrap(info, password)
        for path in store.HOME.glob("*.json.enc"):
            _open(key, path.name.removesuffix(".enc"), path.read_bytes())
        _keep(info["id"], key)


def change_password(password: str) -> None:
    """A new recovery password for the same data. Backups made before still open with the old one."""
    with _lock:
        key, info = _key(), _wrap(_vault()["id"], _key(), password)
        if _unwrap(info, password) != key:
            raise Damaged("The new password could not be tested. The old one still works.")
        store.write_private(VAULT, info)


def backup() -> bytes:
    """One zip with the encrypted files, as they are. It holds nothing readable."""
    with _lock:
        _key()
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for name in (VAULT, *(f"{n}.enc" for n in PRIVATE)):
                path = store.HOME / name
                if path.exists():
                    z.write(path, name)
        return out.getvalue()


def restore(content: bytes, password: str) -> dict:
    """Open a backup. Everything is tested first. What was here before moves to a folder and is not deleted."""
    allowed = {VAULT, *(f"{n}.enc" for n in PRIVATE)}
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            items = [i for i in z.infolist() if i.filename in allowed]
            if sum(i.file_size for i in items) > 50_000_000:
                raise Damaged("This file is too large to be a backup.")
            files = {i.filename: z.read(i) for i in items}
        info = json.loads(files.pop(VAULT))
        ident = info["id"]
        if not re.fullmatch(r"[0-9a-f]{16}", ident):
            raise ValueError
    except (zipfile.BadZipFile, KeyError, ValueError, TypeError):
        raise Damaged("This is not a backup of filing-comps.") from None
    key = _unwrap(info, password)
    data = {name: _open(key, name.removesuffix(".enc"), body) for name, body in files.items()}
    with _lock:
        _keep(ident, key)
        here = [p for p in (store.HOME / n for n in (*allowed, *PRIVATE)) if p.exists()]
        old = ""
        if here:
            old = f"replaced {time.strftime('%Y-%m-%d %H.%M.%S')}"
            (store.HOME / old).mkdir(mode=0o700)
            for path in here:
                path.replace(store.HOME / old / path.name)
        for name, body in files.items():
            store.write_bytes(name, body)
        store.write_private(VAULT, info)
    return {
        "holdings": len(data.get("portfolio.json.enc", [])),
        "days": len(data.get("history.json.enc", [])),
        "old": old,
    }
