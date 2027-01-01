"""Belge sürümlerinin yürürlük kararları: kalıcı, yalnızca eklenen ve doğrulanan kayıt.

Bu modül hiçbir belgenin hukuki durumunu kendisi belirlemez. Karar yoksa durum "bilinmiyor"dur; "yürürlükte" ve
"mülga" yalnızca yöneticinin kanıt ve tarih girmesiyle oluşur. Kanıt bağlantısı saklanır, açılmaz ve doğrulanmaz.

- Karar dosya yoluna değil içeriğe (SHA-256) bağlıdır. Aynı yola yeni içerik gelirse karar ona taşınmaz.
- Kayıt ayrı bir SQLite dosyasıdır; arama indeksinin silinmesi ya da yeniden kurulması onu etkilemez.
- Her olay bir öncekinin özetini taşır. Kayıt eksik, bozuk ya da tutarsızsa KayitHatasi verilir; hiçbir zaman
  sessizce boş kayıtla devam edilmez, çünkü bu mülga belgeleri yeniden aranabilir yapardı.
- Özet zinciri kazara bozulmayı ve kısmi değişikliği yakalar. Dosyaya tam yazma yetkisi olan birinin zinciri baştan
  kurmasını ya da dosyanın eski bir yedekle değiştirilmesini yakalayamaz.

Uygulamanın başka modüllerini içe aktarmaz. Yetki kontrolü çağıranın sorumluluğundadır.
"""
import hashlib
import json
import os
import re
import sqlite3
import stat
import threading
import time
import unicodedata
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Optional
from urllib.parse import quote

BILINMIYOR, YURURLUKTE, MULGA = "bilinmiyor", "yururlukte", "mulga"
DURUMLAR = (BILINMIYOR, YURURLUKTE, MULGA)

# Kararın belgenin ne kadarını kapsadığı. Kesin durumlar yalnızca TAM ile verilebilir.
TAM, KISMI, DIGER = "tam", "kismi", "diger"     # DIGER: askıya alma, süren iptal davası gibi desteklenmeyen hâller

# Aramada nasıl ele alınacağı
UYGUN, UYARILI, INCELEME, ENGELLI = "uygun", "uyarili", "inceleme", "engelli"

UYGULAMA_KODU = 0x48535955      # "HSYU": başka bir SQLite dosyasının yanlışlıkla açılmasını önler
BICIM = 1
ILK_OZET = "0" * 64
TURKIYE = timezone(timedelta(hours=3))

_OZET_RE = re.compile(r"[0-9a-f]{64}")
_KIMLIK_RE = re.compile(r"[0-9a-f]{32}")
_TARIH_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_KARAR_ALANLARI = ("karar_id", "surum_id", "durum", "kapsam", "gecerlilik_tarihi", "kanit_turu", "kanit_ref",
                   "kanit_tarihi", "gerekce", "karar_veren", "yonetici_id", "yonetici_adi", "onceki_karar_id", "zaman")
_YASAK_KATEGORI = ("Cc", "Cs", "Cf", "Zl", "Zp")

_SEMA = """
CREATE TABLE olaylar (
  sira INTEGER PRIMARY KEY,
  tur TEXT NOT NULL CHECK (tur IN ('surum', 'gozlem', 'karar')),
  veri TEXT NOT NULL,
  onceki_ozet TEXT NOT NULL,
  ozet TEXT NOT NULL UNIQUE
);
CREATE TABLE uc (tek INTEGER PRIMARY KEY CHECK (tek = 1), sira INTEGER NOT NULL, ozet TEXT NOT NULL);
CREATE TRIGGER olaylar_degismez BEFORE UPDATE ON olaylar BEGIN SELECT RAISE(ABORT, 'olay degistirilemez'); END;
CREATE TRIGGER olaylar_silinmez BEFORE DELETE ON olaylar BEGIN SELECT RAISE(ABORT, 'olay silinemez'); END;
CREATE TRIGGER uc_silinmez BEFORE DELETE ON uc BEGIN SELECT RAISE(ABORT, 'uc silinemez'); END;
"""

