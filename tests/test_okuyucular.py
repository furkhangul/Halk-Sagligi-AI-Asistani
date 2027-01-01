"""PDF tablo, şekil başlığı, görsel metaverisi ve taranmış/OCR sınırları için birim testleri.

Tamamen yerel sentetik PDF örnekleri üretir; mevcut dokumanlar/ veya veri/ arşivine dokunmaz,
ağ erişimi veya sunucu başlatma gerektirmez.

Çalıştırma:  .venv/bin/python3 -m unittest tests/test_okuyucular.py -v
"""
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, NumberObject

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hs import okuyucular  # noqa: E402


def _make_pdf(path, pages_spec):
    """Sentetik PDF üretir.

    pages_spec: her sayfa için bytes (içerik akışı) veya
    {"content": bytes, "images": [(name, w, h), ...], "shared_images": [(name, ref), ...]} sözlüğü.
    """
    writer = PdfWriter()
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
        NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
    })
    font_ref = writer._add_object(font)
    shared_pool = {}

    for spec in pages_spec:
        if isinstance(spec, bytes):
            spec = {"content": spec}
        page = writer.add_blank_page(width=595, height=842)
        resources = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref}),
        })
        xobjs = DictionaryObject()
        for img_name, w, h in spec.get("images", []):
            img = DecodedStreamObject()
            img.update({
                NameObject("/Type"): NameObject("/XObject"),
                NameObject("/Subtype"): NameObject("/Image"),
                NameObject("/Width"): NumberObject(w),
                NameObject("/Height"): NumberObject(h),
                NameObject("/ColorSpace"): NameObject("/DeviceGray"),
                NameObject("/BitsPerComponent"): NumberObject(8),
            })
            img.set_data(b"\x00" * (w * h))
            xobjs[NameObject("/" + img_name)] = writer._add_object(img)
        for img_name, key, w, h in spec.get("shared_images", []):
            if key not in shared_pool:
                img = DecodedStreamObject()
                img.update({
                    NameObject("/Type"): NameObject("/XObject"),
                    NameObject("/Subtype"): NameObject("/Image"),
                    NameObject("/Width"): NumberObject(w),
                    NameObject("/Height"): NumberObject(h),
                    NameObject("/ColorSpace"): NameObject("/DeviceGray"),
                    NameObject("/BitsPerComponent"): NumberObject(8),
                })
                img.set_data(b"\x00" * (w * h))
                shared_pool[key] = writer._add_object(img)
            xobjs[NameObject("/" + img_name)] = shared_pool[key]
        if xobjs:
            resources[NameObject("/XObject")] = xobjs
        page[NameObject("/Resources")] = resources
        stream = DecodedStreamObject()
        stream.set_data(spec.get("content", b""))
        page[NameObject("/Contents")] = writer._add_object(stream)

    with open(path, "wb") as f:
        writer.write(f)
    return path


def tek_bosluk(text):
    return re.sub(r"[ \t]+", " ", text)


class HamMetin:
    def assertHam(self, text):
        """Sayfada düzen notu var ve hiçbir satırda uydurulmuş tablo ilişkisi yok."""
        self.assertIn("[Düzen notu:", text)
        for satir in text.split("\n"):
            if not satir.startswith("[Düzen notu:"):
                self.assertNotIn(" | ", satir)
                self.assertNotRegex(satir, r"\w: [^;]+; \w[^;]*: ")


