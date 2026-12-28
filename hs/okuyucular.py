"""Doküman okuyucuları.

Her okuyucu ([(konum, metin), ...], uyarı-ya-da-None) döndürür. Konum, cevapta kaynak gösterilirken
kullanılır: "s. 12" (PDF sayfası), "slayt 4", "sayfa: Aşı Takvimi" (Excel), Word'de başlık.
"""
import csv
import io
import json
import os
import re
import subprocess
import zipfile
from collections import Counter
from html.parser import HTMLParser

SUPPORTED = (".pdf", ".docx", ".doc", ".rtf", ".odt", ".xlsx", ".xlsm", ".csv", ".pptx",
             ".html", ".htm", ".txt", ".md")


class SecurityLimitError(Exception):
    """ZIP bombası, XXE veya aşırı kaynak tüketimi tespit edildiğinde fırlatılır."""


def _limits(strict_limits):
    if strict_limits:
        return {
            "max_raw": 5 * 1024 * 1024,
            "max_chars": 1_500_000,
            "max_pages": 300,
            "max_sheets": 30,
            "max_rows": 5_000,
            "max_cols": 100,
            "max_slides": 200,
            "max_zip_bytes": 50 * 1024 * 1024,
            "max_zip_files": 1_000,
            "max_zip_ratio": 100,
            "textutil_timeout": 30,
        }
    return {
        "max_raw": 30 * 1024 * 1024,
        "max_chars": 15_000_000,
        "max_pages": 2_000,
        "max_sheets": 100,
        "max_rows": 30_000,
        "max_cols": 200,
        "max_slides": 1_000,
        "max_zip_bytes": 250 * 1024 * 1024,
        "max_zip_files": 5_000,
        "max_zip_ratio": 100,
        "textutil_timeout": 90,
    }


def _check_zip_safety(path, strict_limits=False):
    """OOXML/ODT arşivlerini ZIP bombası ve XXE/XML varlık genişlemesine karşı denetler."""
    lim = _limits(strict_limits)
    try:
        with zipfile.ZipFile(path, "r") as zf:
            infos = zf.infolist()
            if len(infos) > lim["max_zip_files"]:
                raise SecurityLimitError("Dosya güvenlik sınırlarını aşıyor (çok fazla arşiv öğesi)")
            total_uncomp = 0
            total_comp = 0
            for info in infos:
                total_uncomp += info.file_size
                total_comp += info.compress_size
                if total_uncomp > lim["max_zip_bytes"]:
                    raise SecurityLimitError("Dosya güvenlik sınırlarını aşıyor (açılmış boyut çok büyük)")
                if info.file_size > 1024 * 1024:
                    comp = max(info.compress_size, 1)
                    if info.file_size / comp > lim["max_zip_ratio"]:
                        raise SecurityLimitError("Dosya güvenlik sınırlarını aşıyor (şüpheli sıkıştırma oranı)")
                lname = info.filename.lower()
                if lname.endswith((".xml", ".rels")):
                    with zf.open(info, "r") as member:
                        head = member.read(65536).lower()
                    if b"<!entity" in head or (
                        b"<!doctype" in head and (b"system" in head or b"public" in head or b"[" in head)
                    ):
                        raise SecurityLimitError("Dosya güvenlik sınırlarını aşıyor (güvensiz XML yapısı)")
            if total_uncomp > 1024 * 1024 and total_uncomp / max(total_comp, 1) > lim["max_zip_ratio"]:
                raise SecurityLimitError("Dosya güvenlik sınırlarını aşıyor (şüpheli sıkıştırma oranı)")
    except zipfile.BadZipFile:
        raise ValueError("Geçersiz veya bozuk belge arşivi")


def read_text_file(path, max_bytes=30 * 1024 * 1024):
    with open(path, "rb") as f:
        raw = f.read(max_bytes)
    for enc in ("utf-8-sig", "cp1254"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="ignore")


def heading_segments(text, is_heading):
    """Metni başlıklara göre böler; her bölümün konumu son başlıktır."""
    segs, loc, buf = [], "", []
    for line in text.split("\n"):
        h = is_heading(line)
        if h:
            if any(x.strip() for x in buf):
                segs.append((loc, "\n".join(buf)))
            loc, buf = h[:70], [line]
        else:
            buf.append(line)
    if any(x.strip() for x in buf):
        segs.append((loc, "\n".join(buf)))
    return segs


