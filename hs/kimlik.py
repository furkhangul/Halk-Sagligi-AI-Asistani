"""Kimlik doğrulama: admin (kullanıcı adı + şifre), e-posta kodu, Google ile giriş ve oturumlar."""
import base64
import hashlib
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict

from . import ayarlar, eposta, guvenlik, vt

COOKIE = "hs_oturum"
USER_SESSION_DAYS = 30
ADMIN_SESSION_HOURS = 12
MAX_SESSIONS_PER_USER = 20
CODE_TTL = 600
CODE_MAX_ATTEMPTS = 5
OAUTH_STATE_MAX = 2000

# Hız sınırları
ADMIN_FAILS = guvenlik.RateLimiter(5, 15 * 60)           # IP başına 15 dakikada 5 hatalı admin girişi
ADMIN_FAILS_GLOBAL = guvenlik.RateLimiter(25, 15 * 60)   # tüm IP'ler toplam 15 dakikada 25 hatalı admin girişi
PW_CHANGE_FAILS = guvenlik.RateLimiter(5, 15 * 60)       # oturum başına 15 dakikada 5 hatalı mevcut şifre
CODE_PER_EMAIL = guvenlik.RateLimiter(3, 15 * 60)        # e-posta başına 15 dakikada 3 kod
CODE_PER_IP = guvenlik.RateLimiter(10, 60 * 60)          # IP başına saatte 10 kod
CODE_VERIFY_IP = guvenlik.RateLimiter(20, 15 * 60)       # IP başına 15 dakikada 20 kod doğrulama denemesi

_PW_SLOTS = threading.BoundedSemaphore(4)                # paralel PBKDF2 CPU DoS'unu sınırlar
_CODE_LOCK = threading.Lock()


class AuthError(Exception):
    def __init__(self, message, status=400, code=None):
        super().__init__(message)
        self.status = status
        self.code = code


# ---------------------------------------------------------------- Oturumlar
def create_session(user_id, role, ip, ua):
    token = guvenlik.new_token()
    ttl = ADMIN_SESSION_HOURS * 3600 if role == "admin" else USER_SESSION_DAYS * 86400
    now = time.time()
    clean_ua = guvenlik.strip_ctrl(ua or "")[:300]
    clean_ip = guvenlik.canonical_ip(ip) or guvenlik.strip_ctrl(str(ip or ""))[:45]
    vt.ex("DELETE FROM sessions WHERE expires < ?", (now,))
    vt.ex("INSERT INTO sessions(token_hash, user_id, created, expires, ip, ua) VALUES (?,?,?,?,?,?)",
          (guvenlik.sha256(token), user_id, now, now + ttl, clean_ip, clean_ua))
    # Kullanıcı başına oturum sayısını sınırla (en eski fazlalıkları sil)
    vt.ex("""DELETE FROM sessions WHERE user_id=? AND token_hash NOT IN (
                 SELECT token_hash FROM sessions WHERE user_id=? ORDER BY created DESC LIMIT ?
             )""", (user_id, user_id, MAX_SESSIONS_PER_USER))
    vt.ex("UPDATE users SET last_login=? WHERE id=?", (now, user_id))
    return token, ttl


def session_user(token):
    if not isinstance(token, str) or not token or len(token) > 200:
        return None
    th = guvenlik.sha256(token)
    row = vt.q1("""SELECT u.id, u.email, u.name, u.role, u.must_change, s.expires FROM sessions s
                   JOIN users u ON u.id = s.user_id WHERE s.token_hash=? AND u.disabled=0""",
                (th,))
    if not row:
        return None
    if row["expires"] <= time.time():
        vt.ex("DELETE FROM sessions WHERE token_hash=?", (th,))
        return None
    return dict(row)


def end_session(token):
    if isinstance(token, str) and token:
        vt.ex("DELETE FROM sessions WHERE token_hash=?", (guvenlik.sha256(token),))


def end_all_sessions(user_id, keep_token=None):
    keep = guvenlik.sha256(keep_token) if (isinstance(keep_token, str) and keep_token) else ""
    vt.ex("DELETE FROM sessions WHERE user_id=? AND token_hash<>?", (user_id, keep))


