"""Passwords (scrypt), sessions in a cookie, CSRF token, and a brake on login attempts."""
import hashlib
import hmac
import secrets
import threading
import time

SESSION_DAYS = 14
COOKIE = "mam_session"
N, R, P = 2 ** 14, 8, 1


def hash_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=N, r=R, p=P, dklen=32)
    return f"scrypt${N}${R}${P}${salt.hex()}${digest.hex()}"


def verify_password(password, stored):
    try:
        _, n, r, p, salt, digest = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(got.hex(), digest)
    except (ValueError, TypeError):
        return False


def password_problem(password):
    if len(password or "") < 10:
        return "Le mot de passe doit faire au moins 10 caractères."
    return ""


def new_session(db, user_id):
    token, csrf, now = secrets.token_urlsafe(32), secrets.token_urlsafe(24), time.time()
    db.run("INSERT INTO sessions (token, user_id, csrf, created, expires) VALUES (?,?,?,?,?)",
           (token, user_id, csrf, now, now + SESSION_DAYS * 86400))
    db.run("UPDATE users SET last_login=? WHERE id=?", (now, user_id))
    db.run("DELETE FROM sessions WHERE expires < ?", (now,))
    return token, csrf


def session_user(db, token):
    if not token:
        return None
    row = db.one("SELECT u.*, s.csrf, s.token FROM sessions s JOIN users u ON u.id = s.user_id "
                 "WHERE s.token=? AND s.expires > ?", (token, time.time()))
    return row


def end_session(db, token):
    db.run("DELETE FROM sessions WHERE token=?", (token,))


class Throttle:
    """At most `limit` failed logins per key in `window` seconds."""

    def __init__(self, limit=8, window=900):
        self.limit, self.window, self.fails, self.lock = limit, window, {}, threading.Lock()

    def blocked(self, key, now=None):
        now = time.time() if now is None else now
        with self.lock:
            recent = [t for t in self.fails.get(key, []) if now - t < self.window]
            self.fails[key] = recent
            return len(recent) >= self.limit

    def fail(self, key, now=None):
        with self.lock:
            self.fails.setdefault(key, []).append(time.time() if now is None else now)

    def clear(self, key):
        with self.lock:
            self.fails.pop(key, None)
