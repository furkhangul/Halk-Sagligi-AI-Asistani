#!/usr/bin/env python3
"""Halk Sağlığı AI Asistanı: sunucu.

Çalıştırma:  python3 app.py                       -> http://localhost:8765
             python3 app.py --reindex             -> dokümanları sıfırdan indeksle
             python3 app.py --index-only          -> sadece indeksle ve çık
             python3 app.py --admin-sifre-sifirla -> admin şifresini "admin" yap (ilk girişte değiştirilir)

Sayfalar:  /       sohbet (misafir ya da kullanıcı girişi)
           /admin  yönetim paneli
"""
import json
import os
import smtplib
import socket
import ssl
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
from collections import Counter
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from hs import ayarlar, denetim, eposta, guvenlik, kaynak_filtre, kimlik, llm, rag, sohbet, tokenlar, vt

STATIC = ayarlar.STATIC
STATIC_FILES = {"sohbet.css", "sohbet.js", "admin.css", "admin.js", "ortak.css", "logo.svg", "favicon.svg"}
MAX_JSON = 2 * 1024 * 1024
MAX_PATH_LEN = 4096

CHAT_GUEST = guvenlik.RateLimiter(12, 10 * 60)
CHAT_USER = guvenlik.RateLimiter(40, 10 * 60)
ATTACH_LIMIT = guvenlik.RateLimiter(20, 10 * 60)
GOOGLE_LIMIT = guvenlik.RateLimiter(20, 15 * 60)
TEST_MAIL_LIMIT = guvenlik.RateLimiter(10, 10 * 60)
LLM_SLOTS = threading.BoundedSemaphore(2)  # aynı anda en fazla 2 üretim; fazlası kısa süre sırada bekler

_ACTIVE_CHATS = Counter()
_ACTIVE_LOCK = threading.Lock()

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "img-src 'self'; connect-src 'self'; font-src 'self'; "
        "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
        "form-action 'self' https://accounts.google.com"
    ),
}

_SAFE_GOOGLE_CODES = {"dogrulanamadi", "baglanti", "eposta", "yetkisiz", "devre_disi", "hesap_uyusmuyor", "sinir", "hata"}


class HttpError(Exception):
    def __init__(self, status, message, **extra):
        super().__init__(message)
        self.status, self.message, self.extra = status, message, extra


def now_tr(ts):
    return time.strftime("%d.%m.%Y %H:%M", time.localtime(ts)) if ts else ""


class SecureHTTPServer(ThreadingHTTPServer):
    """Eşzamanlı bağlantı sayısını sınırlayarak iş parçacığı tükenmesi (DoS) saldırısını önler."""
    allow_reuse_address = True
    daemon_threads = True
    max_connections = 64

    def __init__(self, server_address, RequestHandlerClass):
        self._conn_sem = threading.BoundedSemaphore(self.max_connections)
        super().__init__(server_address, RequestHandlerClass)

    def process_request(self, request, client_address):
        if not self._conn_sem.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._conn_sem.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._conn_sem.release()


