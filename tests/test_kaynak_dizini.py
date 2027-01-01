"""Kaynak dizini aracının testleri: geçici klasörde, uydurma kayıtlarla (Ollama ve gerçek belgeler gerekmez)."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

import openpyxl

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(KOK, "araclar"))

import kaynak_dizini as kd  # noqa: E402

BASLIK = ["Kaynak ID", "Normlar Hiyerarşisi Kategorisi", "Mevzuatın / Rehberin Tam Adı", "Halk Sağlığı Ana Alan Teması",
          "İkincil / İlişkili Alan Temaları (Noktalı Virgülle)", "Güncel Web Erişim Bağlantısı (URL)",
          "Standart Dosya Adı (.docx)", "Not"]
T1, T2 = "01. Aile Hekimliği", "02. Bulaşıcı Hastalıklar"
METIN = "Bu rehber aile hekimliği için aşı ve izlem esaslarını belirler ve her il için uygulanır. " * 10


class KaynakDiziniTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        y = lambda *p: os.path.join(self.tmp.name, *p)  # noqa: E731
        self.arsiv, self.xlsx, self.cikti = y("arsiv"), y("dizin.xlsx"), y("cikti.xlsx")
        for ad, yol in (("METIN_DIZINI", y("metin")), ("ONERI_DIZINI", y("oneri"))):
            os.makedirs(yol)
            p = mock.patch.object(kd, ad, yol)
            p.start()
            self.addCleanup(p.stop)
        self.kayitlar = []

    def kayit(self, kid, kategori="07. Rehber", dosya=True, tema=T1, yz=T1, metin=METIN, ikincil=None, url=None, ad=None):
        ad = ad or kid.replace("-", "_") + "_Belge"
        self.kayitlar.append([kid, kategori, ad, tema, ikincil, url or "https://ornek/" + ad, ad, None])
        if not dosya:
            return
        rel = "07.Rehber/%s.txt" % ad
        yol = os.path.join(self.arsiv, rel)
        os.makedirs(os.path.dirname(yol), exist_ok=True)
        with open(yol, "w", encoding="utf-8") as f:
            f.write(metin)
        self.json(kd.METIN_DIZINI, kid, {"id": kid, "dosya": rel, "mtime": os.path.getmtime(yol), "sayfa": 1,
                                         "karakter": len(metin), "uyari": None, "tablo_sekil": [], "segmentler": [["", metin]]})
        self.json(kd.ONERI_DIZINI, kid, {"model": "m", "ana_tema": yz, "ikincil_temalar": [],
                                         "anahtar_kelimeler": "aşı, uydurmaterim", "ozet": "=1+1"})

    @staticmethod
    def json(dizin, kid, veri):
        with open(os.path.join(dizin, kid + ".json"), "w", encoding="utf-8") as f:
            json.dump(veri, f)

    def dizin_yaz(self):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "VERITABANI"
        for s in [["Başlık"], [], [], BASLIK] + self.kayitlar:
            ws.append(s)
        sz = wb.create_sheet("KATEGORI_SOZLUGU")
        for s in [["x"], [], [], ["a", "b", "c", "d"], [None, None, None, T1], [None, None, None, T2]]:
            sz.append(s)
        wb.save(self.xlsx)

    def uret(self):
        self.dizin_yaz()
        with open(self.xlsx, "rb") as f:
            once = f.read()
        with mock.patch("builtins.print"):
            bulgular, _ = kd.excel_yaz(*kd.kayitlari_oku(self.xlsx), self.cikti, self.arsiv)
        with open(self.xlsx, "rb") as f:
            self.assertEqual(once, f.read())
        ws = openpyxl.load_workbook(self.cikti)["YZ_ONERILERI"]
        bas = [c.value for c in ws[1]]
        return {(b[0], b[1]) for b in bulgular}, [dict(zip(bas, s)) for s in ws.iter_rows(min_row=2, values_only=True)]

    def test_temiz_kayit_onay_bekler(self):
        self.kayit("GNR-0001")
        bulgular, (s,) = self.uret()
        self.assertEqual(bulgular, set())
        self.assertEqual((s["Durum"], s["Ana Dizin Satırı"], s["YZ Kısa Özet"]), ("Onay bekliyor", 5, "=1+1"))
        self.assertEqual(s["Metinde Birebir Bulunmayan YZ Kelimeleri"], "uydurmaterim")
        self.assertEqual(openpyxl.load_workbook(self.cikti)["YZ_ONERILERI"]["O2"].data_type, "s")  # formül değil

    def test_mukerrer_id_onerisi_gosterilmez(self):
        self.kayit("GNR-0002", dosya=False, ad="GNR_0002_Baska")
        self.kayit("GNR-0002")
        bulgular, satirlar = self.uret()
        self.assertIn(("Mükerrer ID", "GNR-0002"), bulgular)
        for s in satirlar:
            self.assertEqual((s["Durum"], s["YZ Ana Tema"]), ("Mükerrer ID", None))

    def test_eksik_tur_tema_url_ve_kayitsiz_dosya(self):
        self.kayit("KAN-0001", "01. Kanun", dosya=False, url="https://ayni")
        self.kayit("GNR-0003", "08. Eylem Planı", yz=T2, ikincil="01. Aile", url="https://ayni")
        with open(os.path.join(self.arsiv, "GNR_0999_Fazla.txt"), "w") as f:
            f.write("x")
        bulgular, satirlar = self.uret()
        self.assertEqual(bulgular, {("Dosya yok", "KAN-0001"), ("Tür uyuşmazlığı", "GNR-0003"), ("Ana tema farkı", "GNR-0003"),
                                    ("Sözlük dışı tema", "GNR-0003"), ("Aynı URL", "KAN-0001"), ("Aynı URL", "GNR-0003"),
                                    ("Kaydı yok", "GNR-0999")})
        self.assertEqual([s["Durum"] for s in satirlar], ["Dosya yok", "Onay bekliyor"])

    def test_bozuk_metin_ve_html_onaya_sunulmaz(self):
        self.kayit("GNR-0004", metin="<html><head></head><body>" + METIN + "</body></html>")
        self.kayit("GNR-0005", metin="%\x03\x1dDo$* 6D÷OÕN KDUHNHW " * 60)
        self.kayit("GNR-0006", metin="The manual of the use of pesticides is for the staff and to be used by all. " * 10)
        self.kayit("GNR-0014", metin="\ufffd" * 900 + METIN)
        self.kayit("GNR-0015", metin="kısa")
        _, satirlar = self.uret()
        self.assertEqual([s["Durum"] for s in satirlar],
                         ["Metin sorunlu", "Metin sorunlu", "Onay bekliyor", "Metin sorunlu", "OCR gerekli"])
        self.assertIn("yabancı dilde", satirlar[2]["Kontrol Notları"])
        # Bozuk/OCR satırlarında eski önbellekten kalan YZ önerileri tabloya yazılmamalı.
        for idx in (0, 1, 3, 4):
            self.assertIsNone(satirlar[idx]["YZ Ana Tema"])
            self.assertIsNone(satirlar[idx]["YZ Kısa Özet"])
        self.assertIn("Versiyon", satirlar[0])
        self.assertIn("Belge Hash", satirlar[0])

    def test_elle_dogrulanan_icerik_hatasi(self):
        self.kayit("GNR-0007")
        with mock.patch.dict(kd.ELLE_DOGRULANAN, {"GNR-0007": (len(METIN), "Yanlış belge")}):
            _, (s,) = self.uret()
        self.assertEqual((s["Durum"], s["YZ Ana Tema"]), ("İçerik uyuşmuyor", None))

    def test_ortusen_belgeler(self):
        uzun = " ".join("sözcük%d" % i for i in range(300))
        self.assertEqual([x[:2] for x in kd.ortusen_belgeler({"A": uzun, "B": uzun + " ek", "C": METIN})], [("A", "B")])

    def test_degisen_arsiv_dosyasi_bildirilir(self):
        self.kayit("GNR-0008")
        os.utime(os.path.join(self.arsiv, "07.Rehber", "GNR_0008_Belge.txt"), (1, 1))
        self.assertIn(("Arşiv farkı", "GNR-0008"), self.uret()[0])

    def test_var_olan_ciktinin_uzerine_yazilmaz(self):
        self.kayit("GNR-0009")
        self.dizin_yaz()
        for cikti in (self.xlsx, self.cikti):
            with open(cikti, "ab"):
                pass
            with self.assertRaises(SystemExit):
                kd.cikti_denetle(self.xlsx, cikti)
            with self.assertRaises(SystemExit):
                kd.excel_yaz(*kd.kayitlari_oku(self.xlsx), cikti)

    def test_html_doc_temizlenir(self):
        ham = "<html><head><style>p{}</style></head><body><!-- x --><p>Tuz&nbsp;Tebliği</p><p>Madde <b>1</b></p></body></html>"
        self.assertEqual(kd.html_temizle(ham), "Tuz Tebliği\nMadde 1")
        self.kayit("GNR-0010", metin=ham)
        self.dizin_yaz()
        with mock.patch("builtins.print"), mock.patch.object(kd.okuyucular, "read_file", return_value=([("", ham)], None)):
            kd.komut_metin(self.arsiv, self.xlsx)
        self.assertEqual(kd._oku(os.path.join(kd.METIN_DIZINI, "GNR-0010.json"))["segmentler"], [["", "Tuz Tebliği\nMadde 1"]])

    def test_oner_yalnizca_istenen_kaydi_yeniler(self):
        for kid in ("GNR-0011", "GNR-0012", "GNR-0013", "GNR-0013"):
            self.kayit(kid)
        self.dizin_yaz()
        cevap = json.dumps({"ana_tema": "02", "ikincil_temalar": [], "anahtar_kelimeler": ["aşı", "izlem"], "ozet": "o"})
        with mock.patch("builtins.print"), mock.patch.object(kd.llm, "chat_json", return_value=cevap) as m:
            kd.komut_oner(self.xlsx, self.cikti, "m", ["GNR-0012", "GNR-0013"])
        self.assertEqual(m.call_count, 1)   # mükerrer ID'ye öneri üretilmez
        oku = lambda k: kd._oku(os.path.join(kd.ONERI_DIZINI, k + ".json"))["ana_tema"]  # noqa: E731
        self.assertEqual((oku("GNR-0011"), oku("GNR-0012")), (T1, T2))


if __name__ == "__main__":
    unittest.main()
