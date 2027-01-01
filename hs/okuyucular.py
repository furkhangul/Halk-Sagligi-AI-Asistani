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
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", errors="ignore")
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
CAPTION_RE = re.compile(
    r"^(?:Tablo|Şekil|Sekil|Grafik|Resim|Harita|Figür|Diyagram|Akış\s+Şeması|Şema)\s*[-:]?\s*\d+(?:[.\-]\d+)*\b",
    re.IGNORECASE,
)
_TOC_DOTS_RE = re.compile(r"\.{4,}")
# Yalnızca tek başına duran "Sayfa 3" / "Sayfa 3 / 12" satırı sayfa işaretidir. Yanında başka metin varsa
# ("Gebede kullanılmaz - Sayfa 3") satır olduğu gibi kalır: üst bilgi mi gövde mi olduğu kanıtlanamaz. Çıplak sayı,
# "90/100" ve "s. 12" de yıl, toplam, oran ya da kaynak atfı olabileceğinden silinmez.
_PAGE_MARK_RE = re.compile(r"[-–—]?\s*(?:sayfa|page)\s*[:.]?\s*(\d{1,4})(?:\s*(?:/|of)\s*(\d{1,4}))?\s*[-–—]?", re.IGNORECASE)

TR_KODLAMA = str.maketrans("ýðþÝÐÞ", "ığşİĞŞ")

_MAX_PDF_VEC_SEGS = 8000
_MAX_PDF_LINE_PAIRS = 4_000_000
_MAX_GRID_COLS = 30
_MAX_GRID_ROWS = 400
_MAX_GRID_CELLS = 5000
_VISUAL_NOTE = (
    "[Görsel/şekil notu: Bu sayfada metin olarak çıkarılamayan görsel içerik bulunuyor; "
    "tablo, grafik veya şema ayrıntıları için asıl belgenin bu sayfasına bakınız.]"
)
_LAYOUT_NOTE = (
    "[Düzen notu: Aşağıdaki bölümün düzeni belirsiz (sütunlu, birleşik hücreli, döndürülmüş veya çakışan metin); satır/sütun eşleşmesi güvenilir "
    "biçimde çıkarılamadı, boş hücreler görünmez, ayrı değerler bitişik yazılmış olabilir. Değerleri başlıklarla eşleştirmeyin, asıl belgenin bu "
    "sayfasına bakınız.]"
)
_TABLE_NOTE = (
    "[Tablo notu: Hücreler tablodaki sırasıyla \"|\" ile ayrıldı. İlk satırın sütun başlığı olduğu doğrulanamadı; "
    "satır/sütun anlamını asıl belgenin bu sayfasından kontrol ediniz.]"
)
_OCR_NOTE = (
    "[OCR notu: Bu sayfa taranmış görüntüden okundu; harf ve sayılar hatalı, tablo düzeni kayıp olabilir. "
    "Sayı, doz ve tabloları asıl belgeden doğrulayınız.]"
)
_NOTE_EVERY = 25    # uzun belirsiz bölümde not, metin parçalara bölününce de görünsün diye yinelenir


def _normalize_pdf_line(text):
    """Yumuşak tireyi ve eski Türkçe kodlamayı düzeltir; satırları birleştirmez."""
    # Eski Türkçe yazı tiplerinde (Windows-1254 → 1252 karışıklığı) ı/ğ/ş, ý/ð/þ olarak çıkar: "Saðlýk"
    return text.replace("\u00ad", "").translate(TR_KODLAMA)


def _normalize_pdf_text(text):
    """PDF metnindeki yumuşak tire, eski Türkçe kodlama ve satır sonu tirelemeyi düzeltir."""
    # satır sonunda bölünmüş kelimeler ("yıkan-\nmalıdır"); "COVID-\n19" gibi olanlara dokunma
    return re.sub(r"([a-zçğıöşüâîû])-[ \t]*\n[ \t]*([a-zçğıöşüâîû])", r"\1\2", _normalize_pdf_line(text))


def clean_pdf_page(text):
    """pypdf'in satır satır çıktısını paragraflara birleştirir; tablo/şekil başlıklarını korur."""
    text = _normalize_pdf_text(text)
    out, cur = [], ""
    for l in (x.strip() for x in text.split("\n")):
        if not l:
            if cur:
                out.append(cur)
                cur = ""
            continue
        if cur and (BULLET.match(l) or CAPTION_RE.match(l) or CAPTION_RE.match(cur)
                    or re.search(r"[.:;!?]$", cur) or len(cur) < 45):
            out.append(cur)
            cur = l
        else:
            cur = (cur + " " + l) if cur else l
    if cur:
        out.append(cur)
    return "\n".join(out)


def _transform_pt(m, x, y):
    return m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]


