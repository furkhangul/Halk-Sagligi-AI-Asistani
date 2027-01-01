"""Yürürlük kaydının testleri. Yalnızca geçici klasör ve uydurma içerik kullanır; gerçek belge, indeks ve ağ yok.

Çalıştırma:  .venv/bin/python3 -B -m unittest tests.test_yururluk -v
"""
import hashlib
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unicodedata
import unittest
from datetime import datetime

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, KOK)

from hs import yururluk as y  # noqa: E402

SIMDI = datetime(2030, 6, 15, 12, tzinfo=y.TURKIYE).timestamp()
YOL = "07.Rehber/ornek.pdf"
KANITSIZ = dict(kapsam=None, kanit_turu=None, kanit_ref=None, kanit_tarihi=None, gecerlilik_tarihi=None)


def ozet(metin):
    return hashlib.sha256(metin.encode()).hexdigest()


class Temel(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.klasor = tmp.name
        self.dosya = os.path.join(tmp.name, "yürürlük kaydı?#%.db")   # URI kaçışı da sınansın
        self.an = SIMDI
        self.k = y.Kayit.olustur(self.dosya, saat=lambda: self.an)
        self.addCleanup(lambda: self.k.kapat())

    def ac(self):
        k = y.Kayit.ac(self.dosya, saat=lambda: self.an)
        self.addCleanup(k.kapat)
        return k

    def yeniden_ac(self):
        self.k.kapat()
        self.k = self.ac()

    def gor(self, metin, yol=YOL):
        return self.k.gozlem_kaydet(yol, ozet(metin), len(metin))

    def karar(self, surum, durum, k=None, **degisen):
        k = k or self.k
        son = k.goruntu().son_karar(surum) if isinstance(surum, str) else None
        alan = dict(kapsam=y.TAM, yonetici_id=1, yonetici_adi="Yönetici", karar_veren="Sentetik Uzman",
                    gerekce="Sentetik gerekçe", kanit_turu="sentetik", kanit_ref="Örnek kayıt 1",
                    kanit_tarihi="2030-06-01", gecerlilik_tarihi="2030-05-01",
                    beklenen_karar_id=son.karar_id if son else None)
        alan.update(degisen)
        return k.karar_kaydet(surum, durum, **alan)

    def sonuc(self, metin, yol=YOL):
        d = self.k.goruntu().degerlendir(yol, ozet(metin))
        return d.durum, d.kullanim


class KimlikTest(Temel):
    def test_varsayilan_bilinmiyor(self):
        s = self.gor("a")
        g = self.k.goruntu()
        self.assertEqual(self.sonuc("a"), (y.BILINMIYOR, y.UYARILI))
        self.assertEqual((g.surum_durumu(s), g.gecmis(s)), (y.BILINMIYOR, ()))

    def test_kayitsiz_icerik_incelemede(self):
        self.assertEqual(self.sonuc("hiç görülmedi"), (y.BILINMIYOR, y.INCELEME))

    def test_yineleme_ve_yeniden_acilis_kimligi_korur(self):
        s = self.gor("a")
        self.karar(s, y.YURURLUKTE)
        r = self.k.goruntu().revizyon
        self.yeniden_ac()
        self.assertEqual(self.gor("a"), s)
        self.assertEqual(self.k.goruntu().revizyon, r)      # değişiklik yoksa kayda yazılmaz
        self.assertEqual(self.sonuc("a"), (y.YURURLUKTE, y.UYGUN))

    def test_ayni_yola_yeni_icerik_karari_devralmaz(self):
        s1 = self.gor("v1")
        self.karar(s1, y.YURURLUKTE)
        s2 = self.gor("v2")
        self.assertNotEqual(s1, s2)
        self.assertEqual(self.sonuc("v2"), (y.BILINMIYOR, y.UYARILI))
        self.assertEqual(self.k.goruntu().surum_durumu(s1), y.YURURLUKTE)

    def test_tasima_ve_geri_yukleme(self):
        s = self.gor("a")
        self.karar(s, y.MULGA)
        self.assertEqual(self.gor("a", "baska/ad.pdf"), s)
        for yol in (YOL, "baska/ad.pdf", "hic/gorulmedi.pdf"):
            self.assertEqual(self.sonuc("a", yol), (y.MULGA, y.ENGELLI))

    def test_mulga_sonrasi_yeni_icerik_incelemede_kalir(self):
        self.karar(self.gor("v1"), y.MULGA)
        s2 = self.gor("v2")
        self.assertEqual(self.sonuc("v2"), (y.BILINMIYOR, y.INCELEME))
        self.gor("v3")      # araya başka sürüm girmesi kararı unutturmaz
        self.assertEqual(self.sonuc("v3"), (y.BILINMIYOR, y.INCELEME))
        self.karar(s2, y.YURURLUKTE)
        self.assertEqual(self.sonuc("v2"), (y.YURURLUKTE, y.UYGUN))

    def test_incelemeyi_yalniz_sonraki_karar_kaldirir(self):
        s1, s2 = self.gor("v1"), self.gor("v2")
        self.karar(s2, y.BILINMIYOR, **KANITSIZ)
        self.karar(s1, y.MULGA)
        self.assertEqual(self.sonuc("v2"), (y.BILINMIYOR, y.INCELEME))
        self.karar(s2, y.BILINMIYOR, **KANITSIZ)
        self.assertEqual(self.sonuc("v2"), (y.BILINMIYOR, y.UYARILI))

    def test_yol_bicimleri(self):
        self.karar(self.gor("v1", "Tebliğ/Şey.pdf"), y.MULGA)
        nfd = unicodedata.normalize("NFD", "tebliğ/ŞEY.PDF")
        self.gor("v2", nfd)
        self.assertEqual(self.sonuc("v2", nfd), (y.BILINMIYOR, y.INCELEME))
        for kotu in ("", "/a", "../a", "a/../b", "a//b", "a\\b", "a\x00b", "a\ud800", None):
            with self.assertRaises(ValueError):
                self.k.gozlem_kaydet(kotu, ozet("a"), 1)

    def test_gecersiz_ozet_ve_boyut(self):
        for sha, boyut in ((ozet("a").upper(), 1), ("a" * 40, 1), (None, 1), (ozet("a"), -1), (ozet("a"), True)):
            with self.assertRaises(ValueError):
                self.k.gozlem_kaydet(YOL, sha, boyut)
        self.gor("a")
        with self.assertRaises(ValueError):
            self.k.gozlem_kaydet(YOL, ozet("a"), 99)
        self.assertEqual(self.k.goruntu().ozet()["surum"], 1)

    def test_dosya_ozeti(self):
        yol = os.path.join(self.klasor, "belge.txt")
        with open(yol, "w") as f:
            f.write("sentetik")
        self.assertEqual(y.icerik_ozeti(yol), (ozet("sentetik"), 8))

    def test_dosya_ozeti_sembolik_bag_ve_okuma_yarisi_reddedilir(self):
        gercek = os.path.join(self.klasor, "gercek.bin")
        with open(gercek, "wb") as f:
            f.write(b"A" * (2 << 20))
        bag = os.path.join(self.klasor, "bag.bin")
        os.symlink(gercek, bag)
        with self.assertRaises(OSError):
            y.icerik_ozeti(bag)
        with self.assertRaises(OSError):
            y.icerik_ozeti(self.klasor)

        # Okuma sırasında atomik os.replace() yarışı (eski fd hâlâ açıkken aynı yolda inode değişir)
        yeni = os.path.join(self.klasor, "yeni.bin")
        with open(yeni, "wb") as f:
            f.write(b"B" * (2 << 20))
        eski_fdopen = os.fdopen

        class _DegistirenDosya:
            def __init__(self, f):
                self._f, self._n = f, 0

            def fileno(self):
                return self._f.fileno()

            def read(self, n=-1):
                self._n += 1
                if self._n == 1:
                    os.replace(yeni, gercek)
                return self._f.read(n)

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return self._f.__exit__(*a)

        os.fdopen = lambda fd, mode="r", *a, **kw: _DegistirenDosya(eski_fdopen(fd, mode, *a, **kw))
        try:
            with self.assertRaises(OSError):
                y.icerik_ozeti(gercek)
        finally:
            os.fdopen = eski_fdopen

        # Okuma sırasında dosyanın silinmesi yarışı
        silinecek = os.path.join(self.klasor, "sil.bin")
        with open(silinecek, "wb") as f:
            f.write(b"C" * (2 << 20))

        class _SilenDosya(_DegistirenDosya):
            def read(self, n=-1):
                self._n += 1
                if self._n == 1:
                    os.unlink(silinecek)
                return self._f.read(n)

        os.fdopen = lambda fd, mode="r", *a, **kw: _SilenDosya(eski_fdopen(fd, mode, *a, **kw))
        try:
            with self.assertRaises(OSError):
                y.icerik_ozeti(silinecek)
        finally:
            os.fdopen = eski_fdopen

    def test_turkce_yol_kimligi_ve_normalizasyon_cakismasi(self):
        # Farklı gerçek Türkçe dosyalar (kil.pdf vs kıl.pdf) aynı belge sayılmaz ve birleştirilmez
        s_kil = self.gor("kil_v1", "07.Rehber/kil.pdf")
        s_kil_i = self.gor("kıl_v1", "07.Rehber/kıl.pdf")
        self.karar(s_kil, y.MULGA)
        self.assertEqual(self.sonuc("kil_v1", "07.Rehber/kil.pdf"), (y.MULGA, y.ENGELLI))
        self.assertEqual(self.sonuc("kıl_v1", "07.Rehber/kıl.pdf"), (y.BILINMIYOR, y.UYARILI))
        self.karar(s_kil_i, y.YURURLUKTE)
        self.assertEqual(self.sonuc("kıl_v1", "07.Rehber/kıl.pdf"), (y.YURURLUKTE, y.UYGUN))

        # Türkçe büyük/küçük harf varyantları (İ/i, I/ı) ve ASCII I/i: durum aktarılmaz, fail-closed INCELEME
        self.karar(self.gor("ilac_v1", "07.Rehber/İLAÇ.pdf"), y.MULGA)
        self.gor("ilac_v2", "07.Rehber/ilaç.pdf")
        self.assertEqual(self.sonuc("ilac_v2", "07.Rehber/ilaç.pdf"), (y.BILINMIYOR, y.INCELEME))

        self.karar(self.gor("isik_v1", "07.Rehber/IŞIK.pdf"), y.MULGA)
        self.gor("isik_v2", "07.Rehber/ışık.pdf")
        self.assertEqual(self.sonuc("isik_v2", "07.Rehber/ışık.pdf"), (y.BILINMIYOR, y.INCELEME))

        self.karar(self.gor("idx_v1", "07.Rehber/INDEX.pdf"), y.MULGA)
        self.gor("idx_v2", "07.Rehber/index.pdf")
        self.assertEqual(self.sonuc("idx_v2", "07.Rehber/index.pdf"), (y.BILINMIYOR, y.INCELEME))

        # Normalizasyon çakışmasında yürürlükte durumu aktarılmaz; her iki çakışan yol incelemeye düşer
        s_y1 = self.gor("norm_v1", "07.Rehber/AŞI.pdf")
        self.karar(s_y1, y.YURURLUKTE)
        self.gor("norm_v2", "07.Rehber/aşı.pdf")
        self.assertEqual(self.sonuc("norm_v2", "07.Rehber/aşı.pdf"), (y.BILINMIYOR, y.INCELEME))
        self.assertEqual(self.sonuc("norm_v1", "07.Rehber/AŞI.pdf"), (y.BILINMIYOR, y.INCELEME))

        # Boşluklu ve görünmez/Bidi karakterli yollar sessizce kırpılmaz, açıkça reddedilir
        for kotu in ("07.Rehber/doc.pdf ", " 07.Rehber/doc.pdf", "07.Rehber/ /doc.pdf",
                     "07.Rehber/\u200bdoc.pdf", "07.Rehber/\u202efdp.exe", "07.Rehber/\ufeffa.pdf",
                     "07.Rehber/a\u2028b.pdf", "07.Rehber/a\u2029b.pdf"):
            with self.assertRaises(ValueError, msg=repr(kotu)):
                self.k.gozlem_kaydet(kotu, ozet("x"), 1)

    def test_geri_alma_ve_kismi_diger_ayni_yol_korumasi(self):
        # Eski YURURLUKTE sürüme, daha yeni MULGA sonrasında geri alma -> UYGUN değil INCELEME
        s1 = self.gor("rb_v1", "01.Kanun/kanun.pdf")
        self.karar(s1, y.YURURLUKTE, gecerlilik_tarihi="2028-01-01")
        s2 = self.gor("rb_v2", "01.Kanun/kanun.pdf")
        self.karar(s2, y.MULGA, gecerlilik_tarihi="2030-05-01")
        self.gor("rb_v1", "01.Kanun/kanun.pdf")
        self.assertEqual(self.sonuc("rb_v1", "01.Kanun/kanun.pdf"), (y.BILINMIYOR, y.INCELEME))

        # Eski YURURLUKTE sürüme, daha yeni YURURLUKTE sonrasında geri alma -> UYGUN değil INCELEME
        a1 = self.gor("sup_v1", "01.Kanun/yeni.pdf")
        self.karar(a1, y.YURURLUKTE, gecerlilik_tarihi="2028-01-01")
        a2 = self.gor("sup_v2", "01.Kanun/yeni.pdf")
        self.karar(a2, y.YURURLUKTE, gecerlilik_tarihi="2030-05-01")
        self.assertEqual(self.sonuc("sup_v1", "01.Kanun/yeni.pdf"), (y.BILINMIYOR, y.INCELEME))
        self.assertEqual(self.sonuc("sup_v2", "01.Kanun/yeni.pdf"), (y.YURURLUKTE, y.UYGUN))

        # KISMI / DIGER (INCELEME) kararlı belgede 1 baytlık değişiklik aynı yolda INCELEME kalmalı
        for kapsam, ad in ((y.KISMI, "04.Yonetmelik/kismi.pdf"), (y.DIGER, "04.Yonetmelik/askida.pdf")):
            sk1 = self.gor(kapsam + "_v1", ad)
            self.karar(sk1, y.BILINMIYOR, kapsam=kapsam)
            self.gor(kapsam + "_v2", ad)
            d = self.k.goruntu().degerlendir(ad, ozet(kapsam + "_v2"))
            self.assertEqual((d.durum, d.kullanim), (y.BILINMIYOR, y.INCELEME))
            self.assertFalse(y.aranabilir(d, bilinmeyen_aransin=True))


class KararTest(Temel):
    def test_kesin_karar_kanit_ve_tarih_ister(self):
        s = self.gor("a")
        for durum in (y.MULGA, y.YURURLUKTE):
            for alan in ("kanit_turu", "kanit_ref", "kanit_tarihi", "gecerlilik_tarihi", "gerekce", "karar_veren",
                         "yonetici_adi", "yonetici_id"):
                for deger in (None, "", "  "):
                    with self.assertRaises(y.GecersizKarar, msg=alan):
                        self.karar(s, durum, **{alan: deger})
        self.assertEqual(self.k.goruntu().gecmis(s), ())

    def test_tarih_kurallari(self):
        s = self.gor("a")
        for alan in ("kanit_tarihi", "gecerlilik_tarihi"):
            for deger in ("2030-06-16", "2030-02-30", "01.05.2030", "20300501", 5):
                with self.assertRaises(y.GecersizKarar):
                    self.karar(s, y.MULGA, **{alan: deger})
        self.karar(s, y.MULGA, kanit_tarihi="2030-06-15")      # bugün geçerli
        # UTC'de 15 Haziran iken Türkiye'de 16 Haziran
        self.an = datetime(2030, 6, 16, 1, tzinfo=y.TURKIYE).timestamp()
        self.karar(s, y.MULGA, kanit_tarihi="2030-06-16")

    def test_kismi_ve_diger_tam_iptal_sayilmaz(self):
        s = self.gor("a")
        for durum in (y.MULGA, y.YURURLUKTE):
            for kapsam in (None, y.KISMI, y.DIGER, "bilinmeyen"):
                with self.assertRaises(y.GecersizKarar):
                    self.karar(s, durum, kapsam=kapsam)
        with self.assertRaises(y.GecersizKarar):
            self.karar(s, "kismi_mulga")
        for kapsam in (y.KISMI, y.DIGER):
            with self.assertRaises(y.GecersizKarar):
                self.karar(s, y.BILINMIYOR, kapsam=kapsam, kanit_ref=None)
            self.karar(s, y.BILINMIYOR, kapsam=kapsam)
            self.assertEqual(self.sonuc("a"), (y.BILINMIYOR, y.INCELEME))
            self.assertEqual(self.k.goruntu().surum_durumu(s), y.BILINMIYOR)

    def test_duzeltme_gecmisi_korur(self):
        s = self.gor("a")
        ilk = self.karar(s, y.MULGA)
        ikinci = self.karar(s, y.BILINMIYOR, gerekce="Yanlış belge işaretlenmiş", **KANITSIZ)
        self.yeniden_ac()
        self.assertEqual(self.k.goruntu().gecmis(s), (ilk, ikinci))
        self.assertEqual((ilk.durum, ikinci.onceki_karar_id), (y.MULGA, ilk.karar_id))

    def test_eski_ekrandan_gelen_karar_reddedilir(self):
        s = self.gor("a")
        self.karar(s, y.MULGA)
        with self.assertRaises(y.KararCakismasi):
            self.karar(s, y.YURURLUKTE, beklenen_karar_id=None)
        self.assertEqual(self.k.goruntu().surum_durumu(s), y.MULGA)

    def test_bilinmeyen_surume_karar_verilemez(self):
        for s in ("f" * 32, None, []):
            with self.assertRaises(y.GecersizKarar):
                self.karar(s, y.MULGA)
        self.assertIsNone(self.k.goruntu().surum_durumu("f" * 32))

    def test_kanit_metni_oldugu_gibi_saklanir(self):
        s = self.gor("a")
        k = self.karar(s, y.MULGA, kanit_ref="https://ornek.invalid/x'); DROP TABLE olaylar;--")
        self.assertIn("DROP TABLE", k.kanit_ref)
        self.yeniden_ac()
        self.assertEqual(self.k.goruntu().son_karar(s), k)
        with self.assertRaises(y.GecersizKarar):
            self.karar(s, y.MULGA, kanit_ref="a\x00b")

    def test_aranabilirlik_politikasi_acikca_verilir(self):
        d = [y.Degerlendirme("x", y.BILINMIYOR, ku, "") for ku in (y.UYGUN, y.UYARILI, y.INCELEME, y.ENGELLI)]
        self.assertEqual([y.aranabilir(x, bilinmeyen_aransin=True) for x in d], [True, True, False, False])
        self.assertEqual([y.aranabilir(x, bilinmeyen_aransin=False) for x in d], [True, False, False, False])
        with self.assertRaises(TypeError):
            y.aranabilir(d[0])
        with self.assertRaises(TypeError):
            y.aranabilir(d[0], bilinmeyen_aransin=None)

    def test_gorunmez_ve_bidi_karakterli_kanit_reddedilir(self):
        s = self.gor("a")
        for kotu in ("\u200b", "RG-1\u200b", "\u202e1-GR", "RG-\u20661\u2069", "\ufeffRG-1", "\u2028RG-1", "RG-1\u2029"):
            for alan in ("kanit_turu", "kanit_ref", "gerekce", "karar_veren", "yonetici_adi"):
                with self.assertRaises(y.GecersizKarar, msg=(alan, repr(kotu))):
                    self.karar(s, y.YURURLUKTE, **{alan: kotu})
        self.assertEqual(self.k.goruntu().gecmis(s), ())

    def test_goruntu_degismez_revizyon_degisir(self):
        s = self.gor("a")
        eski = self.k.goruntu()
        self.karar(s, y.MULGA)
        self.assertEqual(eski.surum_durumu(s), y.BILINMIYOR)
        self.assertNotEqual(eski.revizyon, self.k.goruntu().revizyon)


class DayaniklilikTest(Temel):
    def boz(self, *komutlar):
        """Tetikleyicileri kaldırıp kaydı dışarıdan değiştirir: bozulma benzetimi."""
        c = sqlite3.connect(self.dosya)
        for t in ("olaylar_degismez", "olaylar_silinmez", "uc_silinmez"):
            c.execute("DROP TRIGGER " + t)
        for komut in komutlar:
            c.execute(komut)
        c.commit()
        c.close()

    def hazirla(self):
        s = self.gor("a")
        self.karar(s, y.MULGA)
        return s

    def test_eksik_kayit_bos_olarak_yeniden_olusturulmaz(self):
        yok = os.path.join(self.klasor, "yok.db")
        with self.assertRaises(y.KayitYok):
            y.Kayit.ac(yok)
        self.assertFalse(os.path.exists(yok))
        self.assertEqual(y.saglik(yok)["hata"], "KayitYok")

    def test_var_olan_kaydin_uzerine_olusturulmaz(self):
        s = self.hazirla()
        with self.assertRaises(FileExistsError):
            y.Kayit.olustur(self.dosya)
        self.yeniden_ac()
        self.assertEqual(self.k.goruntu().surum_durumu(s), y.MULGA)

    def test_dosya_izinleri(self):
        self.assertEqual(os.stat(self.dosya).st_mode & 0o777, 0o600)

    def test_eksik_ust_dizin_kayit_hatasi_verir(self):
        with self.assertRaises(y.KayitErisilemiyor):
            y.Kayit.olustur(os.path.join(self.klasor, "yok_dizin", "yeni.db"))

    def test_eksik_veya_degistirilmis_tetikleyiciler_reddedilir(self):
        self.hazirla()
        temiz = self.dosya + ".temiz_trg"
        self.k.kapat()
        shutil.copy(self.dosya, temiz)

        # Tek tek her bir değişmezlik tetikleyicisinin silinmesi, etkisizleştirilmesi veya ek tetikleyici eklenmesi
        senaryolar = (
            ("DROP TRIGGER olaylar_degismez",),
            ("DROP TRIGGER olaylar_silinmez",),
            ("DROP TRIGGER uc_silinmez",),
            ("DROP TRIGGER olaylar_degismez",
             "CREATE TRIGGER olaylar_degismez BEFORE UPDATE ON olaylar BEGIN SELECT 1; END"),
            ("CREATE TABLE fazlalik (x INTEGER)",),
            ("CREATE TRIGGER gizli AFTER INSERT ON olaylar BEGIN SELECT 1; END",),
        )
        for komutlar in senaryolar:
            with self.subTest(komutlar):
                shutil.copy(temiz, self.dosya)
                c = sqlite3.connect(self.dosya)
                for km in komutlar:
                    c.execute(km)
                c.commit()
                c.close()
                with self.assertRaises(y.KayitBozuk):
                    y.Kayit.ac(self.dosya)
                self.assertFalse(y.saglik(self.dosya)["saglam"])

    def test_acikken_yerinde_bozulma_ve_sayfa_onbellegi_yakalanir(self):
        s = self.gor("yerinde")
        self.karar(s, y.MULGA, kanit_ref="RG-YERINDE-ISARET")
        self.assertEqual(self.k.goruntu().son_karar(s).kanit_ref, "RG-YERINDE-ISARET")

        # SQLite başlık sayaçlarına (bayt 24-27) dokunmadan aktif olay baytlarını yerinde boz
        with open(self.dosya, "rb") as f:
            ham = bytearray(f.read())
        konum = ham.index(b"RG-YERINDE-ISARET")
        eski_st = os.stat(self.dosya)
        with open(self.dosya, "r+b") as f:
            f.seek(konum)
            f.write(b"XX-BOZULMUS-BAYT!")
        # mtime geri alınsa bile (st_ctime_ns değişir) açık goruntu() ve dogrula() yakalamalı
        os.utime(self.dosya, ns=(eski_st.st_atime_ns, eski_st.st_mtime_ns))

        for _ in range(2):
            with self.assertRaises(y.KayitBozuk):
                self.k.goruntu()
        with self.assertRaises(y.KayitBozuk):
            self.k.dogrula()

    def test_acikken_degisiklik_fark_edilir(self):
        self.hazirla()
        self.boz("UPDATE olaylar SET veri=replace(veri, 'mulga', 'yururlukte') WHERE tur='karar'")
        for _ in range(2):      # ilk hatadan sonra eski görüntüye dönülmez
            with self.assertRaises(y.KayitBozuk):
                self.k.goruntu()
        with self.assertRaises(y.KayitBozuk):
            self.gor("b")

    def test_bozulma_turleri(self):
        self.hazirla()
        self.k.kapat()
        temiz = self.dosya + ".temiz"
        shutil.copy(self.dosya, temiz)
        for komut in ("DELETE FROM olaylar WHERE sira=3",       # son karar kesilmiş
                      "DELETE FROM olaylar WHERE sira=2",
                      "DELETE FROM olaylar",
                      "DELETE FROM uc",
                      "UPDATE uc SET sira=2",
                      "UPDATE olaylar SET ozet='x' WHERE sira=1",
                      "UPDATE olaylar SET veri='{' WHERE sira=2",
                      "UPDATE olaylar SET veri=x'ff00' WHERE sira=2",
                      "PRAGMA user_version=99",
                      "PRAGMA application_id=1"):
            with self.subTest(komut):
                shutil.copy(temiz, self.dosya)
                self.boz(komut)
                with self.assertRaises(y.KayitBozuk):
                    y.Kayit.ac(self.dosya)
                self.assertFalse(y.saglik(self.dosya)["saglam"])

    def test_zinciri_tutarli_ama_kuralsiz_karar_reddedilir(self):
        self.hazirla()
        c = sqlite3.connect(self.dosya)
        veri, onceki = c.execute("SELECT veri, onceki_ozet FROM olaylar WHERE sira=3").fetchone()
        c.close()
        veri = veri.replace('"kapsam":"tam"', '"kapsam":"kismi"')
        yeni = y._olay_ozeti(3, "karar", veri, onceki)
        self.boz("UPDATE olaylar SET veri='%s', ozet='%s' WHERE sira=3" % (veri, yeni), "UPDATE uc SET ozet='%s'" % yeni)
        with self.assertRaises(y.KayitBozuk):
            self.k.goruntu()

    def test_cop_bos_ve_kesik_dosya(self):
        self.hazirla()
        self.k.kapat()
        with open(self.dosya, "rb") as f:
            tam = f.read()
        for icerik in (b"", b"sqlite degil" * 200, tam[:len(tam) // 2], tam[:100]):
            with self.subTest(len(icerik)):
                with open(self.dosya, "wb") as f:
                    f.write(icerik)
                with self.assertRaises(y.KayitHatasi):
                    y.Kayit.ac(self.dosya)
                with open(self.dosya, "rb") as f:
                    self.assertEqual(f.read(), icerik)      # bozuk dosya onarılmaz, olduğu gibi kalır

    def test_calisirken_silinen_veya_degistirilen_dosya(self):
        self.hazirla()
        yedek = self.dosya + ".yedek"
        shutil.copy(self.dosya, yedek)
        os.unlink(self.dosya)
        with self.assertRaises(y.KayitYok):
            self.k.goruntu()
        os.rename(yedek, self.dosya)
        with self.assertRaises(y.KayitBozuk):
            self.k.goruntu()

    def test_sembolik_bag_ve_klasor_reddedilir(self):
        bag = os.path.join(self.klasor, "bag.db")
        os.symlink(self.dosya, bag)
        for yol in (bag, self.klasor):
            with self.assertRaises(y.KayitErisilemiyor):
                y.Kayit.ac(yol)

    def test_tetikleyiciler_gecmisi_korur(self):
        self.hazirla()
        c = sqlite3.connect(self.dosya)
        self.addCleanup(c.close)
        for komut in ("DELETE FROM olaylar", "UPDATE olaylar SET veri='{}'", "DELETE FROM uc"):
            with self.assertRaises(sqlite3.IntegrityError):
                c.execute(komut)
        c.rollback()

    def test_yarim_kalan_yazma_geri_alinir(self):
        s = self.hazirla()
        r = self.k.goruntu().revizyon
        kod = ("import os,sqlite3,sys;c=sqlite3.connect(sys.argv[1],isolation_level=None);c.execute('PRAGMA cache_size=1');"
               "c.execute('BEGIN IMMEDIATE');"
               "[c.execute('INSERT INTO olaylar VALUES (?,?,?,?,?)',(i,'karar','x'*5000,'',str(i))) for i in range(4,80)];"
               "os._exit(9)")
        self.assertEqual(subprocess.run([sys.executable, "-c", kod, self.dosya], timeout=30).returncode, 9)
        self.assertEqual(self.k.dogrula().revizyon, r)
        self.yeniden_ac()
        self.assertEqual(self.k.goruntu().surum_durumu(s), y.MULGA)

    def test_yazma_hatasi_karari_gorunur_yapmaz(self):
        s = self.gor("a")
        gercek = self.k._ekle

        def hatali(g, olaylar):
            gercek(g, olaylar)
            raise sqlite3.OperationalError("disk dolu (benzetim)")
        self.k._ekle = hatali
        with self.assertRaises(y.KayitErisilemiyor):
            self.karar(s, y.MULGA)
        self.k._ekle = gercek
        self.assertEqual(self.k.goruntu().gecmis(s), ())
        self.karar(s, y.MULGA)
        self.assertEqual(self.k.goruntu().surum_durumu(s), y.MULGA)

    def test_baska_baglantinin_karari_gorulur(self):
        s = self.gor("a")
        diger = self.ac()
        self.karar(s, y.MULGA, k=diger)
        self.assertEqual(self.k.goruntu().surum_durumu(s), y.MULGA)

    def test_es_zamanli_kararlardan_biri_kazanir(self):
        s = self.gor("a")
        kayitlar, sonuc, engel = [self.k, self.k, self.ac(), self.ac()], [], threading.Barrier(4)

        def calis(k):
            engel.wait()
            try:
                self.karar(s, y.MULGA, k=k, beklenen_karar_id=None)
                sonuc.append("tamam")
            except y.KararCakismasi:
                sonuc.append("cakisma")
        isler = [threading.Thread(target=calis, args=(k,)) for k in kayitlar]
        for i in isler:
            i.start()
        for i in isler:
            i.join(30)
        self.assertEqual(sorted(sonuc), ["cakisma"] * 3 + ["tamam"])
        self.assertEqual(len(self.k.dogrula().gecmis(s)), 1)

    def test_kapali_kayit(self):
        self.k.kapat()
        with self.assertRaises(y.KayitErisilemiyor):
            self.k.goruntu()

    def test_saglik_ozeti(self):
        self.hazirla()
        self.gor("b", "b.pdf")
        r = y.saglik(self.dosya)
        self.assertTrue(r["saglam"])
        self.assertEqual((r["surum"], r["karar"], r["durum"]), (2, 1, {y.BILINMIYOR: 1, y.YURURLUKTE: 0, y.MULGA: 1}))

    def test_uygulama_modullerinden_bagimsiz(self):
        kod = ("import sys; sys.path.insert(0, sys.argv[1]); import hs.yururluk; "
               "print(sorted(m for m in sys.modules if m.startswith('hs.')))")
        cikti = subprocess.run([sys.executable, "-B", "-c", kod, KOK], capture_output=True, text=True, timeout=30)
        self.assertEqual(cikti.stdout.strip(), "['hs.yururluk']")


if __name__ == "__main__":
    unittest.main()
