"""Güvenlik yardımcıları: şifre özeti, rastgele anahtarlar, hız sınırlama, istemci IP'si, SSRF kontrolü."""
import base64
import hashlib
import hmac
import ipaddress
import re
import secrets
import socket
import threading
import time
from collections import defaultdict, deque

# PBKDF2-HMAC-SHA256, OWASP'ın önerdiği 600.000 tur. (scrypt macOS'un yerleşik Python'unda yok.)
_ITER = 600000
MAX_PASSWORD_LEN = 128

_COMMON_WEAK = {
    "admin", "administrator", "password", "password123", "sifre", "şifre",
    "1234567890", "qwerty1234", "admin12345", "halksagligi", "saglik1234",
}

_DUMMY_LOCK = threading.Lock()
_DUMMY_HASH = None

_PROXY_HEADERS = ("CF-Connecting-IP", "CF-Ray", "X-Forwarded-For", "X-Forwarded-Proto", "Forwarded")
_HOST_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?)*$")
SMTP_ALLOWED_PORTS = (25, 465, 587, 2525)


def has_ctrl(text):
    """Metinde kontrol karakteri (CR, LF, NUL vb.) varsa True."""
    return isinstance(text, str) and any(ord(c) < 32 or ord(c) == 127 for c in text)


def strip_ctrl(text):
    if not isinstance(text, str):
        return ""
    return "".join(c for c in text if ord(c) >= 32 and ord(c) != 127)


def hash_password(password):
    if not isinstance(password, str) or len(password) > MAX_PASSWORD_LEN:
        raise ValueError("Geçersiz şifre")
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _ITER)
    return "pbkdf2_sha256$%d$%s$%s" % (_ITER, base64.b64encode(salt).decode(), base64.b64encode(dk).decode())