def _merge_1d_segments(segs, coord_tol=3.0, gap_tol=3.0):
    """Eşdoğrusal örtüşen/bitişik yatay veya dikey çizgi parçalarını birleştirir."""
    if not segs:
        return []
    ordered = sorted(segs, key=lambda s: (s[0], s[1]))
    clusters = []
    for pos, a, b in ordered:
        if a > b:
            a, b = b, a
        if clusters and abs(pos - clusters[-1][0]) <= coord_tol:
            c_pos, items = clusters[-1]
            items.append((pos, a, b))
            clusters[-1] = (sum(it[0] for it in items) / len(items), items)
        else:
            clusters.append((pos, [(pos, a, b)]))
    merged = []
    for avg_pos, items in clusters:
        spans = sorted((a, b) for _, a, b in items)
        cur_a, cur_b = spans[0]
        for a, b in spans[1:]:
            if a <= cur_b + gap_tol:
                if b > cur_b:
                    cur_b = b
            else:
                merged.append((avg_pos, cur_a, cur_b))
                cur_a, cur_b = a, b
        merged.append((avg_pos, cur_a, cur_b))
    return merged


def _cluster_coords(vals, tol=4.0):
    if not vals:
        return []
    s = sorted(vals)
    out = [[s[0]]]
    for v in s[1:]:
        if v - out[-1][-1] <= tol:
            out[-1].append(v)
        else:
            out.append([v])
    return [sum(g) / len(g) for g in out]


def _extract_pdf_page_geometry(page):
    """Düz metni, eksen hizalı vektör çizgilerini ve sayfada çizim olup olmadığını tek geçişte toplar."""
    h_segs, v_segs, path_segs, rects = [], [], [], []
    state = {"cur": None, "start": None, "draws": False}

    def full():
        return len(h_segs) + len(v_segs) >= _MAX_PDF_VEC_SEGS

    def add_seg(p1, p2):
        if full():
            return
        dx, dy = abs(p1[0] - p2[0]), abs(p1[1] - p2[1])
        if dy <= 1.5 and dx >= 5.0:
            h_segs.append(((p1[1] + p2[1]) / 2.0, min(p1[0], p2[0]), max(p1[0], p2[0])))
        elif dx <= 1.5 and dy >= 5.0:
            v_segs.append(((p1[0] + p2[0]) / 2.0, min(p1[1], p2[1]), max(p1[1], p2[1])))

    def emit_rect(bbox, stroked):
        if full():
            return
        x0, y0, x1, y1 = bbox
        w, h = x1 - x0, y1 - y0
        if h <= 4.0 and w >= 5.0:
            h_segs.append(((y0 + y1) / 2.0, x0, x1))
        elif w <= 4.0 and h >= 5.0:
            v_segs.append(((x0 + x1) / 2.0, y0, y1))
        elif stroked and w >= 5.0 and h >= 5.0:
            h_segs.extend(((y0, x0, x1), (y1, x0, x1)))
            v_segs.extend(((x0, y0, y1), (x1, y0, y1)))

    def reset():
        path_segs.clear()
        rects.clear()
        state["cur"] = state["start"] = None

    def v_op(op, args, cm, tm):
        if op in (b"S", b"s", b"B", b"B*", b"b", b"b*", b"f", b"F", b"f*", b"sh", b"Do", b"BI", b"INLINE IMAGE"):
            state["draws"] = True
        if not cm or len(cm) < 6:
            return
        try:
            if op in (b"m", b"l") and len(args) >= 2:
                pt = _transform_pt(cm, float(args[0]), float(args[1]))
                if op == b"m":
                    state["start"] = pt
                elif state["cur"] is not None:
                    path_segs.append((state["cur"], pt))
                state["cur"] = pt
            elif op == b"re" and len(args) >= 4:
                x, y, w, h = (float(a) for a in args[:4])
                pts = [_transform_pt(cm, *p) for p in ((x, y), (x + w, y), (x + w, y + h), (x, y + h))]
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                # Eğik kutuları atla
                if abs(pts[0][1] - pts[1][1]) <= 1.5 and abs(pts[0][0] - pts[3][0]) <= 1.5:
                    rects.append((min(xs), min(ys), max(xs), max(ys)))
        except (TypeError, ValueError):
            return
        if op in (b"h", b"s", b"b", b"b*") and state["cur"] is not None and state["start"] is not None:
            path_segs.append((state["cur"], state["start"]))
            state["cur"] = state["start"]
        if op in (b"S", b"s", b"B", b"B*", b"b", b"b*"):
            for p1, p2 in path_segs:
                add_seg(p1, p2)
            for bbox in rects:
                emit_rect(bbox, stroked=True)
            reset()
        elif op in (b"f", b"F", b"f*"):
            for bbox in rects:
                emit_rect(bbox, stroked=False)
            reset()
        elif op == b"n":
            reset()

    plain = page.extract_text(visitor_operand_before=v_op) or ""
    return {"plain": plain, "h": h_segs, "v": v_segs, "draws": state["draws"], "overflow": full()}