# ---------------------------------------------------------------- Admin
def admin_login(username, password, ip):
    ip_key = guvenlik.rate_limit_ip(ip)
    if not ADMIN_FAILS.allow(ip_key):
        raise AuthError("Çok fazla hatalı deneme. %d dakika sonra tekrar deneyin."
                        % max(1, ADMIN_FAILS.retry_after(ip_key) // 60), 429)
    if not ADMIN_FAILS_GLOBAL.allow("admin"):
        ADMIN_FAILS.undo(ip_key)
        raise AuthError("Çok fazla hatalı deneme. Lütfen biraz sonra tekrar deneyin.", 429)
    if not isinstance(username, str) or not isinstance(password, str):
        vt.log_event("admin_login_fail", ip=ip_key)
        raise AuthError("Kullanıcı adı veya şifre hatalı", 401)
    with _PW_SLOTS:
        row = vt.q1("SELECT * FROM users WHERE email=? AND role='admin' AND disabled=0", (username.strip(),))
        target_hash = row["pw_hash"] if row else guvenlik.dummy_hash()
        valid = guvenlik.verify_password(password, target_hash)
    if row and valid:
        ADMIN_FAILS.undo(ip_key)
        ADMIN_FAILS_GLOBAL.undo("admin")
        return dict(row)
    vt.log_event("admin_login_fail", ip=ip_key)
    raise AuthError("Kullanıcı adı veya şifre hatalı", 401)


def change_admin_password(user_id, current, new):
    if not isinstance(current, str) or not isinstance(new, str):
        raise AuthError("Geçersiz şifre bilgisi")
    if PW_CHANGE_FAILS.blocked(user_id):
        raise AuthError("Çok fazla hatalı şifre denemesi. Lütfen biraz sonra tekrar deneyin.", 429)
    with _PW_SLOTS:
        row = vt.q1("SELECT * FROM users WHERE id=? AND role='admin'", (user_id,))
        ok = bool(row) and guvenlik.verify_password(current, row["pw_hash"])
    if not ok:
        PW_CHANGE_FAILS.allow(user_id)
        raise AuthError("Mevcut şifre hatalı", 403)
    problem = guvenlik.password_problem(new, row["email"])
    if problem:
        raise AuthError(problem)
    with _PW_SLOTS:
        same = guvenlik.verify_password(new, row["pw_hash"])
    if same:
        raise AuthError("Yeni şifre eskisiyle aynı olamaz")
    vt.ex("UPDATE users SET pw_hash=?, must_change=0 WHERE id=?", (guvenlik.hash_password(new), user_id))
    vt.log_event("admin_password_change", user_id)


# ---------------------------------------------------------------- Kullanıcılar
def upsert_user(email, name="", google_sub=None):
    if not isinstance(email, str):
        raise AuthError("Geçerli bir e-posta adresi girin")
    email = email.strip().lower()
    name = guvenlik.strip_ctrl(name or "")[:120]
    row = None
    if google_sub:
        row = vt.q1("SELECT * FROM users WHERE google_sub=?", (google_sub,))
    if not row:
        row = vt.q1("SELECT * FROM users WHERE email=?", (email,))
    if row:
        if row["role"] == "admin":
            raise AuthError("Bu hesapla buradan giriş yapılamaz", 403, code="yetkisiz")
        if row["disabled"]:
            raise AuthError("Bu hesap yönetici tarafından devre dışı bırakıldı", 403, code="devre_disi")
        if google_sub and row["google_sub"] and row["google_sub"] != google_sub:
            raise AuthError("Bu e-posta başka bir Google hesabıyla eşleşmiş", 403, code="hesap_uyusmuyor")
        if google_sub and not row["google_sub"]:
            vt.ex("UPDATE users SET google_sub=? WHERE id=?", (google_sub, row["id"]))
        if name and not row["name"]:
            vt.ex("UPDATE users SET name=? WHERE id=?", (name, row["id"]))
        return dict(vt.q1("SELECT * FROM users WHERE id=?", (row["id"],)))
    uid = vt.ex("INSERT INTO users(email, name, google_sub, role, created) VALUES (?,?,?,?,?)",
                (email, name or email.split("@")[0], google_sub, "user", time.time()))
    vt.log_event("signup", uid, method="google" if google_sub else "email")
    return dict(vt.q1("SELECT * FROM users WHERE id=?", (uid,)))


def notify_login(user, ip, ua):
    """ChatGPT'deki gibi: her yeni girişte kullanıcıya bilgilendirme e-postası."""
    if not ayarlar.get("login_notify") or not eposta.configured() or "@" not in user["email"]:
        return
    try:
        eposta.send_login_notice(user["email"], time.strftime("%d.%m.%Y %H:%M"), describe_ua(ua), ip)
    except (RuntimeError, ValueError):
        pass


def describe_ua(ua):
    ua = ua or ""
    browser = next((b for k, b in (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"),
                                   ("Chrome/", "Chrome"), ("Safari/", "Safari")) if k in ua), "Tarayıcı")
    osn = next((o for k, o in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"),
                               ("Mac OS X", "macOS"), ("Windows", "Windows"), ("Linux", "Linux")) if k in ua), "")
    return "%s%s" % (browser, (" · " + osn) if osn else "")


# ---------------------------------------------------------------- E-posta kodu
def start_email_login(email, ip, allow_local_console=None):
    if not isinstance(email, str):
        raise AuthError("Geçerli bir e-posta adresi girin")
    email = email.strip().lower()
    if not guvenlik.valid_email(email):
        raise AuthError("Geçerli bir e-posta adresi girin")
    ip_key = guvenlik.rate_limit_ip(ip)
    if not CODE_PER_IP.allow(ip_key) or not CODE_PER_EMAIL.allow(email):
        raise AuthError("Çok fazla kod istendi. Lütfen biraz sonra tekrar deneyin.", 429)
    row = vt.q1("SELECT role, disabled FROM users WHERE email=?", (email,))
    if row and (row["role"] == "admin" or row["disabled"]):
        # Hesabın var olup olmadığını sızdırmamak için aynı cevabı ver ama kod gönderme
        return
    code = guvenlik.new_code()
    salt = guvenlik.new_token(16)
    code_hash = "%s$%s" % (salt, guvenlik.hmac_sha256(salt, email + ":" + code))
    now = time.time()
    vt.ex("DELETE FROM login_codes WHERE expires < ?", (now,))
    vt.ex("INSERT INTO login_codes(email, code_hash, expires, attempts) VALUES (?,?,?,0) "
          "ON CONFLICT(email) DO UPDATE SET code_hash=excluded.code_hash, expires=excluded.expires, attempts=0",
          (email, code_hash, now + CODE_TTL))
    local_ok = (ip in ("127.0.0.1", "::1")) if allow_local_console is None else bool(allow_local_console)
    if eposta.configured():
        eposta.send_code(email, code)
    elif local_ok:
        # E-posta ayarlanmamışsa yalnızca bu bilgisayardan yapılan doğrudan denemelerde kod konsola yazılır
        print("  [E-posta ayarlı değil] %s için giriş kodu: %s" % (email, code))
    else:
        raise AuthError("E-posta ile giriş şu anda kullanılamıyor", 503)


def finish_email_login(email, code, ip=None):
    if not isinstance(email, str) or not isinstance(code, str):
        raise AuthError("Kod hatalı veya süresi doldu. Yeni kod isteyin.")
    if ip is not None and not CODE_VERIFY_IP.allow(guvenlik.rate_limit_ip(ip)):
        raise AuthError("Çok fazla hatalı deneme. Lütfen biraz sonra tekrar deneyin.", 429)
    email = email.strip().lower()
    code = code.strip().replace(" ", "")
    if not guvenlik.valid_email(email) or not code.isdigit() or len(code) != 6:
        raise AuthError("Kod hatalı veya süresi doldu. Yeni kod isteyin.")
    now = time.time()
    # Atomik doğrulama: eşzamanlı isteklerle deneme sınırı aşılamaz ve kod tek seferliktir
    with _CODE_LOCK:
        with vt.transaction() as c:
            row = c.execute("SELECT * FROM login_codes WHERE email=?", (email,)).fetchone()
            if not row or row["expires"] < now:
                if row:
                    c.execute("DELETE FROM login_codes WHERE email=?", (email,))
                err = AuthError("Kod hatalı veya süresi doldu. Yeni kod isteyin.")
            elif row["attempts"] >= CODE_MAX_ATTEMPTS:
                c.execute("DELETE FROM login_codes WHERE email=?", (email,))
                err = AuthError("Çok fazla hatalı deneme. Yeni kod isteyin.", 429)
            else:
                stored = row["code_hash"]
                if "$" in stored:
                    salt, digest = stored.split("$", 1)
                    cand = guvenlik.hmac_sha256(salt, email + ":" + code)
                else:
                    digest = stored
                    cand = guvenlik.sha256(email + ":" + code)
                if not secrets.compare_digest(digest, cand):
                    attempts = row["attempts"] + 1
                    if attempts >= CODE_MAX_ATTEMPTS:
                        c.execute("DELETE FROM login_codes WHERE email=?", (email,))
                        err = AuthError("Çok fazla hatalı deneme. Yeni kod isteyin.", 429)
                    else:
                        c.execute("UPDATE login_codes SET attempts=? WHERE email=?", (attempts, email))
                        err = AuthError("Kod hatalı veya süresi doldu. Yeni kod isteyin.")
                else:
                    c.execute("DELETE FROM login_codes WHERE email=?", (email,))
                    err = None
    if err is not None:
        raise err
    return upsert_user(email)


# ---------------------------------------------------------------- Google (OAuth 2.0 + PKCE S256)
_states = OrderedDict()
_states_lock = threading.Lock()


def google_enabled():
    return bool(ayarlar.get("google_client_id") and ayarlar.get("google_client_secret"))


def google_redirect_uri():
    return ayarlar.get("public_url") + "/auth/google/callback"


def _pkce_challenge(verifier):
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def google_start():
    """Google'a yönlendirme adresi ve tarayıcıya yazılacak state değeri (PKCE S256 destekli)."""
    state = guvenlik.new_token(24)
    verifier = guvenlik.new_token(32)
    now = time.time()
    with _states_lock:
        for k in [k for k, (t, _) in _states.items() if t < now]:
            del _states[k]
        while len(_states) >= OAUTH_STATE_MAX:
            _states.popitem(last=False)
        _states[state] = (now + 600, verifier)
    params = {"client_id": ayarlar.get("google_client_id"), "redirect_uri": google_redirect_uri(),
              "response_type": "code", "scope": "openid email profile", "state": state,
              "code_challenge": _pkce_challenge(verifier), "code_challenge_method": "S256",
              "prompt": "select_account", "access_type": "online"}
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params), state


