"""Güvenlik yardımcıları: şifre özeti, rastgele anahtarlar, hız sınırlama, istemci IP'si."""
import base64
import hashlib
import hmac
import re
import secrets
import threading
import time
from collections import defaultdict, deque

# PBKDF2-HMAC-SHA256, OWASP'ın önerdiği 600.000 tur. (scrypt macOS'un yerleşik Python'unda yok.)
_ITER = 600000


def hash_password(password):
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _ITER)
    return "pbkdf2_sha256$%d$%s$%s" % (_ITER, base64.b64encode(salt).decode(), base64.b64encode(dk).decode())


def verify_password(password, stored):
    try:
        algo, iters, salt_b64, dk_b64 = (stored or "").split("$")
        if algo != "pbkdf2_sha256" or not 100000 <= int(iters) <= 5000000:
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), base64.b64decode(salt_b64), int(iters))
        return hmac.compare_digest(dk, base64.b64decode(dk_b64))
    except (ValueError, TypeError):
        return False


def password_problem(password, username="admin"):
    """Yeni şifre yeterince güçlü değilse nedenini, yeterliyse None döndürür."""
    if len(password) < 10:
        return "Şifre en az 10 karakter olmalı"
    if password.lower() in ("admin", "administrator", "password", "sifre", "şifre", "1234567890", username.lower()):
        return "Bu şifre çok kolay tahmin edilir"
    kinds = sum(bool(re.search(p, password)) for p in (r"[a-zçğıöşü]", r"[A-ZÇĞİÖŞÜ]", r"\d", r"[^\w\s]"))
    if kinds < 3:
        return "Şifre küçük harf, büyük harf, rakam ve sembolden en az üçünü içermeli"
    return None


def new_token(nbytes=32):
    return secrets.token_urlsafe(nbytes)


def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def new_code():
    return "%06d" % secrets.randbelow(1000000)


EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9.\-]{1,190}\.[A-Za-z]{2,24}$")


def valid_email(email):
    return bool(EMAIL_RE.match(email or ""))


class RateLimiter:
    """Kayan pencereli hız sınırı: `limit` istek / `window` saniye."""

    def __init__(self, limit, window):
        self.limit, self.window = limit, window
        self.hits = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, key):
        now = time.time()
        with self.lock:
            dq = self.hits[key]
            while dq and dq[0] <= now - self.window:
                dq.popleft()
            if len(dq) >= self.limit:
                return False
            dq.append(now)
            if len(self.hits) > 50000:  # bellek şişmesin
                for k in [k for k, v in self.hits.items() if not v][:10000]:
                    del self.hits[k]
            return True

    def blocked(self, key):
        """Sayacı artırmadan sınırın dolup dolmadığını söyler."""
        now = time.time()
        with self.lock:
            dq = self.hits.get(key)
            if not dq:
                return False
            while dq and dq[0] <= now - self.window:
                dq.popleft()
            return len(dq) >= self.limit

    def retry_after(self, key):
        with self.lock:
            dq = self.hits.get(key)
            return int(dq[0] + self.window - time.time()) + 1 if dq else 0


def client_ip(handler):
    """Cloudflare Tunnel arkasında gerçek IP CF-Connecting-IP başlığındadır.
    Bu başlığa yalnızca bağlantı bu bilgisayardan (cloudflared) geliyorsa güvenilir."""
    peer = handler.client_address[0]
    if peer in ("127.0.0.1", "::1"):
        cf = handler.headers.get("CF-Connecting-IP", "").strip()
        if cf and len(cf) <= 45:
            return cf
    return peer


def is_https(handler, public_url):
    peer = handler.client_address[0]
    if peer in ("127.0.0.1", "::1") and handler.headers.get("X-Forwarded-Proto", "") == "https":
        return True
    return public_url.startswith("https://") and handler.headers.get("CF-Connecting-IP") is not None