def _page_runs(page):
    """Sayfadaki metin parçaları, çizilme sırasıyla ve yazı tipi genişliğinden hesaplanan başlangıç/bitişleriyle.

    pypdf'in iç düzen kipini kullanır (genel arayüzü parça genişliği vermez). İç yapı değişirse None döner:
    o zaman hiçbir tablo eşleştirilmez, düz metin kalır."""
    try:
        from pypdf._text_extraction._layout_mode._fixed_width_page import recurse_to_target_op
        from pypdf._text_extraction._layout_mode._text_state_manager import TextStateManager
        from pypdf.generic import ContentStream
        contents = page.get_contents()
        if contents is None:
            return []
        if not isinstance(contents, ContentStream):
            contents = ContentStream(contents, page.pdf)
        ops, fonts, tjs = list(contents.operations), page._layout_mode_fonts(), []
        i = 0
        # Dıştaki "q" düzeyi sayfanın tamamıdır; fazladan Q varsa kalan işlemler yeni düzeyde okunur
        it = iter(ops + [([], b"Q")])
        manager = TextStateManager()
        while i < 50:
            i += 1
            before = it.__length_hint__()
            if not before:
                break
            tjs.extend(recurse_to_target_op(it, manager, b"Q", fonts, strip_rotated=False)[1])
        if it.__length_hint__():
            return None
        runs = []
        for tj in tjs:
            text = tj.text
            if not text:
                continue
            a = abs(tj.transform[0])
            space = tj.space_tx * a or 0.25 * tj.font_height
            core = text.strip()
            if not core:
                runs.append({"text": "", "space": True})
                continue
            lead, trail = len(text) - len(text.lstrip()), len(text) - len(text.rstrip())
            runs.append({
                "text": core, "x0": tj.tx + lead * space, "x1": tj.displaced_tx - trail * space, "y": tj.ty,
                "fs": tj.font_height, "sp": space, "lead": bool(lead), "trail": bool(trail), "space": False,
                "rot": bool(tj.rotated or tj.flip_vertical or abs(tj.transform[1]) > 0.01 * a or tj.transform[0] <= 0),
            })
        out, gap = [], False
        for r in runs:      # yalnız boşluk taşıyan parçalar komşusuna işlenir
            if r["space"]:
                gap = True
                continue
            r["lead"] = r["lead"] or gap
            gap = False
            out.append(r)
        return out
    except Exception:
        return None


def _wide_gap(left, right):
    """İki parça arasındaki boşluk sütun aralığı olabilecek kadar geniş mi? Madde imi ile metni arası sayılmaz."""
    return (right["x0"] - left["x1"] >= max(left["fs"], right["fs"])
            and not BULLET.match(left["text"] + " ") and not _TOC_DOTS_RE.search(left["text"] + right["text"]))


def _mark_columns(runs):
    """Aynı taban çizgisinde geniş boşlukla ayrılmış parçaları işaretler (en az iki satırda görülürse)."""
    lines = []
    for r in sorted((r for r in runs if not r["rot"]), key=lambda r: -r["y"]):
        if lines and lines[-1][0]["y"] - r["y"] <= 0.3 * r["fs"]:
            lines[-1].append(r)
        else:
            lines.append([r])
    found = []
    for line in lines:
        line.sort(key=lambda r: r["x0"])
        if (any(_wide_gap(a, b) for a, b in zip(line, line[1:]))
                or any(_SPACED_RE.search(r["text"]) for r in line)):
            found.append(line)
    if len(found) >= 2:
        for line in found:
            for r in line:
                r["amb"] = True


_SPACED_RE = re.compile(r"\S(?:\s{3,}|\t+)\S")


# "5 mg10 mg" gibi birimden hemen sonra gelen rakam: iki ayrı değer bitişik çıkmış olabilir
_GLUED_RE = re.compile(r"\d\s*(?:%|mg|mcg|µg|μg|gr?|kg|ml|cc|lt?|iu|ü|gün|ay|yaş|yıl|saat|hafta|doz)\d", re.IGNORECASE)
_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")


def _unsafe_joins(runs):
    """Aynı satırda art arda yazılan ama sınırı güvenle belirlenemeyen parçaların sıra numaraları.

    Geriye sıçrama ve çakışmada pypdf metni bitiştirebilir; rakam yanındaki yarım boşlukta ise "5 10" mu "510" mu
    olduğu bilinemez. Bu durumlarda boşluk ya da sıra tahmin edilmez."""
    found = []
    for i in range(1, len(runs)):
        a, b = runs[i - 1], runs[i]
        fs, sp = max(a["fs"], b["fs"]), max(a["sp"], b["sp"])
        if abs(a["y"] - b["y"]) > 0.3 * fs or (min(a["fs"], b["fs"]) < 0.85 * fs and abs(a["y"] - b["y"]) > 0.15 * fs):
            continue        # başka satır ya da üst simge
        gap = b["x0"] - a["x1"]
        digit = ((a["text"][-1].isdigit() or b["text"][0].isdigit())
                 and re.search(r"[\w%]$", a["text"]) and re.match(r"[\w%]", b["text"]))
        if gap < -0.15 * fs or (digit and not a["trail"] and not b["lead"] and 0.25 * sp < gap < 0.6 * sp):
            found.append(i)
    return found


