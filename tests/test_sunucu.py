"""HTTP uçlarının entegrasyon testleri: yetki, CSRF, yol aşımı, içerik gizliliği.

Gerçek sunucu rastgele bir portta, geçici veritabanı ve geçici doküman klasörüyle çalışır.
Ollama gerektirmez (sohbet uçları burada test edilmez).
"""
import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app  # noqa: E402
from hs import ayarlar, rag, vt  # noqa: E402


class SunucuTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.saved = (ayarlar.DOCS_DIR, ayarlar.INDEX_FILE, ayarlar.DATA_DIR)
        ayarlar.DOCS_DIR = os.path.join(cls.tmp.name, "dokumanlar")
        ayarlar.DATA_DIR = cls.tmp.name
        ayarlar.INDEX_FILE = os.path.join(cls.tmp.name, "indeks.json")
        os.makedirs(ayarlar.DOCS_DIR)
        vt.use_file(os.path.join(cls.tmp.name, "test.db"))
        vt._settings_cache.clear()
        vt.init()
        rag.INDEX.clear()
        # Dosya diskte ve güncel; kullanıcıdan gizlenmesinin tek nedeni geçerli onayının olmamasıdır.
        path = os.path.join(ayarlar.DOCS_DIR, "gizli_rehber.pdf")
        with open(path, "w", encoding="utf-8") as f:
            f.write("GİZLİ İÇERİK 123")
        rag.INDEX["gizli_rehber.pdf"] = {"hash": rag.file_hash(path), "_stamp": rag._stamp(path), "config": "x", "warning": None, "size": 10, "added": 0,
                                         "pages": 1, "chunks": [{"loc": "s. 1", "text": "GİZLİ İÇERİK 123",
                                                                 "tokens": 5, "vec": [0.0] * 4}]}
        rag.refresh_search()
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        ayarlar.DOCS_DIR, ayarlar.INDEX_FILE, ayarlar.DATA_DIR = cls.saved
        vt.use_file(ayarlar.DB_FILE)
        vt._settings_cache.clear()
        rag.INDEX.clear()
        rag.refresh_search()
        cls.tmp.cleanup()

    def req(self, method, path, body=None, cookie=None, csrf=True, raw=None, extra_headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {}
        if csrf:
            headers["X-HS"] = "1"
        if cookie:
            headers["Cookie"] = cookie
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        if data is not None:
            headers["Content-Type"] = "application/json"
        if extra_headers:
            headers.update(extra_headers)
        c.request(method, path, body=data, headers=headers)
        r = c.getresponse()
        payload = r.read()
        c.close()
        try:
            parsed = json.loads(payload)
        except ValueError:
            parsed = payload
        return r.status, parsed, r

    def login_admin(self, password="admin"):
        st, body, r = self.req("POST", "/api/auth/admin", {"username": "admin", "password": password})
        self.assertEqual(st, 200, body)
        return r.getheader("Set-Cookie").split(";")[0], body

    def test_01_pages_and_headers(self):
        st, _, r = self.req("GET", "/", csrf=False)
        self.assertEqual(st, 200)
        csp = r.getheader("Content-Security-Policy")
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertNotIn("unsafe-inline", csp)
        self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")
        self.assertEqual(r.getheader("Cross-Origin-Opener-Policy"), "same-origin")
        self.assertEqual(r.getheader("Cross-Origin-Resource-Policy"), "same-origin")
        self.assertIsNone(r.getheader("Strict-Transport-Security"))
        st_https, _, r_https = self.req("GET", "/", csrf=False, extra_headers={"X-Forwarded-Proto": "https"})
        self.assertEqual(st_https, 200)
        self.assertIn("max-age=", r_https.getheader("Strict-Transport-Security") or "")
        st_adm, _, r_adm = self.req("GET", "/admin", csrf=False)
        self.assertEqual(st_adm, 200)
        self.assertEqual(r_adm.getheader("Cache-Control"), "no-store")
        self.assertEqual(self.req("GET", "/static/admin.css", csrf=False)[0], 200)

    def test_02_static_traversal(self):
        self.assertEqual(self.req("GET", "/static/../app.py", csrf=False)[0], 404)
        self.assertEqual(self.req("GET", "/static/%2e%2e/app.py", csrf=False)[0], 404)
        self.assertEqual(self.req("GET", "/static/sohbet.js", csrf=False)[0], 200)

    def test_03_csrf_required(self):
        st, body, _ = self.req("POST", "/api/auth/admin", {"username": "admin", "password": "admin"}, csrf=False)
        self.assertEqual(st, 403)

    def test_04_public_docs_have_no_content(self):
        with patch.dict(os.environ, {"HS_KAYNAK_DIZINI": ""}):
            st, body, _ = self.req("GET", "/api/docs", csrf=False)
        self.assertEqual(st, 200)
        # Onaylı dizin yokken belge adı da gösterilmez (onaylı belgenin listelenmesi: test_sohbet_filtre).
        self.assertEqual(body["docs"], [])
        self.assertEqual(body["filters"]["state"], "unconfigured")
        self.assertTrue(body["filters"]["excluded"])
        for secret in ("GİZLİ İÇERİK", "gizli_rehber", "chunks"):
            self.assertNotIn(secret, json.dumps(body, ensure_ascii=False))

    def test_05_admin_endpoints_need_login(self):
        for path in ("/api/admin/status", "/api/admin/doc?name=gizli_rehber.pdf", "/api/admin/stats",
                     "/api/admin/users", "/api/admin/settings", "/api/admin/file?name=gizli_rehber.pdf"):
            self.assertEqual(self.req("GET", path, csrf=False)[0], 401, path)

    def test_06_default_password_must_be_changed(self):
        # Uzaktan varsayılan admin/admin ile giriş engellenir
        st_rem, _, _ = self.req("POST", "/api/auth/admin", {"username": "admin", "password": "admin"},
                                extra_headers={"CF-Connecting-IP": "203.0.113.5"})
        self.assertEqual(st_rem, 403)

        cookie, body = self.login_admin()
        self.assertTrue(body["must_change"])
        st, body, _ = self.req("GET", "/api/admin/status", cookie=cookie, csrf=False)
        self.assertEqual(st, 403)
        self.assertTrue(body.get("must_change"))
        st, body, _ = self.req("POST", "/api/admin/password", {"current": "admin", "new": "zayif"}, cookie=cookie)
        self.assertEqual(st, 400)
        st, body, r_pw = self.req("POST", "/api/admin/password",
                                  {"current": "admin", "new": "Test-Sifresi-2026!"}, cookie=cookie)
        self.assertEqual(st, 200, body)
        # Şifre değişiminde oturum belirteci yenilenir; eski belirteç geçersiz olur
        old_cookie = cookie
        self.assertEqual(self.req("GET", "/api/admin/status", cookie=old_cookie, csrf=False)[0], 401)
        cookie = r_pw.getheader("Set-Cookie").split(";")[0]
        self.assertNotEqual(cookie, old_cookie)
        st, body, _ = self.req("GET", "/api/admin/doc?name=gizli_rehber.pdf", cookie=cookie, csrf=False)
        self.assertEqual(st, 200)
        self.assertIn("GİZLİ İÇERİK", json.dumps(body, ensure_ascii=False))  # admin içeriği görür

        # yol aşımı ve boş dosya denemeleri
        st, _, _ = self.req("GET", "/api/admin/file?name=../../app.py", cookie=cookie, csrf=False)
        self.assertEqual(st, 404)
        st, _, _ = self.req("POST", "/api/admin/upload?name=../../kotu.py", cookie=cookie, raw=b"x")
        self.assertEqual(st, 400)
        st, _, _ = self.req("POST", "/api/admin/upload?name=bos.txt", cookie=cookie, raw=b"")
        self.assertEqual(st, 400)
        st, _, _ = self.req("POST", "/api/admin/delete", {"name": "../app.py"}, cookie=cookie)
        self.assertEqual(st, 404)
        self.assertTrue(os.path.exists(os.path.join(ayarlar.BASE, "app.py")))

        # geçerli yükleme dokümanlar klasörüne yazılır; HTML indirmede octet-stream verilir
        st, _, _ = self.req("POST", "/api/admin/upload?name=" + "not%C3%B6rnek.txt", cookie=cookie,
                            raw="Deneme içeriği".encode())
        self.assertEqual(st, 200)
        self.assertTrue(os.path.exists(os.path.join(ayarlar.DOCS_DIR, "notörnek.txt")))
        st, _, _ = self.req("POST", "/api/admin/upload?name=sayfa.html", cookie=cookie, raw=b"<h1>Test</h1>")
        self.assertEqual(st, 200)
        st_dl, _, r_dl = self.req("GET", "/api/admin/file?name=sayfa.html", cookie=cookie, csrf=False)
        self.assertEqual(st_dl, 200)
        self.assertEqual(r_dl.getheader("Content-Type"), "application/octet-stream")
        self.assertIn("attachment;", r_dl.getheader("Content-Disposition") or "")

        # geçersiz ayar reddedilir, geçerli ayar kaydedilir, gizli değer geri dönmez
        st, _, _ = self.req("POST", "/api/admin/settings", {"top_k": 999}, cookie=cookie)
        self.assertEqual(st, 400)
        st, body, _ = self.req("POST", "/api/admin/settings", {"strict_mode": True, "smtp_password": "gizli"},
                               cookie=cookie)
        self.assertEqual(st, 200, body)
        self.assertTrue(body["settings"]["strict_mode"])
        self.assertEqual(body["settings"]["smtp_password"], "")
        self.assertTrue(body["settings"]["smtp_password_set"])
        vt.set_setting("strict_mode", False)

        # panelin (web/admin.js) okuduğu alanlar sunucu cevabında olmalı
        _, stats, _ = self.req("GET", "/api/admin/stats", cookie=cookie, csrf=False)
        for k in ("chats_7d", "chats_90d", "users", "users_7d", "guest_share", "docs", "chunks", "tokens",
                  "emergency", "daily", "modes", "verify", "doc_usage"):
            self.assertIn(k, stats, k)
        self.assertEqual(len(stats["daily"]), 14)
        self.assertEqual(set(stats["daily"][0]), {"day", "count"})
        _, status, _ = self.req("GET", "/api/admin/status", cookie=cookie, csrf=False)
        for k in ("docs", "indexing", "formats"):
            self.assertIn(k, status, k)
        for k in ("name", "type", "pages", "chunks", "tokens", "size", "added", "warning"):
            self.assertIn(k, status["docs"][0], k)
        for k in ("running", "file", "done", "total", "step"):
            self.assertIn(k, status["indexing"], k)
        _, sett, _ = self.req("GET", "/api/admin/settings", cookie=cookie, csrf=False)
        for k in ("settings", "models", "vision", "tokenizer", "smtp_ok", "google_ok", "google_redirect"):
            self.assertIn(k, sett, k)
        _, users, _ = self.req("GET", "/api/admin/users", cookie=cookie, csrf=False)
        self.assertIn("users", users)

        # çıkış yapınca oturum geçersiz olur
        self.assertEqual(self.req("POST", "/api/auth/logout", {}, cookie=cookie)[0], 200)
        self.assertEqual(self.req("GET", "/api/admin/status", cookie=cookie, csrf=False)[0], 401)

    def test_07_user_cannot_use_admin(self):
        from hs import kimlik
        u = kimlik.upsert_user("kullanici@ornek.com")
        token, _ = kimlik.create_session(u["id"], "user", "127.0.0.1", "test")
        st, _, _ = self.req("GET", "/api/admin/status", cookie="%s=%s" % (kimlik.COOKIE, token), csrf=False)
        self.assertEqual(st, 401)
        st, body, _ = self.req("GET", "/api/me", cookie="%s=%s" % (kimlik.COOKIE, token), csrf=False)
        self.assertEqual(body["user"]["email"], "kullanici@ornek.com")

    def test_08_bad_input(self):
        self.assertEqual(self.req("POST", "/api/chat", raw=b"{bozuk")[0], 400)
        self.assertEqual(self.req("POST", "/api/chat", {"messages": "x"})[0], 400)
        self.assertEqual(self.req("POST", "/api/auth/email/start", {"email": "gecersiz"})[0], 400)
        self.assertEqual(self.req("POST", "/api/auth/admin", {"username": ["admin"], "password": 123})[0], 401)
        self.assertEqual(self.req("GET", "/yok", csrf=False)[0], 404)

    def test_09_security_hardening(self):
        # Negatif Content-Length (boyut sınırı atlatma / OOM) ve Transfer-Encoding reddedilir
        import socket as sock
        with sock.create_connection(("127.0.0.1", self.port), timeout=5) as s:
            s.sendall(b"POST /api/chat HTTP/1.1\r\nHost: 127.0.0.1\r\nX-HS: 1\r\nContent-Length: -1\r\n\r\n")
            resp = s.recv(4096)
            self.assertIn(b" 400 ", resp.splitlines()[0])

        with sock.create_connection(("127.0.0.1", self.port), timeout=5) as s:
            s.sendall(b"POST /api/chat HTTP/1.1\r\nHost: 127.0.0.1\r\nX-HS: 1\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n")
            resp = s.recv(4096)
            self.assertIn(b" 400 ", resp.splitlines()[0])

        # Desteklenmeyen HTTP yöntemleri güvenlik başlıklarıyla 405 döner
        for method in ("PUT", "DELETE", "PATCH", "OPTIONS", "TRACE"):
            st, _, r = self.req(method, "/", csrf=False)
            self.assertEqual(st, 405, method)
            self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")
        self.assertEqual(self.req("HEAD", "/auth/google", csrf=False)[0], 405)
        self.assertEqual(self.req("POST", "/static/sohbet.js", {})[0], 404)

        # Derinlemesine CSRF: çapraz kaynak Origin veya Sec-Fetch-Site reddedilir
        st_ori, _, _ = self.req("POST", "/api/auth/logout", {},
                                extra_headers={"Origin": "https://evil.example"})
        self.assertEqual(st_ori, 403)
        st_sfs, _, _ = self.req("POST", "/api/auth/logout", {},
                                extra_headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(st_sfs, 403)

        # Misafir kapalıyken /api/docs kimlik doğrulaması ister
        vt.set_setting("guest_enabled", False)
        try:
            self.assertEqual(self.req("GET", "/api/docs", csrf=False)[0], 401)
        finally:
            vt.set_setting("guest_enabled", True)

        # Google geri dönüş hatasında ham mesaj yerine yalnızca kapalı kod kullanılır
        st_cb, _, r_cb = self.req("GET", "/auth/google/callback?state=sahte&code=abc", csrf=False)
        self.assertEqual(st_cb, 302)
        loc = r_cb.getheader("Location") or ""
        self.assertEqual(loc, "/?giris=hata&kod=dogrulanamadi")
        self.assertNotIn("mesaj=", loc)


if __name__ == "__main__":
    unittest.main()