class PdfOkuyucuTest(HamMetin, unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def _path(self, name):
        return os.path.join(self.tmp.name, name)

    def test_bordered_table_with_context_and_empty_cell(self):
        content = b"""
        BT /F1 11 Tf 50 795 Td (Asagida ulusal asilama programinin ozeti verilmistir.) Tj ET
        BT /F1 11 Tf 50 772 Td (Tablo 1: Cocukluk Cagi Asi Takvimi) Tj ET
        50 690 450 70 re S
        50 740 m 500 740 l S
        50 715 m 500 715 l S
        200 690 m 200 760 l S
        350 690 m 350 760 l S
        BT /F1 10 Tf 55 746 Td (Asi) Tj ET
        BT /F1 10 Tf 205 746 Td (Zaman) Tj ET
        BT /F1 10 Tf 355 746 Td (Doz) Tj ET
        BT /F1 10 Tf 55 723 Td (KKK) Tj ET
        BT /F1 10 Tf 205 723 Td (12. ay) Tj ET
        BT /F1 10 Tf 355 723 Td (2) Tj ET
        BT /F1 10 Tf 55 698 Td (HepB) Tj ET
        BT /F1 10 Tf 355 698 Td (3) Tj ET
        BT /F1 11 Tf 50 650 Td (Tum asilar aile sagligi merkezlerinde ucretsiz uygulanir.) Tj ET
        """
        pdf = _make_pdf(self._path("kenarlikli.pdf"), [content])
        segs, warn = okuyucular.read_pdf(pdf)
        self.assertIsNone(warn)
        self.assertEqual(len(segs), 1)
        loc, text = segs[0]
        self.assertEqual(loc, "s. 1")
        self.assertIn("Tablo 1: Cocukluk Cagi Asi Takvimi", text)
        self.assertIn("Asi | Zaman | Doz", text)
        self.assertIn("KKK | 12. ay | 2", text)
        # Boş orta hücre nedeniyle Doz değeri Zaman sütununa kaymamalı
        self.assertIn("HepB | (boş) | 3", text)
        self.assertNotIn("HepB | 3", text)
        # Okuma sırası: giriş -> başlık -> tablo -> sonuç
        p_in = text.index("ulusal asilama programinin")
        p_cap = text.index("Tablo 1: Cocukluk Cagi Asi Takvimi")
        p_tbl = text.index("Asi | Zaman | Doz")
        p_out = text.index("aile sagligi merkezlerinde")
        self.assertTrue(p_in < p_cap < p_tbl < p_out)

    def test_bordered_table_thin_filled_rules_multiline_and_tight_padding(self):
        content = b"""
        50 760 450 0.75 re f
        50 740 450 0.75 re f
        50 700 450 0.75 re f
        50 680 450 0.75 re f
        50 680 0.75 80 re f
        200 680 0.75 80 re f
        360 680 0.75 80 re f
        500 680 0.75 80 re f
        BT /F1 10 Tf 55 746 Td (Hastalik) Tj ET
        BT /F1 10 Tf 201 746 Td (Belirti) Tj ET
        BT /F1 10 Tf 361 746 Td (Onlem) Tj ET
        BT /F1 10 Tf 55 726 Td (Kuduz) Tj ET
        BT /F1 10 Tf 201 726 Td (Hayvan isirigi ve) Tj ET
        BT /F1 10 Tf 201 712 Td (tirmalama riski) Tj ET
        BT /F1 10 Tf 361 726 Td (Bol su ve sabunla) Tj ET
        BT /F1 10 Tf 361 712 Td (15 dk yika) Tj ET
        BT /F1 10 Tf 55 686 Td (Tetanoz) Tj ET
        BT /F1 10 Tf 201 686 Td (Kirli yara) Tj ET
        BT /F1 10 Tf 361 686 Td (Asi kontrolu) Tj ET
        """
        pdf = _make_pdf(self._path("ince_dolgu.pdf"), [content])
        segs, warn = okuyucular.read_pdf(pdf)
        self.assertIsNone(warn)
        text = segs[0][1]
        self.assertIn("Hastalik | Belirti | Onlem", text)
        self.assertIn(
            "Kuduz | Hayvan isirigi ve tirmalama riski | Bol su ve sabunla 15 dk yika",
            text,
        )
        self.assertIn("Tetanoz | Kirli yara | Asi kontrolu", text)

    def test_bordered_table_flipped_ctm_and_clipping_rect_ignored(self):
        # Chrome/PDFKit benzeri ters Y ekseni + sayfa kırpma dikdörtgeni (W n)
        content = b"""
        0 0 595 842 re W n
        q
        1 0 0 -1 0 842 cm
        50 80 450 60 re S
        50 100 m 500 100 l S
        50 120 m 500 120 l S
        250 80 m 250 140 l S
        BT /F1 10 Tf 1 0 0 -1 56 94 Tm (Parametre) Tj ET
        BT /F1 10 Tf 1 0 0 -1 256 94 Tm (Sinir Deger) Tj ET
        BT /F1 10 Tf 1 0 0 -1 56 114 Tm (Tuz) Tj ET
        BT /F1 10 Tf 1 0 0 -1 256 114 Tm (5 gram/gun) Tj ET
        BT /F1 10 Tf 1 0 0 -1 56 134 Tm (Seker) Tj ET
        BT /F1 10 Tf 1 0 0 -1 256 134 Tm (Yuzde 10 alti) Tj ET
        Q
        """
        pdf = _make_pdf(self._path("ters_ctm.pdf"), [content])
        segs, warn = okuyucular.read_pdf(pdf)
        self.assertIsNone(warn)
        text = segs[0][1]
        self.assertIn("Parametre | Sinir Deger", text)
        self.assertIn("Tuz | 5 gram/gun", text)
        self.assertIn("Seker | Yuzde 10 alti", text)

    def test_bordered_table_spanned_title_row(self):
        # Satır 0 tüm sütunları kapsıyor (dikey çizgi yok), satır 1 sütun başlıkları
        content = b"""
        50 680 450 80 re S
        50 740 m 500 740 l S
        50 720 m 500 720 l S
        50 700 m 500 700 l S
        200 680 m 200 740 l S
        350 680 m 350 740 l S
        BT /F1 10 Tf 180 746 Td (Kanser Tarama Ozeti) Tj ET
        BT /F1 10 Tf 55 726 Td (Tur) Tj ET
        BT /F1 10 Tf 205 726 Td (Yas) Tj ET
        BT /F1 10 Tf 355 726 Td (Sikligi) Tj ET
        BT /F1 10 Tf 55 706 Td (Meme) Tj ET
        BT /F1 10 Tf 205 706 Td (40-69) Tj ET
        BT /F1 10 Tf 355 706 Td (2 yil) Tj ET
        BT /F1 10 Tf 55 686 Td (Serviks) Tj ET
        BT /F1 10 Tf 205 686 Td (30-65) Tj ET
        BT /F1 10 Tf 355 686 Td (5 yil) Tj ET
        """
        pdf = _make_pdf(self._path("birlestirilmis_baslik.pdf"), [content])
        segs, warn = okuyucular.read_pdf(pdf)
        self.assertIsNone(warn)
        text = segs[0][1]
        self.assertIn("Kanser Tarama Ozeti", text)
        self.assertIn("Tur | Yas | Sikligi", text)
        self.assertIn("Meme | 40-69 | 2 yil", text)
        self.assertIn("Serviks | 30-65 | 5 yil", text)

    def test_borderless_booktabs_table_with_empty_cell_and_wrap(self):
        content = b"""
        BT /F1 11 Tf 50 795 Td (Ulusal tarama rehberi asagidaki gibi uygulanir.) Tj ET
        BT /F1 11 Tf 50 770 Td (Tablo 2: Ulusal Tarama Programlari) Tj ET
        50 760 m 540 760 l S
        50 740 m 540 740 l S
        50 660 m 540 660 l S
        BT /F1 10 Tf 55 746 Td (Tarama) Tj 170 0 Td (Yas Grubu) Tj 160 0 Td (Aralik) Tj ET
        BT /F1 10 Tf 55 724 Td (Meme Kanseri) Tj 170 0 Td (40-69 yas) Tj 160 0 Td (2 yilda bir) Tj ET
        BT /F1 10 Tf 55 704 Td (Serviks Kanseri) Tj 170 0 Td (30-65 yas) Tj 160 0 Td (5 yilda bir) Tj ET
        BT /F1 10 Tf 225 690 Td (kadinlarda) Tj ET
        BT /F1 10 Tf 55 670 Td (Kolorektal) Tj 330 0 Td (2 yilda bir) Tj ET
        BT /F1 11 Tf 50 630 Td (Taramalar KETEM merkezlerinde ucretsizdir.) Tj ET
        """
        pdf = _make_pdf(self._path("kenarliksiz.pdf"), [content])
        segs, warn = okuyucular.read_pdf(pdf)
        self.assertIsNone(warn)
        text = segs[0][1]
        self.assertIn("Tablo 2: Ulusal Tarama Programlari", text)
        # Hücre çizgisi yok: satırlar ham kalır, not konur, başlık-değer ilişkisi kurulmaz
        self.assertHam(text)
        for satir in ("Tarama Yas Grubu Aralik", "Meme Kanseri 40-69 yas 2 yilda bir",
                      "Serviks Kanseri 30-65 yas 5 yilda bir", "kadinlarda", "Kolorektal 2 yilda bir"):
            self.assertIn(satir, tek_bosluk(text))
        self.assertNotIn("Yas Grubu: 2 yilda bir", text)
        self.assertIn("Taramalar KETEM merkezlerinde ucretsizdir.", text)

    def test_single_bt_bordered_table_falls_back_to_layout(self):
        # Tek BT...ET bloğunda Tm ile yazılmış kenarlıklı tablo layout kipinden doğru ayrışmalı
        content = b"""
        50 690 450 70 re S
        50 740 m 500 740 l S
        50 715 m 500 715 l S
        210 690 m 210 760 l S
        360 690 m 360 760 l S
        BT /F1 10 Tf
          1 0 0 1 55 746 Tm (Madde) Tj
          1 0 0 1 215 746 Tm (Limit) Tj
          1 0 0 1 365 746 Tm (Birim) Tj
          1 0 0 1 55 723 Tm (Klor) Tj
          1 0 0 1 215 723 Tm (0.2-0.5) Tj
          1 0 0 1 365 723 Tm (mg/L) Tj
          1 0 0 1 55 698 Tm (Nitrat) Tj
          1 0 0 1 215 698 Tm (50) Tj
          1 0 0 1 365 698 Tm (mg/L) Tj
        ET
        """
        pdf = _make_pdf(self._path("tek_bt.pdf"), [content])
        segs, warn = okuyucular.read_pdf(pdf)
        self.assertIsNone(warn)
        text = segs[0][1]
        self.assertIn("Madde | Limit | Birim", text)
        self.assertIn("Klor | 0.2-0.5 | mg/L", text)
        self.assertIn("Nitrat | 50 | mg/L", text)

    def test_two_column_prose_and_toc_not_misclassified(self):
        prose_2col = b"""
        BT /F1 10 Tf
          50 760 Td (Halk sagligi hizmetleri toplumun genelini) Tj 260 0 Td (Koruyucu hekimlik calismalari birinci basamak) Tj
          -260 -16 Td (kapsayan onleyici uygulamalardan olusur ve) Tj 260 0 Td (kurumlarda ucretsiz olarak yurutulmektedir ve) Tj
          -260 -16 Td (surekli epidemiyolojik izlem gerektirir.) Tj 260 0 Td (erken tani surecini guclendirmektedir.) Tj
        ET
        """
        toc_page = b"""
        BT /F1 10 Tf
          50 760 Td (Icindekiler) Tj
          0 -20 Td (1. Giris .............................. 3) Tj
          0 -16 Td (2. Asilama ............................ 8) Tj
          0 -16 Td (3. Taramalar .......................... 15) Tj
        ET
        """
        pdf = _make_pdf(self._path("iki_sutun_ve_icindekiler.pdf"), [prose_2col, toc_page])
        segs, warn = okuyucular.read_pdf(pdf)
        self.assertIsNone(warn)
        self.assertEqual([loc for loc, _ in segs], ["s. 1", "s. 2"])
        # İki sütunlu düz metin sahte tablo başlığı (" | ") yapılmamalı
        self.assertNotIn(" | ", segs[0][1])
        self.assertIn("epidemiyolojik izlem", segs[0][1])
        self.assertIn("erken tani surecini", segs[0][1])
        self.assertNotIn(" | ", segs[1][1])
        self.assertIn("2. Asilama", segs[1][1])

    def test_multipage_repeated_headers_and_multiple_tables_preserve_loc(self):
        distinct_bodies = {
            1: "Birinci bolumde bulasici hastaliklardan korunma ve el hijyeni ilkeleri ele alinir.",
            3: "Ucuncu bolumde icme suyu guvenligi ve klorlama izlem standartlari anlatilir.",
            4: "Dorduncu bolumde anne ve cocuk sagligi izlem takvimi ayri ayri ozetlenir.",
            5: "Besinci bolumde afet donemlerinde halk sagligi onlemleri ve surveylans aciklanir.",
        }
        pages = []
        for pno in range(1, 6):
            header = f"BT /F1 9 Tf 50 810 Td (T.C. Saglik Rehberi - Sayfa {pno}) Tj ET\n".encode("ascii")
            footer = f"BT /F1 9 Tf 50 30 Td (Sayfa {pno}) Tj ET\n".encode("ascii")
            if pno == 2:
                body = b"""
                BT /F1 11 Tf 50 760 Td (Bolum 2: Iki ayri tablo ornegi.) Tj ET
                50 690 400 50 re S
                50 715 m 450 715 l S
                250 690 m 250 740 l S
                BT /F1 10 Tf 55 723 Td (Etken) Tj ET
                BT /F1 10 Tf 255 723 Td (Kulucka) Tj ET
                BT /F1 10 Tf 55 698 Td (Kizamik) Tj ET
                BT /F1 10 Tf 255 698 Td (10-14 gun) Tj ET
                BT /F1 11 Tf 50 640 Td (Iki tablo arasindaki aciklama paragrafidir.) Tj ET
                50 560 400 50 re S
                50 585 m 450 585 l S
                250 560 m 250 610 l S
                BT /F1 10 Tf 55 593 Td (Test) Tj ET
                BT /F1 10 Tf 255 593 Td (Hedef) Tj ET
                BT /F1 10 Tf 55 568 Td (GGK) Tj ET
                BT /F1 10 Tf 255 568 Td (50-70 yas) Tj ET
                """
            else:
                body = (
                    f"BT /F1 11 Tf 50 740 Td ({distinct_bodies[pno]}) Tj ET\n"
                ).encode("ascii")
            pages.append(header + body + footer)

        pdf = _make_pdf(self._path("cok_sayfali.pdf"), pages)
        segs, warn = okuyucular.read_pdf(pdf)
        self.assertIsNone(warn)
        # Geriye uyumluluk: loc daima "s. N" ve int(loc[3:]) ile çözülebilir olmalı
        self.assertEqual([loc for loc, _ in segs], ["s. 1", "s. 2", "s. 3", "s. 4", "s. 5"])
        self.assertEqual(int(segs[-1][0][3:]), 5)
        for pno, (_, txt) in enumerate(segs, 1):
            # Metin taşıyan satır korunur (üst bilgi olduğu kanıtlanamaz), yalın "Sayfa N" temizlenir
            self.assertIn(f"T.C. Saglik Rehberi - Sayfa {pno}", txt.splitlines())
            self.assertNotIn(f"Sayfa {pno}", txt.splitlines())
        p2 = segs[1][1]
        self.assertIn("Kizamik | 10-14 gun", p2)
        self.assertIn("Iki tablo arasindaki aciklama paragrafidir.", p2)
        self.assertIn("GGK | 50-70 yas", p2)
        self.assertLess(p2.index("Kizamik"), p2.index("Iki tablo arasindaki"))
        self.assertLess(p2.index("Iki tablo arasindaki"), p2.index("GGK"))

    def test_legacy_turkish_encoding_in_pdf_table(self):
        # Windows-1254 -> 1252 karışıklığı: ý->ı, ð->ğ, þ->ş
        row_bytes = (
            b"50 690 420 50 re S 50 715 m 470 715 l S 250 690 m 250 740 l S\n"
            b"BT /F1 10 Tf 55 723 Td (A\xfe\xfd) Tj ET\n"
            b"BT /F1 10 Tf 255 723 Td (Sa\xf0l\xfdk Kurumu) Tj ET\n"
            b"BT /F1 10 Tf 55 698 Td (K\xfdzam\xfdk) Tj ET\n"
            b"BT /F1 10 Tf 255 698 Td (Aile Hekimli\xf0i) Tj ET\n"
        )
        pdf = _make_pdf(self._path("turkce_kodlama.pdf"), [row_bytes])
        segs, warn = okuyucular.read_pdf(pdf)
        self.assertIsNone(warn)
        text = segs[0][1]
        self.assertIn("Aşı | Sağlık Kurumu", text)
        self.assertIn("Kızamık | Aile Hekimliği", text)

    def test_figure_caption_embedded_image_and_repeated_logo_filtering(self):
        # 5 sayfalık belgede her sayfada tekrar eden logo var; yalnızca 2. ve 3. sayfada gerçek şekil var
        text_pages = {
            1: "Birinci sayfa: giris ve halk sagligi amaclari hakkinda genel bilgilendirme.",
            4: "Dorduncu sayfa: kronik hastaliklardan korunma ve beslenme onerileri yer alir.",
            5: "Besinci sayfa: cevre sagligi ve temiz icme suyu temini kurallari aciklanir.",
        }
        pages = []
        for pno in range(1, 6):
            spec = {"shared_images": [("Logo", "logo_key", 140, 100)]}
            if pno == 2:
                spec["images"] = [("Fig1", 320, 220)]
                spec["content"] = b"""
                BT /F1 11 Tf 50 760 Td (Kuduz temas siniflamasi asagidaki semada ozetlenmistir.) Tj ET
                BT /F1 11 Tf 50 735 Td (Sekil 1: Kuduz Riskli Temas Akis Semasi) Tj ET
                """
            elif pno == 3:
                # Yalnızca kısa şekil başlığı (<20 karakter) + gömülü görsel: sayfa sessizce düşmemeli
                spec["images"] = [("Fig2", 300, 200)]
                spec["content"] = b"BT /F1 11 Tf 50 735 Td (Sekil 2: Akis) Tj ET"
            else:
                spec["content"] = f"BT /F1 11 Tf 50 760 Td ({text_pages[pno]}) Tj ET".encode("ascii")
            pages.append(spec)

        pdf = _make_pdf(self._path("sekilli.pdf"), pages)
        segs, warn = okuyucular.read_pdf(pdf)
        self.assertIsNone(warn)
        by_loc = dict(segs)
        # Tekrarlanan kurum logosu normal metin sayfalarında sahte görsel notu üretmemeli
        self.assertNotIn("Görsel/şekil notu", by_loc["s. 1"])
        self.assertNotIn("Görsel/şekil notu", by_loc["s. 4"])
        self.assertNotIn("Görsel/şekil notu", by_loc["s. 5"])
        # Gerçek şekil içeren sayfalarda başlık korunur ve uydurma olmadan görsel notu eklenir
        self.assertIn("Sekil 1: Kuduz Riskli Temas Akis Semasi", by_loc["s. 2"])
        self.assertIn("Görsel/şekil notu", by_loc["s. 2"])
        self.assertIn("s. 3", by_loc)
        self.assertIn("Sekil 2: Akis", by_loc["s. 3"])
        self.assertIn("Görsel/şekil notu", by_loc["s. 3"])

    def test_scanned_pdf_and_ocr_limitations(self):
        # Tamamen taranmış (metin katmansız) 2 sayfalık sentetik PDF
        scanned_pages = [
            {"content": b"", "images": [("Scan1", 600, 800)]},
            {"content": b"", "images": [("Scan2", 600, 800)]},
        ]
        pdf = _make_pdf(self._path("taranmis.pdf"), scanned_pages)

        # 1) strict_limits=True (kullanıcı yüklemesi): OCR çalıştırılmaz, sınır açıkça belirtilir
        segs_strict, warn_strict = okuyucular.read_pdf(pdf, strict_limits=True)
        self.assertEqual(segs_strict, [])
        self.assertTrue(warn_strict.startswith("Metin okunamadı:"))
        self.assertIn("OCR uygulanmaz", warn_strict)

        # 2) Admin yüklemesi ancak OCR aracı yok/başarısız: uydurma yapılmaz, uyarı verilir
        with mock.patch.object(okuyucular, "_ocr_pdf", return_value=None):
            segs_no_ocr, warn_no_ocr = okuyucular.read_pdf(pdf, strict_limits=False)
        self.assertEqual(segs_no_ocr, [])
        self.assertTrue(warn_no_ocr.startswith("Metin okunamadı:"))
        self.assertIn("OCR gerekir", warn_no_ocr)

        # 3) Admin yüklemesi + OCR çıktısı var: OCR sınırları açıkça uyarılır, sahte tablo uydurulmaz
        ocr_mock = (["Tablo 1: Taranmis Tablo\nKKK  12. ay  2 doz", "Taranmis ikinci sayfa metni yeterli uzunlukta."], 2)
        with mock.patch.object(okuyucular, "_ocr_pdf", return_value=ocr_mock):
            segs_ocr, warn_ocr = okuyucular.read_pdf(pdf, strict_limits=False)
        self.assertEqual([loc for loc, _ in segs_ocr], ["s. 1", "s. 2"])
        self.assertIn("Tablo 1: Taranmis Tablo", segs_ocr[0][1])
        self.assertIn("OCR ile okundu", warn_ocr)
        self.assertIn("tablo sütun düzeni", warn_ocr)

    def test_mixed_pdf_with_single_unextractable_visual_page_warns(self):
        # 5 sayfadan yalnızca 3. sayfa metinsiz tam sayfa görsel (1/5 <= %30 olsa da sessizce kaybolmamalı)
        bodies = {
            1: "Birinci sayfa: bagisiklama hedefleri ve ulusal kapsayicilik oranlari.",
            2: "Ikinci sayfa: soguk zincir yonetimi ve sicaklik izlem kayitlari.",
            4: "Dorduncu sayfa: asi sonrasi istenmeyen etki bildirim surecleri.",
            5: "Besinci sayfa: saha ekiplerinin kontrol listesi ve referans kaynaklar.",
        }
        pages = []
        for pno in range(1, 6):
            if pno == 3:
                pages.append({"content": b"", "images": [("FullChart", 500, 700)]})
            else:
                pages.append(f"BT /F1 11 Tf 50 750 Td ({bodies[pno]}) Tj ET".encode("ascii"))
        pdf = _make_pdf(self._path("karma.pdf"), pages)
        segs, warn = okuyucular.read_pdf(pdf, strict_limits=True)
        self.assertEqual([loc for loc, _ in segs], ["s. 1", "s. 2", "s. 4", "s. 5"])
        self.assertIsNotNone(warn)
        self.assertIn("s. 3", warn)

    def test_multipage_repeating_table_header_not_stripped(self):
        # 4 sayfada da üstte tekrarlayan tablo başlığı ("Asi | Doz") sayfa üst bilgisi sanılıp silinmemeli
        rows_by_page = [("KKK", "2"), ("HepB", "3"), ("DaBT", "4"), ("KPA", "3")]
        pages = []
        for asi, doz in rows_by_page:
            pages.append(f"""
            50 700 400 50 re S
            50 725 m 450 725 l S
            250 700 m 250 750 l S
            BT /F1 10 Tf 55 733 Td (Asi) Tj ET
            BT /F1 10 Tf 255 733 Td (Doz) Tj ET
            BT /F1 10 Tf 55 708 Td ({asi}) Tj ET
            BT /F1 10 Tf 255 708 Td ({doz}) Tj ET
            """.encode("ascii"))
        pdf = _make_pdf(self._path("tekrarli_tablo.pdf"), pages)
        segs, warn = okuyucular.read_pdf(pdf)
        self.assertIsNone(warn)
        self.assertEqual(len(segs), 4)
        for (_, text), (asi, doz) in zip(segs, rows_by_page):
            self.assertIn("Asi | Doz", text)
            self.assertIn(f"{asi} | {doz}", text)

        # Kenarlıksız çok sayfalı tabloda da ilk satırdaki tekrarlı sütun başlığı silinmemeli
        borderless_pages = [
            f"""
            BT /F1 10 Tf 55 780 Td (Asi) Tj 180 0 Td (Doz) Tj ET
            BT /F1 10 Tf 55 760 Td ({asi}) Tj 180 0 Td ({doz}) Tj ET
            """.encode("ascii")
            for asi, doz in rows_by_page
        ]
        pdf_bl = _make_pdf(self._path("tekrarli_kenarliksiz_tablo.pdf"), borderless_pages)
        segs_bl, warn_bl = okuyucular.read_pdf(pdf_bl)
        self.assertIsNone(warn_bl)
        self.assertEqual(len(segs_bl), 4)
        for (_, text), (asi, doz) in zip(segs_bl, rows_by_page):
            self.assertHam(text)
            self.assertEqual(tek_bosluk(text).split("\n")[1:], ["Asi Doz", f"{asi} {doz}"])

    def test_dense_vector_chart_grid_does_not_hang_or_corrupt_text(self):
        # 50x50 yoğun çizgili grafik/harita ızgarası tablo sanılmamalı, sayfadaki metin korunmalı
        lines = []
        for i in range(50):
            x = 50 + i * 8
            y = 300 + i * 8
            lines.append(f"{x} 300 m {x} 692 l S")
            lines.append(f"50 {y} m 442 {y} l S")
        lines.append("BT /F1 11 Tf 50 760 Td (Grafik 1: Yillara Gore Asi Kapsayicilik Orani) Tj ET")
        lines.append("BT /F1 10 Tf 50 260 Td (Veriler yillik il saglik istatistiklerinden derlenmistir.) Tj ET")
        pdf = _make_pdf(self._path("yogun_grafik.pdf"), ["\n".join(lines).encode("ascii")])
        segs, warn = okuyucular.read_pdf(pdf)
        self.assertIsNone(warn)
        self.assertEqual(len(segs), 1)
        self.assertIn("Grafik 1: Yillara Gore Asi Kapsayicilik Orani", segs[0][1])
        self.assertIn("il saglik istatistiklerinden", segs[0][1])

    def test_numbered_similar_body_preserved_while_running_header_footer_stripped(self):
        # Regresyon: sayfa/madde numarası değişen benzer gövde satırları üst/alt bilgi sanılıp kaybolmamalı;
        # yalnızca açık sayfalama işaretleri kenarlardan temizlenmeli, gövde ortasındaki ifadeler korunmalı.
        pages = []
        for pno in range(1, 6):
            header = f"BT /F1 9 Tf 50 810 Td (T.C. Saglik Rehberi - Sayfa {pno}) Tj ET\n".encode("ascii")
            body = (
                f"BT /F1 11 Tf 50 740 Td (Sayfa {pno} icerigi: halk sagligi calismalari kapsamli bir yaklasim gerektirir.) Tj ET\n"
            ).encode("ascii")
            # 3. sayfanın gövde ortasında sayfa numaralı ifade geçiyor; gövdedeki korunmalı
            extra = (
                b"BT /F1 11 Tf 50 680 Td (T.C. Saglik Rehberi - Sayfa 3) Tj ET\n"
                b"BT /F1 11 Tf 50 650 Td (Bu bolumde kurumsal standartlar uygulanir.) Tj ET\n"
                if pno == 3 else b""
            )
            footer = f"BT /F1 9 Tf 50 30 Td (Sayfa {pno}) Tj ET\n".encode("ascii")
            pages.append(header + body + extra + footer)

        pdf = _make_pdf(self._path("regresyon_numarali_govde.pdf"), pages)
        segs, warn = okuyucular.read_pdf(pdf)
        self.assertIsNone(warn)
        self.assertEqual([loc for loc, _ in segs], ["s. 1", "s. 2", "s. 3", "s. 4", "s. 5"])
        for pno, (_, text) in enumerate(segs, 1):
            self.assertIn(f"Sayfa {pno} icerigi: halk sagligi calismalari", text)
            # Altbilgi ("Sayfa N") temizlenmiş olmalı (satır olarak kalmamalı)
            self.assertNotIn(f"Sayfa {pno}", [l.strip() for l in text.splitlines()])
            self.assertEqual(text.count(f"T.C. Saglik Rehberi - Sayfa {pno}"), 2 if pno == 3 else 1)
        # 3. sayfadaki gövde içi satır korunmuş olmalı
        self.assertIn("T.C. Saglik Rehberi - Sayfa 3", segs[2][1])

    def test_repeated_short_body_headings_at_edges_preserved(self):
        # Bağımsız regresyon: 5 sayfada da ilk ve son satırda tekrarlanan kısa, noktasız gerçek gövde
        # başlıkları (tablo/liste dışı) belirsizlik nedeniyle silinmemeli; yalnızca açık "Sayfa N" kaldırılmalı.
        bodies = {
            1: "Ilk sayfada kizamik supheli olgu tanimi ve laboratuvar bildirim sureci anlatilir.",
            2: "Ikinci sayfada temasli takibi ve bagisiklama durumu sorgulamasi detaylandirilir.",
            3: "Ucuncu sayfada salgin inceleme ekibinin saha gorevleri ve kayit formu ozetlenir.",
            4: "Dorduncu sayfada izolasyon suresi ve okul ortaminda alinacak onlemler aciklanir.",
            5: "Besinci sayfada il saglik mudurlugu haftalik raporlama adimlari belirtilir.",
        }
        pages = []
        for pno in range(1, 6):
            pages.append(
                f"BT /F1 11 Tf 50 790 Td (Klinik Bulgular) Tj ET\n"
                f"BT /F1 10 Tf 50 740 Td ({bodies[pno]}) Tj ET\n"
                f"BT /F1 10 Tf 50 680 Td (Izlem Notu) Tj ET\n"
                f"BT /F1 9 Tf 50 30 Td (Sayfa {pno}) Tj ET\n".encode("ascii")
            )
        pdf = _make_pdf(self._path("kisa_tekrarli_govde_basliklari.pdf"), pages)
        segs, warn = okuyucular.read_pdf(pdf)
        self.assertIsNone(warn)
        self.assertEqual([loc for loc, _ in segs], ["s. 1", "s. 2", "s. 3", "s. 4", "s. 5"])
        for pno, (_, text) in enumerate(segs, 1):
            lines = [l.strip() for l in text.splitlines()]
            self.assertIn("Klinik Bulgular", text)
            self.assertIn("Izlem Notu", text)
            self.assertIn(bodies[pno], text)
            self.assertNotIn(f"Sayfa {pno}", lines)

        # Sayfa numarası olmadan yalnızca ilk ve son satırda kısa tekrarlı gövde başlığı bulunan 4 sayfa
        pages_no_num = [
            (
                f"BT /F1 11 Tf 50 790 Td (Klinik Bulgular) Tj ET\n"
                f"BT /F1 10 Tf 50 740 Td ({bodies[pno]}) Tj ET\n"
                f"BT /F1 10 Tf 50 80 Td (Kaynak Notu) Tj ET\n"
            ).encode("ascii")
            for pno in range(1, 5)
        ]
        pdf_no_num = _make_pdf(self._path("kisa_baslik_kenar_koruma.pdf"), pages_no_num)
        segs2, warn2 = okuyucular.read_pdf(pdf_no_num)
        self.assertIsNone(warn2)
        self.assertEqual([loc for loc, _ in segs2], ["s. 1", "s. 2", "s. 3", "s. 4"])
        for pno, (_, text) in enumerate(segs2, 1):
            self.assertIn("Klinik Bulgular", text)
            self.assertIn("Kaynak Notu", text)
            self.assertIn(bodies[pno], text)

        # "Asama - 1..4" gibi tireli bölüm/doz başlıkları sayfa numarası sanılıp silinmemeli
        stage_pages = [
            (
                f"BT /F1 11 Tf 50 790 Td (Asama - {pno}) Tj ET\n"
                f"BT /F1 10 Tf 50 740 Td ({bodies[pno]}) Tj ET\n"
            ).encode("ascii")
            for pno in range(1, 5)
        ]
        pdf_stage = _make_pdf(self._path("asama_basliklari.pdf"), stage_pages)
        segs3, warn3 = okuyucular.read_pdf(pdf_stage)
        self.assertIsNone(warn3)
        for pno, (_, text) in enumerate(segs3, 1):
            self.assertIn(f"Asama - {pno}", text)

    def test_single_line_numbered_pages_and_running_page_header_and_captions(self):
        # 1) Başlıksız/altbilgisiz tek satırlı madde sayfaları (yalnızca madde no değişiyor) silinmemeli
        sparse_pages = [
            f"BT /F1 11 Tf 50 750 Td (Madde {i}: Aile sagligi merkezinde aylik izlem kaydi tutulur.) Tj ET".encode("ascii")
            for i in range(1, 6)
        ]
        pdf_sparse = _make_pdf(self._path("tek_satir_maddeler.pdf"), sparse_pages)
        segs_s, warn_s = okuyucular.read_pdf(pdf_sparse)
        self.assertIsNone(warn_s)
        self.assertEqual([loc for loc, _ in segs_s], ["s. 1", "s. 2", "s. 3", "s. 4", "s. 5"])
        for i, (_, txt) in enumerate(segs_s, 1):
            self.assertIn(f"Madde {i}: Aile sagligi merkezinde", txt)

        # 2) Sayfa numaralı akan üst başlık ("Halk Sagligi Rehberi - Sayfa N") temizlenirken,
        #    numarası değişen Tablo başlıkları ve kenarlıksız tekrarlı tablo sütun başlıkları korunmalı
        rows = [("KKK", "2"), ("HepB", "3"), ("DaBT", "4"), ("KPA", "3")]
        pages = []
        for idx, (asi, doz) in enumerate(rows, 1):
            pages.append(f"""
            BT /F1 9 Tf 50 810 Td (Halk Sagligi Rehberi - Sayfa {idx}) Tj ET
            BT /F1 11 Tf 50 770 Td (Tablo {idx}: Yillik asilama ozeti) Tj ET
            BT /F1 10 Tf 55 740 Td (Asi) Tj 180 0 Td (Doz) Tj ET
            BT /F1 10 Tf 55 720 Td ({asi}) Tj 180 0 Td ({doz}) Tj ET
            """.encode("ascii"))
        pdf_cap = _make_pdf(self._path("akan_baslik_ve_tablo_basliklari.pdf"), pages)
        segs_c, warn_c = okuyucular.read_pdf(pdf_cap)
        self.assertIsNone(warn_c)
        self.assertEqual(len(segs_c), 4)
        for idx, ((_, txt), (asi, doz)) in enumerate(zip(segs_c, rows), 1):
            self.assertIn(f"Halk Sagligi Rehberi - Sayfa {idx}", txt.splitlines())
            self.assertIn(f"Tablo {idx}: Yillik asilama ozeti", txt)
            self.assertHam(txt)
            self.assertEqual(tek_bosluk(txt).split("\n")[-2:], ["Asi Doz", f"{asi} {doz}"])

    def test_ocr_path_preserves_numbered_body_and_strips_running_edges(self):
        # OCR yolunda da açık sayfalama alt/üst işareti temizlenir; düz kısa başlık ve numaralı gövde korunur
        dummy_pdf = _make_pdf(self._path("ocr_regresyon.pdf"), [{"content": b"", "images": [("S1", 400, 500)]}])
        ocr_pages = [
            f"Klinik Bulgular\nSayfa {i}: kurum rehberi metin bolumu burada yer alir.\nSayfa {i} / 4"
            for i in range(1, 5)
        ]
        with mock.patch.object(okuyucular, "_ocr_pdf", return_value=(ocr_pages, 4)):
            segs, warn = okuyucular.read_pdf(dummy_pdf, strict_limits=False)
        self.assertEqual([loc for loc, _ in segs], ["s. 1", "s. 2", "s. 3", "s. 4"])
        for i, (_, txt) in enumerate(segs, 1):
            self.assertIn("Klinik Bulgular", txt)
            self.assertNotIn(f"Sayfa {i} / 4", txt)
            self.assertIn(f"Sayfa {i}: kurum rehberi metin bolumu", txt)
        self.assertIn("OCR ile okundu", warn)

    def test_table_lines_backward_compatibility(self):
        self.assertEqual(okuyucular.table_lines([]), [])
        self.assertEqual(okuyucular.table_lines([["Tek", "Satir"]]), ["Tek | Satir"])
        self.assertEqual(
            okuyucular.table_lines([["Asi", "Doz"], ["KKK", "2"], ["HepB", "3"]]),
            ["Asi | Doz", "Asi: KKK; Doz: 2", "Asi: HepB; Doz: 3"],
        )
        self.assertEqual(
            okuyucular.table_lines([["Tablo Basligi", "", ""], ["A", "B", "C"], ["1", "2", "3"]]),
            ["Tablo Basligi", "A | B | C", "A: 1; B: 2; C: 3"],
        )


def T(x, y, s, f=10):
    return f"BT /F1 {f} Tf {x} {y} Td ({s}) Tj ET\n"


def H(y, a, b):
    return f"{a} {y} m {b} {y} l S\n"


def V(x, a, b):
    return f"{x} {a} m {x} {b} l S\n"


def izgara(xs, ys):
    return "".join(H(y, xs[0], xs[-1]) for y in ys) + "".join(V(x, ys[-1], ys[0]) for x in xs)


def hucreler(xs, ys, satirlar):
    return "".join(T(xs[c] + 3, ys[r + 1] + 6, s) for r, satir in enumerate(satirlar) for c, s in enumerate(satir) if s)


def sutunlar(satirlar, xs=(55, 225, 385), y=760, dy=20):
    return "".join(T(x, y - i * dy, s) for i, satir in enumerate(satirlar) for x, s in zip(xs, satir) if s)


X, Y = [50, 200, 350, 500], [760, 740, 720, 700]
GOVDE = ["Ilk sayfada kizamik olgu tanimi ve bildirim sureci ayrintili bicimde anlatilir.",
         "Ikinci sayfada temasli takibi ve bagisiklama durumu sorgulamasi aciklanir.",
         "Ucuncu sayfada salgin inceleme ekibinin saha gorevleri ve formlari ozetlenir.",
         "Dorduncu sayfada izolasyon suresi ve okulda alinacak onlemler siralanir.",
         "Besinci sayfada haftalik raporlama adimlari ve sorumlu birimler belirtilir."]
ILAC = [["Ilac", "Cocuk", "Yetiskin"], ["A", "5 mg", "10 mg"], ["B", "", "20 mg"]]


class BagimsizDenetimTest(HamMetin, unittest.TestCase):
    """Bağımsız denetimde bulunan metin kaybı ve uydurma tablo ilişkilerinin regresyonları."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.klasor = tmp.name

    def oku(self, *sayfalar, rotate=0, strict=True):
        """Okur ve düz metin katmanındaki hiçbir sözcük ya da sayının kaybolmadığını denetler."""
        yol = _make_pdf(os.path.join(self.klasor, "s.pdf"), [s.encode() if isinstance(s, str) else s for s in sayfalar])
        if rotate:
            w = PdfWriter(clone_from=yol)
            for p in w.pages:
                p[NameObject("/Rotate")] = NumberObject(rotate)
            w.write(yol)
        with mock.patch.object(okuyucular, "_ocr_pdf", return_value=None):
            segs, self.uyari = okuyucular.read_pdf(yol, strict_limits=strict)
        metin = "\n".join(t for _, t in segs)
        for sozcuk in re.findall(r"\w+", "\n".join(p.extract_text() for p in PdfReader(yol).pages)):
            self.assertIn(sozcuk, metin)
        return dict(segs)

    def notsuz(self, metin):
        """Tablo notunun bulunduğunu doğrular ve onsuz metni döndürür."""
        self.assertIn(okuyucular._TABLE_NOTE, metin)
        return metin.replace(okuyucular._TABLE_NOTE + "\n", "")

    def tek(self, icerik, **k):
        return self.oku(icerik, **k)["s. 1"]

    # --- düz düzen tablo yapılmaz
    def test_duz_sutun_liste_ve_imza_tablo_degil(self):
        ornekler = {
            "iki sutun duz yazi": sutunlar([["Kizamik bulasicidir", "Su cicegi hastasi"], ["ve ates yapar. Hasta", "kabuklanana dek"],
                                            ["dort gun izole", "okula gitmemelidir"], ["edilmelidir.", "ve dinlenmelidir."]], (50, 320), dy=14),
            "uc sutun duz yazi": sutunlar([["Kizamik bulasici bir", "Su cicegi kabuk", "Kabakulak tukuruk"],
                                           ["hastaliktir ve ates", "baglayana kadar", "bezlerini sisirir ve"],
                                           ["ile dokuntu yapar.", "okula gidilmez.", "agri yapar."]], (50, 220, 390), dy=14),
            "iki sutun liste": sutunlar([["Ates", "El yikama"], ["Oksuruk", "Maske"], ["Dokuntu", "Izolasyon"]], (50, 320), dy=14),
            "imza": T(50, 790, GOVDE[0]) + sutunlar([["Hazirlayan", "Onaylayan"], ["Uzman A", "Mudur B"],
                                                     ["01.02.2024", "05.02.2024"]], (50, 320), dy=14),
        }
        for ad, icerik in ornekler.items():
            with self.subTest(ad):
                self.assertHam(self.tek(icerik))

    def test_kenarliksiz_tablo_eslestirilmez(self):
        for ad, satirlar in {
            "tek karakterli ilk sutun": ILAC,
            "bos ilk hucre": [["Grup", "Yas", "Doz"], ["Cocuk", "0-5", "10 mg"], ["", "6-12", "20 mg"]],
        }.items():
            with self.subTest(ad):
                metin = self.tek(sutunlar(satirlar))
                self.assertHam(metin)
                self.assertEqual(tek_bosluk(metin).split("\n")[1:], [" ".join(c for c in s if c) for s in satirlar])

    def test_sutun_sirasiyla_yazilmis_metin_karismaz(self):
        sol, sag = ["Kizamik bulasicidir", "ve ates yapar."], ["Su cicegi olan", "okula gitmez."]
        metin = self.tek(sutunlar([[s] for s in sol], (50,)) + sutunlar([[s] for s in sag], (320,)))
        self.assertHam(metin)
        self.assertEqual(metin.split("\n")[1:], sol + sag)

    # --- çizgili ama kanıtlanamayan tablolar
    def test_birlesik_hucreler_eslestirilmez(self):
        dikey = (H(760, 50, 500) + H(740, 50, 500) + H(720, 200, 500) + H(700, 50, 500) + "".join(V(x, 700, 760) for x in X)
                 + hucreler(X, Y, [["Grup", "Yas", "Doz"], ["", "0-5", "10 mg"], ["", "6-12", "20 mg"]]) + T(55, 716, "Cocuk"))
        yatay = ("".join(H(y, 50, 500) for y in Y) + "".join(V(x, 700, 760) for x in (50, 200, 500)) + V(350, 740, 760)
                 + V(350, 700, 720) + hucreler(X, Y, [["Ilac", "Cocuk", "Yetiskin"], ["A", "Kullanilmaz", ""], ["B", "5 mg", "10 mg"]]))
        iki_kat = (H(760, 50, 500) + H(740, 200, 500) + H(720, 50, 500) + H(700, 50, 500) + "".join(V(x, 700, 760) for x in (50, 200, 500))
                   + V(350, 700, 740) + T(55, 736, "Ilac") + T(330, 746, "Doz")
                   + hucreler(X, Y, [["", "", ""], ["", "Cocuk", "Yetiskin"], ["A", "5 mg", "10 mg"]]))
        for ad, icerik in {"dikey": dikey, "yatay": yatay, "iki katli baslik": iki_kat}.items():
            with self.subTest(ad):
                self.assertHam(self.tek(icerik))

    def test_satir_cizgisiz_kayitlar_birlestirilmez(self):
        metin = self.tek(H(760, 50, 500) + H(740, 50, 500) + H(700, 50, 500) + "".join(V(x, 700, 760) for x in X)
                         + hucreler(X, Y, ILAC))
        self.assertHam(metin)
        self.assertIn("A 5 mg 10 mg\nB 20 mg", tek_bosluk(metin))

    def test_hucreden_tasan_metin_eslestirilmez(self):
        self.assertHam(self.tek(izgara(X, Y[:3]) + hucreler(X, Y[:3], [
            ["Ilac", "Cocuk", "Yetiskin"], ["Hucre sinirini asan cok uzun bir ilac adi", "", "10 mg"]])))

    def test_dondurulmus_sayfa_ve_metin_eslestirilmez(self):
        y = [460, 440, 420, 400]
        for ad, tablo in {"kenarlikli": izgara(X, y) + hucreler(X, y, ILAC), "kenarliksiz": sutunlar(ILAC, y=460)}.items():
            with self.subTest(ad):
                self.assertHam(self.tek("q 0 1 -1 0 595 0 cm\n" + tablo + "Q\n", rotate=90))
        dikey = "BT /F1 9 Tf 0 1 -1 0 570 600 Tm (GECERSIZ SURUM) Tj ET\n"
        metin = self.tek(izgara(X, Y) + hucreler(X, Y, ILAC) + dikey)
        self.assertHam(metin)
        self.assertIn("GECERSIZ SURUM", metin)

    def test_form_nesnesindeki_tablo_kaybolmaz(self):
        yol = _make_pdf(os.path.join(self.klasor, "f.pdf"), [b"/Fm Do"])
        w = PdfWriter(clone_from=yol)
        form = DecodedStreamObject()
        form.update({NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Form"),
                     NameObject("/BBox"): ArrayObject([NumberObject(v) for v in (0, 0, 595, 842)]),
                     NameObject("/Resources"): w.pages[0]["/Resources"].clone(w)})
        form.set_data((izgara(X, Y) + hucreler(X, Y, ILAC)).encode())
        w.pages[0]["/Resources"][NameObject("/XObject")] = DictionaryObject({NameObject("/Fm"): w._add_object(form)})
        w.write(yol)
        metin = okuyucular.read_pdf(yol, strict_limits=True)[0][0][1]
        self.assertHam(metin)
        for deger in ("Ilac", "5 mg", "10 mg", "20 mg"):
            self.assertIn(deger, metin)

    def test_pypdf_ic_yapisi_degisirse_metin_kalir(self):
        with mock.patch.object(okuyucular, "_page_runs", return_value=None):
            self.assertHam(self.tek(izgara(X, Y) + hucreler(X, Y, ILAC)))

    # --- kanıtlanan tablolar
    def test_tam_cizgili_tablo_eslesir(self):
        metin = self.tek(izgara(X, Y) + hucreler(X, Y, ILAC))
        self.assertEqual(self.notsuz(metin), "Ilac | Cocuk | Yetiskin\nA | 5 mg | 10 mg\nB | (boş) | 20 mg")

    def test_dar_sutunlar_karismaz(self):
        x = [50, 200, 212, 224, 236]
        metin = self.tek(izgara(x, Y) + hucreler(x, Y, [["Asi", "a", "b", "c"], ["KKK", "X", "", ""], ["HepB", "", "", "X"]]))
        self.assertIn("KKK | X | (boş) | (boş)\nHepB | (boş) | (boş) | X", metin)

    def test_basligi_belirsiz_tabloda_yalniz_konum_gosterilir(self):
        x = [50, 200, 350]
        metin = self.tek(izgara(x, Y) + hucreler(x, Y, [["Ad:", "Ali"], ["Yas:", "5"], ["Kilo:", ""]]))
        self.assertEqual(self.notsuz(metin), "Ad: | Ali\nYas: | 5\nKilo: | (boş)")

    def test_bolunmus_sayi_ve_ust_simge(self):
        metin = self.tek(izgara(X, Y[:3]) + hucreler(X, Y[:3], [["Ilac", "Cocuk", "Sayim"], ["A", "", ""]])
                         + T(205, 726, "1") + T(210.56, 726, "50") + T(221.68, 726, " mg") + T(355, 726, "10") + T(366.2, 731, "3", 6))
        self.assertIn("A | 150 mg | 10^3", metin)

    # --- içerik kaybı
    def test_tablo_yanindaki_not_kaybolmaz(self):
        x = [50, 170, 290]
        for ad, y in {"satir hizasinda": 726, "satir arasinda": 733}.items():
            with self.subTest(ad):
                metin = self.tek(T(50, 800, GOVDE[0]) + izgara(x, Y[:3]) + hucreler(x, Y[:3], [["Ilac", "Doz"], ["A", "5 mg"]])
                                 + T(310, y, "Gebede verilmez"))
                self.assertIn("Gebede verilmez", metin)
                self.assertIn("A | 5 mg", metin)
                self.assertNotIn("5 mg Gebede", metin)

    def test_kenarlardaki_sayi_oran_ve_atiflar_kaybolmaz(self):
        for ad, satir in {
            "yil": lambda i: str(2021 + i), "toplam": lambda i: str(100 + i), "sayfa no gibi": lambda i: str(i + 1),
            "kesir": lambda i: f"{i + 1}/4", "oran": lambda i: f"Kapsayicilik hedefi - {90 + i}/100",
            "atif": lambda i: f"Saglik Rehberi s. {[12, 45, 7, 88][i]}", "sirasiz": lambda i: f"Sayfa {[12, 45, 7, 88][i]}",
            "sayili ust bilgi": lambda i: f"Gunde 5 mg - Sayfa {i + 1}",
            "uyari + sayfa": lambda i: f"Gebede kullanilmaz - Sayfa {i + 1}", "sayfa + uyari": lambda i: f"Sayfa {i + 1} | Gebede kullanilmaz",
            "uyari + sayfa/toplam": lambda i: f"Cocukta verilmez | Sayfa {i + 1} / 4", "uyari": lambda i: "Acil durumda 112",
        }.items():
            for y in (800, 60):
                with self.subTest(ad, y=y):
                    segs = self.oku(*(T(50, 740, GOVDE[i]) + T(50, y, satir(i)) for i in range(4)))
                    # Son satır sayfanın altında; üstteyse içerik akışında da ondan sonra yazılmıştır
                    for i in range(4):
                        self.assertIn(satir(i), segs["s. %d" % (i + 1)].split("\n"))

    def test_tablo_altindaki_toplam_kaybolmaz(self):
        x = [50, 200, 350]
        segs = self.oku(*(izgara(x, Y[:3]) + hucreler(x, Y[:3], [["Il", "Olgu"], [f"Il{i}", str(10 * i)]])
                          + T(50, 650, "Toplam olgu sayisi:") + T(50, 630, str(100 + i)) for i in range(4)))
        for i in range(4):
            self.assertTrue(segs["s. %d" % (i + 1)].endswith("Toplam olgu sayisi:\n%d" % (100 + i)))

    def test_kisa_sayfa_kaybolmaz_ve_ocr_ile_degistirilmez(self):
        segs = self.oku(T(50, 740, GOVDE[0]), T(50, 700, "Doz: 5 mg/kg"), T(50, 740, GOVDE[2]))
        self.assertEqual(segs["s. 2"], "Doz: 5 mg/kg")
        yol = _make_pdf(os.path.join(self.klasor, "k.pdf"), [T(50, 700, "KPA 3").encode()])
        with mock.patch.object(okuyucular, "_ocr_pdf", return_value=(["\u041a\u0420\u0410   3"], 1)) as ocr:
            segs, uyari = okuyucular.read_pdf(yol)
        ocr.assert_not_called()
        self.assertEqual((segs, uyari), ([("s. 1", "KPA 3")], None))

    # --- taranmış ve görsel sayfalar
    def test_ocr_yalniz_taranmis_sayfaya_uygulanir(self):
        gorsel = {"content": b"", "images": [("S", 600, 800)]}
        kisa = {"content": T(50, 800, "Ek 1").encode(), "images": [("S", 600, 800)]}
        yol = _make_pdf(os.path.join(self.klasor, "o.pdf"), [T(50, 740, GOVDE[0]).encode(), gorsel, kisa])
        okunan = ["YANLIS", "Ilac  Doz\nA  5 mg\nB  10 mg", "Ucuncu sayfa"]
        with mock.patch.object(okuyucular, "_ocr_pdf", return_value=(okunan, 2)):
            segs, uyari = okuyucular.read_pdf(yol)
        segs = dict(segs)
        self.assertEqual(segs["s. 1"], GOVDE[0])
        self.assertIn("[OCR notu:", segs["s. 2"])
        self.assertHam(segs["s. 2"])
        self.assertIn("A 5 mg\nB 10 mg", tek_bosluk(segs["s. 2"]))
        self.assertTrue(segs["s. 3"].startswith("Ek 1\n[OCR notu:"))
        self.assertTrue(uyari.startswith("2 sayfa OCR ile okundu"))

    def test_satir_ici_gorselli_bos_sayfa_uyarir(self):
        gorsel = "q 500 0 0 700 50 50 cm BI /W 8 /H 8 /CS /G /BPC 8 ID " + "A" * 64 + " EI Q\n"
        segs = self.oku(T(50, 740, GOVDE[0]), T(50, 740, GOVDE[1]), gorsel, T(50, 740, GOVDE[3]))
        self.assertNotIn("s. 3", segs)
        self.assertIn("s. 3", self.uyari)

    def test_html_icerikli_doc(self):
        html = "<html><head><style>p{color:red}</style></head><body><p>Aşı takvimi</p></body></html>"
        for kodlama in ("utf-16", "utf-8", "cp1254"):
            yol = os.path.join(self.klasor, kodlama + ".doc")
            with open(yol, "wb") as f:
                f.write(html.encode(kodlama))
            segs, uyari = okuyucular.read_file(yol)
            self.assertIsNone(uyari)
            self.assertEqual(segs[0][1].strip(), "Aşı takvimi")


    # --- ikinci tur: başlık varsayımı, çizgiye temas, karma tarama
    def test_ilk_satir_baslik_sayilmaz(self):
        x = [50, 200, 350]
        for satirlar in ([["Gebe", "Verilmez"], ["Cocuk", "Verilir"]], [["Ad Soyad", "Ali Veli"], ["Meslek", "Hemsire"]],
                         [["Parasetamol", "Guvenli"], ["Ibuprofen", "Sakincali"], ["Aspirin", "Sakincali"]]):
            with self.subTest(satirlar[0][0]):
                metin = self.notsuz(self.tek(izgara(x, Y[:len(satirlar) + 1]) + hucreler(x, Y, satirlar)))
                self.assertEqual(metin.split("\n"), [" | ".join(s) for s in satirlar])
                self.assertNotIn(": ", metin)

    def test_uzun_tabloda_not_yinelenir(self):
        y = [800 - 14 * i for i in range(53)]
        satirlar = [["Il", "Olgu"]] + [[f"Il{i}", str(i)] for i in range(51)]
        metin = self.tek(izgara([50, 200, 350], y) + "".join(
            T(x, y[i + 1] + 4, s, 8) for i, r in enumerate(satirlar) for x, s in zip((53, 203), r)))
        self.assertEqual(metin.count(okuyucular._TABLE_NOTE), 3)
        self.assertIn("Il50 | 50", metin)

    def test_bos_ve_birlesik_hucre_ayrilir(self):
        bos = [["Grup", "Yas", "Doz"], ["Cocuk", "", "10 mg"], ["", "6-12", "20 mg"]]
        self.assertIn("Cocuk | (boş) | 10 mg\n(boş) | 6-12 | 20 mg", self.tek(izgara(X, Y) + hucreler(X, Y, bos)))
        # Aynı metin, tek bir iç çizgi eksik: hücre birleşik olabilir
        yatay = [(y, a, b) for y in Y for a, b in zip(X, X[1:])]
        dikey = [(x, a, b) for x in X for b, a in zip(Y, Y[1:])]
        for eksik in [(720, 50, 200), (720, 200, 350), (200, 720, 740), (350, 700, 720)]:
            with self.subTest(eksik=eksik):
                cizgi = ("".join(H(*c) for c in yatay if c != eksik) + "".join(V(*c) for c in dikey if c != eksik))
                self.assertHam(self.tek(cizgi + hucreler(X, Y, bos)))

    def test_ilk_satiri_bos_izgara_ve_dikey_cubuklu_hucre_ham_kalir(self):
        self.assertHam(self.tek(izgara(X, Y) + hucreler(X, Y, [["Ilac", "", "Yetiskin"], ["A", "5 mg", "10 mg"], ["B", "", ""]])))
        metin = self.tek(izgara(X, Y[:3]) + hucreler(X, Y[:3], [["Ilac", "Cocuk", "Yetiskin"], ["A", "5|6 mg", "10 mg"]]))
        self.assertIn("[Düzen notu:", metin)
        self.assertNotIn(okuyucular._TABLE_NOTE, metin)

    def test_cizgiye_temas_eden_metin(self):
        tablo = izgara(X, Y[:3]) + hucreler(X, Y[:3], [["Ilac", "Cocuk", "Yetiskin"], ["A", "", ""]])
        son = T(420, 726, "10 mg")
        # Kenara değen ama taşmayan metin hücresinde kalır
        for ad, x, y in (("sol kenar", 200, 726), ("alt kenar", 205, 720), ("sag kenar", 327.2, 726)):
            with self.subTest(ad):
                self.assertIn("A | 5 mg | 10 mg", self.tek(tablo + T(x, y, "5 mg") + son))
        # Çizginin üstüne binen metnin satırı/sütunu belirsizdir
        for ad, x, y in (("dikey cizgi", 190, 726), ("dikey cizgi sagda", 340, 726), ("yatay cizgi", 205, 737), ("alt cizgi", 205, 717.5)):
            with self.subTest(ad):
                self.assertHam(self.tek(tablo + T(x, y, "5 mg") + son))

    def test_hafif_egik_ters_ve_bas_asagi_metin(self):
        tablo = izgara(X, Y) + hucreler(X, Y, ILAC)
        for ad, m in {"egik": "0.996 0.087 -0.087 0.996", "bas asagi": "-1 0 0 -1", "ayna": "-1 0 0 1", "dusey ayna": "1 0 0 -1"}.items():
            with self.subTest(ad):
                self.assertIn("[Düzen notu:", self.tek(tablo + f"BT /F1 10 Tf {m} 300 600 Tm (TASLAK) Tj ET\n"))
        for aci in (90, 180, 270):
            with self.subTest(aci=aci):
                self.assertHam(self.tek(tablo, rotate=aci))

    def karma(self, ocr, *sayfalar):
        yol = _make_pdf(os.path.join(self.klasor, "m.pdf"), [s.encode() if isinstance(s, str) else s for s in sayfalar])
        with mock.patch.object(okuyucular, "_ocr_pdf", return_value=ocr) as cagri:
            segs, uyari = okuyucular.read_pdf(yol)
        return dict(segs), uyari, cagri

    GORSEL = {"content": b"", "images": [("S", 600, 800)]}

    def test_tek_taranmis_sayfa_da_ocr_edilir(self):
        govde = [T(50, 740, g) for g in GOVDE]
        segs, uyari, _ = self.karma((["x", "x", "Taranan: 5 mg", "x", "x"], 1), *govde[:2], self.GORSEL, *govde[3:])
        self.assertIn("Taranan: 5 mg", segs["s. 3"])
        self.assertIn("[OCR notu:", segs["s. 3"])
        self.assertEqual([segs["s. %d" % i] for i in (1, 2, 4, 5)], [GOVDE[i] for i in (0, 1, 3, 4)])
        self.assertTrue(uyari.startswith("1 sayfa OCR ile okundu"))

    def test_ocr_basarisizligi_bildirilir(self):
        govde = T(50, 740, GOVDE[0])
        for ad, ocr in {"arac yok": None, "hepsi bos": (["", ""], 1)}.items():
            with self.subTest(ad):
                segs, uyari, _ = self.karma(ocr, govde, self.GORSEL)
                self.assertEqual(segs, {"s. 1": GOVDE[0]})
                self.assertIn("OCR denendi ama şu sayfalar okunamadı: s. 2", uyari)
                self.assertNotIn("OCR ile okundu", uyari)
        # Kısmi başarı: okunan ve okunamayan sayfa birlikte bildirilir
        segs, uyari, _ = self.karma((["", "Okunan sayfa", ""], 2), govde, self.GORSEL, self.GORSEL)
        self.assertEqual(sorted(segs), ["s. 1", "s. 2"])
        self.assertIn("okunamadı: s. 3", uyari)
        self.assertIn("1 sayfa OCR ile okundu", uyari)

    def test_bozuk_pdf_ve_ocr_hatasi(self):
        yol = os.path.join(self.klasor, "bozuk.pdf")
        with open(yol, "wb") as f:
            f.write(b"PDF degil")
        with mock.patch.object(okuyucular, "_ocr_pdf", return_value=None):
            segs, uyari = okuyucular.read_file(yol)
        self.assertEqual(segs, [])
        self.assertIn("OCR ile de okunamadı", uyari)

    def test_bos_sayfa_ocr_baslatmaz(self):
        segs, uyari, cagri = self.karma(None, T(50, 740, GOVDE[0]), "", T(50, 740, GOVDE[2]), T(50, 740, GOVDE[3]))
        cagri.assert_not_called()
        self.assertIsNone(uyari)
        self.assertEqual(len(segs), 3)

    def test_kisa_ust_yazili_taranmis_sayfa_uyarir(self):
        ust = {"content": T(50, 800, "T.C. Saglik Bakanligi Rehberi").encode(), "images": [("S", 600, 800)]}
        segs, uyari, _ = self.karma(None, T(50, 740, GOVDE[0]), ust)
        self.assertIn("T.C. Saglik Bakanligi Rehberi\n[Görsel/şekil notu:", segs["s. 2"])
        self.assertIn("(s. 2)", uyari)


    # --- bitişme: pypdf aynı satırda geriye sıçrayan ya da çakışan parçaları "10 mg5 mg" diye birleştirebilir
    def assertBelirsiz(self, metin, *ham):
        """Ham çıkarım değişmeden duruyor; hem sayfada hem yönetici uyarısında açıkça belirsiz deniyor."""
        self.assertHam(metin)
        self.assertNotIn(okuyucular._TABLE_NOTE, metin)
        self.assertIn("Metin sınırları doğrulanamayan", self.uyari)
        for satir in ham:
            self.assertIn(satir, metin.split("\n"))

    def konumlar(self, metin):
        m = re.search(r"\[Konum notu: .*?: (“.*”)\]", metin)
        return re.findall("“(.*?)”", m.group(1)) if m else []

    def test_geriye_sicrayan_degerler(self):
        metin = self.tek(T(50, 800, GOVDE[0]) + T(300, 700, "10 mg") + T(200, 700, "5 mg"))
        self.assertBelirsiz(metin, "10 mg5 mg")
        self.assertEqual(self.konumlar(metin), ["10 mg", "5 mg"])

    def test_cakisan_ve_yakin_parcalar_ayri_gosterilmez(self):
        # "10 mg" 26,7 pt geniş: ilk üçü çakışır, sonuncusu ayrıdır ama aralık kanıt için dardır
        for ad, a, b in (("ustune binen", 200, 205), ("yarim binen", 200, 220), ("ayni yerde", 200, 200), ("geriye, bitisik", 230, 203)):
            with self.subTest(ad):
                metin = self.tek(T(50, 800, GOVDE[0]) + T(a, 700, "10 mg") + T(b, 700, "5 mg"))
                self.assertBelirsiz(metin, "10 mg5 mg")
                self.assertEqual(self.konumlar(metin), [])

    def test_bitisik_birimler_belirsiz_sayilir(self):
        for a, b, x in (("5 mg", "10 ml", 222.3), ("20%", "30%", 220.1), ("5 ml", "2 doz", 218.9)):
            with self.subTest(a + b):
                self.assertBelirsiz(self.tek(T(50, 800, GOVDE[0]) + T(200, 700, a) + T(x, 700, b)), a + b)
        # Tek parça hâlinde bitişik yazılmış kaynak metin de belirsizdir
        self.assertBelirsiz(self.tek(T(50, 800, GOVDE[0]) + T(50, 700, "Doz 5 mg10 mg")), "Doz 5 mg10 mg")

    def test_rakam_araligi_taramasi(self):
        """İki rakam parçasının arası adım adım açılır: uyarısız çıktı ya bitişik ("510") ve aralıksız ya da ayrıdır."""
        bosluk = 2.78       # Helvetica 10 pt boşluk
        for onda in range(-60, 121, 5):
            aralik = onda / 10
            with self.subTest(aralik=aralik):
                metin = self.tek(T(50, 800, GOVDE[0]) + T(200, 700, "5") + T(205.56 + aralik, 700, "10"))
                self.assertEqual(sorted(re.findall(r"\d", metin.split("[Konum")[0])), ["0", "1", "5"])
                if "[Düzen notu:" in metin:
                    self.assertBelirsiz(metin)
                elif aralik <= 0.25 * bosluk:
                    self.assertGreaterEqual(aralik, -1.5)
                    self.assertIn("510", metin)
                else:
                    self.assertGreaterEqual(aralik, 0.6 * bosluk)
                    self.assertIn("5 10", metin)

    def test_capraz_sutun_sirasi(self):
        # Sağ sütun önce yazılmış: satırlar ham kalır, sol/sağ eşleşmesi kurulmaz
        metin = self.tek(T(50, 800, GOVDE[0]) + "".join(
            T(320, 700 - 20 * i, b) + T(50, 700 - 20 * i, a) for i, (a, b) in enumerate([("Cocuk", "10 mg"), ("Gebe", "0 mg")])))
        self.assertBelirsiz(metin)
        for ham in PdfReader(os.path.join(self.klasor, "s.pdf")).pages[0].extract_text().split("\n"):
            self.assertIn(ham, metin.split("\n"))

    def test_kanitli_hucreler_geriye_cizilse_de_ayrilir(self):
        tablo = izgara(X, Y[:3]) + hucreler(X, Y[:3], [["Ilac", "Cocuk", "Yetiskin"], ["A", "", ""]])
        yol = _make_pdf(os.path.join(self.klasor, "g.pdf"), [(tablo + T(353, 726, "10 mg") + T(203, 726, "5 mg")).encode()])
        self.assertIn("A | 5 mg | 10 mg", okuyucular.read_pdf(yol, strict_limits=True)[0][0][1])
        # Aynı hücrede geriye sıçrama ya da çakışma varsa tablo bırakılır
        for x in (203, 258):
            self.assertBelirsiz(self.tek(tablo + T(253, 726, "10 mg") + T(x, 726, "5 mg")))

    def test_donusumler_altinda_bitisme(self):
        geri = T(50, 800, GOVDE[0]) + T(300, 700, "10 mg") + T(200, 700, "5 mg")
        for olcek in ("0.5 0 0 0.5 0 0", "1.5 0 0 1 0 0", "1 0 0 1 40 -60"):
            with self.subTest(olcek):
                metin = self.tek(f"q {olcek} cm\n{geri}Q\n")
                self.assertBelirsiz(metin)
                self.assertEqual(self.konumlar(metin), ["10 mg", "5 mg"])
        # Döndürülmüş ya da konumu alınamayan sayfada konumdan hiçbir ayırma yapılmaz
        for aci in (90, 180, 270):
            metin = self.tek(geri, rotate=aci)
            self.assertBelirsiz(metin)
            self.assertEqual(self.konumlar(metin), [])
        with mock.patch.object(okuyucular, "_page_runs", return_value=None):
            metin = self.tek(geri)
        self.assertBelirsiz(metin)
        self.assertEqual(self.konumlar(metin), [])

    def test_iki_cikarim_uyusmazsa_ham_metin_kalir(self):
        gercek = okuyucular._join_runs
        with mock.patch.object(okuyucular, "_join_runs", side_effect=lambda r: [(t.replace("10", "1 0"), a) for t, a in gercek(r)]):
            self.assertBelirsiz(self.tek(izgara(X, Y) + hucreler(X, Y, ILAC)))
            self.assertBelirsiz(self.tek(T(50, 740, GOVDE[0]) + T(50, 700, "Gunde 10 mg verilir.")), "Gunde 10 mg verilir.")


if __name__ == "__main__":
    unittest.main()