def _separate_pieces(runs, unsafe):
    """Bitişik çıkmış olabilecek parçalardan, satırında hiçbir metinle yakınlaşmadığı kanıtlanan kısa olanlar."""
    cuts, chain, chains = set(unsafe), [], []
    for i, r in enumerate(runs):
        if chain and (i in cuts or abs(r["y"] - chain[-1]["y"]) > 0.3 * r["fs"] or _wide_gap(chain[-1], r)):
            chains.append(chain)
            chain = []
        chain.append(r)
    chains.append(chain)
    box = [(c[0]["y"], min(r["x0"] for r in c), max(r["x1"] for r in c), max(r["fs"] for r in c)) for c in chains]
    rows = {round(runs[i]["y"], 1) for i in unsafe}
    out = []
    for n, (y, x0, x1, fs) in enumerate(box):
        text = _join_runs(chains[n])
        if (round(y, 1) in rows and len(text) == 1 and len(text[0][0]) <= 40
                and all(m == n or abs(y - oy) > 1.2 * max(fs, ofs) or o1 <= x0 - fs or o0 >= x1 + fs
                        for m, (oy, o0, o1, ofs) in enumerate(box))):
            out.append(text[0][0])
    return out if 2 <= len(out) <= 20 else []


def _join_runs(runs):
    """Parçaları görsel satırlara çevirir: [(metin, belirsiz_mi), ...]. Bölünmüş sayılara boşluk eklemez,
    üst simgeyi "^" ile gösterir (10³ → 10^3; aksi hâlde 103 ya da "10 3" okunurdu)."""
    lines, base, prev = [], None, None
    for r in runs:
        new = True
        if prev is not None:
            dy, gap = r["y"] - base["y"], r["x0"] - prev["x1"]
            raised = r["fs"] < 0.85 * base["fs"] and 0.15 * base["fs"] < dy < 0.8 * base["fs"] and gap < base["fs"]
            new = gap < -0.5 * base["fs"] or not (raised or abs(dy) <= 0.3 * base["fs"])
        if new:
            lines.append([r["text"], bool(r.get("amb"))])
            base = r
        else:
            was_raised = prev["y"] - base["y"] > 0.15 * base["fs"]
            if raised:
                sep = "" if was_raised and gap <= 0.5 * r["sp"] else "^"
            elif gap >= max(prev["fs"], r["fs"]):
                sep = "   "
            else:
                sep = " " if prev["trail"] or r["lead"] or gap > 0.5 * r["sp"] else ""
            lines[-1][0] += sep + r["text"]
            lines[-1][1] = lines[-1][1] or bool(r.get("amb"))
        prev = r
    return [(t, a) for t, a in lines]


def _covers(segs, pos, a, b, tol=4.0):
    return any(abs(p - pos) <= tol and s0 <= a + tol and s1 >= b - tol for p, s0, s1 in segs)


def _find_grids(h_segs, v_segs):
    """Birbirine bağlı yatay/dikey çizgilerden en az 2x2'lik ızgaraları bulur."""
    mh = [s for s in _merge_1d_segments(h_segs) if s[2] - s[1] >= 20.0]
    mv = [s for s in _merge_1d_segments(v_segs) if s[2] - s[1] >= 8.0]
    if len(mh) < 3 or not mv:
        return []
    if len(mh) * len(mv) > _MAX_PDF_LINE_PAIRS:
        return None
    tol = 4.0
    h_adj, v_adj = [[] for _ in mh], [[] for _ in mv]
    for hi, (hy, hx0, hx1) in enumerate(mh):
        for vi, (vx, vy0, vy1) in enumerate(mv):
            if hx0 - tol <= vx <= hx1 + tol and vy0 - tol <= hy <= vy1 + tol:
                h_adj[hi].append(vi)
                v_adj[vi].append(hi)
    grids, seen_h, seen_v = [], set(), set()
    for start in range(len(mh)):
        if start in seen_h or not h_adj[start]:
            continue
        comp_h, comp_v, stack = [], [], [(True, start)]
        seen_h.add(start)
        while stack:
            is_h, idx = stack.pop()
            (comp_h if is_h else comp_v).append((mh if is_h else mv)[idx])
            seen = seen_v if is_h else seen_h
            for other in (h_adj if is_h else v_adj)[idx]:
                if other not in seen:
                    seen.add(other)
                    stack.append((not is_h, other))
        ys = sorted(_cluster_coords([s[0] for s in comp_h]), reverse=True)
        # Yan kenarlığı çizilmemiş tablolarda dış sınır yatay çizgilerin ucudur
        xs = [s[0] for s in comp_v]
        lo, hi = min(s[1] for s in comp_h), max(s[2] for s in comp_h)
        xs = sorted(_cluster_coords(xs + [x for x, far in ((lo, min(xs) - lo), (hi, hi - max(xs))) if far > 4.0]))
        if len(xs) >= 3 and len(ys) >= 3:
            grids.append({"xs": xs, "ys": ys, "h": comp_h, "v": comp_v})
    return grids


def _inside(grid, r):
    y = r["y"] + 0.3 * r["fs"]
    return (grid["ys"][-1] <= y <= grid["ys"][0]
            and r["x1"] > grid["xs"][0] + 1.0 and r["x0"] < grid["xs"][-1] - 1.0)


