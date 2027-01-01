"""Sentetik, soketsiz (in-process) gizlilik, onay, atıf ve yetki regresyon testleri.

Gerçek arşiv, indeks, Excel veya ağ kullanmaz; yerel TCP soketi açmaz.
"""
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app
from hs import ayarlar, denetim, guvenlik, kaynak_filtre, kimlik, llm, rag, sohbet, vt

A = "GNR_0001_A.pdf"
B = "KAN_0002_B.pdf"
CAT_GNR = "07. Rehber"
CAT_KAN = "01. Kanun"
T1 = "01. Birinci tema"
T2 = "02. İkinci tema"
Q = [{"role": "user", "content": "Sentetik soru?"}]


def make_workbook(path, rows, *, header=None, extra_sheets=()):
    wb = Workbook()
    ws = wb.active
    ws.title = "VERITABANI"
    ws.append(header or [
        "Kaynak ID", "Standart Dosya Adı (.docx)", "Normlar Hiyerarşisi Kategorisi",
        "Halk Sağlığı Ana Alan Teması", "İkincil / İlişkili Alan Temaları (Noktalı Virgülle)",
        "Durum", "Versiyon", "Onaylanan Versiyon", "Onaylanan Hash",
    ])
    for r in rows:
        ws.append(r)
    codes = wb.create_sheet("KATEGORI_SOZLUGU")
    for _ in range(4):
        codes.append(["-"])
    codes.append([CAT_GNR, "GNR", None, T1])
    codes.append([CAT_KAN, "KAN", None, T2])
    for sheet_name, sheet_rows in extra_sheets:
        s = wb.create_sheet(sheet_name)
        for sr in sheet_rows:
            s.append(sr)
    wb.save(path)
    wb.close()


def make_doc(rel, text, score=0.9, loc="Gizli Bölüm 3", copies=1):
    """Gerçek dosya yazar; kayıt onun gerçek özetini ve damgasını taşır."""
    path = Path(ayarlar.DOCS_DIR) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return {
        "hash": rag.file_hash(path), "_stamp": rag._stamp(path),
        "chunks": [{"text": text, "loc": loc, "vec": [score, 0.0], "tokens": 5} for _ in range(copies)],
    }


def stream_reply(content):
    return io.BytesIO((json.dumps({"message": {"content": content}, "done": True}) + "\n").encode("utf-8"))


class _DummyConn:
    def settimeout(self, _):
        pass


def make_handler():
    h = object.__new__(app.Handler)
    h.client_address = ("127.0.0.1", 0)
    h.rfile = io.BytesIO()
    h.wfile = io.BytesIO()
    h.close_connection = False
    h.connection = _DummyConn()
    return h


def call_handler(h, path="/api/docs", body=None, token=None, method=None, extra_headers=None):
    method = method or ("GET" if body is None else "POST")
    raw_body = b"" if body is None else json.dumps(body).encode("utf-8")
    headers = [f"{method} {path} HTTP/1.1", "Host: localhost"]
    if token is not None:
        headers.append(f"Cookie: {kimlik.COOKIE}={token}")
    if method == "POST":
        headers.extend(["X-HS: 1", "Content-Type: application/json", f"Content-Length: {len(raw_body)}"])
    for k, v in (extra_headers or {}).items():
        headers = [x for x in headers if not x.lower().startswith(k.lower() + ":")]
        if v is not None:
            headers.append(f"{k}: {v}")
    start = h.rfile.tell()
    h.rfile.write(("\r\n".join(headers) + "\r\n\r\n").encode("ascii") + raw_body)
    h.rfile.seek(start)
    offset = h.wfile.tell()
    h.handle_one_request()
    resp = h.wfile.getvalue()[offset:]
    head, _, payload = resp.partition(b"\r\n\r\n")
    head_lines = head.decode("latin1").split("\r\n")
    status = int(head_lines[0].split(" ", 2)[1])
    hdrs = {}
    for hl in head_lines[1:]:
        if ":" in hl:
            k, v = hl.split(":", 1)
            hdrs[k.strip().lower()] = v.strip()
    if hdrs.get("content-type", "").startswith("application/x-ndjson"):
        parsed = [json.loads(line) for line in payload.splitlines() if line.strip()]
    elif payload:
        parsed = json.loads(payload)
    else:
        parsed = None
    return status, hdrs, parsed


class KaynakFiltreOnayTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        kaynak_filtre._read.cache_clear()

    def test_unapproved_rejected_empty_and_broken_statuses_fail_closed(self):
        path = self.root / "katalog.xlsx"
        statuses = [
            ("GNR-0001", "GNR_0001_Onayli", "Onaylandı"),
            ("GNR-0002", "GNR_0002_Bekliyor", "Onay bekliyor"),
            ("GNR-0003", "GNR_0003_Red", "Reddedildi"),
            ("GNR-0004", "GNR_0004_Bos", ""),
            ("GNR-0005", "GNR_0005_Uyusmaz", "İçerik uyuşmuyor"),
            ("GNR-0006", "GNR_0006_Sorunlu", "Metin sorunlu"),
            ("GNR-0007", "GNR_0007_Duzeltildi", "Düzeltildi"),
        ]
        rows = [[kid, name, CAT_GNR, T1, T2, st, "v1", "v1", f"hash_{kid}"] for kid, name, st in statuses]
        files = {f"{name}.pdf": {"hash": f"hash_{kid}"} for kid, name, _ in statuses}
        make_workbook(path, rows)
        with patch.dict(os.environ, {"HS_KAYNAK_DIZINI": str(path)}):
            cat1 = kaynak_filtre.Catalog(files)
        self.assertEqual(cat1.items["GNR_0001_Onayli.pdf"], ("GNR_0001_Onayli.pdf", CAT_GNR, [T1, T2]))
        for _, name, _ in statuses[1:]:
            self.assertNotIn(f"{name}.pdf", cat1.items, name)
            self.assertNotIn(f"{name}.pdf", cat1.sources, name)
            self.assertEqual(cat1.excluded[f"{name}.pdf"], "onay_yok", name)
            with self.assertRaises(kaynak_filtre.FilterError):
                cat1.select({"source": f"{name}.pdf", "version": cat1.version})
        self.assertEqual(cat1.select({"theme": T1, "version": cat1.version}), {"GNR_0001_Onayli.pdf"})

        # Durum değişimi (Onaylandı -> Reddedildi) sürümü değiştirmeli ve eski sürümü 409 ile reddetmeli.
        rows[0][5] = "Reddedildi"
        make_workbook(path, rows)
        os.utime(path, (os.path.getatime(path) + 5, os.path.getmtime(path) + 5))
        with patch.dict(os.environ, {"HS_KAYNAK_DIZINI": str(path)}):
            cat2 = kaynak_filtre.Catalog(files)
        self.assertNotEqual(cat1.version, cat2.version)
        self.assertEqual(cat2.options["themes"], [])
        self.assertEqual(cat2.options["categories"], [])
        with self.assertRaises(kaynak_filtre.StaleFilter):
            cat2.select({"theme": T1, "version": cat1.version})

        # Onay bekliyor -> Reddedildi değişimi de sürümü değiştirmeli.
        rows[1][5] = "Reddedildi"
        make_workbook(path, rows)
        os.utime(path, (os.path.getatime(path) + 10, os.path.getmtime(path) + 10))
        with patch.dict(os.environ, {"HS_KAYNAK_DIZINI": str(path)}):
            cat3 = kaynak_filtre.Catalog(files)
        self.assertNotEqual(cat2.version, cat3.version)

    def test_stale_version_or_hash_or_missing_approval_columns_fail_closed(self):
        path = self.root / "baglama.xlsx"
        rows = [
            ["GNR-0001", "GNR_0001_Guncel", CAT_GNR, T1, "", "Onaylandı", "v2", "v2", "h1"],
            ["GNR-0002", "GNR_0002_EskiSurum", CAT_GNR, T1, "", "Onaylandı", "v2", "v1", "h2"],
            ["GNR-0003", "GNR_0003_SurumYok", CAT_GNR, T1, "", "Onaylandı", "", "", "h3"],
            ["GNR-0004", "GNR_0004_EskiHash", CAT_GNR, T1, "", "Onaylandı", "v1", "v1", "eski_h4"],
            ["GNR-0005", "GNR_0005_HashYok", CAT_GNR, T1, "", "Onaylandı", "v1", "v1", ""],
            ["GNR-0006", "GNR_0006_Formul", CAT_GNR, T1, "", "Onaylandı", "=v1", "=v1", "h6"],
        ]
        files = {
            "GNR_0001_Guncel.pdf": {"hash": "h1"},
            "GNR_0002_EskiSurum.pdf": {"hash": "h2"},
            "GNR_0003_SurumYok.pdf": {"hash": "h3"},
            "GNR_0004_EskiHash.pdf": {"hash": "yeni_h4"},
            "GNR_0005_HashYok.pdf": {"hash": "h5"},
            "GNR_0006_Formul.pdf": {"hash": "h6"},
        }
        make_workbook(path, rows)
        with patch.dict(os.environ, {"HS_KAYNAK_DIZINI": str(path)}):
            cat = kaynak_filtre.Catalog(files)
        self.assertEqual(cat.items["GNR_0001_Guncel.pdf"], ("GNR_0001_Guncel.pdf", CAT_GNR, [T1]))
        self.assertEqual(list(cat.items), ["GNR_0001_Guncel.pdf"])
        self.assertEqual(cat.excluded, {
            "GNR_0002_EskiSurum.pdf": "surum", "GNR_0003_SurumYok.pdf": "surum",
            "GNR_0004_EskiHash.pdf": "ozet_uyusmuyor", "GNR_0005_HashYok.pdf": "ozet_yok",
            "GNR_0006_Formul.pdf": "surum"})

        # Onay sütunları olmayan ham/legacy Excel (otomatik otorite olmamalı) fail closed.
        legacy_path = self.root / "legacy.xlsx"
        make_workbook(
            legacy_path,
            [["GNR-0001", "GNR_0001_Guncel", CAT_GNR, T1, T2, "v1"]],
            header=["Kaynak ID", "Standart Dosya Adı (.docx)", "Normlar Hiyerarşisi Kategorisi",
                    "Halk Sağlığı Ana Alan Teması", "İkincil / İlişkili Alan Temaları (Noktalı Virgülle)", "Versiyon"],
        )
        with patch.dict(os.environ, {"HS_KAYNAK_DIZINI": str(legacy_path)}):
            cat_legacy = kaynak_filtre.Catalog({"GNR_0001_Guncel.pdf": {"hash": "h1"}})
        self.assertEqual(cat_legacy.options["themes"], [])
        self.assertEqual(cat_legacy.options["categories"], [])
        self.assertEqual(cat_legacy.items, {})

        # Yalnız YZ_ONERILERI içeren inceleme Excel'i geçersiz sayılır.
        review_path = self.root / "inceleme.xlsx"
        wb = Workbook()
        ws = wb.active
        ws.title = "YZ_ONERILERI"
        ws.append(["Kaynak ID", "YZ Ana Tema", "Durum"])
        ws.append(["GNR-0001", T1, "Onaylandı"])
        wb.save(review_path)
        wb.close()
        with patch.dict(os.environ, {"HS_KAYNAK_DIZINI": str(review_path)}):
            cat_rev = kaynak_filtre.Catalog({"GNR_0001_Guncel.pdf": {"hash": "h1"}})
        self.assertEqual(cat_rev.options["state"], "invalid")
        self.assertEqual(cat_rev.options["themes"], [])
        self.assertEqual(cat_rev.items, {})

    def test_no_hidden_desktop_dependency(self):
        fake_desktop = self.root / "sahte_masaustu"
        fake_project = fake_desktop / "Proje"
        fake_project.mkdir(parents=True)
        desktop_excel = fake_desktop / kaynak_filtre.CATALOG
        make_workbook(desktop_excel, [["GNR-0001", A[:-4], CAT_GNR, T1, "", "Onaylandı", "v1", "v1", "h1"]])
        env = {k: v for k, v in os.environ.items() if k != "HS_KAYNAK_DIZINI"}
        with patch.dict(os.environ, env, clear=True), patch.object(ayarlar, "BASE", str(fake_project)):
            cat = kaynak_filtre.Catalog({A: {"hash": "h1"}})
        self.assertEqual(cat.options["state"], "unconfigured")
        self.assertEqual(cat.options["themes"], [])
        self.assertEqual(cat.options["categories"], [])
        self.assertEqual(cat.items, {})

    def test_secondary_theme_mismatch_xlsm_nested_folder_duplicate_col_and_symlink(self):
        path = self.root / "detay.xlsx"
        rows = [
            ["GNR-0001", "GNR_0001_A", CAT_GNR, T1, "02. UYDURMA YANLIS AD", "Onaylandı", "v1", "v1", "h1"],
            ["GNR-0002", "GNR_0002_B", CAT_GNR, T1, T2, "Onaylandı", "v1", "v1", "h2"],
            ["GNR-0003", "GNR_0003_C", CAT_GNR, T1, "", "Onaylandı", "v1", "v1", "h3"],
        ]
        make_workbook(path, rows)
        files = {
            "GNR_0001_A.pdf": {"hash": "h1"},
            "GNR_0002_B.xlsm": {"hash": "h2"},
            "01.Kanun/alt/GNR_0003_C.pdf": {"hash": "h3"},
        }
        with patch.dict(os.environ, {"HS_KAYNAK_DIZINI": str(path)}):
            cat = kaynak_filtre.Catalog(files)
        # Uyuşmaz ikincil tema satırı fail closed dışlanmalı
        self.assertEqual(cat.excluded["GNR_0001_A.pdf"], "siniflandirma")
        # .xlsm uzantısı doğru eşleşmeli
        self.assertEqual(cat.items["GNR_0002_B.xlsm"], ("GNR_0002_B.xlsm", CAT_GNR, [T1, T2]))
        # Üst dizin çakışması (01.Kanun != 07. Rehber) iç içe klasörde de yakalanmalı
        self.assertEqual(cat.excluded["01.Kanun/alt/GNR_0003_C.pdf"], "klasor")
        self.assertEqual(list(cat.items), ["GNR_0002_B.xlsm"])

        # Yinelenen sütun -> invalid
        dup_path = self.root / "dup.xlsx"
        make_workbook(
            dup_path,
            [["GNR-0001", "GNR_0001_A", CAT_GNR, T1, "", "Onaylandı", "v1", "v1", "h1", T2]],
            header=["Kaynak ID", "Standart Dosya Adı (.docx)", "Normlar Hiyerarşisi Kategorisi",
                    "Halk Sağlığı Ana Alan Teması", "İkincil / İlişkili Alan Temaları (Noktalı Virgülle)",
                    "Durum", "Versiyon", "Onaylanan Versiyon", "Onaylanan Hash", "Halk Sağlığı Ana Alan Teması"],
        )
        with patch.dict(os.environ, {"HS_KAYNAK_DIZINI": str(dup_path)}):
            cat_dup = kaynak_filtre.Catalog({"GNR_0001_A.pdf": {"hash": "h1"}})
        self.assertEqual(cat_dup.options["state"], "invalid")

        # Sembolik link dizin dosyası reddedilmeli
        link_path = self.root / "link.xlsx"
        os.symlink(path, link_path)
        with patch.dict(os.environ, {"HS_KAYNAK_DIZINI": str(link_path)}):
            cat_link = kaynak_filtre.Catalog(files)
        self.assertEqual(cat_link.options["state"], "invalid")


class GizlilikYetkiVeAkisTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.xlsx = self.root / "onayli.xlsx"
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(vt.SCHEMA)

        docs = patch.object(ayarlar, "DOCS_DIR", str(self.root / "docs"))
        docs.start()
        self.addCleanup(docs.stop)
        self.index = {
            "07.Rehber/" + A: make_doc("07.Rehber/" + A, "GIZLI_BELGE_SATIRI_42 10 mg", 0.9, "Gizli Başlık 3"),
            "01.Kanun/" + B: make_doc("01.Kanun/" + B, "DIGER_GIZLI_SATIR 5 mg", 1.0, "Gizli Başlık 9", copies=40),
        }
        self.approve()
        kaynak_filtre._read.cache_clear()

        patches = [
            patch.object(vt, "conn", return_value=self.db),
            patch.object(vt, "_settings_cache", {}),
            patch.dict(os.environ, {"HS_KAYNAK_DIZINI": str(self.xlsx)}),
            patch.object(app, "CHAT_GUEST", guvenlik.RateLimiter(200, 60)),
            patch.object(app, "CHAT_USER", guvenlik.RateLimiter(200, 60)),
            patch.object(rag, "INDEX", self.index),
            patch.object(rag, "SEARCH", {}),
            patch.object(llm, "model_info", return_value={"ctx": 8192, "caps": []}),
            # Yamalanmamış bir model çağrısı bu bilgisayardaki gerçek Ollama'ya gitmemeli
            patch.object(llm, "call", side_effect=llm.OllamaError("testte gerçek model yok")),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

        vt.ex("INSERT INTO users(id, email, name, role, must_change, disabled, created) VALUES (1,'admin','Admin','admin',0,0,0)")
        vt.ex("INSERT INTO users(id, email, name, role, must_change, disabled, created) VALUES (2,'u@ex.invalid','User','user',0,0,0)")
        vt.ex("INSERT INTO users(id, email, name, role, must_change, disabled, created) VALUES (3,'admin2','Admin2','admin',1,0,0)")
        self.admin_tok = kimlik.create_session(1, "admin", "127.0.0.1", "test")[0]
        self.user_tok = kimlik.create_session(2, "user", "127.0.0.1", "test")[0]
        self.mc_tok = kimlik.create_session(3, "admin", "127.0.0.1", "test")[0]
        vt.set_setting("verify_answers", True)
        vt.set_setting("guest_enabled", True)
        rag.refresh_search()

    def approve(self, status_a="Onaylandı"):
        """Sentetik dizini dosyaların gerçek özetleriyle yazar."""
        ha, hb = (self.index[rel]["hash"] for rel in ("07.Rehber/" + A, "01.Kanun/" + B))
        make_workbook(self.xlsx, [
            ["GNR-0001", A[:-4], CAT_GNR, T1, T2, status_a, "v1", "v1", ha],
            ["KAN-0002", B[:-4], CAT_KAN, T2, "", "Onaylandı", "v1", "v1", hb],
        ])

    def test_public_never_receives_untagged_verbatim_secret_or_verify_issues(self):
        # Model etiketsiz birebir gizli cümle üretiyor + doğrulayıcı gizli issue döndürüyor.
        ver_calls = []
        with patch.object(llm, "embed", return_value=[[1.0, 0.0]]), \
             patch.object(llm, "chat_stream", return_value=stream_reply("GIZLI_BELGE_SATIRI_42 hiçbir etiket olmadan.")), \
             patch.object(llm, "chat_json", side_effect=lambda *a, **k: (ver_calls.append(1), '{"desteklenmeyen": ["GIZLI_ISSUE_METNI"]}')[1]):
            st, _, frames = call_handler(make_handler(), "/api/chat", {
                "messages": Q,
                "filters": {"source": A, "version": rag.catalog().version},
            }, token=self.user_tok)
        self.assertEqual(st, 200)
        blob = json.dumps(frames, ensure_ascii=False)
        self.assertNotIn("GIZLI_BELGE_SATIRI_42", blob)
        self.assertNotIn("GIZLI_ISSUE_METNI", blob)
        self.assertNotIn("Gizli Başlık 3", blob)
        self.assertEqual(frames[0]["candidate_count"], 0)
        self.assertEqual(frames[-1]["sources_final"], [])
        self.assertEqual(frames[-1]["verify"], {"status": "restricted", "issues": []})
        self.assertEqual(frames[-1]["audience"], "public-v1")
        self.assertEqual(ver_calls, [])

    def test_public_receives_only_fixed_text_and_filter_names_without_model(self):
        with patch.object(llm, "embed", return_value=[[1.0, 0.0]]), \
             patch.object(llm, "chat_stream", side_effect=AssertionError("yetkisiz kullanıcıda model çağrılmamalı")), \
             patch.object(llm, "chat_json", side_effect=AssertionError("yetkisiz kullanıcıda doğrulayıcı çağrılmamalı")):
            st, _, frames = call_handler(make_handler(), "/api/chat", {
                "messages": Q,
                "filters": {"source": A, "version": rag.catalog().version},
            })
        self.assertEqual(st, 200)
        blob = json.dumps(frames, ensure_ascii=False)
        self.assertNotIn("GIZLI_BELGE_SATIRI_42", blob)
        self.assertNotIn("Gizli Başlık 3", blob)
        self.assertIn("- " + A, frames[-1]["replace"])
        self.assertNotIn(B, blob)
        self.assertNotIn("[Kaynak:", blob)
        self.assertEqual(frames[-1]["sources_final"], [])
        self.assertEqual(frames[-1]["verify"], {"status": "restricted", "issues": []})
        self.assertEqual(frames[-1]["audience"], "public-v1")

    def test_public_general_mode_fails_closed_without_raw_model_output(self):
        with patch.object(llm, "embed", return_value=[[0.0, 1.0]]), \
             patch.object(llm, "chat_stream", side_effect=AssertionError("yetkisiz genel modda ham model çalışmamalı")), \
             patch.object(llm, "chat_json", side_effect=AssertionError("yetkisiz genel modda doğrulayıcı çalışmamalı")):
            st, _, frames = call_handler(make_handler(), "/api/chat", {"messages": Q}, token=self.user_tok)
        self.assertEqual(st, 200)
        self.assertEqual(frames[-1]["sources_final"], [])
        self.assertEqual(frames[-1]["verify"], {"status": "restricted", "issues": []})
        self.assertEqual(frames[-1]["audience"], "public-v1")
        self.assertIn("yapay zekâ yanıtı üretilmedi", frames[-1]["replace"])

    def test_malformed_spaced_numbered_and_multiline_citations_stripped_and_caught(self):
        srcs = [{"name": A, "where": "Gizli Başlık 3"}]
        variants = [
            "Metin [Kaynak 1: %s, Gizli Başlık 3]." % A,
            "Metin [Kaynak : %s, Gizli Başlık 3]." % A,
            "Metin [Kaynak: %s,\nGizli Başlık 3]." % A,
            "Metin [Kaynak\n: %s, Gizli Başlık 3]." % A,
            "Metin [\nKaynak: %s, Gizli Başlık 3]." % A,
            "Metin [Kaynak 1: %s, Gizli Başlık 3" % A,
        ]
        for sample in variants:
            cleaned, cited, rejected = sohbet.resolve_citations(sample, srcs)
            self.assertNotIn("Gizli Başlık 3", cleaned, sample)
            self.assertEqual(cited, [], sample)
            self.assertTrue(rejected, sample)

        # denetim.verify sayı ve kaynak kontrolü bozuk/boşluklu/numaralı/küçük harf etiketlerde atlanmamalı
        hits = [(0.9, A, "s. 1", "Doz 10 mg.")]
        for bad in (
            "Doz 9999 mg [Kaynak 1: uydurma.pdf, Gizli].",
            "Doz 9999 mg [Kaynak : uydurma.pdf, Gizli].",
            "Doz 9999 mg [kaynak: uydurma.pdf, Gizli].",
            "Doz 9999 mg [Kaynak 1: %s, Gizli]." % A,
        ):
            v = denetim.verify(bad, hits, use_llm=False)
            self.assertEqual(v["status"], "warn", bad)
            self.assertTrue(any("9999" in x for x in v["issues"]), (bad, v["issues"]))

        # Admin akışında bile bozuk çok satırlı atıf sızmadan temizlenmeli
        with patch.object(llm, "embed", return_value=[[1.0, 0.0]]), \
             patch.object(llm, "chat_stream", return_value=stream_reply(
                 "Cevap [Kaynak: %s, Gizli Başlık 3] [Kaynak 1: %s,\nGizli Başlık 3]." % (A, A)
             )), \
             patch.object(llm, "chat_json", return_value='{"desteklenmeyen": []}'):
            st, _, frames = call_handler(make_handler(), "/api/chat", {
                "messages": Q,
                "filters": {"source": A, "version": rag.catalog().version},
            }, token=self.admin_tok)
        self.assertEqual(st, 200)
        self.assertEqual(frames[-1]["audience"], "admin-v1")
        self.assertNotIn("Gizli Başlık 3", frames[-1]["replace"])
        self.assertIn("[Kaynak: %s]" % A, frames[-1]["replace"])
        self.assertEqual(frames[-1]["verify"]["status"], "warn")

    def test_role_change_mid_chat_revocation_and_direct_endpoints(self):
        # 1) Aynı kalıcı HTTP/1.1 bağlantısında admin rolü düşürülürse /api/admin/status 401 olur
        h = make_handler()
        st, _, _ = call_handler(h, "/api/admin/status", token=self.admin_tok)
        self.assertEqual(st, 200)
        vt.ex("UPDATE users SET role='user' WHERE id=1")
        st, _, _ = call_handler(h, "/api/admin/status", token=self.admin_tok)
        self.assertEqual(st, 401)
        vt.ex("UPDATE users SET role='admin' WHERE id=1")

        # 2) Admin üretim sırasında rol düşürülürse hata döner, ham içerik sızmaz
        def demote_admin(*_):
            vt.ex("UPDATE users SET role='user' WHERE id=1")
            return stream_reply("ADMIN_HAM_GIZLI [Kaynak: %s]" % A)
        with patch.object(llm, "embed", return_value=[[1.0, 0.0]]), \
             patch.object(llm, "chat_stream", side_effect=demote_admin), \
             patch.object(llm, "chat_json", return_value='{"desteklenmeyen": []}'):
            st, _, frames = call_handler(make_handler(), "/api/chat", {
                "messages": Q, "filters": {"source": A, "version": rag.catalog().version},
            }, token=self.admin_tok)
        self.assertEqual(st, 200)
        self.assertIn("error", frames[-1])
        self.assertNotIn("ADMIN_HAM_GIZLI", json.dumps(frames))

        # 3) Normal kullanıcı gövde okunurken devre dışı bırakılırsa (guest_enabled=False) istek reddedilir
        vt.ex("UPDATE users SET role='admin' WHERE id=1")
        vt.set_setting("guest_enabled", False)
        read_json = app.Handler.read_json
        def disable_user(h):
            body = read_json(h)
            vt.ex("UPDATE users SET disabled=1 WHERE id=2")
            kimlik.end_all_sessions(2)
            return body
        with patch.object(app.Handler, "read_json", disable_user):
            st, _, frames = call_handler(make_handler(), "/api/chat", {
                "messages": Q, "filters": {"source": A, "version": rag.catalog().version},
            }, token=self.user_tok)
        self.assertEqual(st, 401)
        self.assertIn("error", frames)
        self.assertNotIn(A, json.dumps(frames))

        # 4) Misafir isteğinin gövdesi okunurken guest_enabled kapatılırsa istek reddedilir
        vt.set_setting("guest_enabled", True)
        def disable_guest(h):
            body = read_json(h)
            vt.set_setting("guest_enabled", False)
            return body
        with patch.object(app.Handler, "read_json", disable_guest):
            st, _, frames = call_handler(make_handler(), "/api/chat", {
                "messages": Q, "filters": {"source": A, "version": rag.catalog().version},
            })
        self.assertEqual(st, 401)
        self.assertIn("error", frames)
        self.assertNotIn(A, json.dumps(frames))

        # 5) must_change=1 admin /api/docs, /api/attach, /api/chat için 403 almalı
        for path, body in (("/api/docs", None), ("/api/chat", {"messages": Q}), ("/api/attach?name=a.txt", {})):
            st, _, data = call_handler(make_handler(), path, body=body, token=self.mc_tok)
            self.assertEqual(st, 403, path)
            self.assertTrue(data.get("must_change"), path)

    def test_prefilter_before_ranking_and_mid_generation_status_revocation(self):
        # 100 yüksek skorlu dışlanmış parça varken izinli A belgesi hem numpy hem saf Python yolunda bulunmalı
        with patch.object(rag, "INDEX", {
            "07.Rehber/" + A: make_doc("07.Rehber/" + A, "hedef kelime", 0.62, "s. 1"),
            "01.Kanun/" + B: make_doc("01.Kanun/" + B, "hedef kelime.", 1.0, "s. 2", copies=100),
        }) as index, patch.object(llm, "embed", return_value=[[1.0, 0.0]]):
            self.index = index
            self.approve()
            for use_np in (rag.np, None):
                with patch.object(rag, "np", use_np):
                    rag.refresh_search()
                    allowed = rag.catalog().select({"theme": T1, "version": rag.catalog().version})
                    self.assertEqual([r[1] for r in rag.search(["hedef kelime"], k=3, allowed=allowed)],
                                     ["07.Rehber/" + A])
        self.index = rag.INDEX
        self.index.update({
            "07.Rehber/" + A: make_doc("07.Rehber/" + A, "GIZLI_BELGE_SATIRI_42 10 mg", 0.9, "Gizli Başlık 3"),
            "01.Kanun/" + B: make_doc("01.Kanun/" + B, "DIGER_GIZLI_SATIR 5 mg", 0.9, "Gizli Başlık 9")})  # ikisi de ilk sıralarda
        self.approve()
        rag.refresh_search()

        # Üretim sırasında belgenin katalog durumu Onaylandı -> Reddedildi olursa sources_current False olmalı
        def revoke_catalog(*_):
            self.approve("Reddedildi")
            os.utime(self.xlsx, (os.path.getatime(self.xlsx) + 5, os.path.getmtime(self.xlsx) + 5))
            return stream_reply("Eski onaylı yanıt [Kaynak: %s]" % A)
        for filtered in (True, False):  # onay iptali filtresiz soruda da yakalanmalı
            self.approve()
            os.utime(self.xlsx, (1, 1 + filtered))
            body = {"messages": Q}
            if filtered:
                body["filters"] = {"theme": T1, "version": rag.catalog().version}
            with patch.object(llm, "embed", return_value=[[1.0, 0.0]]), \
                 patch.object(llm, "chat_stream", side_effect=revoke_catalog):
                st, _, frames = call_handler(make_handler(), "/api/chat", body, token=self.admin_tok)
            self.assertEqual(st, 200)
            self.assertIn("değişti", frames[-1]["replace"])
            self.assertNotIn("Eski onaylı", str(frames))
            self.assertEqual(frames[-1]["sources_final"], [])
            self.assertEqual(frames[-1]["audience"], "admin-v1")


class FrontendGizlilikTest(unittest.TestCase):
    def test_sohbet_js_privacy_legacy_storage_and_admin_ephemeral(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node kurulu değil")
        js_path = str(ROOT / "web" / "sohbet.js")
        script = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const code = fs.readFileSync(process.argv[1], 'utf8');

const lsData = new Map();
const localStorage = {
  getItem: k => lsData.has(k) ? lsData.get(k) : null,
  setItem: (k, v) => lsData.set(k, String(v)),
  removeItem: k => lsData.delete(k),
};
const fakeEl = () => ({
  innerHTML: '', textContent: '', value: '', title: '', hidden: false, disabled: false,
  dataset: {}, style: {}, classList: { toggle() {}, add() {}, remove() {}, contains: () => false },
  addEventListener() {}, setAttribute() {}, focus() {}, close() {}, showModal() {},
  replaceChildren() {}, append() {}, appendChild() {}, remove() {}, add() {},
  querySelector: () => fakeEl(), querySelectorAll: () => [],
});
const els = new Map();
const document = {
  getElementById: id => { if (!els.has(id)) els.set(id, fakeEl()); return els.get(id); },
  querySelector: () => fakeEl(), querySelectorAll: () => [], createElement: () => fakeEl(),
  addEventListener() {}, body: fakeEl(), documentElement: { dataset: {} }, title: '',
};
const ctx = {
  document, localStorage, sessionStorage: { getItem: () => null, setItem: () => {} },
  matchMedia: () => ({ matches: false, addEventListener() {} }),
  location: { search: '' }, history: { replaceState() {} },
  navigator: { platform: 'MacIntel', clipboard: { writeText: () => Promise.resolve() } },
  Option: function(t, v) { this.text = t; this.value = v; },
  fetch: async (u) => ({ ok: true, json: async () => u === '/api/me' ? { user: null, features: { guest: true }, attach_types: [] } : { docs: [], filters: { version: 'v1', state: 'ok', sources: [], themes: [], categories: [], partial: false } } }),
  setTimeout: () => 1, clearTimeout() {}, setInterval: () => 1, clearInterval() {},
  requestAnimationFrame: () => 1, cancelAnimationFrame() {},
  performance: { now: () => 0 }, URLSearchParams, console,
};
vm.createContext(ctx);
vm.runInContext(code + ';globalThis.__t={inline,checksHTML,botBody,sourcesHTML,actionsHTML,renderHistory,VERIFY,save,loadChats,logout,setMe:v=>{me=v;},setChats:v=>{chats=v;},getChats:()=>chats,setCite:v=>{CITE=v;}};', ctx);

(async () => {
  const T = ctx.__t;
  // 1) VERIFY.restricted mevcut ve render edilir
  assert.ok(T.VERIFY.restricted, 'VERIFY.restricted eksik');
  T.setMe({ user: null, features: { guest: true }, attach_types: [] });
  const rBadge = T.checksHTML({ role: 'assistant', audience: 'public-v1', citationsChecked: true, mode: 'dokuman', verify: { status: 'restricted', issues: ['SIZMAMALI'] } });
  assert.ok(rBadge.includes('Belge içeriği gizli'), rBadge);
  assert.ok(!rBadge.includes('SIZMAMALI'), 'public kullanıcıya verify.issues sızdı');

  // 2) Legacy localStorage verisi otomatik silinmez ama sıradan kullanıcıya render/arama/kopyalama yapılmaz
  const legacyGuest = [{
    id: 'old1', title: 'Soru', updated: Date.now(),
    messages: [
      { role: 'user', content: 'Soru' },
      { role: 'assistant', mode: 'dokuman', citationsChecked: true,
        content: 'GIZLI_LEGACY_METIN [Kaynak 1: a.pdf, Gizli Baslik]',
        sources: [{ name: 'a.pdf' }],
        verify: { status: 'warn', issues: ['GIZLI_LEGACY_ISSUE'] } },
    ],
  }];
  const legacyRaw = JSON.stringify(legacyGuest);
  localStorage.setItem('hs.chats.misafir', legacyRaw);
  localStorage.setItem('hs.chats.admin', JSON.stringify([{ id: 'adm_old', title: 'Eski Admin', updated: Date.now(), messages: [] }]));

  T.loadChats();
  // Otomatik silme/migrasyon yok
  assert.strictEqual(localStorage.getItem('hs.chats.misafir'), legacyRaw);
  assert.ok(localStorage.getItem('hs.chats.admin'), 'mevcut hs.chats.admin otomatik silinmemeli');
  const legacyMsg = T.getChats()[0].messages[1];
  const bodyHtml = T.botBody(legacyMsg, 'm1');
  const chkHtml = T.checksHTML(legacyMsg);
  const srcHtml = T.sourcesHTML(legacyMsg, 'm1');
  const actHtml = T.actionsHTML(legacyMsg, true);
  assert.ok(!bodyHtml.includes('GIZLI_LEGACY_METIN'), bodyHtml);
  assert.ok(!bodyHtml.includes('Gizli Baslik'), bodyHtml);
  assert.ok(!chkHtml.includes('GIZLI_LEGACY_ISSUE'), chkHtml);
  assert.strictEqual(srcHtml, '');
  assert.ok(!actHtml.includes('data-act="copy"'), actHtml);

  // Kenar araması gizli legacy yanıt içeriğini sızdırmamalı
  document.getElementById('search').value = 'GIZLI_LEGACY_METIN';
  T.renderHistory();
  assert.ok(document.getElementById('history').innerHTML.includes('Eşleşen sohbet yok'));

  // 3) Yeni yönetici içerikleri kalıcı localStorage'a yazılmaz
  const beforeAdminKey = localStorage.getItem('hs.chats.admin');
  T.setMe({ user: { email: 'admin', role: 'admin', name: 'Admin', must_change: false }, features: { guest: true }, attach_types: [] });
  T.loadChats();
  assert.strictEqual(T.getChats().length, 0);
  T.setChats([{ id: 'a1', title: 'Yeni Admin', updated: Date.now(), messages: [{ role: 'assistant', audience: 'admin-v1', content: 'YENI_ADMIN_GIZLI' }] }]);
  T.save();
  assert.strictEqual(localStorage.getItem('hs.chats.admin'), beforeAdminKey, 'yeni yönetici sohbeti localStorage a yazılmamalı');
  await T.logout();
  assert.strictEqual(localStorage.getItem('hs.chats.admin'), beforeAdminKey, 'logout mevcut legacy anahtarı otomatik silmemeli');

  // 4) inline() bozuk/boşluklu/numaralı/küçük harf/kapatılmamış etiketleri sızdırmaz
  T.setCite({ list: [{ name: 'a.pdf' }], id: 'm0' });
  for (const s of ['X [Kaynak 1: a.pdf, Gizli].', 'X [Kaynak : a.pdf, Gizli].', 'X [kaynak: a.pdf, Gizli].', 'X [Kaynak 1: a.pdf, Gizli']) {
    const out = T.inline(s);
    assert.ok(!out.includes('Gizli'), s + ' -> ' + out);
  }
  assert.ok(T.inline('X [Kaynak: a.pdf].').includes('href="#ref-m0-1"'));

  // 5) Yapay testte kullanıcı onaylı açık silme çalışır
  localStorage.removeItem('hs.chats.admin');
  assert.strictEqual(localStorage.getItem('hs.chats.admin'), null);
})();
"""
        proc = subprocess.run([node, "-e", script, js_path], capture_output=True, text=True, timeout=15)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
