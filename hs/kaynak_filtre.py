"""Arama için salt okunur onaylı ana dizin. Öneri dosyaları ve belge metinleri burada okunmaz.

Bu dizin aynı zamanda aramanın giriş kapısıdır: geçerli insan onayı, sürümü ve dosya özeti (rag.file_hash,
bugün SHA-1) eşleşmeyen belge hiçbir aramaya, filtreye veya kaynak listesine girmez.
"""
import hashlib
import json
import os
import re
import unicodedata
import warnings
import zipfile
from collections import Counter
from functools import lru_cache

CATALOG = "HSU_Sohbet_Botu_Kaynak_Dizini.xlsx"
CHANGED = "Kaynak listesi değişti. Filtreleri açıp güncel seçenekleri yeniden seçin."
APPROVED_STATUS = "Onaylandı"
MAX_CATALOG_BYTES = 25 * 1024 * 1024
MAX_ZIP_ENTRIES = 5000
MAX_ZIP_UNCOMPRESSED = 100 * 1024 * 1024
_TRACKED_COLS = (
    "Kaynak ID",
    "Standart Dosya Adı (.docx)",
    "Normlar Hiyerarşisi Kategorisi",
    "Halk Sağlığı Ana Alan Teması",
    "İkincil / İlişkili Alan Temaları (Noktalı Virgülle)",
    "Durum",
    "Versiyon",
    "Onaylanan Versiyon",
    "Onaylanan Hash",
)


# Dışlanan belgelerin yöneticiye gösterilen nedenleri
REASONS = {
    "dizin": "Kaynak dizini kullanılamıyor",
    "kayit_yok": "Kaynak dizininde kaydı yok",
    "cift_kimlik": "Kimlik dizinde birden fazla satırda geçiyor veya dosya adıyla çelişiyor",
    "onay_yok": "İnsan onayı yok",
    "surum": "Onaylanan sürüm güncel sürümle eşleşmiyor",
    "ozet_yok": "Onaylanan dosya özeti yok",
    "ozet_uyusmuyor": "Dosya onaylanan özetle eşleşmiyor",
    "siniflandirma": "Kategori veya tema kaydı çelişkili",
    "klasor": "Klasör, onaylı kategoriyle çelişiyor",
    "ayni_ad": "Aynı kaynak adına sahip birden fazla dosya var",
}


class FilterError(ValueError):
    status = 400


class StaleFilter(FilterError):
    status = 409


def canonical(text):
    return unicodedata.normalize("NFC", text).casefold()


def _text(value):
    return unicodedata.normalize("NFC", value.strip()) if isinstance(value, str) and not value.lstrip().startswith("=") else ""


def _scalar_text(value):
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, str):
        return _text(value)
    if isinstance(value, (int, float)):
        return str(value).strip()
    return ""


def _stem(name):
    # Ana dizindeki standart dosya adı genellikle uzantısızdır.
    stem = re.sub(r"\.(pdf|docx?|xls[xm]?|pptx|txt|md|rtf|odt|html?|csv)$", "", name, flags=re.I)
    return re.sub(r"^([a-z]{3})[_-](\d{3,4})(?=_|-|$)",
                  lambda m: "%s_%04d" % (m[1], int(m[2])), canonical(stem))


def _id_key(value):
    """Kimliğin yazım farklarından bağımsız anahtarı: GNR_1, gnr 0001 ve GNR-0001 aynı kimliktir."""
    if value is None or isinstance(value, bool):
        return None
    m = re.match(r"[\W_]*([^\W\d_]{3})[\W_]*(\d+)", unicodedata.normalize("NFKC", str(value)))
    return "%s-%04d" % (m[1].upper(), int(m[2])) if m else None


def _check_zip_safety(path):
    if os.path.islink(path):
        raise ValueError("Sembolik bağlantı dizin dosyası kabul edilmez")
    if os.path.getsize(path) > MAX_CATALOG_BYTES:
        raise ValueError("Dizin dosyası boyut sınırını aşıyor")
    with zipfile.ZipFile(path, "r") as zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise ValueError("Dizin arşivinde çok fazla girdi var")
        if sum(max(0, i.file_size) for i in infos) > MAX_ZIP_UNCOMPRESSED:
            raise ValueError("Dizin arşivi açılmış boyut sınırını aşıyor")