def _read_grid(grid, runs):
    """Izgarayı hücre sırasını koruyan satırlara çevirir; hücre sınırları çizgilerle kanıtlanamıyorsa None.

    Kabul koşulu: her hücrenin bütün iç sınırları çizilmiş (tek istisna, tabloyu boydan boya kaplayan üst
    satır), her metin parçası çizgilere taşmadan tek hücrenin içinde, ilk satır dolu ve hiçbir satır içinde
    birden çok veri satırı saklanıyor olamaz. Çizgiler hücre konumunu kanıtlar, ilk satırın başlık olduğunu
    kanıtlamaz ("Gebe | Verilmez" ilk kayıt da olabilir); bu yüzden "başlık: değer" yazılmaz."""
    xs, ys = grid["xs"], grid["ys"]
    ncols, nrows = len(xs) - 1, len(ys) - 1
    if (ncols > _MAX_GRID_COLS or nrows > _MAX_GRID_ROWS or ncols * nrows > _MAX_GRID_CELLS
            or min(b - a for a, b in zip(xs, xs[1:])) < 6.0 or min(a - b for a, b in zip(ys, ys[1:])) < 6.0):
        return None
    divided = [[_covers(grid["v"], xs[c], ys[r + 1], ys[r]) for c in range(1, ncols)] for r in range(nrows)]
    titled = nrows >= 3 and not any(divided[0])
    if not all(all(row) for row in divided[1 if titled else 0:]):
        return None
    if not all(_covers(grid["h"], y, xs[c], xs[c + 1]) for y in ys for c in range(ncols)):
        return None
    cells = [[[] for _ in range(ncols)] for _ in range(nrows)]
    for run in runs:
        y = run["y"] + 0.3 * run["fs"]
        r = next(i for i in range(nrows) if ys[i + 1] <= y <= ys[i])
        # Yatay çizgiye binen yazının hangi satıra ait olduğu belirsizdir; genişliği bilinmeyen yazının da sütunu
        if (run["y"] < ys[r + 1] - 1.5 or run["y"] + 0.65 * run["fs"] > ys[r] + 1.5
                or run["x1"] - run["x0"] < 0.1 * run["fs"] * len(run["text"])):
            return None
        if titled and r == 0:
            cells[0][0].append(run)
            continue
        c = next((i for i in range(ncols) if run["x0"] >= xs[i] - 1.5 and run["x1"] <= xs[i + 1] + 1.5), None)
        if c is None:
            return None
        cells[r][c].append(run)
    if any(_unsafe_joins(cell) for row in cells for cell in row):
        return None
    texts = []
    for r, row in enumerate(cells):
        lines = [[t for t, _ in _join_runs(cell)] for cell in row]
        if not (titled and r == 0):
            multi = [c for c in lines if len(c) >= 2]
            # Satır çizgisi olmayan alt alta kayıtlar: hangi değerin hangi kayda ait olduğu kanıtlanamaz
            if (len(multi) >= 2 and len(lines[0]) >= 2
                    or sum(all(re.search(r"\d", t) for t in c) for c in multi) >= 2
                    or any("   " in t for c in lines for t in c)):
                return None
        texts.append([re.sub(r"\s+", " ", _normalize_pdf_text("\n".join(c))).strip() for c in lines])
    title = texts.pop(0)[0] if titled else ""
    rows = [r for r in texts if any(r)]
    if len(rows) < 2 or not all(texts[0][1:]) or any("|" in c for r in rows for c in r):
        return None
    out = [title] if title else []
    for i, r in enumerate(rows):
        if i % _NOTE_EVERY == 0:
            out.append(_TABLE_NOTE)
        out.append(" | ".join(c or "(boş)" for c in r))
    return out


def _page_mark(line):
    """Tek başına duran sayfa işaretini (toplam, numara) olarak çözer; değilse None."""
    m = _PAGE_MARK_RE.fullmatch((line or "").strip())
    return (m.group(2), int(m.group(1))) if m else None


def _edge_indexes(lines):
    full = [i for i, l in enumerate(lines) if l is None or l.strip()]     # None: tablo
    return full[:2], full[:-3:-1]


def _detect_repeated_edges(pages_plain):
    """Sayfaların çoğunda bulunan ve sayfa sırasıyla birlikte artan "Sayfa N" satırlarını bulur.

    Tekrarlanan başka hiçbir satır kaldırılmaz: gövde başlığı, uyarı ya da tablo başlığı olabilir."""
    n, count = len(pages_plain), Counter()
    if n < 4:
        return set()
    for p, text in enumerate(pages_plain):
        lines = text.split("\n")
        keys = set()
        for side, idxs in enumerate(_edge_indexes(lines)):
            for i in idxs:
                m = _page_mark(lines[i])
                if m:
                    keys.add((side, m[0], m[1] - p))
        count.update(keys)
    return {k for k, c in count.items() if c >= max(3, n * 0.5)}


def _edge_drop(lines, page_no, edges):
    """Üst ve alt kenarda silinecek sayfa işareti satırlarının sıra numaraları."""
    drop = set()
    for side, idxs in enumerate(_edge_indexes(lines)):
        for i in idxs:
            m = _page_mark(lines[i])
            if not m or (side, m[0], m[1] - page_no) not in edges:
                break
            drop.add(i)
    return drop


