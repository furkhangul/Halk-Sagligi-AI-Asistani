"""Kimlik doğrulama: admin (kullanıcı adı + şifre), e-posta kodu, Google ile giriş ve oturumlar."""
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import ayarlar, eposta, guvenlik, vt

COOKIE = "hs_oturum"
USER_SESSION_DAYS = 30
ADMIN_SESSION_HOURS = 12
CODE_TTL = 600
CODE_MAX_ATTEMPTS = 5

# Hız sınırları
ADMIN_FAILS = guvenlik.RateLimiter(5, 15 * 60)       # IP başına 15 dakikada 5 hatalı admin girişi
CODE_PER_EMAIL = guvenlik.RateLimiter(3, 15 * 60)    # e-posta başına 15 dakikada 3 kod
CODE_PER_IP = guvenlik.RateLimiter(10, 60 * 60)      # IP başına saatte 10 kod


class AuthError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------- Oturumlar
def create_session(user_id, role, ip, ua):
    token = guvenlik.new_token()
    ttl = ADMIN_SESSION_HOURS * 3600 if role == "admin" else USER_SESSION_DAYS * 86400
    now = time.time()
    vt.ex("INSERT INTO sessions(token_hash, user_id, created, expires, ip, ua) VALUES (?,?,?,?,?,?)",
          (guvenlik.sha256(token), user_id, now, now + ttl, ip, (ua or "")[:300]))
    vt.ex("UPDATE users SET last_login=? WHERE id=?", (now, user_id))
    return token, ttl


def session_user(token):
    if not token or len(token) > 200:
        return None
    row = vt.q1("""SELECT u.id, u.email, u.name, u.role, u.must_change, s.expires FROM sessions s
                   JOIN users u ON u.id = s.user_id WHERE s.token_hash=? AND u.disabled=0""",
                (guvenlik.sha256(token),))
    if not row or row["expires"] < time.time():
        return None
    return dict(row)


def end_session(token):
    if token:
        vt.ex("DELETE FROM sessions WHERE token_hash=?", (guvenlik.sha256(token),))


def end_all_sessions(user_id, keep_token=None):
    keep = guvenlik.sha256(keep_token) if keep_token else ""
    vt.ex("DELETE FROM sessions WHERE user_id=? AND token_hash<>?", (user_id, keep))