def read_txt(path, strict_limits=False):
    lim = _limits(strict_limits)
    text = read_text_file(path, max_bytes=lim["max_raw"])[:lim["max_chars"]]
    if path.lower().endswith(".md"):
        return heading_segments(text, lambda l: l.lstrip("#").strip() if l.startswith("#") else None), None
    return [("", text)], None


BULLET = re.compile(r"^([•▪●◦○■□➢►\-–*]|\d{1,2}[.)]|[a-zçğıöşü][.)])\s")


TR_KODLAMA = str.maketrans("ýðþÝÐÞ", "ığşİĞŞ")


def clean_pdf_page(text):
    """pypdf'in satır satır çıktısını paragraflara birleştirir."""
    text = text.replace("­", "")  # yumuşak tire
    # Eski Türkçe yazı tiplerinde (Windows-1254 → 1252 karışıklığı) ı/ğ/ş, ý/ð/þ olarak çıkar: "Saðlýk"
    text = text.translate(TR_KODLAMA)
    # satır sonunda bölünmüş kelimeler ("yıkan-\nmalıdır"); "COVID-\n19" gibi olanlara dokunma
    text = re.sub(r"([a-zçğıöşüâîû])-[ \t]*\n[ \t]*([a-zçğıöşüâîû])", r"\1\2", text)
    out, cur = [], ""
    for l in (x.strip() for x in text.split("\n")):
        if not l:
            if cur:
                out.append(cur)
                cur = ""
            continue
        if cur and (BULLET.match(l) or re.search(r"[.:;!?]$", cur) or len(cur) < 45):
            out.append(cur)
            cur = l
        else:
            cur = (cur + " " + l) if cur else l
    if cur:
        out.append(cur)
    return "\n".join(out)


OCR_BIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "veri", "pdf_ocr")


def _ocr_pdf(path, max_pages):
    """Taranmış PDF'yi macOS Vision ile okur (araclar/pdf_ocr.swift). Araç derlenmemişse None."""
    if not os.access(OCR_BIN, os.X_OK):
        return None
    try:
        out = subprocess.run([OCR_BIN, os.path.abspath(path)], capture_output=True, timeout=1800, check=True,
                             env={"PATH": "/usr/bin:/bin"}).stdout
        sayfalar = json.loads(out.decode("utf-8"))
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    sayfalar = sayfalar[:max_pages]
    return [p.get("metin", "") for p in sayfalar], sum(1 for p in sayfalar if p.get("yontem") == "ocr")


def read_pdf(path, strict_limits=False):
    from pypdf import PdfReader
    lim = _limits(strict_limits)
    pages, total_pages, hata = [], 0, None
    try:
        reader = PdfReader(path)
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:
                return [], "Şifreli PDF açılamadı"
        total_pages = len(reader.pages)
        limit_pages = min(total_pages, lim["max_pages"])
        char_count = 0
        for i in range(limit_pages):
            txt = reader.pages[i].extract_text() or ""
            char_count += len(txt)
            pages.append(txt)
            if char_count >= lim["max_chars"]:
                break
    except Exception as e:  # pypdf'in açamadığı PDF'ler PDFKit/OCR yoluyla denenir
        hata = str(e)[:120] or type(e).__name__
    ocr_sayfa = 0
    bos = sum(1 for t in pages if len(t.strip()) < 20)
    # Admin dokümanlarında taranmış sayfalar OCR'lanır; kullanıcı yüklemelerinde (strict) ağır işlem yapılmaz
    if not strict_limits and (hata or not pages or bos / len(pages) > 0.3):
        sonuc = _ocr_pdf(path, lim["max_pages"])
        if sonuc and sum(len(t.strip()) for t in sonuc[0]) > sum(len(t.strip()) for t in pages):
            pages, ocr_sayfa = sonuc
            total_pages = max(total_pages, len(pages))
            hata = None
    if hata:
        raise ValueError(hata)
    n = len(pages)
    # Her sayfada tekrar eden üst/alt bilgileri (kurum adı, sayfa no vb.) at
    edge = Counter()
    for t in pages:
        ls = [l.strip() for l in t.split("\n") if l.strip()]
        for l in set(ls[:2] + ls[-2:]):
            edge[re.sub(r"\d+", "#", l)] += 1
    repeated = {k for k, c in edge.items() if n >= 4 and c >= max(3, n * 0.5)}
    segs, empty = [], 0
    for i, t in enumerate(pages):
        t = "\n".join(l for l in t.split("\n") if re.sub(r"\d+", "#", l.strip()) not in repeated)
        t = clean_pdf_page(t)
        if len(t.strip()) < 20:
            empty += 1
            continue
        segs.append(("s. %d" % (i + 1), t))
    warn = None
    if n and empty == n:
        warn = "Metin okunamadı: taranmış (resim) PDF olabilir, OCR gerekir"
    elif n and empty / n > 0.3:
        warn = "%d/%d sayfada metin yok (taranmış sayfa olabilir)" % (empty, n)
    elif total_pages > n:
        warn = "Belge çok uzun: ilk %d/%d sayfa okundu" % (n, total_pages)
    if ocr_sayfa and not warn:
        warn = "%d sayfa OCR ile okundu (taranmış belge): sayı ve dozları asıl belgeden kontrol edin" % ocr_sayfa
    return segs, warn