_BEKLENEN_SEMA = {
    ("table", "olaylar", "olaylar"): (
        "CREATE TABLE olaylar ( sira INTEGER PRIMARY KEY, tur TEXT NOT NULL CHECK "
        "(tur IN ('surum', 'gozlem', 'karar')), veri TEXT NOT NULL, onceki_ozet TEXT NOT NULL, "
        "ozet TEXT NOT NULL UNIQUE )"
    ),
    ("table", "uc", "uc"): (
        "CREATE TABLE uc (tek INTEGER PRIMARY KEY CHECK (tek = 1), sira INTEGER NOT NULL, ozet TEXT NOT NULL)"
    ),
    ("trigger", "olaylar_degismez", "olaylar"): (
        "CREATE TRIGGER olaylar_degismez BEFORE UPDATE ON olaylar BEGIN SELECT RAISE(ABORT, 'olay degistirilemez'); END"
    ),
    ("trigger", "olaylar_silinmez", "olaylar"): (
        "CREATE TRIGGER olaylar_silinmez BEFORE DELETE ON olaylar BEGIN SELECT RAISE(ABORT, 'olay silinemez'); END"
    ),
    ("trigger", "uc_silinmez", "uc"): (
        "CREATE TRIGGER uc_silinmez BEFORE DELETE ON uc BEGIN SELECT RAISE(ABORT, 'uc silinemez'); END"
    ),
}


class KayitHatasi(Exception):
    """Kayıt kullanılamıyor. Çağıran, kurum belgelerini aramaya kapatmalı; "hepsi geçerli" varsaymamalı."""


class KayitYok(KayitHatasi):
    pass


class KayitBozuk(KayitHatasi):
    pass


class KayitErisilemiyor(KayitHatasi):
    """Geçici olabilir: dosya kilitli, disk dolu ya da okunamıyor."""


class GecersizKarar(ValueError):
    """İstek eksik ya da desteklenmiyor; kayda hiçbir şey yazılmadı."""


class KararCakismasi(Exception):
    """Yöneticinin gördüğü karardan sonra başka bir karar girilmiş; kayda hiçbir şey yazılmadı."""


@dataclass(frozen=True)
class Karar:
    karar_id: str
    surum_id: str
    durum: str
    kapsam: Optional[str]
    gecerlilik_tarihi: Optional[str]    # mülgada yürürlükten kalkma, yürürlükteyse teyit edilen tarih
    kanit_turu: Optional[str]
    kanit_ref: Optional[str]
    kanit_tarihi: Optional[str]
    gerekce: str
    karar_veren: str
    yonetici_id: int
    yonetici_adi: str
    onceki_karar_id: Optional[str]
    zaman: float
    sira: int


@dataclass(frozen=True)
class Degerlendirme:
    surum_id: Optional[str]
    durum: str
    kullanim: str
    neden: str
    karar: Optional[Karar] = None


# ---------------------------------------------------------------- Doğrulama
def _metin(deger, ad, sinir, zorunlu=True):
    if deger is None and not zorunlu:
        return None
    if not isinstance(deger, str):
        raise GecersizKarar("%s metin olmalı" % ad)
    deger = unicodedata.normalize("NFC", deger)
    # Görünmez/Bidi/satır ayırıcı karakterler sessizce silinmez; doğrulamada açıkça reddedilir.
    if any(unicodedata.category(c) in _YASAK_KATEGORI and c not in "\n\t" for c in deger):
        raise GecersizKarar("%s görünmez veya geçersiz karakter içeriyor" % ad)
    deger = deger.strip()
    if not deger:
        if zorunlu:
            raise GecersizKarar("%s boş olamaz" % ad)
        return None
    if len(deger) > sinir:
        raise GecersizKarar("%s en fazla %d karakter olabilir" % (ad, sinir))
    return deger


def _tarih(deger, ad, bugun, zorunlu=True):
    if deger is None and not zorunlu:
        return None
    if not isinstance(deger, str) or not _TARIH_RE.fullmatch(deger):
        raise GecersizKarar("%s YYYY-AA-GG biçiminde olmalı" % ad)
    try:
        t = date.fromisoformat(deger)
    except ValueError:
        raise GecersizKarar("%s geçerli bir tarih değil" % ad) from None
    if t > bugun:
        raise GecersizKarar("%s gelecekte olamaz" % ad)
    return deger


def _tam_sayi(deger, en_az):
    return isinstance(deger, int) and not isinstance(deger, bool) and deger >= en_az


def _ozet_denetle(sha256):
    if not isinstance(sha256, str) or not _OZET_RE.fullmatch(sha256):
        raise ValueError("İçerik özeti küçük harfli 64 haneli SHA-256 olmalı")
    return sha256


def yol_duzelt(yol):
    """Belge klasörüne göreli yolu tek biçime getirir (macOS'un ayrık Türkçe harfleri dahil).

    Görünmez/Bidi karakterler ve parça başı/sonu boşluklar sessizce silinmez, açıkça reddedilir.
    """
    if not isinstance(yol, str):
        raise ValueError("Yol metin olmalı")
    yol = unicodedata.normalize("NFC", yol)
    if (not yol or len(yol) > 1024 or yol.startswith("/") or "\\" in yol
            or any(unicodedata.category(c) in _YASAK_KATEGORI for c in yol)
            or any(p in ("", ".", "..") or p != p.strip() for p in yol.split("/"))):
        raise ValueError("Geçersiz göreli yol")
    return yol


