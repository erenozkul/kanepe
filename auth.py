"""Control-panel authentication: one panel password, browser sessions and an
API key for automations (Home Assistant rest_command etc.).

Everything lives in auth.json (mode 0600). Only hashes are stored: the
password as PBKDF2-SHA256, session tokens and the API key as SHA-256, so a
copy of auth.json does not let anyone in.
"""
import hashlib
import hmac
import json
import os
import secrets
import threading
import time

PBKDF2_ITER = 240_000
SESSION_TTL = 30 * 86400          # a browser stays signed in for 30 days
COOKIE = "tvk_session"
MIN_PASSWORD = 8


def _sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


class Auth:
    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()
        self._fails = {}  # ip -> [count, locked_until]
        try:
            with open(path) as f:
                self.data = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            self.data = {}
        self.data.setdefault("sessions", {})

    def _save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.data, f, indent=2)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)

    # -- password ---------------------------------------------------------
    def has_password(self):
        return bool(self.data.get("password"))

    def set_password(self, pw):
        if len(pw or "") < MIN_PASSWORD:
            return False
        salt = secrets.token_bytes(16)
        h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, PBKDF2_ITER)
        with self._lock:
            self.data["password"] = f"pbkdf2_sha256${PBKDF2_ITER}${salt.hex()}${h.hex()}"
            self.data["password_changed"] = int(time.time())
            self._save()
        return True

    def check_password(self, pw):
        try:
            _, it, salt, h = self.data["password"].split("$")
        except (KeyError, ValueError, AttributeError):
            return False
        got = hashlib.pbkdf2_hmac("sha256", (pw or "").encode(), bytes.fromhex(salt), int(it))
        return hmac.compare_digest(got.hex(), h)

    # -- brute-force throttle (per client IP) ------------------------------
    def login_allowed(self, ip):
        n, until = self._fails.get(ip, (0, 0))
        return time.time() >= until

    def login_failed(self, ip):
        n, _ = self._fails.get(ip, (0, 0))
        n += 1
        # 5 free tries, then 1, 2, 3 … minutes (max 15) between attempts
        until = time.time() + min(15, n - 4) * 60 if n >= 5 else 0
        self._fails[ip] = (n, until)

    def login_ok(self, ip):
        self._fails.pop(ip, None)

    # -- sessions ------------------------------------------------------------
    def new_session(self, ua):
        tok = secrets.token_urlsafe(32)
        now = int(time.time())
        with self._lock:
            self.data["sessions"][_sha(tok)] = {"created": now, "seen": now, "ua": (ua or "")[:160]}
            self._prune()
            self._save()
        return tok

    def session_id(self, tok):
        """Return the session's id (hash) if tok is a live session, else None."""
        if not tok:
            return None
        sid = _sha(tok)
        s = self.data["sessions"].get(sid)
        now = int(time.time())
        if not s or now - s["seen"] > SESSION_TTL:
            return None
        if now - s["seen"] > 300:  # sliding expiry; write at most every 5 min
            with self._lock:
                s["seen"] = now
                self._save()
        return sid

    def _prune(self):
        now = time.time()
        self.data["sessions"] = {k: v for k, v in self.data["sessions"].items()
                                 if now - v["seen"] <= SESSION_TTL}

    def sessions(self, current=None):
        return sorted(({"id": k[:12], "ua": v["ua"], "created": v["created"], "seen": v["seen"],
                        "current": k == current} for k, v in self.data["sessions"].items()),
                      key=lambda s: -s["seen"])

    def revoke(self, short_id=None, keep=None):
        """Revoke one session (by its 12-char id) or, with short_id=None, every
        session except keep."""
        with self._lock:
            for k in list(self.data["sessions"]):
                if (k[:12] == short_id) if short_id else (k != keep):
                    del self.data["sessions"][k]
            self._save()

    # -- API key ---------------------------------------------------------------
    def new_api_key(self):
        key = "tvk_" + secrets.token_urlsafe(24)
        with self._lock:
            self.data["api_key"] = {"hash": _sha(key), "last4": key[-4:], "created": int(time.time())}
            self._save()
        return key  # shown once; only the hash is kept

    def api_key_ok(self, key):
        k = self.data.get("api_key")
        return bool(k and key) and hmac.compare_digest(_sha(key), k["hash"])

    def api_key_info(self):
        k = self.data.get("api_key")
        return {"set": bool(k), "last4": k["last4"] if k else None, "created": k["created"] if k else None}


if __name__ == "__main__":  # self-check: python3 auth.py
    import tempfile
    p = os.path.join(tempfile.mkdtemp(), "auth.json")
    a = Auth(p)
    assert not a.has_password() and not a.set_password("short")
    assert a.set_password("correct horse") and a.check_password("correct horse")
    assert not a.check_password("wrong") and not Auth(p).check_password("")
    t = a.new_session("ua")
    sid = a.session_id(t)
    assert sid and Auth(p).session_id(t) == sid and a.session_id("nope") is None
    a.revoke(sid[:12])
    assert a.session_id(t) is None
    k = a.new_api_key()
    assert a.api_key_ok(k) and not a.api_key_ok(k + "x") and not a.api_key_ok("")
    for _ in range(5):
        a.login_failed("1.2.3.4")
    assert not a.login_allowed("1.2.3.4") and a.login_allowed("5.6.7.8")
    assert oct(os.stat(p).st_mode & 0o777) == "0o600"
    print("auth ok")