def dummy_hash():
    """Kullanıcı bulunamadığında zamanlama farkını gizlemek için kullanılan sabit PBKDF2 özeti."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        with _DUMMY_LOCK:
            if _DUMMY_HASH is None:
                _DUMMY_HASH = hash_password(secrets.token_urlsafe(24))
    return _DUMMY_HASH


def verify_password(password, stored):
    if not isinstance(password, str) or not isinstance(stored, str) or len(password) > MAX_PASSWORD_LEN:
        return False
    try:
        algo, iters, salt_b64, dk_b64 = stored.split("$")
        n_iters = int(iters)
        if algo != "pbkdf2_sha256" or not 100000 <= n_iters <= 5000000:
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), base64.b64decode(salt_b64), n_iters)
        return hmac.compare_digest(dk, base64.b64decode(dk_b64))
    except (ValueError, TypeError):
        return False


def password_problem(password, username="admin"):
    """Yeni şifre yeterince güçlü değilse nedenini, yeterliyse None döndürür."""
    if not isinstance(password, str):
        return "Geçersiz şifre"
    if len(password) < 10:
        return "Şifre en az 10 karakter olmalı"
    if len(password) > MAX_PASSWORD_LEN:
        return "Şifre en fazla %d karakter olabilir" % MAX_PASSWORD_LEN
    if not password.strip():
        return "Şifre yalnızca boşluktan oluşamaz"
    low = password.lower()
    uname = (username or "").strip().lower()
    if low in _COMMON_WEAK or (len(uname) >= 3 and uname in low):
        return "Bu şifre çok kolay tahmin edilir"
    kinds = sum(bool(re.search(p, password)) for p in (r"[a-zçğıöşü]", r"[A-ZÇĞİÖŞÜ]", r"\d", r"[^\w\s]"))
    if kinds < 3:
        return "Şifre küçük harf, büyük harf, rakam ve sembolden en az üçünü içermeli"
    return None


def new_token(nbytes=32):
    return secrets.token_urlsafe(nbytes)


def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def hmac_sha256(key, text):
    k = key.encode("utf-8") if isinstance(key, str) else key
    return hmac.new(k, text.encode("utf-8"), hashlib.sha256).hexdigest()


def new_code():
    return "%06d" % secrets.randbelow(1000000)


EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9.\-]{1,190}\.[A-Za-z]{2,24}$")


def valid_email(email):
    if not isinstance(email, str) or len(email) > 254 or has_ctrl(email):
        return False
    if ".." in email:
        return False
    return bool(EMAIL_RE.match(email))


class RateLimiter:
    """Kayan pencereli hız sınırı: `limit` istek / `window` saniye (bellek sınırlı)."""

    def __init__(self, limit, window, max_keys=10000):
        self.limit, self.window, self.max_keys = limit, window, max_keys
        self.hits = defaultdict(deque)
        self.lock = threading.Lock()

    def _prune_all(self, now):
        cutoff = now - self.window
        expired = [k for k, v in self.hits.items() if not v or v[-1] <= cutoff]
        for k in expired:
            del self.hits[k]
        if len(self.hits) > self.max_keys:
            # Aktif saldırı altında en eski son erişimli anahtarları at
            excess = len(self.hits) - self.max_keys
            oldest = sorted(self.hits.items(), key=lambda kv: kv[1][-1])[:excess]
            for k, _ in oldest:
                del self.hits[k]

    def allow(self, key):
        now = time.time()
        with self.lock:
            dq = self.hits[key]
            cutoff = now - self.window
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= self.limit:
                return False
            dq.append(now)
            if len(self.hits) > self.max_keys:
                self._prune_all(now)
            return True

    def undo(self, key):
        """Son eklenen kaydı geri alır (ör. atomik ön-rezervasyon sonrası başarılı girişte)."""
        with self.lock:
            dq = self.hits.get(key)
            if dq:
                dq.pop()
                if not dq:
                    del self.hits[key]

    def blocked(self, key):
        """Sayacı artırmadan sınırın dolup dolmadığını söyler."""
        now = time.time()
        with self.lock:
            dq = self.hits.get(key)
            if not dq:
                return False
            cutoff = now - self.window
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if not dq:
                del self.hits[key]
                return False
            return len(dq) >= self.limit

    def retry_after(self, key):
        now = time.time()
        with self.lock:
            dq = self.hits.get(key)
            if not dq:
                return 0
            cutoff = now - self.window
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if not dq:
                del self.hits[key]
                return 0
            return max(1, int(dq[0] + self.window - now) + 1)


def canonical_ip(raw):
    """Geçerli bir IPv4/IPv6 adresini standart biçimine çevirir; geçersizse None."""
    if not isinstance(raw, str):
        return None
    s = raw.strip()
    if not s or len(s) > 45:
        return None
    try:
        return str(ipaddress.ip_address(s))
    except ValueError:
        return None


def rate_limit_ip(ip):
    """Hız sınırı anahtarı: IPv4 için adresin kendisi, IPv6 için /64 ağı (adres döndürme atlatmasını önler)."""
    c = canonical_ip(ip)
    if not c:
        return str(ip or "unknown")[:45]
    addr = ipaddress.ip_address(c)
    if addr.version == 6:
        return str(ipaddress.ip_network(f"{c}/64", strict=False))
    return c


def is_direct_local(handler):
    """İstek doğrudan bu bilgisayardan (ters vekil / tünel olmadan) mı geldi?"""
    peer = handler.client_address[0]
    if peer not in ("127.0.0.1", "::1"):
        return False
    return not any(handler.headers.get(h) for h in _PROXY_HEADERS)


def client_ip(handler):
    """Cloudflare Tunnel arkasında gerçek IP CF-Connecting-IP başlığındadır.
    Bu başlığa yalnızca bağlantı bu bilgisayardan (cloudflared) geliyorsa ve geçerli IP ise güvenilir."""
    peer = handler.client_address[0]
    if peer in ("127.0.0.1", "::1"):
        cf = canonical_ip(handler.headers.get("CF-Connecting-IP", ""))
        if cf:
            return cf
    return canonical_ip(peer) or peer


def is_https(handler, public_url):
    peer = handler.client_address[0]
    if peer not in ("127.0.0.1", "::1"):
        return False
    if handler.headers.get("X-Forwarded-Proto", "").strip().lower() == "https":
        return True
    cf_vis = handler.headers.get("CF-Visitor", "")
    if '"https"' in cf_vis.lower():
        return True
    return bool(public_url.startswith("https://") and canonical_ip(handler.headers.get("CF-Connecting-IP", "")))


def _is_forbidden_ip(addr):
    return (addr.is_loopback or addr.is_link_local or addr.is_unspecified
            or addr.is_multicast or addr.is_reserved)


def validate_smtp_host(host):
    """SMTP sunucu adının biçimini ve yerel/metadata adreslerine yönelmediğini doğrular."""
    if not isinstance(host, str) or has_ctrl(host) or len(host) > 253:
        raise ValueError("Geçersiz SMTP sunucusu")
    h = host.strip().lower()
    if not h:
        return ""
    if h in ("localhost", "ip6-localhost", "ip6-loopback") or h.endswith((".localhost", ".local")):
        raise ValueError("Yerel adresler SMTP sunucusu olarak kullanılamaz")
    try:
        addr = ipaddress.ip_address(h.strip("[]"))
    except ValueError:
        if not _HOST_RE.match(h):
            raise ValueError("Geçersiz SMTP sunucu adı")
        return h
    if _is_forbidden_ip(addr):
        raise ValueError("Bu IP adresi SMTP sunucusu olarak kullanılamaz")
    return str(addr)


def ensure_safe_smtp_target(host, port):
    """Bağlantı anında DNS çözerek loopback/link-local/metadata SSRF ve DNS rebinding'i engeller."""
    h = validate_smtp_host(host)
    if not h:
        raise ValueError("SMTP sunucusu boş")
    if port not in SMTP_ALLOWED_PORTS:
        raise ValueError("SMTP portu yalnızca 25, 465, 587 veya 2525 olabilir")
    try:
        infos = socket.getaddrinfo(h, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise ValueError("SMTP sunucusu çözümlenemedi")
    if not infos:
        raise ValueError("SMTP sunucusu çözümlenemedi")
    for _, _, _, _, sockaddr in infos:
        ip_str = sockaddr[0].split("%", 1)[0]
        addr = ipaddress.ip_address(ip_str)
        if _is_forbidden_ip(addr):
            raise ValueError("SMTP sunucusu izin verilmeyen bir ağ adresine çözümlendi")
    return h