class Handler(BaseHTTPRequestHandler):
    server_version = "HalkSagligi"
    sys_version = ""
    protocol_version = "HTTP/1.1"
    timeout = 30  # Slowloris koruması

    def log_message(self, *a):
        pass

    def handle_one_request(self):
        # HTTP/1.1 aynı Handler'ı tekrar kullanır. Çerez değişmese bile rol, süre
        # ve oturum iptali her istek için yeniden denetlenmelidir.
        self.__dict__.pop("_user", None)
        try:
            super().handle_one_request()
        finally:
            self.__dict__.pop("_user", None)

    # ------------------------------------------------------------ yardımcılar
    @property
    def ip(self):
        return guvenlik.client_ip(self)

    @property
    def ip_key(self):
        return guvenlik.rate_limit_ip(self.ip)

    def direct_local(self):
        return guvenlik.is_direct_local(self)

    def cookies(self):
        c = SimpleCookie()
        try:
            c.load(self.headers.get("Cookie", ""))
        except Exception:
            return {}
        return {k: v.value for k, v in c.items()}

    def session_token(self):
        return self.cookies().get(kimlik.COOKIE)

    def user(self):
        if not hasattr(self, "_user"):
            self._user = kimlik.session_user(self.session_token())
        return self._user

    def require_admin(self, allow_must_change=False):
        u = self.user()
        if not u or u["role"] != "admin":
            raise HttpError(401, "Yönetici girişi gerekli")
        if u["must_change"] and not allow_must_change:
            raise HttpError(403, "Önce şifrenizi değiştirin", must_change=True)
        return u

    def recheck_admin(self, before, allow_must_change=False):
        """Gövde okunurken geçen sürede oturum, rol veya süre değişmiş olabilir: veritabanından yeniden denetle."""
        self.__dict__.pop("_user", None)
        u = self.require_admin(allow_must_change)
        if u["id"] != before["id"]:
            raise HttpError(401, "Yönetici oturumu değişti. Yeniden giriş yapın.")
        return u

    def admin_json(self, allow_must_change=False):
        """Yetkiyi gövdeden önce ve sonra denetler. Dönüş: (yönetici, gövde)"""
        u = self.require_admin(allow_must_change)
        body = self.read_json()
        return self.recheck_admin(u, allow_must_change), body

    def guest_or_user(self, message, **extra):
        """Sohbet, ek ve kaynak listesi için ortak erişim kuralı. Dönüş: kullanıcı ya da None (misafir)."""
        u = self.user()
        if u and u["role"] == "admin" and u["must_change"]:
            raise HttpError(403, "Önce şifrenizi değiştirin", must_change=True)
        if not u and not ayarlar.get("guest_enabled"):
            raise HttpError(401, message, **extra)
        return u

    def recheck_user(self, before, message, **extra):
        self.__dict__.pop("_user", None)
        u = self.guest_or_user(message, **extra)
        if (u and u["id"]) != (before and before["id"]):
            raise HttpError(401, "Oturumunuz değişti. Yeniden giriş yapın.", need_login=True)
        return u

    def https(self):
        return guvenlik.is_https(self, ayarlar.get("public_url"))

    def cookie_header(self, name, value, max_age, http_only=True):
        parts = ["%s=%s" % (name, value), "Path=/", "Max-Age=%d" % max_age, "SameSite=Lax"]
        if http_only:
            parts.append("HttpOnly")
        if self.https():
            parts.append("Secure")
        return "; ".join(parts)

    def send_security_headers(self):
        for k, v in SECURITY_HEADERS.items():
            self.send_header(k, v)
        if self.https():
            self.send_header("Strict-Transport-Security", "max-age=31536000; includeSubDomains")

    def send(self, status, body, ctype, headers=None, cache="no-store"):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.send_security_headers()
        for k, v in (headers or []):
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def json(self, obj, status=200, headers=None):
        self.send(status, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8", headers)

    def read_body(self, limit):
        if self.headers.get("Transfer-Encoding"):
            self.close_connection = True
            raise HttpError(400, "Geçersiz aktarım biçimi")
        cl_vals = self.headers.get_all("Content-Length") or []
        if len(cl_vals) > 1:
            self.close_connection = True
            raise HttpError(400, "Geçersiz istek")
        try:
            size = int(cl_vals[0]) if cl_vals else 0
        except ValueError:
            self.close_connection = True
            raise HttpError(400, "Geçersiz istek")
        if size < 0:
            self.close_connection = True
            raise HttpError(400, "Geçersiz istek")
        if size > limit:
            self.close_connection = True
            raise HttpError(413, "İstek çok büyük (sınır %d MB)" % (limit // (1024 * 1024)))
        if not size:
            return b""
        data = self.rfile.read(size)
        if len(data) != size:
            self.close_connection = True
            raise HttpError(400, "Eksik istek gövdesi")
        return data

    def read_json(self):
        raw = self.read_body(MAX_JSON)
        try:
            data = json.loads(raw or b"{}")
        except ValueError:
            raise HttpError(400, "Geçersiz JSON")
        if not isinstance(data, dict):
            raise HttpError(400, "Geçersiz istek")
        return data

    def query(self):
        return {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).items()}

    def redirect(self, location, headers=None):
        self.send(302, "", "text/plain", [("Location", location)] + (headers or []))

    def _valid_post_origin(self):
        """Derinlemesine CSRF savunması: X-HS + Sec-Fetch-Site + Origin eşleşmesi."""
        if self.headers.get("X-HS") != "1":
            return False
        sfs = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if sfs and sfs not in ("same-origin", "none"):
            return False
        origin = (self.headers.get("Origin") or "").strip()
        if origin:
            if origin.lower() == "null":
                return False
            op = urllib.parse.urlparse(origin)
            if op.scheme not in ("http", "https") or not op.netloc:
                return False
            allowed = set()
            host = (self.headers.get("Host") or "").strip().lower()
            if host:
                allowed.add(("https" if self.https() else "http", host))
            pub = urllib.parse.urlparse(ayarlar.get("public_url"))
            if pub.scheme in ("http", "https") and pub.netloc:
                allowed.add((pub.scheme.lower(), pub.netloc.lower()))
            if (op.scheme.lower(), op.netloc.lower()) not in allowed:
                return False
        return True

    def _method_not_allowed(self):
        self.close_connection = True
        self.json({"error": "Bu HTTP yöntemi desteklenmiyor"}, 405, headers=[("Allow", "GET, HEAD, POST")])

    # ------------------------------------------------------------ yönlendirme
    def do_HEAD(self):
        path = urllib.parse.urlparse(self.path).path
        if path in ("/auth/google", "/auth/google/callback"):
            return self._method_not_allowed()
        self.do_GET()

    def do_GET(self):
        self.dispatch(GET_ROUTES)

    def do_POST(self):
        if not self._valid_post_origin():
            self.close_connection = True
            return self.json({"error": "Geçersiz istek kaynağı"}, 403)
        self.dispatch(POST_ROUTES)

    def do_PUT(self):
        self._method_not_allowed()

    def do_DELETE(self):
        self._method_not_allowed()

    def do_PATCH(self):
        self._method_not_allowed()

    def do_OPTIONS(self):
        self._method_not_allowed()

    def do_TRACE(self):
        self._method_not_allowed()

    def dispatch(self, routes):
        try:
            if len(self.path) > MAX_PATH_LEN:
                raise HttpError(414, "İstek adresi çok uzun")
            path = urllib.parse.urlparse(self.path).path
            fn = routes.get(path)
            if fn is None and routes is GET_ROUTES and path.startswith("/static/"):
                fn = Handler.static
            if fn is None:
                raise HttpError(404, "Bulunamadı")
            fn(self)
        except HttpError as e:
            self.close_connection = True  # okunmamış gövde bir sonraki isteği bozmasın
            self.json(dict({"error": e.message}, **e.extra), e.status)
        except (kimlik.AuthError, sohbet.ChatError) as e:
            self.close_connection = True
            self.json({"error": str(e)}, e.status)
        except (BrokenPipeError, ConnectionResetError, socket.timeout, TimeoutError):
            self.close_connection = True
        except Exception:
            # Hata metni belge veya model içeriği taşıyabilir: günlüğe yalnızca tür ve kod konumu yazılır.
            kind, _, tb = sys.exc_info()
            print("  ! Beklenmeyen hata:", kind.__name__, file=sys.stderr)
            traceback.print_tb(tb)
            self.close_connection = True
            try:
                self.json({"error": "Beklenmeyen bir hata oluştu"}, 500)
            except Exception:
                pass

    # ------------------------------------------------------------ sayfalar
    def page(self, name, cache="no-cache"):
        with open(os.path.join(ayarlar.WEB_DIR, name), encoding="utf-8") as f:
            self.send(200, f.read(), "text/html; charset=utf-8", cache=cache)

    def index(self):
        self.page("sohbet.html")

    def admin_page(self):
        self.page("admin.html", cache="no-store")

    def static(self):
        name = urllib.parse.urlparse(self.path).path[len("/static/"):]
        if name not in STATIC_FILES:
            raise HttpError(404, "Bulunamadı")
        with open(os.path.join(ayarlar.WEB_DIR, name), "rb") as f:
            data = f.read()
        ctype = {"css": "text/css; charset=utf-8", "js": "text/javascript; charset=utf-8",
                 "svg": "image/svg+xml"}.get(name.rsplit(".", 1)[-1], "application/octet-stream")
        self.send(200, data, ctype, cache="no-cache")

    def health(self):
        self.json({"ok": True})

    # ------------------------------------------------------------ genel API
    def me(self):
        u = self.user()
        self.json({
            "user": {"email": u["email"], "name": u["name"], "role": u["role"], "must_change": bool(u["must_change"])}
            if u else None,
            "features": {"google": kimlik.google_enabled(), "email": eposta.configured() or self.direct_local(),
                         "guest": ayarlar.get("guest_enabled"), "guest_attachments": ayarlar.get("guest_attachments"),
                         "strict": ayarlar.get("strict_mode"), "verify": ayarlar.get("verify_answers")},
            "attach_types": list(sohbet.ATTACH_EXT),
        })

    def public_docs(self):
        # Misafir erişimi kapalıysa kimliği doğrulanmamış kullanıcılar doküman adlarını da göremez.
        u = self.guest_or_user("Giriş yapın")
        # Kullanıcılar yalnızca doküman adlarını görür; içerik ve dosyanın kendisi admin'e özeldir.
        directory = rag.catalog()
        out = {"docs": rag.public_docs(directory), "filters": directory.options}
        if u and u["role"] == "admin":
            out["excluded"] = [{"name": rel, "reason": kaynak_filtre.REASONS[why]}
                               for rel, why in directory.excluded.items()]
        self.json(out)

    # ------------------------------------------------------------ giriş
    def set_session(self, user):
        # Oturum sabitleme (session fixation) önlemi: eski oturum varsa iptal et
        old = self.session_token()
        if old:
            kimlik.end_session(old)
        token, ttl = kimlik.create_session(user["id"], user["role"], self.ip, self.headers.get("User-Agent"))
        vt.log_event("login", user["id"], role=user["role"])
        if user["role"] != "admin":
            kimlik.notify_login(user, self.ip, self.headers.get("User-Agent"))
        return ("Set-Cookie", self.cookie_header(kimlik.COOKIE, token, ttl))

    def auth_admin(self):
        b = self.read_json()
        u = kimlik.admin_login(b.get("username"), b.get("password"), self.ip)
        if u["must_change"] and not self.direct_local():
            raise HttpError(403, "Varsayılan şifre ile uzaktan giriş yapılamaz. Önce sunucunun bulunduğu bilgisayardan şifreyi değiştirin.")
        self.json({"ok": True, "must_change": bool(u["must_change"])}, headers=[self.set_session(u)])

    def auth_email_start(self):
        kimlik.start_email_login(self.read_json().get("email"), self.ip, allow_local_console=self.direct_local())
        self.json({"ok": True})

    def auth_email_verify(self):
        b = self.read_json()
        u = kimlik.finish_email_login(b.get("email"), b.get("code"), ip=self.ip)
        self.json({"ok": True}, headers=[self.set_session(u)])

    def auth_logout(self):
        kimlik.end_session(self.session_token())
        self.json({"ok": True}, headers=[("Set-Cookie", self.cookie_header(kimlik.COOKIE, "", 0))])

    def google_start(self):
        if not kimlik.google_enabled():
            raise HttpError(404, "Google ile giriş ayarlanmamış")
        if not GOOGLE_LIMIT.allow(self.ip_key):
            return self.redirect("/?giris=hata&kod=sinir")
        url, state = kimlik.google_start()
        self.redirect(url, [("Set-Cookie", self.cookie_header("hs_g", state, 600))])

    def google_callback(self):
        q = self.query()
        clear = ("Set-Cookie", self.cookie_header("hs_g", "", 0))
        if not GOOGLE_LIMIT.allow(self.ip_key):
            return self.redirect("/?giris=hata&kod=sinir", [clear])
        if "error" in q:
            return self.redirect("/?giris=iptal", [clear])
        try:
            u = kimlik.google_finish(q.get("code", ""), q.get("state", ""), self.cookies().get("hs_g"))
        except kimlik.AuthError as e:
            kod = e.code if e.code in _SAFE_GOOGLE_CODES else "hata"
            return self.redirect("/?giris=hata&kod=" + kod, [clear])
        self.redirect("/?giris=tamam", [clear, self.set_session(u)])

    # ------------------------------------------------------------ sohbet
    def owner(self):
        u = self.user()
        return ("u:%d" % u["id"]) if u else ("g:" + self.ip_key)

    def attachments_allowed(self):
        return bool(self.user()) or ayarlar.get("guest_attachments")

    def attach(self):
        u = self.guest_or_user("Giriş yapın")
        if not self.attachments_allowed():
            raise HttpError(403, "Dosya ya da fotoğraf eklemek için giriş yapın", need_login=True)
        if not ATTACH_LIMIT.allow(self.owner()):
            raise HttpError(429, "Çok fazla dosya eklendi. Biraz sonra tekrar deneyin.")
        data = self.read_body(sohbet.MAX_ATTACH_MB * 1024 * 1024)
        self.recheck_user(u, "Giriş yapın")
        if not self.attachments_allowed():
            raise HttpError(403, "Dosya ya da fotoğraf eklemek için giriş yapın", need_login=True)
        self.json(sohbet.add_attachment(self.query().get("name", ""), data, self.owner()))

    def chat(self):
        u = self.guest_or_user("Sohbet için giriş yapın", need_login=True)
        limiter, key = (CHAT_USER, "u%d" % u["id"]) if u else (CHAT_GUEST, self.ip_key)
        if not limiter.allow(key):
            extra = {} if u else {"need_login": True}
            raise HttpError(429, "Kısa sürede çok fazla soru soruldu. %d saniye sonra tekrar deneyin."
                            % limiter.retry_after(key), **extra)
        body = self.read_json()
        u = self.recheck_user(u, "Sohbet için giriş yapın", need_login=True)
        privileged = bool(u and u["role"] == "admin" and not u["must_change"])
        t0 = time.time()
        owner_key = self.owner()
        max_parallel = 2 if u else 1
        with _ACTIVE_LOCK:
            if _ACTIVE_CHATS[owner_key] >= max_parallel:
                raise HttpError(429, "Önceki sorunuz hâlâ işleniyor. Lütfen tamamlanmasını bekleyin.")
            _ACTIVE_CHATS[owner_key] += 1
        try:
            if "filters" in body and not isinstance(body["filters"], dict):
                raise HttpError(400, "Geçersiz kaynak filtresi.")
            audience = "admin-v1" if privileged else "public-v1"
            if privileged:
                prep = sohbet.prepare(body.get("messages"), owner_key, self.attachments_allowed(), body.get("filters"))
            else:
                prep = sohbet.prepare_public(body.get("messages"), self.attachments_allowed(), body.get("filters"))

            try:
                self.connection.settimeout(300)
            except OSError:
                pass

            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Accel-Buffering", "no")
            self.send_security_headers()
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True

            def emit(obj):
                self.wfile.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
                self.wfile.flush()

            def log(verify, sources=()):
                vt.log_event("chat", u["id"] if u else None, mode=prep["mode"], guest=not u,
                             sources=sorted({s["name"] for s in sources}), verify=verify["status"],
                             issues=len(verify["issues"]), emergency=prep["emergency"],
                             ms=int((time.time() - t0) * 1000))

            if not privileged:
                # Arama ve model hiç çalışmadı: yanıt belge içeriğine bağlı değildir (bkz. prepare_public).
                verify = {"status": prep["status"], "issues": []}
                emit({"sources": [], "candidate_count": 0, "mode": prep["mode"], "emergency": prep["emergency"],
                      "audience": audience})
                emit({"t": prep["answer"]})
                emit({"replace": prep["answer"], "verify": verify, "sources_final": [], "audience": audience,
                      "done": True})
                log(verify)
                return

            # Arama sonuçları henüz atıf değildir.
            emit({"sources": [], "candidate_count": len(prep["sources"]), "mode": prep["mode"],
                  "emergency": prep["emergency"], "audience": audience})
            final_sources = []

            def changed():
                emit({"replace": "Kaynaklar değişti. Filtreleri kontrol edip soruyu yeniden gönderin.",
                      "sources_final": [], "verify": {"status": "unknown", "issues": []},
                      "audience": audience, "done": True})

            answer, verify = "", None
            if prep["fixed_answer"]:
                answer = prep["fixed_answer"]
                verify = {"status": prep.get("fixed_status", "fixed"), "issues": []}
            else:
                if not LLM_SLOTS.acquire(timeout=1):
                    emit({"phase": "queue"})
                    if not LLM_SLOTS.acquire(timeout=180):
                        emit({"error": "Sistem şu anda çok yoğun. Lütfen biraz sonra tekrar deneyin."})
                        return
                try:
                    if not sohbet.sources_current(prep):
                        changed()
                        return
                    resp = llm.chat_stream(prep["messages"], prep.get("model"))
                    # Ham model parçalarını yayımlama. Yayımlama kararı yanıt tamamlandığında verilir.
                    complete = False
                    with resp:  # bağlantı koparsa resp kapanır ve Ollama üretimi keser
                        for line in resp:
                            if not line.strip():
                                continue
                            part = json.loads(line)
                            tok = part.get("message", {}).get("content", "")
                            if tok:
                                answer += tok
                            if part.get("done"):
                                complete = True
                                break
                    if not complete:
                        emit({"error": "Yanıt akışı tamamlanmadı. Kaynaklar doğrulanamadı."})
                        return
                    answer, final_sources, rejected = sohbet.resolve_citations(
                        answer, prep["sources"], prep["hits"], rag.approved_files())
                    if not answer.strip():
                        answer = "Doğrulanabilir bir yanıt alınamadı. Lütfen soruyu yeniden ifade edin."
                        rejected = True
                    if prep["mode"] == "dokuman" or (prep["mode"] == "ek" and prep["extra_texts"]):
                        emit({"phase": "verifying"})
                        verify = denetim.verify(answer, prep["hits"], prep["extra_texts"],
                                                use_llm=ayarlar.get("verify_answers"))
                        if rejected or (prep["hits"] and not final_sources):
                            verify["status"] = "warn"
                            verify["issues"].append("Eşleşmeyen atıf kaldırıldı." if rejected else
                                                    "Yanıtta doğrulanabilir bir kaynak etiketi yok.")
                    elif prep["mode"] == "ek":
                        verify = {"status": "image", "issues": []}
                    else:
                        verify = {"status": "general", "issues": []}
                except llm.OllamaError as e:
                    print("  ! Ollama hatası:", str(e).split(":")[0])  # ayrıntı istem metni taşıyabilir
                    emit({"error": "Yapay zekâ servisine şu anda ulaşılamıyor. Lütfen biraz sonra tekrar deneyin."})
                    return
                except (ValueError, KeyError, TypeError, AttributeError, OSError) as e:
                    print("  ! Akış hatası:", type(e).__name__)
                    emit({"error": "Yanıt akışı sırasında beklenmeyen bir hata oluştu."})
                    return
                finally:
                    LLM_SLOTS.release()
            if not sohbet.sources_current(prep):
                changed()
                return
            # Uzun süren üretimde oturum, rol veya hesap durumu değişmiş olabilir.
            fresh = kimlik.session_user(self.session_token())
            if not fresh or fresh["id"] != u["id"] or fresh["role"] != "admin" or fresh["must_change"]:
                emit({"error": "Yönetici oturumu değişti. Yeniden giriş yapın."})
                return
            emit({"t": answer})
            emit({"replace": answer, "verify": verify, "sources_final": final_sources,
                  "audience": audience, "done": True})
            log(verify, final_sources)
        finally:
            with _ACTIVE_LOCK:
                _ACTIVE_CHATS[owner_key] -= 1
                if _ACTIVE_CHATS[owner_key] <= 0:
                    _ACTIVE_CHATS.pop(owner_key, None)

    # ------------------------------------------------------------ admin
    def admin_status(self):
        self.require_admin()
        self.json({"docs": rag.admin_docs(),
                   "indexing": {k: rag.STATUS[k] for k in ("running", "file", "step", "done", "total")},
                   "formats": list(rag.SUPPORTED)})

    def admin_doc(self):
        self.require_admin()
        name = self.query().get("name", "")
        chunks = rag.doc_chunks(name)
        if chunks is None:
            raise HttpError(404, "Doküman bulunamadı")
        self.json({"name": name, "chunks": chunks})

    def admin_file(self):
        self.require_admin()
        path = rag.safe_doc_path(self.query().get("name", ""))
        if not path or not os.path.isfile(path) or os.path.islink(path):
            raise HttpError(404, "Dosya bulunamadı")
        with open(path, "rb") as f:
            data = f.read()
        base = guvenlik.strip_ctrl(os.path.basename(path))
        ascii_name = "".join(c if 32 <= ord(c) < 127 and c not in ('"', "\\", ";") else "_" for c in base) or "dokuman"
        fname = urllib.parse.quote(base)
        # Yüklenen HTML/SVG vb. dosyalar indirme sırasında hiçbir zaman tarayıcıda çalıştırılmasın
        self.send(200, data, "application/octet-stream",
                  [("Content-Disposition", 'attachment; filename="%s"; filename*=UTF-8\'\'%s' % (ascii_name, fname))])

    def admin_upload(self):
        u = self.require_admin()
        name = self.query().get("name", "")
        path = rag.safe_doc_path(os.path.basename(name.replace("\\", "/")))
        if not path:
            raise HttpError(400, "Desteklenmeyen dosya türü")
        data = self.read_body(STATIC["max_upload_mb"] * 1024 * 1024)
        if not data:
            raise HttpError(400, "Dosya boş")
        os.makedirs(ayarlar.DOCS_DIR, exist_ok=True)
        try:
            if os.path.abspath(ayarlar.DOCS_DIR) == os.path.abspath(os.path.join(ayarlar.BASE, "dokumanlar")):
                os.chmod(ayarlar.DOCS_DIR, 0o700)
        except OSError:
            pass
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(dir=ayarlar.DOCS_DIR, prefix=".yukleniyor-", delete=False) as tf:
                tmp_path = tf.name
                tf.write(data)
            try:
                os.chmod(tmp_path, 0o600)
            except OSError:
                pass
            self.recheck_admin(u)  # yetki gövde okunurken kaybolduysa geçici dosya silinir, belge değişmez
            os.replace(tmp_path, path)
            tmp_path = None
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
        vt.log_event("upload", u["id"], name=os.path.basename(path), size=len(data))
        rag.request_index()
        self.admin_status()

    def admin_delete(self):
        u, b = self.admin_json()
        name = b.get("name", "")
        path = rag.safe_doc_path(name)
        if not path or not os.path.isfile(path) or os.path.islink(path):
            raise HttpError(404, "Dosya bulunamadı")
        try:
            os.remove(path)
        except FileNotFoundError:
            raise HttpError(404, "Dosya bulunamadı")
        vt.log_event("delete", u["id"], name=os.path.basename(path))
        rag.request_index()
        self.admin_status()

    def admin_reindex(self):
        _, b = self.admin_json()
        rag.request_index(force=bool(b.get("force")))
        self.admin_status()

    def admin_stats(self):
        self.require_admin()
        now = time.time()
        rows = vt.q("SELECT ts, user_id, data FROM events WHERE kind='chat' AND ts > ?", (now - 90 * 86400,))
        modes, verify, usage, last_used, daily = Counter(), Counter(), Counter(), {}, Counter()
        guests = emerg = 0
        for r in rows:
            d = json.loads(r["data"])
            modes[d.get("mode")] += 1
            verify[d.get("verify")] += 1
            guests += bool(d.get("guest"))
            emerg += bool(d.get("emergency"))
            for s in d.get("sources", []):
                usage[s] += 1
                last_used[s] = max(last_used.get(s, 0), r["ts"])
            if r["ts"] > now - 14 * 86400:
                daily[time.strftime("%Y-%m-%d", time.localtime(r["ts"]))] += 1
        days = [time.strftime("%Y-%m-%d", time.localtime(now - i * 86400)) for i in range(13, -1, -1)]
        docs = rag.admin_docs()
        doc_usage = sorted(({"name": d["name"], "count": usage.get(os.path.basename(d["name"]), 0),
                             "last": now_tr(last_used.get(os.path.basename(d["name"])))} for d in docs),
                           key=lambda x: -x["count"])
        self.json({
            "chats_90d": len(rows),
            "chats_7d": sum(1 for r in rows if r["ts"] > now - 7 * 86400),
            "guest_share": round(guests / len(rows) * 100) if rows else 0,
            "emergency": emerg,
            "modes": dict(modes), "verify": dict(verify),
            "daily": [{"day": d[8:] + "." + d[5:7], "count": daily.get(d, 0)} for d in days],  # gün.ay
            "users": vt.q1("SELECT COUNT(*) n FROM users WHERE role='user'")["n"],
            "users_7d": vt.q1("SELECT COUNT(*) n FROM users WHERE role='user' AND created > ?", (now - 7 * 86400,))["n"],
            "docs": len(docs), "chunks": sum(d["chunks"] for d in docs),
            "tokens": sum(d.get("tokens", 0) or 0 for d in docs),
            "doc_usage": doc_usage,
        })

    def admin_users(self):
        self.require_admin()
        counts = Counter(r["user_id"] for r in vt.q("SELECT user_id FROM events WHERE kind='chat' AND user_id IS NOT NULL"))
        users = [{"id": r["id"], "email": r["email"], "name": r["name"], "google": bool(r["google_sub"]),
                  "created": now_tr(r["created"]), "last_login": now_tr(r["last_login"]),
                  "disabled": bool(r["disabled"]), "chats": counts.get(r["id"], 0)}
                 for r in vt.q("SELECT * FROM users WHERE role='user' ORDER BY created DESC LIMIT 1000")]
        self.json({"users": users})

    def admin_user_action(self):
        admin_u, b = self.admin_json()
        uid, action = b.get("id"), b.get("action")
        if not isinstance(uid, int) or isinstance(uid, bool):
            raise HttpError(400, "Geçersiz kullanıcı kimliği")
        row = vt.q1("SELECT * FROM users WHERE id=? AND role='user'", (uid,))
        if not row:
            raise HttpError(404, "Kullanıcı bulunamadı")
        if action == "disable":
            vt.ex("UPDATE users SET disabled=1 WHERE id=?", (uid,))
            vt.ex("DELETE FROM login_codes WHERE email=?", (row["email"],))
            kimlik.end_all_sessions(uid)
        elif action == "enable":
            vt.ex("UPDATE users SET disabled=0 WHERE id=?", (uid,))
        elif action == "delete":
            vt.ex("DELETE FROM login_codes WHERE email=?", (row["email"],))
            kimlik.end_all_sessions(uid)
            vt.ex("DELETE FROM users WHERE id=?", (uid,))
        else:
            raise HttpError(400, "Geçersiz işlem")
        vt.log_event("user_action", admin_u["id"], target=uid, action=action)
        self.admin_users()

    def admin_settings_get(self):
        self.require_admin()
        model = ayarlar.get("chat_model")
        info = llm.model_info(model)
        ratio = tokenlar.model_ratio(model)
        self.json({"settings": ayarlar.all_panel(), "models": llm.models(),
                   "vision": "vision" in info["caps"],
                   "vision_models": [m["name"] for m in llm.models() if "vision" in llm.model_info(m["name"])["caps"]],
                   "ctx": {"trained": info["ctx"], "effective": llm.effective_ctx(model)},
                   "token_ratio": round(ratio, 3) if ratio else None,
                   "smtp_ok": eposta.configured(), "google_ok": kimlik.google_enabled(),
                   "google_redirect": kimlik.google_redirect_uri(), "tokenizer": tokenlar.available()})

    def admin_settings_set(self):
        u, b = self.admin_json()
        changes = {}
        for k, v in b.items():
            if k in ayarlar.SECRET_KEYS and v in ("", None):
                continue  # boş bırakılan şifre alanı mevcut değeri korur
            try:
                changes[k] = ayarlar.validate(k, v)
            except ValueError as e:
                raise HttpError(400, str(e))
        try:
            ayarlar.validate_cross(changes)
        except ValueError as e:
            raise HttpError(400, str(e))
        installed = {m["name"] for m in llm.models()}
        for k in ("chat_model", "vision_model"):
            if k in changes and changes[k] and changes[k] not in installed:
                raise HttpError(400, "Bu model Ollama'da kurulu değil: %s" % changes[k])
        reindex = any(k in changes and changes[k] != ayarlar.get(k) for k in ("chunk_tokens", "chunk_overlap_tokens"))
        reload = any(k in changes and changes[k] != ayarlar.get(k) for k in ("chat_model", "num_ctx"))
        self.recheck_admin(u)  # model listesi sorgusu da zaman alabilir
        for k, v in changes.items():
            vt.set_setting(k, v)
        vt.log_event("settings", u["id"], keys=sorted(changes))
        if reindex:
            rag.request_index()
        if reload:
            threading.Thread(target=llm.warm_up, args=(ayarlar.system_prompt(),), daemon=True).start()
        self.admin_settings_get()

    def admin_password(self):
        u, b = self.admin_json(allow_must_change=True)
        if u["must_change"] and not self.direct_local():
            raise HttpError(403, "Varsayılan şifre yalnızca sunucunun bulunduğu bilgisayardan değiştirilebilir.")
        kimlik.change_admin_password(u["id"], b.get("current"), b.get("new"))
        # Tüm eski oturumları (mevcut dahil) iptal edip yeni oturum belirteci üret (session rotation)
        kimlik.end_all_sessions(u["id"])
        fresh = dict(u, must_change=0)
        self.json({"ok": True}, headers=[self.set_session(fresh)])

    def admin_test_mail(self):
        u, b = self.admin_json()
        if not TEST_MAIL_LIMIT.allow(u["id"]):
            raise HttpError(429, "Çok fazla deneme e-postası istendi. Biraz sonra tekrar deneyin.")
        raw_to = b.get("to")
        to = raw_to.strip() if isinstance(raw_to, str) else ""
        if not guvenlik.valid_email(to):
            raise HttpError(400, "Geçerli bir e-posta adresi girin")
        try:
            eposta.send(to, "Halk Sağlığı Asistanı: deneme e-postası",
                        "E-posta ayarlarınız çalışıyor.",
                        eposta.layout("E-posta ayarlarınız çalışıyor", "<p>Bu bir deneme e-postasıdır.</p>"),
                        background=False)
        except ValueError as e:
            raise HttpError(400, str(e))
        except smtplib.SMTPAuthenticationError:
            raise HttpError(400, "SMTP kimlik doğrulaması başarısız. Kullanıcı adı ve uygulama şifresini kontrol edin.")
        except ssl.SSLError:
            raise HttpError(400, "SMTP TLS/SSL bağlantısı doğrulanamadı.")
        except (socket.timeout, TimeoutError):
            raise HttpError(400, "SMTP sunucusuna bağlanırken zaman aşımı oluştu.")
        except (smtplib.SMTPException, OSError, RuntimeError) as e:
            print("  ! Deneme e-postası hatası:", type(e).__name__, e)
            raise HttpError(400, "E-posta gönderilemedi. SMTP sunucu, port ve hesap bilgilerini kontrol edin.")
        self.json({"ok": True})


GET_ROUTES = {
    "/": Handler.index, "/admin": Handler.admin_page, "/healthz": Handler.health,
    "/api/me": Handler.me, "/api/docs": Handler.public_docs,
    "/auth/google": Handler.google_start, "/auth/google/callback": Handler.google_callback,
    "/api/admin/status": Handler.admin_status, "/api/admin/doc": Handler.admin_doc,
    "/api/admin/file": Handler.admin_file, "/api/admin/stats": Handler.admin_stats,
    "/api/admin/users": Handler.admin_users, "/api/admin/settings": Handler.admin_settings_get,
}
POST_ROUTES = {
    "/api/auth/admin": Handler.auth_admin, "/api/auth/email/start": Handler.auth_email_start,
    "/api/auth/email/verify": Handler.auth_email_verify, "/api/auth/logout": Handler.auth_logout,
    "/api/chat": Handler.chat, "/api/attach": Handler.attach,
    "/api/admin/upload": Handler.admin_upload, "/api/admin/delete": Handler.admin_delete,
    "/api/admin/reindex": Handler.admin_reindex, "/api/admin/settings": Handler.admin_settings_set,
    "/api/admin/password": Handler.admin_password, "/api/admin/test-mail": Handler.admin_test_mail,
    "/api/admin/user": Handler.admin_user_action,
}


def main():
    print("Halk Sağlığı Asistanı başlatılıyor...")
    vt.init()
    if "--admin-sifre-sifirla" in sys.argv:
        vt.ex("UPDATE users SET pw_hash=?, must_change=1 WHERE email='admin' AND role='admin'",
              (guvenlik.hash_password("admin"),))
        vt.ex("DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE role='admin')")
        print("  Admin şifresi 'admin' yapıldı. İlk girişte yeni şifre belirlemeniz istenecek.")
        return
    model = ayarlar.get("chat_model")
    try:
        llm.call("/api/show", {"model": model}, timeout=10)
    except llm.OllamaError:
        print("\n HATA: Ollama çalışmıyor ya da '%s' modeli yok.\n"
              " Ollama uygulamasını açın ve kurulum.command'ı çalıştırın.\n" % model)
        sys.exit(1)
    if rag.np is None:
        print("  (numpy kurulu değil: arama çalışır ama büyük doküman setlerinde yavaşlar)")
    tokenlar.available()
    rag.load_index()
    force = "--reindex" in sys.argv
    if "--index-only" in sys.argv:
        rag.build_index(force)
        return
    rag.start_worker()
    rag.request_index(force)
    threading.Thread(target=llm.warm_up, args=(ayarlar.system_prompt(),), daemon=True).start()
    host, port = STATIC["host"], STATIC["port"]
    srv = SecureHTTPServer((host, port), Handler)
    url = "http://localhost:%d" % port
    print("Hazır: %s  ·  Yönetim paneli: %s/admin  (kapatmak için Ctrl+C)" % (url, url))
    admin = vt.q1("SELECT must_change FROM users WHERE role='admin'")
    if admin and admin["must_change"]:
        print("  ! Admin şifresi hâlâ varsayılan (admin/admin). Panele ilk girişte değiştirin.")
    if "--no-browser" not in sys.argv:
        import webbrowser
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nKapatıldı.")


if __name__ == "__main__":
    main()
