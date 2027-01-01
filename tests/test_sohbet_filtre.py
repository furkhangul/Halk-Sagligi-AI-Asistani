"""Sentetik kaynaklarla arama, atıf ve sohbet sözleşmesi. Gerçek belge ve model gerekmez."""
import hashlib
import http.client
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app
from hs import ayarlar, guvenlik, kimlik, llm, rag, sohbet, vt

A = "GNR_0001_A.pdf"
B = "KAN_0002_B.pdf"
THEME = "01. Birinci tema"
OTHER = "02. İkinci tema"
CAT = "07. Rehber"
LAW = "01. Kanun"
QUESTION = [{"role": "user", "content": "Sentetik soru?"}]


def sha(text):
    """Diskteki sentetik dosyanın gerçek özeti (rag.file_hash ile aynı)."""
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def workbook(path, more=(), version="v1", status="Onaylandı", hash_a=None, hash_b=None):
    hash_a = sha("ALFA_SENTINEL_731") if hash_a is None else hash_a
    hash_b = sha("BETA_SENTINEL_732") if hash_b is None else hash_b
    wb = Workbook()
    ws = wb.active
    ws.title = "VERITABANI"
    ws.append(["Kaynak ID", "Standart Dosya Adı (.docx)", "Normlar Hiyerarşisi Kategorisi",
               "Halk Sağlığı Ana Alan Teması", "İkincil / İlişkili Alan Temaları (Noktalı Virgülle)",
               "Durum", "Versiyon", "Onaylanan Versiyon", "Onaylanan Hash"])
    ws.append(["GNR-0001", A[:-4], CAT, THEME, OTHER, status, version, version, hash_a])
    ws.append(["KAN-0002", B[:-4], LAW, None, None, status, version, version, hash_b])
    for row in more:
        ws.append(row)
    codes = wb.create_sheet("KATEGORI_SOZLUGU")
    for i in range(4):
        codes.append(["-"])
    codes.append([CAT, "GNR", None, THEME])
    codes.append([LAW, "KAN", None, OTHER])
    wb.create_sheet("YZ_ONERILERI").append(["KAN-0002", "03. Öneri", "Onay bekliyor"])
    wb.save(path)
    wb.close()


def doc(rel, text, score=0.9, copies=1):
    """Gerçek dosya yazar; indeks kaydı onun gerçek özetini ve damgasını taşır."""
    path = Path(ayarlar.DOCS_DIR) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return {"hash": rag.file_hash(path), "_stamp": rag._stamp(path),
            "chunks": [{"text": text, "loc": "s. 7", "vec": [score, 0.0], "tokens": 3} for _ in range(copies)]}


def reply(answer):
    return io.BytesIO((json.dumps({"message": {"content": answer}, "done": True}) + "\n").encode())


class SearchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        (cls.root / "docs").mkdir()
        cls.path = cls.root / "ana.xlsx"
        cls.db = vt._db_file
        vt.use_file(str(cls.root / "test.db"))
        vt.init()
        vt.set_setting("verify_answers", False)
        vt.ex("UPDATE users SET must_change=0 WHERE role='admin'")
        cls.admin = kimlik.create_session(vt.q1("SELECT id FROM users WHERE role='admin'")["id"], "admin", "127.0.0.1", "test")[0]
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        vt.use_file(cls.db)
        cls.tmp.cleanup()

    def start(self, p):
        self.addCleanup(p.stop)
        return p.start()

    def setUp(self):
        self.start(patch.dict(os.environ, HS_KAYNAK_DIZINI=str(self.path)))
        self.start(patch.object(app, "CHAT_GUEST", guvenlik.RateLimiter(50, 60)))
        self.start(patch.object(ayarlar, "DOCS_DIR", str(self.root / "docs")))
        self.start(patch.object(ayarlar, "INDEX_FILE", str(self.root / "test-index.json")))
        self.start(patch.object(ayarlar, "DATA_DIR", str(self.root)))
        self.start(patch.object(rag, "INDEX", {"özel/" + A: doc("özel/" + A, "ALFA_SENTINEL_731", 0.61),
                                                B: doc(B, "BETA_SENTINEL_732", 1, 40)}))
        self.start(patch.object(rag, "SEARCH", {}))
        self.embed = self.start(patch.object(llm, "embed", return_value=[[1., 0.]]))
        self.start(patch.object(llm, "call", side_effect=llm.OllamaError("testte gerçek model yok")))
        self.start(patch.object(llm, "model_info", return_value={"ctx": 8192, "caps": []}))
        self.stream = self.start(patch.object(llm, "chat_stream", side_effect=lambda *_: reply("Yanıt.")))
        workbook(self.path)
        rag.refresh_search()

    def request(self, path="/api/docs", body=None, status=200, admin=False):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=6)
        try:
            conn.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body),
                         dict({"Content-Type": "application/json", "X-HS": "1"},
                              **({"Cookie": "%s=%s" % (kimlik.COOKIE, self.admin)} if admin else {})))
            res = conn.getresponse()
            raw = res.read()
            self.assertEqual(res.status, status, raw[:200])
            if res.getheader("Content-Type", "").startswith("application/x-ndjson"):
                return [json.loads(line) for line in raw.splitlines()]
            return json.loads(raw)
        finally:
            conn.close()

    def filters(self, **fields):
        return dict(fields, version=rag.catalog().version)

    def test_public_names_and_options(self):
        data = self.request()
        self.assertCountEqual(data["docs"], [{"name": A}, {"name": B}])
        self.assertEqual(data["filters"]["themes"], [THEME, OTHER])
        self.assertEqual(data["filters"]["categories"], [LAW, CAT])
        self.assertTrue(data["filters"]["partial"])
        for forbidden in ("özel", "ALFA_SENTINEL_731", "BETA_SENTINEL_732", "Öneri", "s. 7", "chunks", "hash", "where"):
            self.assertNotIn(forbidden, json.dumps(data, ensure_ascii=False))
        self.request("/api/admin/file?name=" + B, status=401)
        self.request("/api/admin/doc?name=" + B, status=401)
        get = ayarlar.get
        with patch.object(ayarlar, "get", side_effect=lambda key: False if key == "guest_enabled" else get(key)):
            self.request(status=401)
            self.request("/api/chat", {"messages": QUESTION}, status=401)

    def test_prefilter_both_search_engines(self):
        for numpy in (rag.np, None):
            with patch.object(rag, "np", numpy):
                rag.refresh_search()
                self.assertEqual(rag.search(["soru"], 1)[0][1], B)
                for f in (dict(theme=THEME), dict(theme=OTHER), dict(category=CAT), dict(source=A),
                          dict(theme=THEME, category=CAT, source=A)):
                    allowed = rag.catalog().select(self.filters(**f))
                    self.assertEqual([r[1] for r in rag.search(["BETA"], allowed=allowed)], ["özel/" + A])
                self.assertEqual(rag.search(["soru"], allowed=set()), [])

    def test_conflicts_and_no_guessing(self):
        workbook(self.path, [["GNR-0001", "GNR_0001_ikinci", CAT, THEME, "", "Onaylandı", "v1", "v1", sha("ALFA_SENTINEL_731")],
                             ["GNR-0003", "GNR_0003_C", LAW, THEME, "", "Onaylandı", "v1", "v1", sha("çelişki")]])
        rag.INDEX["GNR_0003_C.pdf"] = doc("GNR_0003_C.pdf", "çelişki")
        rag.INDEX["KAN_0002_yanlis.pdf"] = doc("KAN_0002_yanlis.pdf", "yanlış dosya")
        rag.refresh_search()
        opts = rag.catalog().options
        self.assertEqual(opts["themes"], [])
        self.assertEqual(opts["categories"], [LAW])
        self.assertEqual(opts["sources"], [B])
        self.assertTrue(opts["excluded"])
        self.assertEqual({r[1] for r in rag.search(["soru"], 50)}, {B})
        self.assertEqual(rag.catalog().excluded, {"özel/" + A: "cift_kimlik", "GNR_0003_C.pdf": "siniflandirma",
                                                  "KAN_0002_yanlis.pdf": "kayit_yok"})
        rag.INDEX["başka/" + B] = doc("başka/" + B, "ayrı sürüm")
        rag.refresh_search()
        self.assertNotIn(B, rag.catalog().sources)
        self.assertRaises(sohbet.ChatError, sohbet.prepare, QUESTION, "x", False, self.filters(source=B))

    def test_missing_invalid_and_empty(self):
        for path, state in ((self.root / "yok.xlsx", "missing"), (self.root / "test.db", "invalid")):
            with patch.dict(os.environ, HS_KAYNAK_DIZINI=str(path)):
                opts = self.request()["filters"]
                self.assertEqual(opts["state"], state)
                self.assertFalse(opts["themes"] or opts["categories"])
                self.assertEqual(opts["sources"], [])
                self.assertEqual(self.request()["docs"], [])
                self.assertEqual(rag.search(["soru"]), [])
                self.assertFalse(rag.has_docs())
                self.assertRaises(sohbet.ChatError, sohbet.prepare, QUESTION, "x", False, self.filters(source=B))
                self.assertRaises(sohbet.ChatError, sohbet.prepare, QUESTION, "x", False, self.filters(theme=THEME))
        old = self.filters(source=A)
        rag.INDEX.clear()
        rag.refresh_search()
        self.assertEqual(self.request()["filters"]["state"], "empty")
        self.request("/api/chat", {"messages": QUESTION, "filters": old}, 409)
        self.assertEqual(sohbet.prepare(QUESTION, "x", False)["mode"], "yok")
        self.embed.assert_not_called()

    def test_no_matches_no_general_or_attachment_fallback(self):
        f = self.filters(theme=THEME, source=B)
        result = self.request("/api/chat", {"messages": QUESTION, "filters": f})
        self.assertIn("eşleşen belge yok", result[-1]["replace"])
        self.assertEqual(result[-1]["sources_final"], [])
        self.embed.assert_not_called()
        self.embed.return_value = [[0., 1.]]
        f = self.filters(theme=THEME)
        result = self.request("/api/chat", {"messages": QUESTION, "filters": f}, admin=True)
        self.assertIn("yeterli bilgi", result[-1]["replace"])
        resp = sohbet.prepare([{"role": "user", "content": "Babam bayıldı, bilincini kaybetti"}], "x", False, f)
        self.assertIn("112", resp["fixed_answer"])
        self.assertRaises(sohbet.ChatError, sohbet.prepare, [dict(QUESTION[0], attachments=["x"])], "x", True, f)
        self.stream.assert_not_called()

    def test_reject_invalid_filters(self):
        for invalid in (None, False, [], "string", self.filters(source="../" + A), self.filters(theme=[THEME]),
                        self.filters(category=""), self.filters(typo=LAW), self.filters(theme="03. Öneri")):
            self.request("/api/chat", {"messages": QUESTION, "filters": invalid}, 400)
        self.embed.assert_not_called()
        self.stream.assert_not_called()

    def test_chat_end_to_end(self):
        history = [{"role": "user", "content": "eskisoru"}, {"role": "assistant", "content": "BETA_SENTINEL_732"}]
        self.stream.side_effect = lambda *_: reply("HAM_MODEL_CIKTISI_991 ALFA_SENTINEL_731 [Kaynak: %s, s. 7]." % A)
        opts = self.request()["filters"]
        filt = dict(theme=OTHER, category=CAT, source=A, version=opts["version"])
        frames = self.request("/api/chat", {"messages": history + QUESTION, "filters": filt})
        self.stream.assert_not_called()
        self.embed.assert_not_called()
        self.assertEqual(frames[0]["sources"], [])
        self.assertEqual(frames[-1]["sources_final"], [])
        self.assertIn("- " + A, frames[-1]["replace"])
        self.assertEqual(frames[-1]["verify"], {"status": "restricted", "issues": []})
        self.assertEqual(frames[-1]["audience"], "public-v1")
        for secret in ("HAM_MODEL_CIKTISI_991", "ALFA_SENTINEL_731", "BETA_SENTINEL_732", "s. 7", "özel"):
            self.assertNotIn(secret, str(frames))
        frames = self.request("/api/chat", {"messages": history + QUESTION, "filters": filt}, admin=True)
        self.assertEqual(frames[0]["sources"], [])
        self.assertEqual(frames[-1]["sources_final"], [{"name": A}])
        self.assertIn("[Kaynak: %s]" % A, frames[-1]["replace"])
        self.assertEqual(frames[-1]["audience"], "admin-v1")
        self.assertNotIn("s. 7", str(frames))
        prompt = str(self.stream.call_args[0][0])
        self.assertIn("ALFA_SENTINEL_731", prompt)
        self.assertNotIn("BETA_SENTINEL_732", prompt)
        self.assertNotIn("eskisoru", prompt)

    def test_uncited_and_legacy_requests(self):
        for answer in ("Dosya " + B, "Yanıt.", "Yanıt [Kaynak: %s, s. 99]" % B, "Yanıt [Kaynak: hatali.pdf]"):
            self.stream.side_effect = lambda *_: reply(answer)
            frames = self.request("/api/chat", {"messages": QUESTION}, admin=True)
            self.assertEqual(frames[0]["mode"], "dokuman")
            self.assertEqual(frames[-1]["sources_final"], [])
            self.assertEqual(frames[-1]["verify"]["status"], "warn")
            self.assertNotIn("[Kaynak:", str(frames))
        self.assertEqual(sohbet.prepare(QUESTION, "x", False, {})["mode"], "dokuman")

    def test_changed_during_generation(self):
        def replace(*_):
            rag.INDEX[B] = doc(B, "DEĞİŞTİ")
            rag.refresh_search()
            return reply("Önceki içeriği gönderme [Kaynak: %s]" % B)
        self.stream.side_effect = replace
        frames = self.request("/api/chat", {"messages": QUESTION, "filters": self.filters(source=B)}, admin=True)
        self.assertIn("değişti", frames[-1]["replace"])
        self.assertNotIn("Önceki", str(frames))
        self.assertFalse(frames[-1]["sources_final"])

    def test_catalog_revision_and_failed_refresh(self):
        old = self.filters(theme=THEME)
        workbook(self.path, version="v2")
        self.request("/api/chat", {"messages": QUESTION, "filters": old}, 409)
        new = self.filters(theme=OTHER)
        self.path.write_bytes(b"broken")
        self.request("/api/chat", {"messages": QUESTION, "filters": new}, 409)
        self.assertFalse(self.request()["filters"]["themes"])
        self.stream.assert_not_called()
        self.embed.assert_not_called()

    def test_unfiltered_chat_with_citation_and_split_tokens(self):
        parts = ["Metin ", "[Kay", "nak: " + B, ", s. 7]", "."]
        self.stream.side_effect = lambda *_: io.BytesIO(b"".join(
            (json.dumps({"message": {"content": p}, "done": i == len(parts)-1}) + "\n").encode()
            for i, p in enumerate(parts)))
        frames = self.request("/api/chat", {"messages": QUESTION}, admin=True)
        emitted = "".join(f.get("t", "") for f in frames)
        self.assertIn("[Kaynak: %s]" % B, emitted)
        self.assertEqual(frames[-1]["sources_final"], [{"name": B}])
        self.assertEqual(frames[-1]["audience"], "admin-v1")
        self.assertNotIn("s. 7", str(frames))
        self.stream.reset_mock()
        frames = self.request("/api/chat", {"messages": QUESTION})
        self.assertNotIn("Metin", str(frames))
        self.assertNotIn(B, str(frames))
        self.assertEqual(frames[-1]["sources_final"], [])
        self.assertEqual(frames[-1]["verify"], {"status": "restricted", "issues": []})
        self.assertEqual(frames[-1]["audience"], "public-v1")
        self.stream.assert_not_called()
        self.assertNotIn("s. 7", str(frames))

    def test_indexed_names_can_be_ambiguous_outside_top_k(self):
        rag.INDEX["ikinci/" + B] = doc("ikinci/" + B, "Başka metin", 0.1)
        rag.refresh_search()
        self.stream.side_effect = lambda *_: reply("Yanıt [Kaynak: %s]" % B)
        result = self.request("/api/chat", {"messages": QUESTION}, admin=True)
        self.assertNotIn("[Kaynak:", str(result))
        self.assertEqual(result[-1]["sources_final"], [])

    def test_interrupted_stream_never_promotes_candidates(self):
        partial = json.dumps({"message": {"content": "Kısmi [Kaynak: %s]" % A}})
        self.stream.side_effect = lambda *_: io.BytesIO(partial.encode())
        frames = self.request("/api/chat", {"messages": QUESTION, "filters": self.filters(source=A)}, admin=True)
        self.assertEqual(frames[0]["sources"], [])
        self.assertIn("error", frames[-1])
        self.assertNotIn("sources_final", str(frames))
        self.assertNotIn(A, str(frames))

    def test_replaced_and_deleted_disk_file(self):
        path = self.root / "docs" / "GNR_0003_gecici.txt"
        path.write_text("Tamamen sentetik ilk belge örneği.", encoding="utf8")
        rag.INDEX.clear()
        with patch.object(rag, "STATUS", dict(rag.STATUS)):
            rag.build_index()
            self.assertFalse(rag.search(["metin"]))  # indekslenmiş ama onaysız
            workbook(self.path, [["GNR-0003", path.stem, CAT, THEME, "", "Onaylandı", "v1", "v1", rag.file_hash(path)]])
            filters = self.filters(source=path.name)
            rag.load_index()
            self.assertEqual(self.filters(source=path.name), filters)
            self.assertEqual(rag.search(["metin"])[0][1], path.name)
            path.write_text("İkinci, farklı bir sentetik belge örneği.", encoding="utf8")
            self.assertFalse(rag.search(["metin"]))
            rag.load_index()
            self.assertFalse(rag.has_docs())
            rag.build_index()
            self.request("/api/chat", {"messages": QUESTION, "filters": filters}, 409)
            path.unlink()
            self.assertFalse(rag.public_docs())
            self.assertFalse(rag.search(["metin"]))


class CitationTest(unittest.TestCase):
    def test_exact_explicit_and_ambiguous(self):
        sources = [{"name": "a.pdf", "where": "s. 1"}, {"name": "ba.pdf", "where": "s. 2"}]
        for answer in ("a.pdf", "belge", "[Kaynak: a.pdf.bak]", "[Kaynak: a.pdf, s. 9]", "[Kaynak: a.pdf,]"):
            self.assertFalse(sohbet.cited_sources(answer, sources))
        self.assertEqual(sohbet.cited_sources("[Kaynak: ba.pdf, s. 2]", sources), [{"name": "ba.pdf"}])
        self.assertFalse(sohbet.cited_sources("[Kaynak: a.pdf]", [sources[0], sources[0]]))
        text, cited, rejected = sohbet.resolve_citations("Bilgi [Kaynak: a.pdf] [Kaynak: x.pdf]", sources)
        self.assertEqual((text, cited, rejected), ("Bilgi [Kaynak: a.pdf]", [{"name": "a.pdf"}], True))