def _tr_yol_anahtari(yol):
    # Türkçe büyük/küçük harf eşlemesi: İ <-> i, I <-> ı. Farklı gerçek kelimeler (kil / kıl) ayrılır.
    return unicodedata.normalize("NFC", yol.replace("İ", "i").replace("I", "ı")).casefold()


def _ascii_yol_anahtari(yol):
    # Unicode/ASCII büyük/küçük harf eşlemesi: I <-> i, İ <-> i. kil / kıl yine ayrı kalır.
    return unicodedata.normalize("NFC", yol.replace("İ", "i")).casefold().replace("\u0307", "")


def _karar_dogrula(k, bugun):
    """Karar alanlarını kurallara göre denetler; hem yazarken hem kaydı okurken kullanılır."""
    durum, kapsam = k["durum"], k["kapsam"]
    if durum not in DURUMLAR:
        raise GecersizKarar("Desteklenmeyen durum: %r" % (durum,))
    if kapsam not in (None, TAM, KISMI, DIGER):
        raise GecersizKarar("Desteklenmeyen kapsam: %r" % (kapsam,))
    kesin = durum != BILINMIYOR
    if kesin and kapsam != TAM:
        raise GecersizKarar("'%s' yalnızca belgenin tamamı için verilebilir. Kısmi ya da farklı hâllerde durum "
                            "'bilinmiyor', kapsam 'kismi' veya 'diger' olarak kaydedilmeli" % durum)
    if not kesin and kapsam == TAM:
        raise GecersizKarar("'bilinmiyor' kararı 'tam' kapsamla verilemez")
    kanit = kapsam is not None      # düz "bilinmiyor"a dönüş için gerekçe yeter
    sonuc = dict(k)
    sonuc["kanit_turu"] = _metin(k["kanit_turu"], "Kanıt türü", 100, kanit)
    sonuc["kanit_ref"] = _metin(k["kanit_ref"], "Kanıt referansı", 2000, kanit)
    sonuc["kanit_tarihi"] = _tarih(k["kanit_tarihi"], "Kanıt tarihi", bugun, kanit)
    sonuc["gecerlilik_tarihi"] = _tarih(k["gecerlilik_tarihi"], "Geçerlilik tarihi", bugun, kanit)
    sonuc["gerekce"] = _metin(k["gerekce"], "Gerekçe", 4000)
    sonuc["karar_veren"] = _metin(k["karar_veren"], "Karar veren", 200)
    sonuc["yonetici_adi"] = _metin(k["yonetici_adi"], "Yönetici adı", 200)
    if not _tam_sayi(k["yonetici_id"], 1):
        raise GecersizKarar("Yönetici kimliği geçersiz")
    return sonuc


def icerik_ozeti(dosya):
    """Normal bir dosyayı sembolik bağ izlemeden okur ve (sha256, boyut) döndürür.

    Okuma sırasında yerinde değişiklik, atomik değiştirme (os.replace) veya silme olursa OSError verir.
    """
    yol_once = os.lstat(dosya)
    if not stat.S_ISREG(yol_once.st_mode):
        raise OSError("Belge normal bir dosya değil")
    bayrak = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(dosya, bayrak)
    h, boyut = hashlib.sha256(), 0
    try:
        with os.fdopen(fd, "rb") as f:
            fd = -1
            once = os.fstat(f.fileno())
            if (not stat.S_ISREG(once.st_mode)
                    or (once.st_dev, once.st_ino) != (yol_once.st_dev, yol_once.st_ino)):
                raise OSError("Dosya açılırken değişti")
            for blok in iter(lambda: f.read(1 << 20), b""):
                h.update(blok)
                boyut += len(blok)
            sonra = os.fstat(f.fileno())
            try:
                yol_sonra = os.lstat(dosya)
            except FileNotFoundError:
                raise OSError("Dosya okunurken silindi") from None
    finally:
        if fd >= 0:
            os.close(fd)
    if (not stat.S_ISREG(yol_sonra.st_mode)
            or (once.st_dev, once.st_ino) != (yol_sonra.st_dev, yol_sonra.st_ino)
            or (once.st_size, once.st_mtime_ns, once.st_ctime_ns)
            != (sonra.st_size, sonra.st_mtime_ns, sonra.st_ctime_ns)
            or (once.st_size, once.st_mtime_ns, once.st_ctime_ns)
            != (yol_sonra.st_size, yol_sonra.st_mtime_ns, yol_sonra.st_ctime_ns)
            or boyut != sonra.st_size):
        raise OSError("Dosya okunurken değişti")
    return h.hexdigest(), boyut