def _parse(book):
    categories, themes = {}, {}
    for row in book["KATEGORI_SOZLUGU"].iter_rows(min_row=5, max_col=4, values_only=True):
        category, prefix, _, theme = map(_text, row)
        if re.match(r"^\d{2}\. ", category) and re.fullmatch(r"[A-Z]{3}", prefix):
            if category in categories:
                raise ValueError("Çakışan kategori kodu")
            categories[category] = prefix
        if re.match(r"^\d{2}\. ", theme):
            if theme[:2] in themes:
                raise ValueError("Çakışan tema kodu")
            themes[theme[:2]] = theme
    rows = book["VERITABANI"].iter_rows(values_only=True)
    header = next(row for row in rows if row and row[0] == "Kaynak ID")
    header = [col.strip() if isinstance(col, str) else col for col in header]
    if header.count("Kaynak ID") != 1 or header.count("Standart Dosya Adı (.docx)") != 1:
        raise ValueError("Ana dizin sütunları bulunamadı")
    for col in _TRACKED_COLS:
        if header.count(col) > 1:
            raise ValueError("Ana dizinde yinelenen sütun: %s" % col)
    records, counts = [], Counter()
    for row in rows:
        if not row:
            continue
        fields = dict(zip(header, row))
        # Onaysız, kimliği boş veya farklı yazılmış satır da aynı kimliği çelişkili yapar.
        keys = {_id_key(row[0]), _id_key(fields["Standart Dosya Adı (.docx)"])} - {None}
        if not keys and not row[0]:
            continue
        counts.update(keys)
        records.append((
            _text(row[0]).upper(),
            _text(fields["Standart Dosya Adı (.docx)"]),
            _text(fields.get("Normlar Hiyerarşisi Kategorisi")),
            _text(fields.get("Halk Sağlığı Ana Alan Teması")),
            _text(fields.get("İkincil / İlişkili Alan Temaları (Noktalı Virgülle)")),
            _text(fields.get("Durum")),
            _scalar_text(fields.get("Versiyon")),
            _scalar_text(fields.get("Onaylanan Versiyon")),
            _scalar_text(fields.get("Onaylanan Hash")),
        ))
    raw_digest = hashlib.sha256(json.dumps({
        "categories": sorted(categories.items()),
        "themes": sorted(themes.items()),
        "records": records,
        "ids": sorted(counts.items()),
    }, ensure_ascii=False).encode("utf-8")).hexdigest()
    result = {}
    problems = {key: "cift_kimlik" for key, n in counts.items() if n > 1}
    for kid, name, category, main, other, status, version, approved_version, approved_hash in records:
        stem = _stem(name)
        key = _id_key(kid)
        if key in problems:
            continue
        if (not re.fullmatch(r"[A-Z]{3}-\d{4}", kid)
                or not re.match(re.escape(_stem(kid)) + r"(?:[_-]|$)", stem)):
            for k in {key, _id_key(name)} - {None}:
                problems[k] = "cift_kimlik"
            continue
        # Fail-closed insan onayı: yalnızca Onaylandı + sürüm ve içerik özeti bağlı satırlar.
        if status != APPROVED_STATUS:
            problems[key] = "onay_yok"
            continue
        if not version or approved_version != version:
            problems[key] = "surum"
            continue
        if not approved_hash:
            problems[key] = "ozet_yok"
            continue
        problems[key] = "siniflandirma"  # aşağıdaki denetimlerin hepsi geçilirse kaldırılır
        if category and categories.get(category) != kid[:3]:
            continue  # Çelişen tip/kimlik için klasör veya dosya adından tahmin yürütme.
        if main and themes.get(main[:2]) != main:
            continue  # Sözlükle birebir uyuşmayan ana tema bozuk sayılır.
        labels = set()
        if main:
            labels.add(main)
        bad_secondary = False
        for label in other.split(";"):
            label = label.strip()
            if not label:
                continue
            if themes.get(label[:2]) != label:
                bad_secondary = True
                break
            labels.add(label)
        if bad_secondary or (labels and not main):
            continue
        del problems[key]
        result[stem] = (category, sorted(labels), version, approved_hash)
    return result, problems, raw_digest


