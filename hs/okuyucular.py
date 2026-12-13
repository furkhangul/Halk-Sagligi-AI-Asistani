"""Doküman okuyucuları.

Her okuyucu ([(konum, metin), ...], uyarı-ya-da-None) döndürür. Konum, cevapta kaynak gösterilirken
kullanılır: "s. 12" (PDF sayfası), "slayt 4", "sayfa: Aşı Takvimi" (Excel), Word'de başlık.
"""
import csv
import io
import os
import re
import subprocess
from collections import Counter
from html.parser import HTMLParser

SUPPORTED = (".pdf", ".docx", ".doc", ".rtf", ".odt", ".xlsx", ".xlsm", ".csv", ".pptx",
             ".html", ".htm", ".txt", ".md")

def read_text_file(path):
    with open(path, "rb") as f:
        raw = f.read()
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


def read_txt(path):
    text = read_text_file(path)
    if path.lower().endswith(".md"):
        return heading_segments(text, lambda l: l.lstrip("#").strip() if l.startswith("#") else None), None
    return [("", text)], None


BULLET = re.compile(r"^([•▪●◦○■□➢►\-–*]|\d{1,2}[.)]|[a-zçğıöşü][.)])\s")


def clean_pdf_page(text):
    """pypdf'in satır satır çıktısını paragraflara birleştirir."""
    text = text.replace("­", "")  # yumuşak tire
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


def read_pdf(path):
    from pypdf import PdfReader
    reader = PdfReader(path)
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            return [], "Şifreli PDF açılamadı"
    pages = [(p.extract_text() or "") for p in reader.pages]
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


def read_docx(path):
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    d = docx.Document(path)
    segs, loc, buf = [], "", []

    def flush():
        if any(x.strip() for x in buf):
            segs.append((loc, "\n".join(buf)))
        buf.clear()

    for el in d.element.body.iterchildren():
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
        elif tag == "tbl":
            rows = []
            for row in Table(el, d).rows:
                cells, prev = [], None
                for c in row.cells:  # birleştirilmiş hücreler tekrar eder
                    cells.append("" if c._tc is prev else c.text)
                    prev = c._tc
                rows.append(cells)
            buf.extend(table_lines(rows))
    flush()
    return segs, None


def read_xlsx(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    segs = []
    for ws in wb.worksheets:
        lines = table_lines([list(r) for r in ws.iter_rows(values_only=True)])
        if lines:
            segs.append(("sayfa: %s" % ws.title, "\n".join(lines)))
    wb.close()
    return segs, None


def read_csv(path):
    text = read_text_file(path)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    return [("", "\n".join(table_lines(rows)))], None


def read_pptx(path):
    from pptx import Presentation
    segs = []
    for i, slide in enumerate(Presentation(path).slides, 1):
        lines = []
        for sh in slide.shapes:
            if sh.has_text_frame:
                lines.extend(p.text.strip() for p in sh.text_frame.paragraphs if p.text.strip())
            if getattr(sh, "has_table", False):
                lines.extend(table_lines([[c.text for c in r.cells] for r in sh.table.rows]))
        if slide.has_notes_slide:
            note = slide.notes_slide.notes_text_frame.text.strip()
            if note:
                lines.append("Not: " + note)
        if lines:
            segs.append(("slayt %d" % i, "\n".join(lines)))
    return segs, None


class _HTMLText(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "table"}
    SKIP = {"script", "style", "noscript", "nav", "footer"}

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


def read_html(path):
    p = _HTMLText()
    p.feed(read_text_file(path))
    text = "\n".join(re.sub(r"\s+", " ", l).strip(" |") for l in "".join(p.parts).split("\n"))
    return [("", text)], None


def read_textutil(path):
    """Eski Word (.doc), RTF ve ODT: macOS'un yerleşik textutil aracıyla."""
    try:
        out = subprocess.run(["/usr/bin/textutil", "-convert", "txt", "-stdout", path],
                             capture_output=True, timeout=120, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return [], "Dosya okunamadı (textutil)"
    return [("", out.decode("utf-8", errors="ignore"))], None


READERS = {".pdf": read_pdf, ".docx": read_docx, ".xlsx": read_xlsx, ".xlsm": read_xlsx,
           ".csv": read_csv, ".pptx": read_pptx, ".html": read_html, ".htm": read_html,
           ".txt": read_txt, ".md": read_txt, ".doc": read_textutil, ".rtf": read_textutil,
           ".odt": read_textutil}


def read_file(path):
    ext = os.path.splitext(path)[1].lower()
    try:
        return READERS[ext](path)
    except ImportError as e:
        return [], "Okuma kütüphanesi eksik (%s): kurulum.command'ı çalıştırın" % e.name
    except Exception as e:  # bozuk dosya tüm indekslemeyi durdurmasın
        return [], "Dosya okunamadı: %s" % (str(e)[:120] or type(e).__name__)

