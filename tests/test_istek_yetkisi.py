"""Tek HTTP/1.1 bağlantısında istek başına kimlik ve yetki. Soket ve disk verisi kullanılmaz."""
import io
import json
import os
import sqlite3
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app
from hs import kimlik, vt


class IstekYetkisiTest(unittest.TestCase):
    def setUp(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.executescript(vt.SCHEMA)
        for p in (patch.object(vt, "conn", return_value=db),
                  patch.object(vt, "_settings_cache", {}),
                  patch.object(app.rag, "admin_docs", return_value=[])):
            p.start()
            self.addCleanup(p.stop)
        for uid, role in ((1, "admin"), (2, "user")):
            vt.ex("INSERT INTO users(id, email, name, role, created) VALUES (?,?,?,?,0)",
                  (uid, role + "@example.invalid", role, role))
        self.admin = kimlik.create_session(1, "admin", "127.0.0.1", "test")[0]
        self.member = kimlik.create_session(2, "user", "127.0.0.1", "test")[0]

        # Standart HTTP işleyicisi kalıcı bağlantıda aynı nesne ve akışları kullanır.
        self.handler = object.__new__(app.Handler)
        self.handler.client_address = ("127.0.0.1", 0)
        self.handler.rfile = io.BytesIO()
        self.handler.wfile = io.BytesIO()
        self.handler.close_connection = False

    def request(self, path, token=None, method="GET", status=200):
        h = self.handler
        self.assertFalse(h.close_connection, "Bir önceki istek bağlantıyı kapattı")
        headers = [f"{method} {path} HTTP/1.1", "Host: localhost"]
        if token is not None:
            headers.append(f"Cookie: {kimlik.COOKIE}={token}")
        if method == "POST":
            headers.extend(["X-HS: 1", "Content-Length: 0"])
        start = h.rfile.tell()
        h.rfile.write(("\r\n".join(headers) + "\r\n\r\n").encode("ascii"))
        h.rfile.seek(start)
        offset = h.wfile.tell()
        h.handle_one_request()
        head, _, body = h.wfile.getvalue()[offset:].partition(b"\r\n\r\n")
        self.assertEqual(int(head.split(b" ", 2)[1]), status)
        return json.loads(body) if body else None

    def test_logout_invalidates_same_cookie(self):
        self.request("/api/admin/status", self.admin)
        self.request("/api/auth/logout", self.admin, "POST")
        self.assertIsNone(kimlik.session_user(self.admin))
        self.request("/api/admin/status", self.admin, status=401)

    def test_admin_then_guest(self):
        self.request("/api/admin/status", self.admin)
        self.request("/api/admin/status", status=401)

    def test_admin_then_member(self):
        self.request("/api/admin/status", self.admin)
        self.request("/api/admin/status", self.member, status=401)

    def test_guest_member_admin_and_back(self):
        self.assertIsNone(self.request("/api/me")["user"])
        self.assertEqual((self.request("/api/me", self.member)["user"] or {}).get("role"), "user")
        self.request("/api/admin/status", self.admin)
        self.assertEqual(self.request("/api/me", self.admin)["user"]["role"], "admin")
        self.assertIsNone(self.request("/api/me")["user"])

    def test_same_token_role_changed(self):
        self.request("/api/admin/status", self.admin)
        vt.ex("UPDATE users SET role='user' WHERE id=1")
        self.request("/api/admin/status", self.admin, status=401)

    def test_disabled_account(self):
        self.request("/api/admin/status", self.admin)
        vt.ex("UPDATE users SET disabled=1 WHERE id=1")
        self.request("/api/admin/status", self.admin, method="HEAD", status=401)

    def test_must_change_rechecked(self):
        self.request("/api/admin/status", self.admin)
        vt.ex("UPDATE users SET must_change=1 WHERE id=1")
        data = self.request("/api/admin/status", self.admin, status=403)
        self.assertTrue(data["must_change"])
        # must_change=1 yönetici /api/docs erişimini de şifre değişene kadar yapamamalı
        self.handler.close_connection = False
        data_docs = self.request("/api/docs", self.admin, status=403)
        self.assertTrue(data_docs["must_change"])

    def test_revocation_elsewhere(self):
        self.request("/api/admin/status", self.admin)
        kimlik.end_all_sessions(1)
        self.request("/api/admin/status", self.admin, status=401)

    def test_admin_expiry(self):
        self.request("/api/admin/status", self.admin)
        vt.ex("UPDATE sessions SET expires=0 WHERE user_id=1")
        self.request("/api/admin/status", self.admin, status=401)

    def test_expiry_boundary(self):
        expires = vt.q1("SELECT expires FROM sessions WHERE user_id=2")["expires"]
        with patch.object(kimlik, "time") as clock:
            clock.time.return_value = expires - 1
            self.assertEqual(self.request("/api/me", self.member)["user"]["role"], "user")
            clock.time.return_value = expires
            self.assertIsNone(self.request("/api/me", self.member)["user"])

    def test_guest_access_off_after_logout(self):
        vt.set_setting("guest_enabled", False)
        self.request("/api/admin/status", self.admin)
        self.request("/api/auth/logout", self.admin, "POST")
        self.request("/api/docs", status=401)

    def test_valid_admin_rechecked_per_request(self):
        with patch.object(kimlik, "session_user", wraps=kimlik.session_user) as lookup:
            self.request("/api/admin/status", self.admin)
            self.request("/api/admin/status", self.admin)
            self.assertEqual(lookup.call_count, 2)