# ---------------------------------------------------------------- Görüntü
def _kanonik(veri):
    return json.dumps(veri, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _olay_ozeti(sira, tur, veri, onceki):
    return hashlib.sha256(("%d\n%s\n%s\n%s" % (sira, onceki, tur, veri)).encode("utf-8")).hexdigest()


def _sart(kosul, aciklama):
    if not kosul:
        raise ValueError(aciklama)


class Goruntu:
    """Kaydın belirli bir andaki değişmeyen hâli. Bir soru boyunca aynı görüntü kullanılmalı."""

    def __init__(self, onceki=None):
        self._surumler = dict(onceki._surumler) if onceki else {}          # surum_id -> (sha256, boyut, zaman)
        self._ozetler = dict(onceki._ozetler) if onceki else {}            # sha256 -> surum_id
        self._tam_yollar = dict(onceki._tam_yollar) if onceki else {}      # birebir NFC yol -> ((surum_id, sira), ...)
        self._tr_yollar = dict(onceki._tr_yollar) if onceki else {}        # TR küçük harf -> ((yol, surum_id, sira), ...)
        self._ascii_yollar = dict(onceki._ascii_yollar) if onceki else {}  # Unicode/ASCII -> ((yol, surum_id, sira), ...)
        self._kararlar = dict(onceki._kararlar) if onceki else {}          # surum_id -> (Karar, ...)
        self._karar_kimlikleri = set(onceki._karar_kimlikleri) if onceki else set()
        self.sira = onceki.sira if onceki else 0
        self.revizyon = onceki.revizyon if onceki else ILK_OZET            # her olayda değişir; önbellek anahtarı olur

    def _uygula(self, sira, tur, veri, ozet):
        """Tek olayı işler. Yalnızca kurulum sırasında çağrılır; tutarsızlıkta hata verir."""
        v = json.loads(veri)
        _sart(isinstance(v, dict) and _kanonik(v) == veri, "olay biçimi")
        zaman = v.get("zaman")
        _sart(isinstance(zaman, (int, float)) and not isinstance(zaman, bool) and zaman > 0, "olay zamanı")
        if tur == "surum":
            _sart(set(v) == {"surum_id", "sha256", "boyut", "zaman"}, "sürüm alanları")
            kimlik = v["surum_id"]
            _sart(isinstance(kimlik, str) and _KIMLIK_RE.fullmatch(kimlik), "sürüm kimliği")
            _ozet_denetle(v["sha256"])
            _sart(_tam_sayi(v["boyut"], 0), "boyut")
            _sart(kimlik not in self._surumler and v["sha256"] not in self._ozetler, "yinelenen sürüm")
            self._surumler[kimlik] = (v["sha256"], v["boyut"], zaman)
            self._ozetler[v["sha256"]] = kimlik
        elif tur == "gozlem":
            _sart(set(v) == {"surum_id", "yol", "zaman"}, "gözlem alanları")
            _sart(v["surum_id"] in self._surumler, "bilinmeyen sürüm")
            yol = v["yol"]
            _sart(yol_duzelt(yol) == yol, "yol biçimi")
            sid = v["surum_id"]
            self._tam_yollar[yol] = self._tam_yollar.get(yol, ()) + ((sid, sira),)
            tr_a = _tr_yol_anahtari(yol)
            self._tr_yollar[tr_a] = self._tr_yollar.get(tr_a, ()) + ((yol, sid, sira),)
            asc_a = _ascii_yol_anahtari(yol)
            self._ascii_yollar[asc_a] = self._ascii_yollar.get(asc_a, ()) + ((yol, sid, sira),)
        elif tur == "karar":
            _sart(set(v) == set(_KARAR_ALANLARI), "karar alanları")
            _sart(v["surum_id"] in self._surumler, "bilinmeyen sürüm")
            _sart(isinstance(v["karar_id"], str) and _KIMLIK_RE.fullmatch(v["karar_id"])
                  and v["karar_id"] not in self._karar_kimlikleri, "karar kimliği")
            _sart(_karar_dogrula(v, datetime.fromtimestamp(zaman, TURKIYE).date()) == v, "karar içeriği")
            eski = self._kararlar.get(v["surum_id"], ())
            _sart(v["onceki_karar_id"] == (eski[-1].karar_id if eski else None), "karar sırası")
            self._kararlar[v["surum_id"]] = eski + (Karar(sira=sira, **v),)
            self._karar_kimlikleri.add(v["karar_id"])
        else:
            raise ValueError("bilinmeyen olay türü")
        self.sira, self.revizyon = sira, ozet

    def surum_bul(self, sha256):
        return self._ozetler.get(_ozet_denetle(sha256))

    def gecmis(self, surum_id):
        """Sürümün bütün kararları, eskiden yeniye."""
        if surum_id not in self._surumler:
            raise KeyError(surum_id)
        return self._kararlar.get(surum_id, ())

    def son_karar(self, surum_id):
        kararlar = self._kararlar.get(surum_id, ())
        return kararlar[-1] if kararlar else None

    def surum_durumu(self, surum_id):
        """Geçmiş atıflar için: kayıtlı sürümün güncel durumu. Tanınmayan kimlikte None; tahmin yapılmaz."""
        if not isinstance(surum_id, str) or surum_id not in self._surumler:
            return None
        k = self.son_karar(surum_id)
        return k.durum if k else BILINMIYOR

    def degerlendir(self, yol, sha256):
        """Şu anda bu yolda duran içeriğin aramada nasıl ele alınacağı."""
        yol = yol_duzelt(yol)
        kimlik = self.surum_bul(sha256)
        if kimlik is None:
            return Degerlendirme(None, BILINMIYOR, INCELEME, "Bu içerik kayda alınmamış")
        k = self.son_karar(kimlik)
        if k and k.durum == MULGA:
            return Degerlendirme(kimlik, MULGA, ENGELLI, "Yönetici kararıyla yürürlükten kalkmış", k)
        if k and k.kapsam == KISMI:
            return Degerlendirme(kimlik, BILINMIYOR, INCELEME, "Belgenin bir kısmı yürürlükten kalkmış olabilir", k)
        if k and k.kapsam == DIGER:
            return Degerlendirme(kimlik, BILINMIYOR, INCELEME, "Yürürlük hâli desteklenen durumlara uymuyor", k)

        # Birebir aynı yolda veya Türkçe/Unicode harf normalizasyonuyla çakışan yollardaki diğer sürümler:
        # kayıtlar birleştirilmez ve durum aktarılmaz; kritik karar veya çakışma varsa fail-closed INCELEME.
        ilgili = {eski for eski, _ in self._tam_yollar.get(yol, ()) if eski != kimlik}
        cakisan = {}
        for depo, anahtar in ((self._tr_yollar, _tr_yol_anahtari(yol)),
                              (self._ascii_yollar, _ascii_yol_anahtari(yol))):
            for diger_yol, eski, gozlem_sira in depo.get(anahtar, ()):
                if eski == kimlik:
                    continue
                ilgili.add(eski)
                if diger_yol != yol:
                    key = (diger_yol, eski)
                    if gozlem_sira > cakisan.get(key, 0):
                        cakisan[key] = gozlem_sira

        for eski in ilgili:
            e = self.son_karar(eski)
            if not e or (k is not None and k.sira >= e.sira):
                continue
            if e.durum == MULGA:
                return Degerlendirme(kimlik, BILINMIYOR, INCELEME,
                                     "Aynı veya çakışan yoldaki başka bir sürüm yürürlükten kalkmış", k)
            if e.kapsam in (KISMI, DIGER):
                return Degerlendirme(kimlik, BILINMIYOR, INCELEME,
                                     "Aynı veya çakışan yoldaki başka bir sürüm inceleme kapsamında", k)
            if k and k.durum == YURURLUKTE and e.durum == YURURLUKTE:
                return Degerlendirme(kimlik, BILINMIYOR, INCELEME,
                                     "Aynı veya çakışan yolda daha yeni yürürlükte kararı olan başka bir sürüm var", k)

        for gozlem_sira in cakisan.values():
            if k is None or k.sira < gozlem_sira:
                return Degerlendirme(kimlik, BILINMIYOR, INCELEME,
                                     "Yol normalizasyon çakışması: farklı harf biçimiyle başka bir sürüm kayıtlı", k)

        if k and k.durum == YURURLUKTE:
            return Degerlendirme(kimlik, YURURLUKTE, UYGUN, "%s itibarıyla yönetici teyidi var" % k.gecerlilik_tarihi, k)
        return Degerlendirme(kimlik, BILINMIYOR, UYARILI, "Yürürlük durumu teyit edilmedi", k)

    def ozet(self):
        """Yönetici ekranı için sayılar (sürüm başına güncel durum)."""
        sayi = {d: 0 for d in DURUMLAR}
        for s in self._surumler:
            sayi[self.surum_durumu(s)] += 1
        return {"surum": len(self._surumler), "durum": sayi, "karar": len(self._karar_kimlikleri),
                "olay": self.sira, "revizyon": self.revizyon}


def aranabilir(degerlendirme, *, bilinmeyen_aransin):
    """Aramaya girer mi? Durumu bilinmeyen belgeler için seçim kurumundur; bu yüzden varsayılanı yoktur."""
    if not isinstance(bilinmeyen_aransin, bool):
        raise TypeError("bilinmeyen_aransin açıkça True ya da False olmalı")
    return degerlendirme.kullanim == UYGUN or (degerlendirme.kullanim == UYARILI and bilinmeyen_aransin)


# ---------------------------------------------------------------- Kayıt
class Kayit:
    """Yürürlük kaydı. İlk kurulumda Kayit.olustur(), sonra her açılışta Kayit.ac() kullanılır.

    Ayrı tutulmaları bilinçlidir: var olması gereken kayıt kaybolmuşsa ac() yenisini oluşturmaz, KayitYok verir."""

    def __init__(self, dosya, saat):
        self._dosya, self._saat = os.path.abspath(dosya), saat
        self._kilit = threading.RLock()
        self._goruntu = None
        self._surum_no = None
        self._dosya_izi = None
        self._kapali = False
        try:
            bilgi = os.lstat(self._dosya)
        except FileNotFoundError:
            raise KayitYok("Yürürlük kaydı bulunamadı: %s" % self._dosya) from None
        except OSError as e:
            raise KayitErisilemiyor("Yürürlük kaydına erişilemiyor: %s" % e) from e
        if not stat.S_ISREG(bilgi.st_mode):
            raise KayitErisilemiyor("Yürürlük kaydı normal bir dosya değil")
        self._kimlik = (bilgi.st_dev, bilgi.st_ino)
        self._c = self._baglan(self._dosya)

    @staticmethod
    def _baglan(dosya):
        # mode=rw: dosya yoksa SQLite boş bir tane oluşturmasın
        try:
            c = sqlite3.connect("file:%s?mode=rw" % quote(os.fsencode(dosya)), uri=True, timeout=15,
                                isolation_level=None, check_same_thread=False)
        except sqlite3.Error as e:
            raise KayitErisilemiyor("Yürürlük kaydı açılamadı: %s" % e) from e
        try:
            for ayar in ("synchronous=FULL", "fullfsync=ON", "recursive_triggers=ON", "trusted_schema=OFF"):
                c.execute("PRAGMA " + ayar)
        except sqlite3.Error as e:
            c.close()
            raise KayitBozuk("Yürürlük kaydı okunamadı: %s" % e) from e
        return c

    @classmethod
    def olustur(cls, dosya, *, saat=time.time):
        """Yeni ve boş kayıt oluşturur. Dosya varsa dokunmaz, FileExistsError verir."""
        dosya = os.path.abspath(dosya)
        try:
            os.close(os.open(dosya, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600))
        except FileExistsError:
            raise
        except OSError as e:
            raise KayitErisilemiyor("Yürürlük kaydı oluşturulamadı: %s" % e) from e
        c = None
        try:
            c = cls._baglan(dosya)
            c.executescript("BEGIN IMMEDIATE;%sINSERT INTO uc VALUES (1, 0, '%s');PRAGMA application_id=%d;"
                            "PRAGMA user_version=%d;COMMIT;" % (_SEMA, ILK_OZET, UYGULAMA_KODU, BICIM))
        except BaseException as e:
            if c:
                c.close()
                c = None
            os.unlink(dosya)    # az önce bu çağrının oluşturduğu, içi boş dosya
            if isinstance(e, sqlite3.Error):
                raise KayitErisilemiyor("Yürürlük kaydı oluşturulamadı: %s" % e) from e
            raise
        finally:
            if c:
                c.close()
        return cls.ac(dosya, saat=saat)

    @classmethod
    def ac(cls, dosya, *, saat=time.time):
        """Var olan kaydı açar ve tamamını doğrular. Eksik ya da bozuksa KayitHatasi verir."""
        k = cls(dosya, saat)
        try:
            k.dogrula()
        except BaseException:
            k.kapat()
            raise
        return k

    def kapat(self):
        with self._kilit:
            self._kapali = True
            self._goruntu = None
            self._dosya_izi = None
            if self._c is not None:
                self._c.close()
                self._c = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.kapat()

    def _dosya_denetle(self):
        if self._kapali:
            raise KayitErisilemiyor("Yürürlük kaydı kapatılmış")
        try:
            bilgi = os.lstat(self._dosya)
        except FileNotFoundError:
            raise KayitYok("Yürürlük kaydı çalışırken silinmiş ya da taşınmış") from None
        except OSError as e:
            raise KayitErisilemiyor("Yürürlük kaydına erişilemiyor: %s" % e) from e
        if not stat.S_ISREG(bilgi.st_mode) or (bilgi.st_dev, bilgi.st_ino) != self._kimlik:
            raise KayitBozuk("Yürürlük kaydı çalışırken başka bir dosyayla değiştirilmiş")
        return (bilgi.st_size, bilgi.st_mtime_ns, bilgi.st_ctime_ns)

    def _yeniden_baglan(self):
        """SQLite sayfa önbelleğini sıfırlamak için taze bağlantı açar (kilit altında, işlem dışında)."""
        eski, self._c = self._c, None
        self._goruntu = None
        self._surum_no = None
        self._dosya_izi = None
        if eski is not None:
            try:
                eski.close()
            except sqlite3.Error:
                pass
        self._c = self._baglan(self._dosya)

    @contextmanager
    def _islem(self, tur, *, tazele=False):
        """Kilitli SQLite işlemi; dosya izi değiştiyse veya tazele=True ise soğuk bağlantıyla doğrular."""
        with self._kilit:
            iz = self._dosya_denetle()
            if tazele or self._c is None or self._goruntu is None or iz != self._dosya_izi:
                self._yeniden_baglan()
            try:
                self._c.execute("BEGIN " + tur)
                try:
                    yield iz
                    self._c.execute("COMMIT")
                except BaseException:
                    if self._c is not None and self._c.in_transaction:
                        self._c.execute("ROLLBACK")
                    raise
            except sqlite3.OperationalError as e:
                self._goruntu = None
                self._dosya_izi = None
                raise KayitErisilemiyor("Yürürlük kaydı okunamadı ya da yazılamadı: %s" % e) from e
            except sqlite3.Error as e:
                self._goruntu = None
                self._dosya_izi = None
                raise KayitBozuk("Yürürlük kaydı bozuk: %s" % e) from e
            except KayitHatasi:
                self._goruntu = None
                self._dosya_izi = None
                raise

    @staticmethod
    def _sema_denetle(c):
        bulunan = {}
        for tur, ad, tablo, sql in c.execute("SELECT type, name, tbl_name, sql FROM sqlite_master"):
            if tur == "index" and ad.startswith("sqlite_autoindex_") and sql is None and tablo in ("olaylar", "uc"):
                continue
            anahtar = (tur, ad, tablo)
            beklenen = _BEKLENEN_SEMA.get(anahtar)
            if beklenen is None or re.sub(r"\s+", " ", (sql or "").strip()) != beklenen:
                raise KayitBozuk("Yürürlük kaydının şeması veya değişmezlik tetikleyicileri bozulmuş")
            bulunan[anahtar] = True
        if len(bulunan) != len(_BEKLENEN_SEMA):
            raise KayitBozuk("Yürürlük kaydında eksik tablo veya değişmezlik tetikleyicisi var")

    def _tam_oku(self):
        c = self._c
        if c.execute("PRAGMA application_id").fetchone()[0] != UYGULAMA_KODU:
            raise KayitBozuk("Dosya bir yürürlük kaydı değil ya da kurulumu yarım kalmış")
        bicim = c.execute("PRAGMA user_version").fetchone()[0]
        if bicim != BICIM:
            raise KayitBozuk("Yürürlük kaydının biçimi desteklenmiyor: %s" % bicim)
        if [r[0] for r in c.execute("PRAGMA integrity_check")] != ["ok"]:
            raise KayitBozuk("Yürürlük kaydının dosya bütünlüğü bozuk")
        self._sema_denetle(c)
        g, beklenen = Goruntu(), 1
        for sira, tur, veri, onceki, ozet in c.execute(
                "SELECT sira, tur, veri, onceki_ozet, ozet FROM olaylar ORDER BY sira"):
            try:
                _sart(sira == beklenen, "eksik olay")
                _sart(onceki == g.revizyon and ozet == _olay_ozeti(sira, tur, veri, onceki), "özet zinciri")
                g._uygula(sira, tur, veri, ozet)
            except (ValueError, TypeError, KeyError, OverflowError, OSError, RecursionError) as e:
                raise KayitBozuk("Yürürlük kaydının %s. olayı geçersiz: %s" % (beklenen, e)) from e
            beklenen += 1
        if c.execute("SELECT sira, ozet FROM uc").fetchall() != [(g.sira, g.revizyon)]:
            raise KayitBozuk("Yürürlük kaydının son olayları eksik")
        return g

    def _guncel(self, iz):
        """Açık işlem içinde: başka bir bağlantı yazdıysa kaydı baştan doğrulayarak okur."""
        no = self._c.execute("PRAGMA data_version").fetchone()[0]
        if self._goruntu is None or no != self._surum_no:
            self._goruntu = None
            self._goruntu, self._surum_no, self._dosya_izi = self._tam_oku(), no, iz
        return self._goruntu

    def dogrula(self):
        """Diskteki kaydın tamamını taze bağlantıyla (soğuk önbellekle) yeniden denetler ve güncel görüntüyü döndürür."""
        with self._islem("DEFERRED", tazele=True) as iz:
            self._c.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchall()
            return self._guncel(iz)

    def goruntu(self):
        with self._islem("DEFERRED") as iz:
            # data_version'ın işlemle aynı anı göstermesi için önce okuma kilidi alınır
            self._c.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchall()
            return self._guncel(iz)

    def _ekle(self, g, olaylar):
        """Açık yazma işleminde olayları ekler; yeni görüntüyü döndürür (henüz yayımlamaz)."""
        yeni = Goruntu(g)
        for tur, veri in olaylar:
            sira, onceki, metin = yeni.sira + 1, yeni.revizyon, _kanonik(veri)
            ozet = _olay_ozeti(sira, tur, metin, onceki)
            yeni._uygula(sira, tur, metin, ozet)
            self._c.execute("INSERT INTO olaylar VALUES (?,?,?,?,?)", (sira, tur, metin, onceki, ozet))
        self._c.execute("UPDATE uc SET sira=?, ozet=? WHERE tek=1", (yeni.sira, yeni.revizyon))
        return yeni

    def gozlem_kaydet(self, yol, sha256, boyut):
        """Bir yolda görülen içeriği kaydeder ve kalıcı surum_id döndürür. Durum atamaz.

        Aynı içerik her yerde aynı sürümdür. Birebir aynı yolda değişiklik yoksa kayda yazmaz."""
        yol = yol_duzelt(yol)
        _ozet_denetle(sha256)
        if not _tam_sayi(boyut, 0):
            raise ValueError("Boyut sıfır ya da pozitif tam sayı olmalı")
        with self._kilit:
            yeni = None
            with self._islem("IMMEDIATE") as iz:
                g, zaman, olaylar = self._guncel(iz), float(self._saat()), []
                kimlik = g.surum_bul(sha256)
                if kimlik is None:
                    kimlik = uuid.uuid4().hex
                    olaylar.append(("surum", {"surum_id": kimlik, "sha256": sha256, "boyut": boyut, "zaman": zaman}))
                elif g._surumler[kimlik][1] != boyut:
                    raise ValueError("Aynı içerik özeti farklı boyutla bildirildi")
                if g._tam_yollar.get(yol, ((None, 0),))[-1][0] != kimlik:
                    olaylar.append(("gozlem", {"surum_id": kimlik, "yol": yol, "zaman": zaman}))
                if olaylar:
                    yeni = self._ekle(g, olaylar)
            if yeni:
                self._goruntu = yeni
                self._dosya_izi = self._dosya_denetle()
            return kimlik

    def karar_kaydet(self, surum_id, durum, *, kapsam=None, yonetici_id, yonetici_adi, karar_veren, gerekce,
                     beklenen_karar_id, kanit_turu=None, kanit_ref=None, kanit_tarihi=None, gecerlilik_tarihi=None):
        """Yönetici kararını geçmişe ekler ve Karar döndürür. Eski kararlar değişmez.

        beklenen_karar_id: yöneticinin ekranda gördüğü son kararın kimliği (hiç yoksa None)."""
        with self._kilit:
            with self._islem("IMMEDIATE") as iz:
                g, zaman = self._guncel(iz), float(self._saat())
                if not isinstance(surum_id, str) or surum_id not in g._surumler:
                    raise GecersizKarar("Sürüm kayıtlı değil")
                son = g.son_karar(surum_id)
                veri = _karar_dogrula({
                    "karar_id": uuid.uuid4().hex, "surum_id": surum_id, "durum": durum, "kapsam": kapsam,
                    "gecerlilik_tarihi": gecerlilik_tarihi, "kanit_turu": kanit_turu, "kanit_ref": kanit_ref,
                    "kanit_tarihi": kanit_tarihi, "gerekce": gerekce, "karar_veren": karar_veren,
                    "yonetici_id": yonetici_id, "yonetici_adi": yonetici_adi,
                    "onceki_karar_id": son.karar_id if son else None, "zaman": zaman,
                }, datetime.fromtimestamp(zaman, TURKIYE).date())
                if beklenen_karar_id != veri["onceki_karar_id"]:
                    raise KararCakismasi("Bu sürüm için başka bir karar girilmiş. Güncel kararı görüp yeniden deneyin")
                yeni = self._ekle(g, [("karar", veri)])
            self._goruntu = yeni
            self._dosya_izi = self._dosya_denetle()
            return yeni.son_karar(surum_id)


def saglik(dosya):
    """Kaydı değiştirmeden denetler; yönetici ekranında göstermek için sonucu sözlük olarak verir."""
    try:
        with Kayit.ac(dosya) as k:
            return {"saglam": True, "hata": None, **k.goruntu().ozet()}
    except KayitHatasi as e:
        return {"saglam": False, "hata": type(e).__name__, "aciklama": str(e)}