def google_finish(code, state, cookie_state):
    if not isinstance(code, str) or not code or not isinstance(state, str) or not state:
        raise AuthError("Google girişi doğrulanamadı. Lütfen tekrar deneyin.", code="dogrulanamadi")
    with _states_lock:
        entry = _states.pop(state, None)
    if not entry:
        raise AuthError("Google girişi doğrulanamadı. Lütfen tekrar deneyin.", code="dogrulanamadi")
    exp, verifier = entry
    if exp < time.time() or not isinstance(cookie_state, str) or not cookie_state or not secrets.compare_digest(state, cookie_state):
        raise AuthError("Google girişi doğrulanamadı. Lütfen tekrar deneyin.", code="dogrulanamadi")
    data = urllib.parse.urlencode({
        "code": code, "client_id": ayarlar.get("google_client_id"),
        "client_secret": ayarlar.get("google_client_secret"),
        "redirect_uri": google_redirect_uri(), "grant_type": "authorization_code",
        "code_verifier": verifier}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=data),
                                    timeout=15) as r:
            tok = json.loads(r.read())
        access_token = tok["access_token"]
        if not isinstance(access_token, str) or guvenlik.has_ctrl(access_token):
            raise ValueError("invalid token")
        req = urllib.request.Request("https://openidconnect.googleapis.com/v1/userinfo",
                                     headers={"Authorization": "Bearer " + access_token})
        with urllib.request.urlopen(req, timeout=15) as r:
            info = json.loads(r.read())
    except (urllib.error.URLError, KeyError, ValueError) as e:
        print("  ! Google OAuth hatası:", type(e).__name__)
        raise AuthError("Google ile iletişim kurulamadı. Lütfen tekrar deneyin.", 502, code="baglanti")
    if not info.get("email") or not info.get("email_verified") or not info.get("sub"):
        raise AuthError("Google hesabının e-postası doğrulanmamış", code="eposta")
    return upsert_user(info["email"], info.get("name", ""), google_sub=str(info["sub"]))