def _render_lines(lines):
    """[(metin, belirsiz_mi) ya da [tablo satırları]] dizisini metne çevirir; belirsiz bölümlerin başına not koyar."""
    out, prose, since = [], [], None      # since: son nottan beri geçen satır

    def flush():
        if prose:
            text = clean_pdf_page("\n".join(prose))
            if text:
                out.append(text)
            prose.clear()

    for item in lines:
        if isinstance(item, list):
            flush()
            out.extend(item)
            since = None
        elif item[1]:
            flush()
            if since is None or since >= _NOTE_EVERY:
                out.append(_LAYOUT_NOTE)
                since = 0
            out.append(_normalize_pdf_line(item[0]).strip())
            since += 1
        else:
            prose.append(item[0])
            since = None if since is None else since + 1
    flush()
    return "\n".join(out)


def _extract_structured_page(page, geom, page_no, edges):
    """Bir PDF sayfasını metne çevirir. Hücre sırasını yalnızca çizgileriyle kanıtlanan tablolarda gösterir;
    belirsiz düzenlerde ham satırları ve açık bir notu korur."""
    plain = geom["plain"]
    plain_lines = plain.split("\n")
    drop = _edge_drop(plain_lines, page_no, edges)
    plain_lines = [l for i, l in enumerate(plain_lines) if i not in drop and l.strip()]

    def raw(ambiguous, unsure=False):
        """Ham metin. unsure: parça sınırları da doğrulanamadı; sayfa yönetici uyarısında listelenir."""
        geom["unsure"] = unsure or bool(_GLUED_RE.search(plain))
        return _render_lines([(l, ambiguous or geom["unsure"]) for l in plain_lines])

    if not plain.strip():
        return ""
    runs = _page_runs(page)
    grids = [] if geom["overflow"] else _find_grids(geom["h"], geom["v"])
    unknown_lines = geom["overflow"] or grids is None
    grids = grids or []
    try:
        rotated = int(page.get("/Rotate", 0) or 0) % 360 != 0
    except (TypeError, ValueError):
        rotated = True
    if rotated or any(r["rot"] for r in runs or []):
        return raw(True, unsure=True)

    _mark_columns(runs or [])
    # Parçalar düz metnin tamamını taşımıyorsa (ör. form nesneleri) ne düzen ne de değer sınırları doğrulanabilir
    nospace = lambda t: Counter(re.sub(r"\s+", "", t))  # noqa: E731
    if runs is None or nospace("".join(r["text"] for r in runs)) != nospace(plain):
        return raw(True, unsure=True)

    owner = {}
    for g_no, grid in enumerate(grids):
        for i, r in enumerate(runs):
            if _inside(grid, r):
                owner.setdefault(i, []).append(g_no)
    nested = {g for gs in owner.values() if len(gs) > 1 for g in gs}
    tables = {}
    for g_no, grid in enumerate(grids):
        idxs = [i for i, gs in owner.items() if g_no in gs]
        if not idxs:
            continue
        rows = None if g_no in nested else _read_grid(grid, [runs[i] for i in idxs])
        if rows:
            tables[g_no] = rows
        else:
            for i in idxs:
                runs[i]["amb"] = True
    # Metni tablolarla bölünmüş parça dizilerine ayır (çizilme sırası)
    items, done = [[]], set()
    for i, r in enumerate(runs):
        g_no = owner.get(i, [None])[0]
        if g_no not in tables:
            items[-1].append(r)
        elif g_no not in done:
            done.add(g_no)
            items.extend((tables[g_no], []))
    bufs = [it for it in items if it and isinstance(it[0], dict)]
    unsafe = [(buf, idx) for buf in bufs for idx in [_unsafe_joins(buf)] if idx]
    if unsafe:
        text = raw(True, unsure=True)
        pieces = [p for buf, idx in unsafe for p in _separate_pieces(buf, idx)]
        if pieces:
            text += ("\n[Konum notu: Şu parçalar sayfada ayrı yerlerde duruyor ama yukarıda bitişik çıkmış olabilir, "
                     "aralarındaki ilişki bilinmiyor: %s]" % _normalize_pdf_line(" · ".join("“%s”" % p for p in pieces)))
        return text

    lines = [line for it in items for line in ([it] if it and isinstance(it[0], str) else _join_runs(it))]
    flat = "\n".join("\n".join(l) if isinstance(l, list) else l[0] for l in lines).replace(_TABLE_NOTE, "")
    # İki bağımsız çıkarım aynı sayıları vermiyorsa hiçbirine göre ayırma yapılmaz
    numbers = lambda t: Counter(_NUMBER_RE.findall(t))  # noqa: E731
    if numbers(plain) not in (numbers(flat), numbers(flat.replace("^", ""))) or _GLUED_RE.search(flat):
        return raw(True, unsure=True)
    if not tables and "^" not in flat.replace("^", "", plain.count("^")) and not any(r.get("amb") for r in runs):
        return raw(unknown_lines)
    drop = _edge_drop([None if isinstance(l, list) else l[0] for l in lines], page_no, edges)
    return _render_lines([l for i, l in enumerate(lines) if i not in drop])


