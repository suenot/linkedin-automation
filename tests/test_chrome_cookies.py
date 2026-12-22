import hashlib
import sqlite3
import time

import pytest
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from linkedin_automation.chrome_cookies import EPOCH_OFFSET, chrome_cookies
from linkedin_automation.errors import PublishError

KEY = b"0123456789abcdef"


def encrypt(value, host, hashed=True, key=KEY):
    plain = (hashlib.sha256(host.encode()).digest() if hashed else b"") + value.encode()
    pad = 16 - len(plain) % 16
    worker = Cipher(algorithms.AES(key), modes.CBC(b" " * 16)).encryptor()
    return b"v10" + worker.update(plain + bytes([pad]) * pad) + worker.finalize()


def database(tmp_path, rows, version=24):
    (tmp_path / "Network").mkdir()
    db = sqlite3.connect(tmp_path / "Network" / "Cookies")
    db.execute("CREATE TABLE meta (key, value)")
    db.execute("INSERT INTO meta VALUES ('version', ?)", (str(version),))
    db.execute("CREATE TABLE cookies (host_key,name,value,encrypted_value,path,expires_utc,is_secure,is_httponly,samesite,top_frame_site_key)")
    db.executemany("INSERT INTO cookies VALUES (?,?,'',?,'/',?,1,1,?,?)", rows)
    db.commit()
    db.close()


def stamp(offset):
    return int((time.time() + offset + EPOCH_OFFSET) * 1_000_000)


def row(name="li_at", host=".www.linkedin.com", expires=600, same_site=0, partition="", **kw):
    return (host, name, encrypt("dummy-" + name, host, **kw), stamp(expires) if expires else 0, same_site, partition)


def test_reads_only_live_unpartitioned_linkedin_cookies(tmp_path):
    database(tmp_path, [row(), row("session", expires=0, same_site=-1), row("old", expires=-5), row("part", partition="https://a.example"),
                        row("fake", host=".notlinkedin.com")])
    cookies = {c["name"]: c for c in chrome_cookies(tmp_path, lambda: KEY)}
    assert set(cookies) == {"li_at", "session"}
    assert cookies["li_at"]["value"] == "dummy-li_at" and cookies["li_at"]["sameSite"] == "None"
    assert cookies["li_at"]["httpOnly"] and time.time() < cookies["li_at"]["expires"] < time.time() + 601
    assert cookies["session"]["expires"] == -1 and "sameSite" not in cookies["session"]


def test_older_database_has_no_host_digest(tmp_path):
    database(tmp_path, [row(hashed=False)], version=23)
    assert chrome_cookies(tmp_path, lambda: KEY)[0]["value"] == "dummy-li_at"


@pytest.mark.parametrize("bad", [
    lambda: row(key=b"f" * 16),
    lambda: (".www.linkedin.com", "li_at", encrypt("x", ".other.linkedin.com"), 0, 0, ""),
    lambda: (".www.linkedin.com", "li_at", b"v20" + b"0" * 16, 0, 0, ""),
])
def test_foreign_encryption_is_refused_without_the_value(tmp_path, bad):
    database(tmp_path, [bad()])
    with pytest.raises(PublishError) as failure:
        chrome_cookies(tmp_path, lambda: KEY)
    assert failure.value.code == "CHROME_DECRYPT_FAILED" and "dummy" not in failure.value.message


def test_signed_out_profile_never_asks_the_keychain(tmp_path):
    database(tmp_path, [row("bcookie")])
    with pytest.raises(PublishError) as failure:
        chrome_cookies(tmp_path, lambda: pytest.fail("asked for the key"))
    assert failure.value.code == "CHROME_SESSION_MISSING"


def test_missing_profile(tmp_path):
    with pytest.raises(PublishError) as failure:
        chrome_cookies(tmp_path, lambda: KEY)
    assert failure.value.code == "CHROME_PROFILE_UNREADABLE"