def table_lines(rows):
    """Tablo satırlarını, her satır tek başına anlaşılsın diye başlıkla birlikte yazar."""
    rows = [[re.sub(r"\s+", " ", str(c if c is not None else "")).strip() for c in r] for r in rows]
    rows = [r for r in rows if any(r)]
    if not rows:
        return []
    head = rows[0]
    if len(rows) == 1 or sum(1 for h in head if h) < max(1, len(head) // 2):
        return [" | ".join(c for c in r if c) for r in rows]
    out = [" | ".join(h for h in head if h)]
    for r in rows[1:]:
        cells = []
        for j, c in enumerate(r):
            if not c:
                continue
            h = head[j] if j < len(head) else ""
            cells.append("%s: %s" % (h, c) if h and h != c else c)
        out.append("; ".join(cells))
    return out


def read_docx(path, strict_limits=False):
    _check_zip_safety(path, strict_limits=strict_limits)
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    lim = _limits(strict_limits)
    d = docx.Document(path)
    segs, loc, buf = [], "", []
    total_chars = 0

    def flush():
        if any(x.strip() for x in buf):
            segs.append((loc, "\n".join(buf)))
        buf.clear()

    for el in d.element.body.iterchildren():
        if total_chars >= lim["max_chars"]:
            break
        tag = el.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = Paragraph(el, d)
            t = p.text.strip()
            if not t:
                continue
            try:
                style = (p.style.name or "") if p.style is not None else ""
            except Exception:
                style = ""
            if style.lower().startswith(("heading", "başlık", "title")):
                flush()
                loc = t[:70]
            buf.append(t)
            total_chars += len(t)
        elif tag == "tbl":
            rows = []
            for r_idx, row in enumerate(Table(el, d).rows):
                if r_idx >= lim["max_rows"]:
                    break
                cells, prev = [], None
                for c in row.cells[:lim["max_cols"]]:  # birleştirilmiş hücreler tekrar eder
                    cells.append("" if c._tc is prev else c.text)
                    prev = c._tc
                rows.append(cells)
            tlines = table_lines(rows)
            buf.extend(tlines)
            total_chars += sum(len(x) for x in tlines)
    flush()
    return segs, None


def read_xlsx(path, strict_limits=False):
    _check_zip_safety(path, strict_limits=strict_limits)
    import openpyxl
    lim = _limits(strict_limits)
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    segs = []
    total_chars = 0
    try:
        for ws in wb.worksheets[:lim["max_sheets"]]:
            if total_chars >= lim["max_chars"]:
                break
            rows = []
            for r_idx, r in enumerate(ws.iter_rows(max_row=lim["max_rows"], max_col=lim["max_cols"], values_only=True)):
                if r_idx >= lim["max_rows"]:
                    break
                rows.append(list(r))
            lines = table_lines(rows)
            if lines:
                txt = "\n".join(lines)[:max(0, lim["max_chars"] - total_chars)]
                total_chars += len(txt)
                if txt:
                    segs.append(("sayfa: %s" % ws.title, txt))
    finally:
        wb.close()
    return segs, None


def read_csv(path, strict_limits=False):
    lim = _limits(strict_limits)
    text = read_text_file(path, max_bytes=lim["max_raw"])
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = []
    for idx, row in enumerate(csv.reader(io.StringIO(text), dialect)):
        if idx >= lim["max_rows"]:
            break
        rows.append([c[:4096] for c in row[:lim["max_cols"]]])
    out = "\n".join(table_lines(rows))[:lim["max_chars"]]
    return [("", out)], None


def read_pptx(path, strict_limits=False):
    _check_zip_safety(path, strict_limits=strict_limits)
    from pptx import Presentation
    lim = _limits(strict_limits)
    segs = []
    total_chars = 0
    for i, slide in enumerate(Presentation(path).slides, 1):
        if i > lim["max_slides"] or total_chars >= lim["max_chars"]:
            break
        lines = []
        for sh in slide.shapes:
            if sh.has_text_frame:
                lines.extend(p.text.strip() for p in sh.text_frame.paragraphs if p.text.strip())
            if getattr(sh, "has_table", False):
                rows = [[c.text for c in r.cells[:lim["max_cols"]]] for r in list(sh.table.rows)[:lim["max_rows"]]]
                lines.extend(table_lines(rows))
        if slide.has_notes_slide:
            note = slide.notes_slide.notes_text_frame.text.strip()
            if note:
                lines.append("Not: " + note)
        if lines:
            txt = "\n".join(lines)[:max(0, lim["max_chars"] - total_chars)]
            total_chars += len(txt)
            if txt:
                segs.append(("slayt %d" % i, txt))
    return segs, None


class _HTMLText(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "table"}
    SKIP = {"script", "style", "noscript", "nav", "footer", "iframe", "svg", "template", "object", "embed"}

    def __init__(self):
        super().__init__()
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append(" | ")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def read_html(path, strict_limits=False):
    lim = _limits(strict_limits)
    p = _HTMLText()
    p.feed(read_text_file(path, max_bytes=lim["max_raw"]))
    text = "\n".join(re.sub(r"\s+", " ", l).strip(" |") for l in "".join(p.parts).split("\n"))[:lim["max_chars"]]
    return [("", text)], None


def read_textutil(path, strict_limits=False):
    """Eski Word (.doc), RTF ve ODT: macOS'un yerleşik textutil aracıyla."""
    lim = _limits(strict_limits)
    if path.lower().endswith(".odt"):
        _check_zip_safety(path, strict_limits=strict_limits)
    abs_path = os.path.abspath(path)
    try:
        out = subprocess.run(
            ["/usr/bin/textutil", "-convert", "txt", "-stdout", abs_path],
            capture_output=True, timeout=lim["textutil_timeout"], check=True,
            env={"PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8"},
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return [], "Dosya okunamadı (textutil)"
    return [("", out[:lim["max_raw"]].decode("utf-8", errors="ignore")[:lim["max_chars"]])], None


READERS = {".pdf": read_pdf, ".docx": read_docx, ".xlsx": read_xlsx, ".xlsm": read_xlsx,
           ".csv": read_csv, ".pptx": read_pptx, ".html": read_html, ".htm": read_html,
           ".txt": read_txt, ".md": read_txt, ".doc": read_textutil, ".rtf": read_textutil,
           ".odt": read_textutil}


def read_file(path, strict_limits=False):
    ext = os.path.splitext(path)[1].lower()
    if ext not in READERS:
        return [], "Desteklenmeyen dosya türü"
    try:
        return READERS[ext](path, strict_limits=strict_limits)
    except SecurityLimitError as e:
        return [], str(e)
    except ImportError as e:
        return [], "Okuma kütüphanesi eksik (%s): kurulum.command'ı çalıştırın" % e.name
    except Exception as e:  # bozuk dosya tüm indekslemeyi durdurmasın
        return [], "Dosya okunamadı: %s" % (str(e)[:120] or type(e).__name__)