def _page_image_signatures(page, max_xobjs=200):
    """Sayfadaki dekoratif olmayan gömülü görsellerin hafif sözlük imzalarını döndürür (piksel açmaz)."""
    sigs = []
    visited = set()

    def walk(res, depth):
        if not res or depth > 2 or len(visited) >= max_xobjs:
            return
        try:
            res_obj = res.get_object() if hasattr(res, "get_object") else res
            xobjs = res_obj.get("/XObject")
            if not xobjs:
                return
            xobjs = xobjs.get_object() if hasattr(xobjs, "get_object") else xobjs
        except Exception:
            return
        if not hasattr(xobjs, "items"):
            return
        for _, ref in xobjs.items():
            if len(visited) >= max_xobjs:
                break
            iref = getattr(ref, "indirect_reference", None)
            vid = (iref.idnum, iref.generation) if iref is not None else id(ref)
            if vid in visited:
                continue
            visited.add(vid)
            try:
                obj = ref.get_object() if hasattr(ref, "get_object") else ref
                sub = str(obj.get("/Subtype", ""))
            except Exception:
                continue
            if sub == "/Image":
                try:
                    w = int(obj.get("/Width", 0) or 0)
                    h = int(obj.get("/Height", 0) or 0)
                except (TypeError, ValueError):
                    continue
                # Küçük simge, ayırıcı çizgi ve dekoratif görselleri atla
                if w >= 100 and h >= 80 and w * h >= 10000:
                    sigs.append((vid if iref is not None else (w, h), w, h))
            elif sub == "/Form":
                try:
                    walk(obj.get("/Resources"), depth + 1)
                except Exception:
                    pass

    try:
        walk(page.get("/Resources"), 0)
    except Exception:
        return []
    return sigs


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


def _ocr_page_text(text, page_no, edges):
    """OCR metni: tablo eşleştirilmez, sütunlu görünen satırlar birleştirilmez, her sayfaya not konur."""
    lines = text.split("\n")
    drop = _edge_drop(lines, page_no, edges)
    lines = [l.strip() for i, l in enumerate(lines) if i not in drop and l.strip()]
    spaced = {i for i, l in enumerate(lines) if re.search(r"\S\s{2,}\S", l)}
    body = _render_lines([(l, len(spaced) >= 2 and i in spaced) for i, l in enumerate(lines)])
    return _OCR_NOTE + "\n" + body if body else ""


