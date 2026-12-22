"""Read the LinkedIn cookies of a Google Chrome profile on macOS.

Chrome encrypts cookie values with a key derived from the "Chrome Safe Storage" Keychain item;
macOS asks the person before it hands that item over. The database is only read. Values stay in
memory until Camoufox stores them in its private profile. Never include values in exceptions,
diagnostics or command output.
"""

import hashlib
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

from .errors import PublishError

CHROME_ROOT = Path("~/Library/Application Support/Google/Chrome")
MAX_COOKIES = 4096
SAME_SITE = {0: "None", 1: "Lax", 2: "Strict"}
EPOCH_OFFSET = 11644473600  # Chrome counts microseconds from 1601
# From this database version the plaintext starts with SHA-256 of the cookie's host.
HOST_HASH_VERSION = 24


def _linkedin(host) -> bool:
    name = host.lstrip(".").lower() if isinstance(host, str) else ""
    return name == "linkedin.com" or name.endswith(".linkedin.com")


def safe_storage_key() -> bytes:
    if sys.platform != "darwin":
        raise PublishError("CHROME_UNSUPPORTED", "Chrome import works on macOS only; use the visible login.")
    try:
        done = subprocess.run(["/usr/bin/security", "find-generic-password", "-w", "-s", "Chrome Safe Storage", "-a", "Chrome"],
                              capture_output=True, timeout=120)
    except subprocess.TimeoutExpired:
        raise PublishError("CHROME_KEYCHAIN_DENIED", "Nobody answered the Keychain prompt for Chrome Safe Storage.") from None
    if done.returncode or not done.stdout.strip():
        raise PublishError("CHROME_KEYCHAIN_DENIED", "The Keychain did not release Chrome Safe Storage; allow the prompt or use the visible login.")
    return hashlib.pbkdf2_hmac("sha1", done.stdout.strip(), b"saltysalt", 1003, 16)


def decrypt(blob: bytes, key: bytes, host: str, version: int) -> str:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    if blob[:3] != b"v10" or (len(blob) - 3) % 16 or len(blob) < 19:
        raise ValueError("unknown format")
    worker = Cipher(algorithms.AES(key), modes.CBC(b" " * 16)).decryptor()
    plain = worker.update(blob[3:]) + worker.finalize()
    pad = plain[-1]
    if not 1 <= pad <= 16 or plain[-pad:] != bytes([pad]) * pad:
        raise ValueError("wrong key")
    plain = plain[:-pad]
    if version >= HOST_HASH_VERSION:
        if plain[:32] != hashlib.sha256(host.encode()).digest():
            raise ValueError("wrong host")
        plain = plain[32:]
    return plain.decode("utf-8")


def _rows(path: Path):
    columns = "host_key,name,value,encrypted_value,path,expires_utc,is_secure,is_httponly,samesite,top_frame_site_key"
    # A running Chrome may hold the lock; its journal is not a WAL, so the file itself is current.
    for options in ("mode=ro", "mode=ro&immutable=1"):
        db = None
        try:
            db = sqlite3.connect(path.as_uri() + "?" + options, uri=True, timeout=1)
            version = int(db.execute("SELECT value FROM meta WHERE key='version'").fetchone()[0])
            return version, db.execute(f"SELECT {columns} FROM cookies WHERE host_key LIKE '%linkedin.com' LIMIT ?", (MAX_COOKIES,)).fetchall()
        except sqlite3.OperationalError as exc:
            if "locked" in str(exc) or "busy" in str(exc):
                continue
            raise
        finally:
            if db is not None:
                db.close()
    raise PublishError("CHROME_PROFILE_BUSY", "Chrome is using its cookie database; try again.")


def chrome_cookies(profile: Path, key_source=safe_storage_key) -> list[dict]:
    """`profile` is a Chrome profile directory, or just its name such as `Default`."""
    profile = profile.expanduser()
    if not profile.is_absolute() and len(profile.parts) == 1:
        profile = CHROME_ROOT.expanduser() / profile
    path = next((p for p in (profile / "Network" / "Cookies", profile / "Cookies") if p.is_file()), None)
    if path is None:
        raise PublishError("CHROME_PROFILE_UNREADABLE", "This Chrome profile has no readable cookie database.")
    try:
        version, rows = _rows(path.resolve())
    except (sqlite3.Error, OSError, TypeError, ValueError):
        raise PublishError("CHROME_PROFILE_UNREADABLE", "Cannot read this Chrome profile's cookies.") from None
    now, live = time.time(), []
    for row in rows:
        expires = row[5] / 1_000_000 - EPOCH_OFFSET if row[5] else -1
        # Partitioned cookies belong to LinkedIn embedded in another site: never flatten that scope.
        if _linkedin(row[0]) and not row[9] and (expires == -1 or expires > now):
            live.append((row, expires))
    if not any(row[1] == "li_at" for row, _ in live):
        raise PublishError("CHROME_SESSION_MISSING", "This Chrome profile is not signed in to LinkedIn.")
    key, result = key_source(), []
    for (host, name, value, encrypted, cookie_path, _, secure, http_only, same_site, _), expires in live:
        if encrypted:
            try:
                value = decrypt(encrypted, key, host, version)
            except ValueError:
                raise PublishError("CHROME_DECRYPT_FAILED", "Chrome's cookie encryption was not understood; use the visible login.") from None
        cookie = {"name": name, "value": value, "path": cookie_path, "domain": host, "expires": expires,
                  "secure": bool(secure), "httpOnly": bool(http_only)}
        if same_site in SAME_SITE:
            cookie["sameSite"] = SAME_SITE[same_site]
        result.append(cookie)
    return result
