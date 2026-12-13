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
        rag.INDEX["gizli_rehber.pdf"] = {"hash": "x", "config": "x", "warning": None, "size": 10, "added": 0,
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

    def req(self, method, path, body=None, cookie=None, csrf=True, raw=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {}
        if csrf:
            headers["X-HS"] = "1"
        if cookie:
            headers["Cookie"] = cookie
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        if data is not None:
            headers["Content-Type"] = "application/json"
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
        self.assertIn("frame-ancestors 'none'", r.getheader("Content-Security-Policy"))
        self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")
        self.assertEqual(self.req("GET", "/admin", csrf=False)[0], 200)

    def test_02_static_traversal(self):
        self.assertEqual(self.req("GET", "/static/../app.py", csrf=False)[0], 404)
        self.assertEqual(self.req("GET", "/static/%2e%2e/app.py", csrf=False)[0], 404)
        self.assertEqual(self.req("GET", "/static/sohbet.js", csrf=False)[0], 200)

    def test_03_csrf_required(self):
        st, body, _ = self.req("POST", "/api/auth/admin", {"username": "admin", "password": "admin"}, csrf=False)
        self.assertEqual(st, 403)

    def test_04_public_docs_have_no_content(self):
        st, body, _ = self.req("GET", "/api/docs", csrf=False)
        self.assertEqual(st, 200)
        self.assertEqual(body["docs"][0]["name"], "gizli_rehber.pdf")
        self.assertNotIn("GİZLİ İÇERİK", json.dumps(body, ensure_ascii=False))
        self.assertNotIn("chunks", body["docs"][0])

    def test_05_admin_endpoints_need_login(self):
        for path in ("/api/admin/status", "/api/admin/doc?name=gizli_rehber.pdf", "/api/admin/stats",
                     "/api/admin/users", "/api/admin/settings", "/api/admin/file?name=gizli_rehber.pdf"):
            self.assertEqual(self.req("GET", path, csrf=False)[0], 401, path)

    def test_06_default_password_must_be_changed(self):
        cookie, body = self.login_admin()
        self.assertTrue(body["must_change"])
        st, body, _ = self.req("GET", "/api/admin/status", cookie=cookie, csrf=False)
        self.assertEqual(st, 403)
        self.assertTrue(body.get("must_change"))
        st, body, _ = self.req("POST", "/api/admin/password", {"current": "admin", "new": "zayif"}, cookie=cookie)
        self.assertEqual(st, 400)
        st, body, _ = self.req("POST", "/api/admin/password",
                               {"current": "admin", "new": "Test-Sifresi-2026!"}, cookie=cookie)
        self.assertEqual(st, 200, body)
        st, body, _ = self.req("GET", "/api/admin/doc?name=gizli_rehber.pdf", cookie=cookie, csrf=False)
        self.assertEqual(st, 200)
        self.assertIn("GİZLİ İÇERİK", json.dumps(body, ensure_ascii=False))  # admin içeriği görür

        # yol aşımı denemeleri
        st, _, _ = self.req("GET", "/api/admin/file?name=../../app.py", cookie=cookie, csrf=False)
        self.assertEqual(st, 404)
        st, _, _ = self.req("POST", "/api/admin/upload?name=../../kotu.py", cookie=cookie, raw=b"x")
        self.assertEqual(st, 400)
        st, _, _ = self.req("POST", "/api/admin/delete", {"name": "../app.py"}, cookie=cookie)
        self.assertEqual(st, 404)
        self.assertTrue(os.path.exists(os.path.join(ayarlar.BASE, "app.py")))

        # geçerli yükleme dokümanlar klasörüne yazılır
        st, _, _ = self.req("POST", "/api/admin/upload?name=" + "not%C3%B6rnek.txt", cookie=cookie,
                            raw="Deneme içeriği".encode())
        self.assertEqual(st, 200)
        self.assertTrue(os.path.exists(os.path.join(ayarlar.DOCS_DIR, "notörnek.txt")))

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
        self.assertEqual(self.req("GET", "/yok", csrf=False)[0], 404)


if __name__ == "__main__":
    unittest.main()