@lru_cache(maxsize=2)
def _read(path, stamp):
    import openpyxl
    _check_zip_safety(path)
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="Data Validation extension is not supported.*")
        book = openpyxl.load_workbook(path, read_only=True, data_only=False, keep_links=False)
        try:
            return _parse(book)
        finally:
            book.close()


def _metadata():
    # Açık yapılandırma olmadan Masaüstü veya başka bir Excel otomatik otorite yapılmaz.
    path = (os.environ.get("HS_KAYNAK_DIZINI") or "").strip()
    if not path:
        return ({}, {}, ""), "unconfigured"
    try:
        st = os.lstat(path)
        if os.path.islink(path):
            return ({}, {}, ""), "invalid"
        return _read(path, (st.st_ino, st.st_mtime_ns, st.st_ctime_ns, st.st_size)), "ok"
    except FileNotFoundError:
        return ({}, {}, ""), "missing"
    except Exception:  # Bozuk/uyumsuz Excel sohbeti veya ada göre seçimi kapatmamalı.
        return ({}, {}, ""), "invalid"


class Catalog:
    """Yalnızca onayı geçerli, güncel dosyalar. `excluded` dışlananların nedenini yöneticiye açıklar."""
    def __init__(self, files):
        (metadata, problems, raw_digest), state = _metadata() if files else (({}, {}, ""), "empty")
        stems = Counter(_stem(os.path.basename(rel)) for rel in files)
        self.items, self.excluded = {}, {}
        categories, themes, versions = set(), set(), []
        for rel, doc in sorted(files.items()):
            name = os.path.basename(rel)
            stem = _stem(name)
            doc_hash = doc.get("hash")
            category, labels, version, approved_hash = metadata.get(stem, ("", [], "", ""))
            reason = None
            if state != "ok":
                reason = "dizin"
            elif stems[stem] != 1:
                reason = "ayni_ad"
            elif stem not in metadata:
                reason = problems.get(_id_key(name), "kayit_yok")
            elif not isinstance(doc_hash, str) or not doc_hash.strip() or approved_hash != doc_hash:
                reason = "ozet_uyusmuyor"
            elif category:
                # Üst dizinlerin herhangi birinde kategori koduyla çelişen klasör öneki varsa dışla.
                for part in rel.replace("\\", "/").split("/")[:-1]:
                    folder = re.match(r"^(\d{2})[._ -]", part)
                    if folder and folder[1] != category[:2]:
                        reason = "klasor"
                        break
            versions.append((rel, doc_hash, version, category, labels, reason))
            if reason:
                self.excluded[rel] = reason
                continue
            if category:
                categories.add(category)
            themes.update(labels)
            self.items[rel] = (name, category, labels)
        self.sources = [name for name, _, _ in self.items.values()]  # kök ad tekil olduğundan adlar da tekildir
        self.version = hashlib.sha256(json.dumps({
            "state": state,
            "catalog": raw_digest,
            "items": versions,
        }, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        self.options = {"version": self.version, "state": state, "sources": self.sources,
                        "themes": sorted(themes), "categories": sorted(categories),
                        "partial": any(not c or not ts for _, c, ts in self.items.values()),
                        "excluded": bool(self.excluded)}

    def select(self, filters):
        if (not isinstance(filters, dict) or set(filters) - {"source", "theme", "category", "version"}
                or not (set(filters) - {"version"})
                or any(not isinstance(v, str) or not v.strip() or len(v) > 512 for v in filters.values())):
            raise FilterError("Geçersiz kaynak filtresi. Lütfen listeden seçim yapın.")
        if filters.get("version") != self.version:
            raise StaleFilter(CHANGED)
        source, category, theme = (filters.get(k) for k in ("source", "category", "theme"))
        if ((source and source not in self.sources) or (category and category not in self.options["categories"])
                or (theme and theme not in self.options["themes"])):
            raise FilterError("Seçili kaynak, kategori veya tema kullanılamıyor. Filtreleri gözden geçirin.")
        return {rel for rel, (name, cat, labels) in self.items.items()
                if (not source or source == name) and (not category or category == cat)
                and (not theme or theme in labels)}