# ---------------------------------------------------------------- Admin
def admin_login(username, password, ip):
    if ADMIN_FAILS.blocked(ip):
        raise AuthError("Çok fazla hatalı deneme. %d dakika sonra tekrar deneyin."
                        % max(1, ADMIN_FAILS.retry_after(ip) // 60), 429)
    row = vt.q1("SELECT * FROM users WHERE email=? AND role='admin' AND disabled=0", ((username or "").strip(),))
    if row and guvenlik.verify_password(password or "", row["pw_hash"]):
        return dict(row)
    ADMIN_FAILS.allow(ip)  # yalnızca hatalı denemeler sayılır
    raise AuthError("Kullanıcı adı veya şifre hatalı", 401)


def change_admin_password(user_id, current, new):
    row = vt.q1("SELECT * FROM users WHERE id=? AND role='admin'", (user_id,))
    if not row or not guvenlik.verify_password(current or "", row["pw_hash"]):
        raise AuthError("Mevcut şifre hatalı", 403)
    problem = guvenlik.password_problem(new or "", row["email"])
    if problem:
        raise AuthError(problem)
    if guvenlik.verify_password(new, row["pw_hash"]):
        raise AuthError("Yeni şifre eskisiyle aynı olamaz")
    vt.ex("UPDATE users SET pw_hash=?, must_change=0 WHERE id=?", (guvenlik.hash_password(new), user_id))


# ---------------------------------------------------------------- Kullanıcılar
def upsert_user(email, name="", google_sub=None):
    email = email.strip().lower()
    row = None
    if google_sub:
        row = vt.q1("SELECT * FROM users WHERE google_sub=?", (google_sub,))
    if not row:
        row = vt.q1("SELECT * FROM users WHERE email=?", (email,))
    if row:
        if row["role"] == "admin":
            raise AuthError("Bu hesapla buradan giriş yapılamaz", 403)
        if row["disabled"]:
            raise AuthError("Bu hesap yönetici tarafından devre dışı bırakıldı", 403)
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
    except RuntimeError:
        pass


def describe_ua(ua):
    ua = ua or ""
    browser = next((b for k, b in (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"),
                                   ("Chrome/", "Chrome"), ("Safari/", "Safari")) if k in ua), "Tarayıcı")
    osn = next((o for k, o in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"),
                               ("Mac OS X", "macOS"), ("Windows", "Windows"), ("Linux", "Linux")) if k in ua), "")
    return "%s%s" % (browser, (" · " + osn) if osn else "")


# ---------------------------------------------------------------- E-posta kodu
def start_email_login(email, ip):
    email = (email or "").strip().lower()
    if not guvenlik.valid_email(email):
        raise AuthError("Geçerli bir e-posta adresi girin")
    if not CODE_PER_IP.allow(ip) or not CODE_PER_EMAIL.allow(email):
        raise AuthError("Çok fazla kod istendi. Lütfen biraz sonra tekrar deneyin.", 429)
    row = vt.q1("SELECT role, disabled FROM users WHERE email=?", (email,))
    if row and (row["role"] == "admin" or row["disabled"]):
        # Hesabın var olup olmadığını sızdırmamak için aynı cevabı ver ama kod gönderme
        return
    code = guvenlik.new_code()
    vt.ex("INSERT INTO login_codes(email, code_hash, expires, attempts) VALUES (?,?,?,0) "
          "ON CONFLICT(email) DO UPDATE SET code_hash=excluded.code_hash, expires=excluded.expires, attempts=0",
          (email, guvenlik.sha256(email + ":" + code), time.time() + CODE_TTL))
    if eposta.configured():
        eposta.send_code(email, code)
    elif ip in ("127.0.0.1", "::1"):
        # E-posta ayarlanmamışsa yalnızca bu bilgisayardan yapılan denemelerde kod konsola yazılır
        print("  [E-posta ayarlı değil] %s için giriş kodu: %s" % (email, code))
    else:
        raise AuthError("E-posta ile giriş şu anda kullanılamıyor", 503)


def finish_email_login(email, code):
    email = (email or "").strip().lower()
    code = (code or "").strip().replace(" ", "")
    row = vt.q1("SELECT * FROM login_codes WHERE email=?", (email,))
    if not row or row["expires"] < time.time():
        raise AuthError("Kodun süresi doldu. Yeni kod isteyin.")
    if row["attempts"] >= CODE_MAX_ATTEMPTS:
        vt.ex("DELETE FROM login_codes WHERE email=?", (email,))
        raise AuthError("Çok fazla hatalı deneme. Yeni kod isteyin.", 429)
    if not secrets.compare_digest(row["code_hash"], guvenlik.sha256(email + ":" + code)):
        vt.ex("UPDATE login_codes SET attempts=attempts+1 WHERE email=?", (email,))
        raise AuthError("Kod hatalı")
    vt.ex("DELETE FROM login_codes WHERE email=?", (email,))
    return upsert_user(email)


# ---------------------------------------------------------------- Google
_states = {}
_states_lock = threading.Lock()


def google_enabled():
    return bool(ayarlar.get("google_client_id") and ayarlar.get("google_client_secret"))


def google_redirect_uri():
    return ayarlar.get("public_url") + "/auth/google/callback"


def google_start():
    """Google'a yönlendirme adresi ve tarayıcıya yazılacak state değeri."""
    state = guvenlik.new_token(24)
    now = time.time()
    with _states_lock:
        for k in [k for k, t in _states.items() if t < now]:
            del _states[k]
        _states[state] = now + 600
    params = {"client_id": ayarlar.get("google_client_id"), "redirect_uri": google_redirect_uri(),
              "response_type": "code", "scope": "openid email profile", "state": state,
              "prompt": "select_account", "access_type": "online"}
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params), state


def google_finish(code, state, cookie_state):
    with _states_lock:
        exp = _states.pop(state or "", None)
    if not exp or exp < time.time() or not cookie_state or not secrets.compare_digest(state, cookie_state):
        raise AuthError("Google girişi doğrulanamadı. Lütfen tekrar deneyin.")
    data = urllib.parse.urlencode({
        "code": code, "client_id": ayarlar.get("google_client_id"),
        "client_secret": ayarlar.get("google_client_secret"),
        "redirect_uri": google_redirect_uri(), "grant_type": "authorization_code"}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=data),
                                    timeout=15) as r:
            tok = json.loads(r.read())
        req = urllib.request.Request("https://openidconnect.googleapis.com/v1/userinfo",
                                     headers={"Authorization": "Bearer " + tok["access_token"]})
        with urllib.request.urlopen(req, timeout=15) as r:
            info = json.loads(r.read())
    except (urllib.error.URLError, KeyError, ValueError) as e:
        raise AuthError("Google ile iletişim kurulamadı: %s" % e, 502)
    if not info.get("email") or not info.get("email_verified") or not info.get("sub"):
        raise AuthError("Google hesabının e-postası doğrulanmamış")
    return upsert_user(info["email"], info.get("name", ""), google_sub=info["sub"])