def read_pdf(path, strict_limits=False):
    from pypdf import PdfReader
    lim = _limits(strict_limits)
    pages_plain, page_objs, page_geom, page_img_sigs = [], [], [], []
    total_pages, hata = 0, None
    try:
        reader = PdfReader(path)
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:
                return [], "Şifreli PDF açılamadı"
        total_pages = len(reader.pages)
        char_count = 0
        for i in range(min(total_pages, lim["max_pages"])):
            pg = reader.pages[i]
            try:
                geom = _extract_pdf_page_geometry(pg)
            except Exception:
                geom = {"plain": pg.extract_text() or "", "h": [], "v": [], "draws": True, "overflow": True}
            char_count += len(geom["plain"])
            pages_plain.append(geom["plain"])
            page_objs.append(pg)
            page_geom.append(geom)
            page_img_sigs.append(_page_image_signatures(pg))
            if char_count >= lim["max_chars"]:
                break
    except Exception as e:  # pypdf'in açamadığı PDF'ler PDFKit/OCR yoluyla denenir
        hata = str(e)[:70] or type(e).__name__

    # Kısa ama gerçek metin katmanı ("Doz: 5 mg/kg") taranmış sayfa değildir; OCR onun yerine geçmez
    def scanned(i):
        t = pages_plain[i].strip()
        if not t:
            return bool(page_img_sigs[i]) or page_geom[i]["draws"]      # hiç çizimi olmayan sayfa boştur
        return len(t) < 20 and bool(page_img_sigs[i]) and not CAPTION_RE.match(t)

    ocr = {}
    bekleyen = {i for i in range(len(pages_plain)) if scanned(i)}
    # Admin dokümanlarında taranmış sayfalar OCR'lanır; kullanıcı yüklemelerinde (strict) ağır işlem yapılmaz
    ocr_denendi = not strict_limits and bool(hata or bekleyen)
    if ocr_denendi:
        sonuc = _ocr_pdf(path, lim["max_pages"])
        if sonuc and any(t.strip() for t in sonuc[0]):
            # pypdf yarıda kaldıysa okuyabildiği sayfalar korunur, yalnızca kalanlar OCR'dan alınır
            okunan_sayfa = len(pages_plain)
            ocr = {i: t for i, t in enumerate(sonuc[0]) if t.strip() and (i >= okunan_sayfa or i in bekleyen)}
            if hata:
                bekleyen.update(range(okunan_sayfa, len(sonuc[0])))
                hata = None if ocr else hata
            pages_plain.extend([""] * (len(sonuc[0]) - okunan_sayfa))
            total_pages = max(total_pages, len(pages_plain))
    if hata:
        raise ValueError(hata + (" (OCR ile de okunamadı)" if ocr_denendi else ""))

    n = len(pages_plain)
    edges = _detect_repeated_edges([ocr.get(i) or t for i, t in enumerate(pages_plain)])

    # Her sayfada tekrar eden kurum logosu/antet görsellerini ayıkla
    img_freq = Counter(sig for sigs in page_img_sigs for sig in set(sigs))
    repeated_imgs = {sig for sig, c in img_freq.items() if n >= 4 and c >= max(3, n * 0.5)}

    segs, empty, empty_visual_pages = [], 0, []
    for i in range(n):
        t, has_visual, drawn = "", False, False
        if i < len(page_objs):
            t = _extract_structured_page(page_objs[i], page_geom[i], i, edges).strip()
            has_visual = any(s not in repeated_imgs for s in page_img_sigs[i])
            drawn = page_geom[i]["draws"]
        if i in ocr:
            okunan = _ocr_page_text(ocr[i], i, edges)
            if okunan:
                segs.append(("s. %d" % (i + 1), t + "\n" + okunan if t else okunan))
                continue
        has_caption = any(CAPTION_RE.match(l.strip()) for l in t.splitlines())
        if not pages_plain[i].strip() or (len(t) < 20 and has_visual and not has_caption):
            empty += 1
            if has_visual or drawn:
                empty_visual_pages.append(i + 1)
        elif has_visual and len(t) < 80 and not has_caption:
            empty_visual_pages.append(i + 1)        # kısa üst yazılı taranmış sayfa: asıl içerik görselde
        if t:
            segs.append(("s. %d" % (i + 1), t + "\n" + _VISUAL_NOTE if has_visual else t))

    def sayfalar(nolar):
        nolar = sorted(nolar)
        return ", ".join("s. %d" % p for p in nolar[:5]) + (" ..." if len(nolar) > 5 else "")

    warns = []
    if n and empty == n:
        if strict_limits:
            warns.append("Metin okunamadı: taranmış (resim) PDF olabilir (kullanıcı yüklemelerinde OCR uygulanmaz; asıl belgeyi kontrol edin)")
        else:
            warns.append("Metin okunamadı: taranmış (resim) PDF olabilir, OCR gerekir (görsel tablo/şekiller okunamadı)")
    elif n and empty / n > 0.3:
        warns.append("%d/%d sayfada metin yok (taranmış sayfa veya görsel olabilir; %s)" % (
            empty, n, "ek yüklemelerde OCR uygulanmaz" if strict_limits else "OCR gerekir"))
    if empty_visual_pages and empty < n:
        warns.append("Bazı sayfalarda metin çıkarılamayan görsel/taranmış içerik var (%s); ayrıntılar için asıl belgeye bakınız"
                     % sayfalar(empty_visual_pages))
    okunamayan = {i + 1 for i in bekleyen if i not in ocr}
    if ocr_denendi and okunamayan:
        warns.append("OCR denendi ama şu sayfalar okunamadı: %s" % sayfalar(okunamayan))
    unsure = [i + 1 for i, g in enumerate(page_geom) if g.get("unsure")]
    if unsure:
        warns.append("Metin sınırları doğrulanamayan sayfalar var, ayrı değerler bitişik çıkmış olabilir (%s); "
                     "sayı ve dozları asıl belgeden kontrol edin" % sayfalar(unsure))
    if total_pages > n:
        warns.append("Belge çok uzun: ilk %d/%d sayfa okundu" % (n, total_pages))
    if ocr:
        warns.append("%d sayfa OCR ile okundu (taranmış belge): OCR çıktısında tablo sütun düzeni ve şekiller "
                     "tam korunamayabilir; sayı, doz ve tabloları asıl belgeden kontrol edin" % len(ocr))
    return segs, "; ".join(warns) or None


def table_lines(rows):
    """Tablo satırlarını, her satır tek başına anlaşılsın diye başlıkla birlikte yazar."""
    rows = [[re.sub(r"\s+", " ", str(c if c is not None else "")).strip() for c in r] for r in rows]
    rows = [r for r in rows if any(r)]
    if not rows:
        return []
    prefix = []
    if len(rows) >= 3:
        r0_non = [c for c in rows[0] if c]
        r1_non = [c for c in rows[1] if c]
        max_cols = max(len(r) for r in rows)
        if len(r0_non) == 1 and max_cols >= 2 and len(r1_non) >= max(2, max_cols // 2):
            prefix.append(r0_non[0])
            rows = rows[1:]
    head = rows[0]
    if len(rows) == 1 or sum(1 for h in head if h) < max(1, len(head) // 2):
        return prefix + [" | ".join(c for c in r if c) for r in rows]
    out = prefix + [" | ".join(h for h in head if h)]
    for r in rows[1:]:
        cells = []
        for j, c in enumerate(r):
            if not c:
                continue
            h = head[j] if j < len(head) else ""
            cells.append("%s: %s" % (h, c) if h and h != c else c)
        if cells:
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


def _is_html(path):
    return bool(re.match(r"\s*(?:<\?xml[^>]*>\s*)?(?:<!--.*?-->\s*)*<(?:!doctype\s+html|html|head|body)\b",
                         read_text_file(path, max_bytes=8192), re.IGNORECASE | re.DOTALL))


def read_textutil(path, strict_limits=False):
    """Eski Word (.doc), RTF ve ODT: macOS'un yerleşik textutil aracıyla."""
    lim = _limits(strict_limits)
    if path.lower().endswith(".odt"):
        _check_zip_safety(path, strict_limits=strict_limits)
    elif _is_html(path):     # uzantısı .doc olan web sayfası: textutil etiketleri metin sanır
        return read_html(path, strict_limits=strict_limits)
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

