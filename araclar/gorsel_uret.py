#!/usr/bin/env python3
"""Halk Sağlığı AI Asistanı — İnfografik Posterleri (2 PNG) ve 12 Sunum Slaydı (2400x1350 PNG) Üretici.

Çıktılar:
  ~/Desktop/Halk_Sagligi_Ozet_1_GPU_vs_CPU.png
  ~/Desktop/Halk_Sagligi_Ozet_2_Olcek_ve_Sunucu.png
  ~/Desktop/Halk_Sagligi_CPU_GPU_Gorseller/
      ├── 00_Ozet_1_GPU_vs_CPU.png
      ├── 00_Ozet_2_Olcek_ve_Sunucu.png
      ├── slaytlar/Slayt_01_...png .. Slayt_12_...png
      └── grafikler/01_...png .. 07_...png
"""
import os
import shutil
from PIL import Image, ImageDraw, ImageFont

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DESKTOP = os.path.dirname(KOK)
CHART_DIR = os.path.join(KOK, "docs", "cpu_test_grafikler")
OUT_ROOT = os.path.join(DESKTOP, "Halk_Sagligi_CPU_GPU_Gorseller")
SLIDE_DIR = os.path.join(OUT_ROOT, "slaytlar")
GRAPH_COPY_DIR = os.path.join(OUT_ROOT, "grafikler")

os.makedirs(SLIDE_DIR, exist_ok=True)
os.makedirs(GRAPH_COPY_DIR, exist_ok=True)

# Renk paleti
C_DARK = (15, 76, 92)        # #0F4C5C
C_DARK2 = (11, 47, 58)       # #0B2F3A
C_TEAL = (13, 148, 136)      # #0D9488
C_MINT = (94, 234, 212)      # #5EEAD4
C_MINT_BG = (240, 253, 250)  # #F0FDFA
C_BLUE = (2, 132, 199)       # #0284C7
C_AMBER = (217, 119, 6)      # #D97706
C_AMBER_BG = (255, 251, 235) # #FFFBEB
C_RED = (220, 38, 38)        # #DC2626
C_RED_BG = (254, 242, 242)   # #FEF2F2
C_BG = (244, 247, 250)       # #F4F7FA
C_WHITE = (255, 255, 255)
C_TEXT = (15, 23, 42)        # #0F172A
C_SLATE = (71, 85, 105)      # #475569
C_LIGHT_TXT = (226, 232, 240)
C_BORDER = (203, 213, 225)   # #CBD5E1
C_ZEBRA = (241, 245, 249)    # #F1F5F9
C_SHADOW = (226, 232, 240)

FONT_REG_PATH = "/System/Library/Fonts/Supplemental/Arial.ttf"
FONT_BOLD_PATH = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
FONT_MONO_PATH = "/System/Library/Fonts/SFNSMono.ttf"

_FONT_CACHE = {}


def F(size, bold=False, mono=False):
    size = int(round(size))
    key = (size, bold, mono)
    if key not in _FONT_CACHE:
        path = FONT_MONO_PATH if mono else (FONT_BOLD_PATH if bold else FONT_REG_PATH)
        _FONT_CACHE[key] = ImageFont.truetype(path, size)
    return _FONT_CACHE[key]


def text_w(draw, text, font):
    bb = draw.textbbox((0, 0), text, font=font)
    return bb[2] - bb[0]


def text_h(draw, text, font):
    bb = draw.textbbox((0, 0), text, font=font)
    return bb[3] - bb[1]


def wrap_lines(draw, text, font, max_w):
    lines = []
    for para in text.split("\n"):
        if not para.strip():
            lines.append("")
            continue
        words = para.split(" ")
        cur = ""
        for w in words:
            cand = (cur + " " + w).strip() if cur else w
            if text_w(draw, cand, font) <= max_w or not cur:
                cur = cand
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
    return lines


def draw_wrapped(draw, x, y, max_w, text, font, fill=C_TEXT, line_gap=1.28, align="left"):
    lines = wrap_lines(draw, text, font, max_w)
    lh = int(font.size * line_gap)
    cy = y
    for line in lines:
        if align == "center":
            lx = x + (max_w - text_w(draw, line, font)) // 2
        elif align == "right":
            lx = x + max_w - text_w(draw, line, font)
        else:
            lx = x
        draw.text((lx, cy), line, font=font, fill=fill)
        cy += lh
    return cy


def draw_rich_bullets(draw, x, y, max_w, items, size=24, fill=C_TEXT, bullet_col=C_TEAL,
                      line_gap=1.28, item_gap=14):
    """(kalın_başlık, normal_metin) listesini taşmadan alt alta yazar."""
    f_reg = F(size, bold=False)
    f_bold = F(size, bold=True)
    lh = int(size * line_gap)
    cy = y
    bullet = "•  "
    bw = text_w(draw, bullet, f_bold)
    inner_w = max_w - bw

    for lead, body in items:
        draw.text((x, cy), bullet, font=f_bold, fill=bullet_col)
        # Kelime bazlı satır sarma (bold lead + regular body)
        tokens = [(w, True) for w in lead.split(" ") if w] + [(w, False) for w in body.split(" ") if w]
        line_tokens = []
        line_w = 0
        space_w = text_w(draw, " ", f_reg)
        first_line = True

        def flush_line(toks, y_pos):
            cx = x + bw
            for idx, (word, is_b) in enumerate(toks):
                fnt = f_bold if is_b else f_reg
                draw.text((cx, y_pos), word, font=fnt, fill=fill)
                cx += text_w(draw, word, fnt) + (space_w if idx < len(toks) - 1 else 0)

        for word, is_b in tokens:
            fnt = f_bold if is_b else f_reg
            ww = text_w(draw, word, fnt)
            add_w = ww if not line_tokens else (space_w + ww)
            if line_tokens and line_w + add_w > inner_w:
                flush_line(line_tokens, cy)
                cy += lh
                line_tokens = [(word, is_b)]
                line_w = ww
                first_line = False
            else:
                line_tokens.append((word, is_b))
                line_w += add_w
        if line_tokens:
            flush_line(line_tokens, cy)
            cy += lh
        cy += item_gap
    return cy


def draw_card(draw, x, y, w, h, fill=C_WHITE, border=C_BORDER, radius=18, bw=2,
              top_bar=None, left_bar=None, shadow=True):
    if shadow:
        draw.rounded_rectangle((x + 3, y + 5, x + w + 3, y + h + 5), radius=radius, fill=C_SHADOW)
    draw.rounded_rectangle((x, y, x + w, y + h), radius=radius, fill=fill, outline=border, width=bw)
    if top_bar:
        draw.rounded_rectangle((x, y, x + w, y + 14), radius=radius, fill=top_bar)
        draw.rectangle((x, y + 7, x + w, y + 14), fill=top_bar)
    if left_bar:
        draw.rounded_rectangle((x, y, x + 16, y + h), radius=radius, fill=left_bar)
        draw.rectangle((x + 8, y, x + 16, y + h), fill=left_bar)


def paste_chart_fit(img, chart_name, x, y, w, h, pad=10):
    p = os.path.join(CHART_DIR, chart_name)
    with Image.open(p) as ch:
        ch = ch.convert("RGBA")
        cw, ch_h = ch.size
        avail_w = w - 2 * pad
        avail_h = h - 2 * pad
        scale = min(avail_w / cw, avail_h / ch_h)
        nw, nh = int(cw * scale), int(ch_h * scale)
        ch_res = ch.resize((nw, nh), Image.Resampling.LANCZOS)
        px = x + (w - nw) // 2
        py = y + (h - nh) // 2
        img.paste(ch_res, (px, py), ch_res)


def draw_table(draw, x, y, w, headers, rows, col_fracs, row_h=66, hdr_h=64, font_size=21,
               highlight_rows=(), align_cols=None):
    col_ws = [int(w * f) for f in col_fracs]
    col_ws[-1] = w - sum(col_ws[:-1])
    xs = [x]
    for cw in col_ws[:-1]:
        xs.append(xs[-1] + cw)

    # Başlık
    draw.rounded_rectangle((x, y, x + w, y + hdr_h), radius=10, fill=C_DARK)
    draw.rectangle((x, y + hdr_h - 10, x + w, y + hdr_h), fill=C_DARK)
    fh = F(font_size, bold=True)
    for j, htxt in enumerate(headers):
        al = (align_cols[j] if align_cols else ("left" if j == 0 else "center"))
        lines = wrap_lines(draw, htxt, fh, col_ws[j] - 20)
        tot_h = len(lines) * int(font_size * 1.15)
        ty = y + (hdr_h - tot_h) // 2 - 2
        draw_wrapped(draw, xs[j] + 10, ty, col_ws[j] - 20, htxt, fh, fill=C_WHITE, line_gap=1.15, align=al)

    cy = y + hdr_h
    for i, rdata in enumerate(rows):
        bg = C_MINT_BG if i in highlight_rows else (C_WHITE if i % 2 == 0 else C_ZEBRA)
        draw.rectangle((x, cy, x + w, cy + row_h), fill=bg)
        draw.line((x, cy + row_h, x + w, cy + row_h), fill=C_BORDER, width=1)
        for j, val in enumerate(rdata):
            is_b = (j == 0) or (i in highlight_rows)
            fc = F(font_size, bold=is_b)
            txt = str(val)
            col = C_DARK if (i in highlight_rows and j == 0) else C_TEXT
            if "0/3" in txt or "BAYPAS" in txt or "0/4" in txt or "291" in txt:
                col = C_RED
            elif "Önerilen" in txt or "En dengeli" in txt or "Mükemmel" in txt or "(OK)" in txt:
                col = C_TEAL if "(OK)" in txt else C_DARK
            al = (align_cols[j] if align_cols else ("left" if j == 0 else "center"))
            lines = wrap_lines(draw, txt, fc, col_ws[j] - 20)
            tot_h = len(lines) * int(font_size * 1.15)
            ty = cy + (row_h - tot_h) // 2 - 2
            draw_wrapped(draw, xs[j] + 10, ty, col_ws[j] - 20, txt, fc, fill=col, line_gap=1.15, align=al)
        cy += row_h
    draw.rectangle((x, y, x + w, cy), outline=C_BORDER, width=2)
    return cy


def draw_kpi_card(draw, x, y, w, h, big, title, sub, accent=C_TEAL):
    draw_card(draw, x, y, w, h, fill=C_WHITE, border=C_BORDER, radius=18, top_bar=accent)
    draw.text((x + 26, y + 32), big, font=F(48, bold=True), fill=accent)
    draw.text((x + 26, y + 98), title, font=F(23, bold=True), fill=C_TEXT)
    draw_wrapped(draw, x + 26, y + 134, w - 52, sub, F(18), fill=C_SLATE, line_gap=1.25)


# ==============================================================================
#  A. İKİ ADET YÜKSEK ÇÖZÜNÜRLÜKLÜ ÖZET İNFOGRAFİK POSTERİ (2400 x 3150 px)
# ==============================================================================
def build_poster_1():
    W, H = 2400, 3150
    img = Image.new("RGB", (W, H), C_BG)
    d = ImageDraw.Draw(img)

    # Üst Kapak Şeridi
    d.rectangle((0, 0, W, 310), fill=C_DARK)
    d.rectangle((0, 310, W, 322), fill=C_TEAL)
    d.text((80, 44), "HALK SAĞLIĞI AI ASİSTANI  ·  TEST ÖZETİ POSTER 1 / 2", font=F(26, bold=True), fill=C_MINT)
    d.text((80, 92), "CPU (%100) vs GPU (Metal) Performans Kıyaslaması", font=F(56, bold=True), fill=C_WHITE)
    d.text((80, 178), "4 Yerel Dil Modeli (Gemma 4 E2B / E4B / 12B, Bilge 9B) + bge-m3  ·  Ollama 0.40 (llamacpp)  ·  num_gpu=0 Doğrulandı",
           font=F(26), fill=C_LIGHT_TXT)
    d.text((80, 232), "Depo: github.com/furkhangul/Halk-Sagligi-AI-Asistani  |  Tarih: 25 Aralık 2026  |  46/46 Birim & Güvenlik Testi OK",
           font=F(22), fill=C_MINT)

    # 4 KPI Kartı
    ky, kh = 360, 225
    kw = (W - 160 - 3 * 34) // 4
    kpis = [
        ("3,7× Hızlı", "Gemma 4 E4B (Önerilen)", "12B CPU (72,8 sn) yerine 19,6 sn (verify'sız 11,5 sn), %100 olgu", C_TEAL),
        ("7,05 GB", "Toplam RAM (+bge-m3)", "E4B + bge-m3 @ 12K bağlam; 16 GB RAM sunucuda rahat çalışır", C_BLUE),
        ("2,0×–2,9×", "Dense CPU Prefill Farkı", "9B/12B CPU'da prefill yavaşlarken E2B/E4B PLE yüksek verim sunar", C_AMBER),
        ("12×–16×", "KV-Cache Önek Kazancı", "warm_up + KEEP_ALIVE=-1 ile E4B TTFT 27,5 sn → 2,1 sn iner", C_DARK),
    ]
    for i, (big, ttl, sub, acc) in enumerate(kpis):
        draw_kpi_card(d, 80 + i * (kw + 34), ky, kw, kh, big, ttl, sub, accent=acc)

    # Grafik 1: CPU vs GPU RAG Süreleri
    c1y, c1h = 625, 760
    draw_card(d, 80, c1y, W - 160, c1h, fill=C_WHITE, border=C_BORDER, radius=20)
    paste_chart_fit(img, "01_cpu_vs_gpu_rag_sure.png", 95, c1y + 15, W - 190, c1h - 30)

    # Grafik 2: CPU vs GPU Prefill & Decode Hızı
    c2y, c2h = 1420, 790
    draw_card(d, 80, c2y, W - 160, c2h, fill=C_WHITE, border=C_BORDER, radius=20)
    paste_chart_fit(img, "02_cpu_vs_gpu_hiz_toks.png", 95, c2y + 15, W - 190, c2h - 30)

    # 4 Model Karar Matrisi Tablosu
    ty = 2248
    d.text((80, ty), "4 Model + bge-m3 — GPU vs CPU ve Kalite Karar Matrisi (num_ctx = 8.192)",
           font=F(32, bold=True), fill=C_DARK)
    draw_table(
        d, 80, ty + 52, W - 160,
        ["Model", "Toplam RAM", "Prefill CPU/GPU", "Sıcak RAG CPU/GPU", "Uçtan Uca CPU (Ver. Yok/Var)", "Olgu & [Kaynak:]", "Vision", "CPU Kararı"],
        [
            ["gemma4:e2b-it-qat (4.6B)", "5,02 GB", "293 / 472 (1,6×)", "7,8s / 6,3s (1,2×)", "5,5 / 8,1 sn", "%100 · 3/3 (OK)", "Var", "Düşük RAM / Çoklu kullanıcı"],
            ["gemma4:e4b-it-qat (Önerilen)", "7,05 GB", "87 / 211 (2,4×)", "16,1s / 11,3s (1,4×)", "11,5 / 19,6 sn", "%100 · 3/3 (OK)", "Var", "En dengeli CPU önerisi"],
            ["bilge-9b-kivilcim (9.0B)", "7,87 GB", "22 / 64 (2,9×)", "12,3s / 5,2s (2,3×)", "16,6 / 32,0 sn", "%100 · 0/3 (BAYPAS)", "Yok", "Prompt uyumu düzeltilmeli"],
            ["gemma4:12b-it-qat (11.9B)", "9,59 GB", "22 / 44 (2,0×)", "39,8s / 25,5s (1,6×)", "43,0 / 72,8 sn", "%100 · 3/3 (4/4 LLM)", "Var", "GPU / güçlü Xeon-EPYC"],
            ["bge-m3 (Embedding 566M)", "1,19 GB", "Tekli: 86/50 ms", "2'li: 183/99 ms", "296 belge: 6,0s / 2,4s", "—", "—", "Sorgu çok hızlı (86 ms)"],
        ],
        col_fracs=[0.18, 0.08, 0.12, 0.13, 0.14, 0.13, 0.06, 0.16],
        row_h=78, hdr_h=74, font_size=21, highlight_rows=(1,),
    )

    # Alt Karar Şeridi
    by = 2815
    draw_card(d, 80, by, W - 160, 260, fill=C_DARK, border=C_TEAL, bw=3, radius=20, shadow=False)
    d.text((120, by + 26), "YÖNETİCİ KARARI (CPU TABANLI KURUM SUNUCUSU)", font=F(26, bold=True), fill=C_MINT)
    draw_rich_bullets(
        d, 120, by + 74, W - 240,
        [
            ("1. Ana Model — gemma4:e4b-it-qat: ",
             "12B CPU'ya göre 3,7× hızlı (11,5–19,6 sn), 7,05 GB RAM, %100 olgu doğruluğu, 3/3 doğru [Kaynak:] atıfı ve yerleşik fotoğraf (Vision) desteği."),
            ("2. Varsayılan gemma4:12b-it-qat: ",
             "Kalite mükemmel (%100, LLM Verify 4/4) ancak CPU'da 72,8 sn (soğuk 128,8 sn) sürdüğünden standart CPU sunucuda etkileşimli sohbet için yavaştır."),
            ("3. bilge-9b-kivilcim Uyarısı: ",
             "Türkçe token verimliliği %35,2 daha iyi olmasına karşın [Kaynak:] yazmadığı için kod tabanlı sayı denetimini baypas etmiş ve 0/4 LLM verify false positive vermiştir."),
        ],
        size=22, fill=C_WHITE, bullet_col=C_MINT, line_gap=1.22, item_gap=10,
    )

    out1 = os.path.join(OUT_ROOT, "00_Ozet_1_GPU_vs_CPU.png")
    desk1 = os.path.join(DESKTOP, "Halk_Sagligi_Ozet_1_GPU_vs_CPU.png")
    img.save(out1, "PNG", optimize=True)
    shutil.copy2(out1, desk1)
    print("Poster 1 yazıldı:", desk1)


def build_poster_2():
    W, H = 2400, 3150
    img = Image.new("RGB", (W, H), C_BG)
    d = ImageDraw.Draw(img)

    # Üst Kapak Şeridi
    d.rectangle((0, 0, W, 295), fill=C_DARK)
    d.rectangle((0, 295, W, 307), fill=C_TEAL)
    d.text((80, 42), "HALK SAĞLIĞI AI ASİSTANI  ·  TEST ÖZETİ POSTER 2 / 2", font=F(26, bold=True), fill=C_MINT)
    d.text((80, 90), "Ölçeklenebilirlik (50K Parça), Thread/RAM ve Linux Sunucu Hazırlığı", font=F(50, bold=True), fill=C_WHITE)
    d.text((80, 174), "Uçtan Uca Süre Kırılımı  ·  num_thread Çekirdek Ayarı  ·  296 Mevzuat Belgesi Ölçekleme  ·  Eşzamanlılık  ·  Linux Geçiş Planı",
           font=F(25), fill=C_LIGHT_TXT)
    d.text((80, 226), "Kurum CPU Sunucusunda Tekrarlanabilir Ölçüm:  .venv/bin/python3 araclar/cpu_test.py --skip-gpu",
           font=F(22, mono=True), fill=C_MINT)

    # Satır 1: Uçtan uca süre kırılımı (tam genişlik)
    r1y, r1h = 342, 700
    draw_card(d, 80, r1y, W - 160, r1h, fill=C_WHITE, border=C_BORDER, radius=20)
    paste_chart_fit(img, "03_e2e_sure_kirilimi.png", 100, r1y + 12, W - 200, r1h - 24)

    # Satır 2: Sol Thread Ölçekleme | Sağ RAM & Bağlam
    r2y, r2h = 1074, 620
    half_w = (W - 160 - 36) // 2
    draw_card(d, 80, r2y, half_w, r2h, fill=C_WHITE, border=C_BORDER, radius=20)
    paste_chart_fit(img, "04_thread_olcekleme.png", 92, r2y + 12, half_w - 24, r2h - 24)

    draw_card(d, 80 + half_w + 36, r2y, half_w, r2h, fill=C_WHITE, border=C_BORDER, radius=20)
    paste_chart_fit(img, "05_ram_ve_baglam.png", 80 + half_w + 48, r2y + 12, half_w - 24, r2h - 24)

    # Satır 3: Sol bge-m3 & 50K RAG | Sağ Eşzamanlılık & Kapasite
    r3y, r3h = 1726, 620
    draw_card(d, 80, r3y, half_w, r3h, fill=C_WHITE, border=C_BORDER, radius=20)
    paste_chart_fit(img, "06_bge_m3_ve_rag_olcek.png", 92, r3y + 12, half_w - 24, r3h - 24)

    draw_card(d, 80 + half_w + 36, r3y, half_w, r3h, fill=C_WHITE, border=C_BORDER, radius=20)
    paste_chart_fit(img, "07_eszamanlilik_kapasite.png", 80 + half_w + 48, r3y + 12, half_w - 24, r3h - 24)

    # Satır 4: Sol Linux Uyumluluk + Kod Yamaları | Sağ Donanım & Ollama Ayarları
    r4y, r4h = 2382, 705
    draw_card(d, 80, r4y, half_w, r4h, fill=C_WHITE, border=C_RED, bw=2, radius=20, left_bar=C_RED)
    d.text((120, r4y + 26), "Linux CPU Sunucu Uyumluluğu & Öncelikli Yamalar", font=F(28, bold=True), fill=C_RED)
    draw_rich_bullets(
        d, 120, r4y + 78, half_w - 65,
        [
            ("macOS → Linux (4 Zorunlu Değişiklik): ",
             "sips (görsel) → Pillow · textutil (.doc/.rtf/.odt) → LibreOffice/odfpy · Swift pdf_ocr → Tesseract (tur) · .command → bash + systemd."),
            ("Acil Durum 0. sn 112 Akışı: ",
             "Q4 acil soruda 12B CPU TTFT 58,5 sn oldu; app.py acil algılayınca 112 satırını LLM beklemeden hemen göndermeli."),
            ("Kimlik Soruları & Alaka Eşiği: ",
             "is_identity_question() rag.search() öncesine alınmalı (<5 ms); min_score 0,45 → 0,52 çekilmeli (Q5 tuz false-hit önlenir)."),
            ("Proxy Heartbeat & indeks.json: ",
             "Prefill sırasında 15 sn'de bir nabız gönderilmeli (Cloudflare 100 sn timeout); 50K parçada 290 MB indeks.json dosya başı yazılmamalı."),
            ("Sayı Denetimi & VERIFY_PROMPT: ",
             "[Kaynak:] yoksa kod denetimi uyarı vermeli; VERIFY_PROMPT'ta genel bilgilendirme uyarıları muaf tutulmalı."),
        ],
        size=21, fill=C_TEXT, bullet_col=C_RED, line_gap=1.24, item_gap=14,
    )

    rx = 80 + half_w + 36
    draw_card(d, rx, r4y, half_w, r4h, fill=C_MINT_BG, border=C_TEAL, bw=2, radius=20, left_bar=C_TEAL)
    d.text((rx + 40, r4y + 26), "Önerilen CPU Sunucu Yapılandırması", font=F(28, bold=True), fill=C_DARK)
    draw_rich_bullets(
        d, rx + 40, r4y + 78, half_w - 65,
        [
            ("Pilot (1–3 kullanıcı): ",
             "gemma4:e2b-it-qat · 8 çekirdek, 16 GB RAM · beklenen yanıt 4–9 sn."),
            ("Kurumsal Standart — Önerilen (3–8 kullanıcı): ",
             "gemma4:e4b-it-qat · 16–32 çekirdek Xeon/EPYC (DDR5), 32 GB RAM · beklenen yanıt 6–20 sn."),
            ("Thread Kuralı (Kritik): ",
             "num_thread = fiziksel performans çekirdek sayısı (thread=8 E4B'de 4,9× düşüş yaptı; SMT/NUMA aşmayın)."),
            ("Ollama systemd Ortamı: ",
             "OLLAMA_KEEP_ALIVE=-1 · OLLAMA_MAX_LOADED_MODELS=2 · OLLAMA_NUM_PARALLEL=1 · OLLAMA_FLASH_ATTENTION=1."),
            ("Admin Paneli Ayarı: ",
             "chat_model=gemma4:e4b-it-qat · num_ctx=8192 · min_score=0,52 · hız modunda strict_mode=True + verify_answers=False (11,5 sn)."),
            ("İlk İndeksleme (296 Belge / 50K Parça): ",
             "CPU'da ~6,0 saat (GPU'da 2,4 saat); indeks bir kez çevrimdışı üretilip veri/indeks.json sunucuya kopyalanabilir."),
        ],
        size=21, fill=C_TEXT, bullet_col=C_TEAL, line_gap=1.24, item_gap=12,
    )

    out2 = os.path.join(OUT_ROOT, "00_Ozet_2_Olcek_ve_Sunucu.png")
    desk2 = os.path.join(DESKTOP, "Halk_Sagligi_Ozet_2_Olcek_ve_Sunucu.png")
    img.save(out2, "PNG", optimize=True)
    shutil.copy2(out2, desk2)
    print("Poster 2 yazıldı:", desk2)


# ==============================================================================
#  B. 12 SUNUM SLAYDINI 2400 x 1350 (2K QHD 16:9) PNG OLARAK ÜRET
# ==============================================================================
SW, SH = 2400, 1350


def new_slide(title, subtitle, num):
    img = Image.new("RGB", (SW, SH), C_BG)
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, SW, 184), fill=C_DARK)
    d.rectangle((0, 184, SW, 194), fill=C_TEAL)
    d.text((96, 30), title, font=F(44, bold=True), fill=C_WHITE)
    d.text((96, 108), subtitle, font=F(24), fill=C_MINT)
    # Alt bilgi şeridi
    d.rectangle((0, SH - 68, SW, SH), fill=C_WHITE)
    d.line((0, SH - 68, SW, SH - 68), fill=C_BORDER, width=2)
    d.text((96, SH - 46), "Halk Sağlığı AI Asistanı  ·  CPU Tabanlı Sunucu Performans ve GPU vs CPU Kıyaslama Sunumu",
           font=F(19), fill=C_SLATE)
    pstr = f"{num} / 12"
    d.text((SW - 96 - text_w(d, pstr, F(20, bold=True)), SH - 47), pstr, font=F(20, bold=True), fill=C_DARK)
    return img, d


def save_slide(img, filename):
    p = os.path.join(SLIDE_DIR, filename)
    img.save(p, "PNG", optimize=True)
    print("Slayt PNG yazıldı:", filename)


def build_all_slides():
    # ---- Slayt 1: Kapak ----
    img = Image.new("RGB", (SW, SH), C_DARK)
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, 50, SH), fill=C_TEAL)
    d.rectangle((50, 1035, SW, 1043), fill=C_MINT)
    d.text((160, 195), "HALK SAĞLIĞI AI ASİSTANI  ·  SUNUCU PERFORMANS DEĞERLENDİRMESİ",
           font=F(28, bold=True), fill=C_MINT)
    d.text((160, 295), "CPU Tabanlı Sunucu Testi ve\nGPU vs CPU Kıyaslama Raporu",
           font=F(82, bold=True), fill=C_WHITE)
    draw_wrapped(d, 160, 640, 2040,
                 "4 Yerel Dil Modeli (Gemma 4 E2B / E4B / 12B, Bilge 9B) + bge-m3 RAG Motoru\n"
                 "Doğrulanmış %100 CPU (num_gpu=0) vs GPU (Metal) Ölçümleri · 50.000 Parça Ölçekleme · Linux Hazırlık Denetimi",
                 F(30), fill=C_LIGHT_TXT, line_gap=1.45)
    for i, (k, v) in enumerate([
        ("PROJE DEPOSU", "github.com/furkhangul/Halk-Sagligi-AI-Asistani"),
        ("TEST YÖNTEMİ", "Ollama 0.40 (llamacpp) · 8 Aşama · 46/46 Test OK"),
        ("TARİH & ARAÇ", "25 Aralık 2026 · araclar/cpu_test.py (Tekrarlanabilir)"),
    ]):
        lx = 160 + i * 710
        d.text((lx, 1085), k, font=F(20, bold=True), fill=C_MINT)
        d.text((lx, 1130), v, font=F(24), fill=C_WHITE)
    save_slide(img, "Slayt_01_Kapak.png")

    # ---- Slayt 2: Yönetici Özeti ----
    img, d = new_slide("Yönetici Özeti ve CPU Sunucu Kararı",
                       "Halk Sağlığı AI Asistanı GPU olmadan %100 CPU sunucuda çalışabilir mi?", 2)
    kw = (SW - 192 - 3 * 36) // 4
    for i, (big, ttl, sub, acc) in enumerate([
        ("3,7× Hızlı", "Gemma 4 E4B (Önerilen)", "12B CPU (72,8 sn) yerine 19,6 sn (verify'sız 11,5 sn), %100 olgu", C_TEAL),
        ("7,05 GB", "Toplam RAM (+bge-m3)", "E4B + bge-m3 @ 12K bağlam; 16 GB RAM sunucuda rahat çalışır", C_BLUE),
        ("69,6 ms", "50.000 Parça RAG (CPU)", "296 gerçek mevzuat belgesinde NumPy + Türkçe BM25 çok hızlı", C_DARK),
        ("46 / 46 OK", "Mevcut Test Sağlığı", "Tüm güvenlik, CSRF, RAG, sayı ve acil durum testleri 12,3 sn", C_AMBER),
    ]):
        draw_kpi_card(d, 96 + i * (kw + 36), 236, kw, 285, big, ttl, sub, accent=acc)

    draw_card(d, 96, 560, SW - 192, 680, fill=C_WHITE, border=C_BORDER, radius=20, left_bar=C_TEAL)
    d.text((146, 594), "Temel Sonuçlar ve Stratejik Tavsiye", font=F(30, bold=True), fill=C_DARK)
    draw_rich_bullets(d, 146, 662, SW - 290, [
        ("Varsayılan gemma4:12b-it-qat CPU'da yavaştır: ",
         "Kalitede lider (%100, LLM verify 4/4) ancak CPU'da soğuk prefill 107,7 sn, sıcak uçtan uca yanıt 72,8 sn; 3+ eşzamanlı kullanıcıda 180 sn kuyruk aşımı ve proxy timeout riski taşır."),
        ("Önerilen ana CPU modeli — gemma4:e4b-it-qat: ",
         "PLE mimarisi sayesinde CPU'da 14,7 tok/sn, 1,7–2,8 sn ilk yanıt (TTFT), 3/3 doğru [Kaynak:] atıfı ve yerleşik fotoğraf okuma (Vision) desteği sunar."),
        ("Düşük kaynaklı / yüksek trafik alternatifi — gemma4:e2b-it-qat: ",
         "5,02 GB RAM ile 27,5 tok/sn (5,5–8,1 sn toplam yanıt); 12B CPU'dan 9× daha hızlıdır."),
        ("bilge-9b-kivilcim uyarısı: ",
         "Türkçe tokenizer'da %35,2 daha az token harcar ancak doküman cevaplarında [Kaynak:] koymadığı için kod tabanlı sayı denetimini baypas etmiş ve LLM doğrulamada 0/4 false positive vermiştir."),
        ("Linux CPU sunucusu ön koşulu: ",
         "sips, textutil ve Swift pdf_ocr gibi macOS bağımlılıkları Linux eşdeğerleriyle (Pillow, LibreOffice/odfpy, Tesseract) değiştirilmelidir."),
    ], size=24, line_gap=1.30, item_gap=18)
    save_slide(img, "Slayt_02_Yonetici_Ozeti.png")

    # ---- Slayt 3: Mimari & Metodoloji ----
    img, d = new_slide("Proje Mimarisi, Test Metodolojisi ve Sunucu Projeksiyonu",
                       "Gerçek uygulama modülleri ve %100 CPU izolasyonuyla (VRAM = 0 MB) ölçüldü", 3)
    hw = (SW - 192 - 44) // 2
    draw_card(d, 96, 236, hw, 1004, fill=C_WHITE, border=C_BORDER, radius=20)
    d.text((138, 270), "Proje Akışı ve CPU Maliyet Noktaları", font=F(30, bold=True), fill=C_DARK)
    draw_rich_bullets(d, 138, 342, hw - 80, [
        ("1. Sorgu Gömme (bge-m3, 566M F16): ", "Soruyu 1024-boyut vektöre çevirir (CPU'da 86,3 ms — hafif)."),
        ("2. Hibrit Arama (hs/rag.py): ", "NumPy kosinüs + Türkçe 5-harf gövdelemeli BM25 + RRF (50K parçada 69,6 ms — hafif)."),
        ("3. Bağlam ve Prompt (hs/sohbet.py): ", "sistem_prompt.txt (~2.076 tok Gemma / 1.344 tok Bilge) + top_k=5 parça. CPU'da en pahalı adım prefill'dir."),
        ("4. Akışlı Üretim (app.py, LLM_SLOTS=2): ", "Ollama üzerinden NDJSON akışı; decode hızı RAM bant genişliğine bağlıdır."),
        ("5. 3 Katmanlı Doğrulama (hs/denetim.py): ", "Kod kaynak+sayı kontrolü (<1 ms) + ikinci geçiş LLM Verify (T=0, CPU'da +8–30 sn ek maliyet)."),
        ("6. Güvenlik ve Depolama: ", "PBKDF2 600k (181 ms), SQLite WAL, CSRF/CSP, ZIP/XXE koruması — CPU'da ihmal edilebilir."),
    ], size=23, line_gap=1.32, item_gap=20)

    rx = 96 + hw + 44
    draw_card(d, rx, 236, hw, 480, fill=C_WHITE, border=C_BORDER, radius=20)
    d.text((rx + 42, 270), "Kontrollü Test Ortamı & Doğrulama", font=F(30, bold=True), fill=C_DARK)
    draw_rich_bullets(d, rx + 42, 340, hw - 80, [
        ("Donanım: ", "Apple M1 (4P + 4E = 8 çekirdek), 16 GB RAM, Ollama 0.40.19."),
        ("%100 CPU İzolasyonu: ", "num_gpu=0 zorlaması; her testte /api/ps → size_vram=0 doğrulandı."),
        ("Temiz Bellek: ", "Her model geçişinde keep_alive=0 boşaltma (%78 serbest RAM, 0 swap baskısı)."),
        ("Geçmiş Baz Çizgisi: ", "veri/sistem.db (29 GPU sohbet): doküman medyan 27,7 sn, maks 83,0 sn."),
    ], size=22, line_gap=1.30, item_gap=14)

    draw_card(d, rx, 752, hw, 488, fill=C_MINT_BG, border=C_TEAL, bw=2, radius=20)
    d.text((rx + 42, 786), "Kurumsal x86_64 CPU Sunucuya Projeksiyon", font=F(30, bold=True), fill=C_DARK)
    draw_rich_bullets(d, rx + 42, 856, hw - 80, [
        ("Decode = Bellek Bant Genişliği Bağımlı: ", "M1 CPU ~45–55 GB/sn efektif bant genişliği sunar."),
        ("Standart VM / 2-Kanal DDR4 (8–16 vCPU): ", "M1 CPU sonuçlarının ~0,75×–0,95× hızı beklenir."),
        ("Xeon / EPYC (4–8 Kanal DDR5, AVX-512/AMX): ", "M1 CPU'dan 1,8×–3,5× daha hızlı decode ve 2×–4× hızlı prefill."),
        ("Kesin Ölçüm: ", "araclar/cpu_test.py --skip-gpu doğrudan kurum sunucusunda koşar."),
    ], size=22, line_gap=1.30, item_gap=14)
    save_slide(img, "Slayt_03_Mimari_ve_Metodoloji.png")

    # ---- Slayt 4: GPU vs CPU Hız ----
    img, d = new_slide("GPU vs CPU Kıyaslaması — İşlem Hızı (Prefill ve Decode)",
                       "Aynı makinede %100 CPU (num_gpu=0) vs Apple M1 GPU (Metal) — num_ctx=8192", 4)
    draw_card(d, 96, 218, SW - 192, 790, fill=C_WHITE, border=C_BORDER, radius=18)
    paste_chart_fit(img, "02_cpu_vs_gpu_hiz_toks.png", 110, 226, SW - 220, 774)
    cw3 = (SW - 192 - 2 * 32) // 3
    for i, (t, b, col) in enumerate([
        ("PLE Mimarisi (E2B / E4B) CPU'da Parlıyor",
         "Gemma 4 E2B CPU'da 293 tok/sn prefill ve 17,8–29,1 tok/sn decode ile GPU'ya çok yakın; E4B 87 tok/sn prefill ile Bilge/12B'nin 4× üzerinde.", C_TEAL),
        ("Dense 9B / 12B'de CPU Prefill Cezası: 2,0×–2,9×",
         "Bilge 9B (22 vs 64 tok/sn) ve Gemma 4 12B (22 vs 44 tok/sn) CPU prefill'de ciddi darboğaza giriyor; uzun sistem promptu doğrudan gecikmeye dönüyor.", C_AMBER),
        ("Türkçe Tokenizer Farkı (-%35,2 Token)",
         "Bilge 9B aynı sistem_prompt.txt + RAG metnini 1.632 tok ile işlerken Gemma 4 2.393 tok harcar — ancak PLE avantajı E4B'yi çok daha hızlı kılar.", C_BLUE),
    ]):
        lx = 96 + i * (cw3 + 32)
        draw_card(d, lx, 1034, cw3, 216, fill=C_WHITE, border=col, bw=2, radius=16)
        d.text((lx + 24, 1052), t, font=F(21, bold=True), fill=col)
        draw_wrapped(d, lx + 24, 1094, cw3 - 48, b, F(18.5), fill=C_TEXT, line_gap=1.28)
    save_slide(img, "Slayt_04_GPU_vs_CPU_Hiz.png")

    # ---- Slayt 5: GPU vs CPU Süre & KV-Cache ----
    img, d = new_slide("GPU vs CPU Kıyaslaması — Gerçek RAG ve Doğrulama Süreleri",
                       "Soğuk ilk istek, KV-cache önek önbellekli sıcak istek ve ikinci geçiş LLM doğrulama süreleri", 5)
    draw_card(d, 96, 218, SW - 192, 775, fill=C_WHITE, border=C_BORDER, radius=18)
    paste_chart_fit(img, "01_cpu_vs_gpu_rag_sure.png", 110, 226, SW - 220, 759)
    draw_card(d, 96, 1018, SW - 192, 232, fill=C_MINT_BG, border=C_TEAL, bw=2, radius=16)
    draw_rich_bullets(d, 132, 1044, SW - 264, [
        ("KV-Cache Önek Önbelleği 12×–16× Hızlanma Sağlıyor: ",
         "sistem_prompt.txt bir kez işlendikten sonra TTFT: E2B 8,2→0,66 sn | E4B 27,5→2,07 sn | Bilge 9B 74,0→4,50 sn | 12B 107,7→9,06 sn. CPU sunucuda OLLAMA_KEEP_ALIVE=-1 ve warm_up() kritik öneme sahiptir."),
        ("LLM Doğrulama (Verify) Maliyeti ve Önbellek Etkisi: ",
         "Doğrulama geçişi CPU'da GPU'ya göre 1,6×–2,8× uzun sürer (E4B +10,7 sn, Bilge +19,7 sn, 12B +30,1 sn) ve sonraki sorunun prefill süresini %16–%126 artırır."),
    ], size=21, line_gap=1.28, item_gap=14)
    save_slide(img, "Slayt_05_GPU_vs_CPU_RAG_Sure.png")

    # ---- Slayt 6: Uçtan Uca Süre Kırılımı ----
    img, d = new_slide("%100 CPU Uçtan Uca RAG + Doğrulama Aşama Kırılımı",
                       "Gerçek proje modülleriyle (hs.rag + hs.sohbet + hs.denetim) 3 kurum dokümanı sorusu (Q1–Q3) ortalaması", 6)
    draw_card(d, 96, 218, SW - 192, 790, fill=C_WHITE, border=C_BORDER, radius=18)
    paste_chart_fit(img, "03_e2e_sure_kirilimi.png", 110, 226, SW - 220, 774)
    draw_card(d, 96, 1032, hw, 218, fill=C_WHITE, border=C_TEAL, bw=2, radius=16)
    d.text((126, 1052), "Gecikmenin >%98'i LLM Çıkarımındadır", font=F(23, bold=True), fill=C_TEAL)
    draw_wrapped(d, 126, 1096, hw - 60,
                 "bge-m3 CPU gömme (0,10–0,31 sn) + hibrit RAG arama (6–29 ms) + kod tabanlı kaynak/sayı denetimi (<1 ms) toplamda yarım saniyenin altındadır. E4B'de LLM verify kapatıldığında yanıt 11,5–13,0 sn'ye iner.",
                 F(19.5), fill=C_TEXT, line_gap=1.30)

    draw_card(d, rx, 1032, hw, 218, fill=C_RED_BG, border=C_RED, bw=2, radius=16)
    d.text((rx + 30, 1052), "Kritik Bulgu: Acil Durum (Q4) 58,5 sn TTFT (12B CPU)", font=F(23, bold=True), fill=C_RED)
    draw_wrapped(d, rx + 30, 1096, hw - 60,
                 "Göğüs ağrısı sorusunda sistem promptuna dinamik acil notu eklendiği için KV-cache kaybı oluştu (12B TTFT 58,5 sn, E4B 11,9 sn). Çözüm: app.py acil durumda 112 satırını 0. sn'de anında akışa vermelidir.",
                 F(19.5), fill=C_TEXT, line_gap=1.30)
    save_slide(img, "Slayt_06_Uctan_Uca_Kirilim.png")

    # ---- Slayt 7: Kalite & Doğrulama Matrisi ----
    img, d = new_slide("Model Kalitesi, Kaynak Atıfı ve Doğrulama Güvenilirliği (%100 CPU)",
                       "5 gerçekçi halk sağlığı test sorusunda (aşı, kuduz, kanser tarama, acil 112, tuz) niteliksel denetim", 7)
    draw_table(
        d, 96, 236, SW - 192,
        ["Model", "Q1–Q3 Olgu", "[Kaynak:] Uyumu", "Q4 Acil 112", "Q5 (Tuz / Dok. Dışı)", "Kod Doğrulama", "LLM Doğrulama", "Genel Kalite"],
        [
            ["gemma4:e2b-it-qat", "12/12 (%100)", "3/3 (OK)", "Doğru (OK)", "Genel bilgi verdi", "4/4 (OK)", "1/4 ok (3 FP)", "Hızlı, üslup orta"],
            ["gemma4:e4b-it-qat (Önerilen)", "12/12 (%100)", "3/3 (OK)", "Doğru (OK)", "Bilgim yok + ALO 184", "4/4 (OK)", "1/4 ok (3 FP*)", "Yüksek & güvenli"],
            ["bilge-9b-kivilcim", "12/12 (%100)", "0/3 (YOK)", "Doğru (OK)", "Doğru (5 g / DSÖ)", "4/4 (BAYPAS!)", "0/4 (4 FP)", "Türkçe iyi, RAG eksik"],
            ["gemma4:12b-it-qat", "12/12 (%100)", "3/3 (OK)", "Doğru (OK)", "Dok. yok + Genel 5 g", "4/4 (OK)", "4/4 (OK)", "Mükemmel (yavaş)"],
        ],
        col_fracs=[0.17, 0.11, 0.11, 0.10, 0.16, 0.12, 0.13, 0.10],
        row_h=92, hdr_h=78, font_size=21, highlight_rows=(1,),
    )
    draw_card(d, 96, 730, SW - 192, 510, fill=C_AMBER_BG, border=C_AMBER, bw=2, radius=20)
    d.text((138, 764), "Testte Yakalanan 3 Somut Doğrulama Bulgusu", font=F(30, bold=True), fill=C_DARK)
    draw_rich_bullets(d, 138, 830, SW - 276, [
        ("Bilge 9B [Kaynak:] İhlali → Sayı Denetimi Baypası: ",
         "hs/denetim.py yalnızca [Kaynak: ...] etiketi içeren cümlelerdeki sayıları kontrol eder. Bilge 9B hiç etiket koymadığı için yanlış sayı üretse bile kod denetimi 'ok' döndürür; ayrıca LLM doğrulayıcı olarak doğru cümleleri bile reddetmiştir."),
        ("Gemma 4 E4B Yanlış Pozitifleri Kolayca Giderilebilir (*): ",
         "E4B'nin 3/4 LLM verify uyarısının tamamı 'Bu bilgiler genel bilgilendirme amaçlıdır / güncellenebilir' gibi standart sorumluluk cümlelerinden kaynaklandı; VERIFY_PROMPT'a 1 satır istisna eklenmesi sorunu çözer."),
        ("RAG Eşiği (min_score = 0.45) Çok Gevşek: ",
         "Q5 (tuz) sorusu dokümanlarda hiç geçmediği hâlde bge-m3'te 0,45'i geçerek alakasız kuduz/aşı belgelerini çekti ve 12B'de +32,7 sn boşa doğrulama çalıştırdı → 0,52–0,58 bandına çekilmelidir."),
    ], size=23, line_gap=1.32, item_gap=20)
    save_slide(img, "Slayt_07_Kalite_ve_Dogrulama.png")

    # ---- Slayt 8: Thread & RAM ----
    img, d = new_slide("CPU İş Parçacığı (num_thread) ve Bellek (num_ctx / RAM) Analizi",
                       "Yanlış thread ayarı performansı 4,9× düşürebilir; Gemma 4 KV-cache RAM'de 4× daha tasarrufludur", 8)
    draw_card(d, 96, 224, hw, 775, fill=C_WHITE, border=C_BORDER, radius=18)
    paste_chart_fit(img, "04_thread_olcekleme.png", 108, 236, hw - 24, 750)
    draw_card(d, rx, 224, hw, 775, fill=C_WHITE, border=C_BORDER, radius=18)
    paste_chart_fit(img, "05_ram_ve_baglam.png", rx + 12, 236, hw - 24, 750)

    draw_card(d, 96, 1026, hw, 224, fill=C_RED_BG, border=C_RED, bw=2, radius=16)
    d.text((126, 1046), "Kural 1: num_thread = Fiziksel Çekirdek (Asla Tüm vCPU Değil)", font=F(22, bold=True), fill=C_RED)
    draw_wrapped(d, 126, 1090, hw - 60,
                 "E4B 2–4 çekirdekte 12,3 tok/sn iken thread=8'de 2,5 tok/sn'ye çöktü (41,97 sn). x86_64 sunucularda SMT/HT ve çapraz NUMA soketleri aynı bariyer etkisini yaratır.",
                 F(19.5), fill=C_TEXT, line_gap=1.30)

    draw_card(d, rx, 1026, hw, 224, fill=C_MINT_BG, border=C_TEAL, bw=2, radius=16)
    d.text((rx + 30, 1046), "Kural 2: 16 GB RAM'de E4B + bge-m3 Güvenli Sınırda", font=F(22, bold=True), fill=C_DARK)
    draw_wrapped(d, rx + 30, 1090, hw - 60,
                 "4K→12K bağlamda Gemma 4 yalnızca +108..310 MB artarken Bilge 9B (Qwen3) +1.296 MB artar. 12K bağlamda toplam RAM: E2B 5,0 GB · E4B 7,1 GB · Bilge 8,5 GB · 12B 9,6 GB.",
                 F(19.5), fill=C_TEXT, line_gap=1.30)
    save_slide(img, "Slayt_08_Thread_ve_RAM.png")

    # ---- Slayt 9: bge-m3 & 50K RAG ----
    img, d = new_slide("bge-m3 (CPU vs GPU) ve 296 Belgelik (~50.000 Parça) RAG Ölçekleme",
                       "Gerçek mevzuat arşivinin (43,76 MB, 20.333 sayfa) CPU'da indeksleme ve arama performansı", 9)
    draw_card(d, 96, 218, SW - 192, 785, fill=C_WHITE, border=C_BORDER, radius=18)
    paste_chart_fit(img, "06_bge_m3_ve_rag_olcek.png", 110, 226, SW - 220, 769)
    for i, (t, b, col) in enumerate([
        ("Sorgu Anı RAG: ~156 ms (Çok Hızlı)",
         "50.000 parçada bile bge-m3 CPU gömme (86,3 ms) + NumPy vektör (15,6 ms) + BM25 (54,2 ms) toplam 156 ms. Vektör matrisi RAM'de yalnızca 195 MB.", C_TEAL),
        ("İlk İndeksleme: ~6,0 Saat CPU (GPU: 2,4 Saat)",
         "296 belge (~50.138 parça) parçalama yalnızca 2,2 dk sürer, fakat bge-m3 CPU (2,33 parça/sn) ~359 dk gerektirir. İlk indeks bir kez çevrimdışı veya GPU'da hazırlanabilir.", C_AMBER),
        ("Mimari Darboğaz: indeks.json O(N²) Yazım",
         "50K parçada indeks.json ~290 MB olur. rag.py her dosyadan sonra tüm JSON'ı baştan yazdığı için 296 belgede ~43 GB disk yazımı yapar → toplu kayıt / SQLite BLOB önerilir.", C_RED),
    ]):
        lx = 96 + i * (cw3 + 32)
        draw_card(d, lx, 1028, cw3, 222, fill=C_WHITE, border=col, bw=2, radius=16)
        d.text((lx + 24, 1046), t, font=F(20.5, bold=True), fill=col)
        draw_wrapped(d, lx + 24, 1088, cw3 - 48, b, F(18.2), fill=C_TEXT, line_gap=1.28)
    save_slide(img, "Slayt_09_bge_m3_ve_50K_RAG.png")

    # ---- Slayt 10: Eşzamanlılık ----
    img, d = new_slide("Eşzamanlı Kullanıcı Stres Testi ve Saatlik Kapasite",
                       "CPU'da paralel istekler bellek bant genişliği nedeniyle kuyruklanır (OLLAMA_NUM_PARALLEL=1)", 10)
    draw_card(d, 96, 218, SW - 192, 785, fill=C_WHITE, border=C_BORDER, radius=18)
    paste_chart_fit(img, "07_eszamanlilik_kapasite.png", 110, 226, SW - 220, 769)
    draw_card(d, 96, 1028, SW - 192, 222, fill=C_WHITE, border=C_BORDER, bw=2, radius=16)
    draw_rich_bullets(d, 132, 1052, SW - 264, [
        ("Kapasite Karşılaştırması (Verify Açık / Kapalı): ",
         "Gemma 4 E2B: ~440 / 650 soru-saat  |  Gemma 4 E4B: ~180 / 310 soru-saat  |  Bilge 9B: ~110 / 215 soru-saat  |  Gemma 4 12B: ~49 / 84 soru-saat."),
        ("Zaman Aşımı (Timeout) Uyarısı: ",
         "12B CPU'da 4 eşzamanlı kullanıcı geldiğinde son kişi ~291 sn bekler → app.py'deki 180 sn LLM_SLOTS kuyruk sınırı ve Cloudflare (100 sn) / Nginx (60 sn) idle timeout'u tetiklenir. E4B'de 4 paralel son kullanıcı ~78 sn'de yanıt alır."),
    ], size=21, line_gap=1.28, item_gap=14)
    save_slide(img, "Slayt_10_Eszamanlilik_ve_Kapasite.png")

    # ---- Slayt 11: Linux & Kod İyileştirme ----
    img, d = new_slide("Linux CPU Sunucu Uyumluluğu ve Öncelikli Kod İyileştirmeleri",
                       "Mevcut kod tabanı macOS üzerinde geliştirildiği için Linux sunucuda 4 taşınabilirlik uyarlaması gerekir", 11)
    draw_card(d, 96, 236, hw, 1004, fill=C_WHITE, border=C_RED, bw=2, radius=20, left_bar=C_RED)
    d.text((146, 272), "Linux Sunucu İçin Zorunlu 4 Uyarlama", font=F(30, bold=True), fill=C_RED)
    draw_rich_bullets(d, 146, 350, hw - 88, [
        ("Fotoğraf İşleme (hs/sohbet.py:79–118): ",
         "/usr/bin/sips yalnızca macOS'tadır → Linux'ta fotoğraf ekleme hata verir. Çözüm: Pillow (PIL.Image)."),
        ("Eski Ofis Belgeleri (hs/okuyucular.py:399–413): ",
         "/usr/bin/textutil (.doc, .rtf, .odt) yalnızca macOS'tadır. Çözüm: libreoffice --headless veya odfpy/striprtf."),
        ("Taranmış PDF OCR (araclar/pdf_ocr.swift): ",
         "macOS Vision + PDFKit kullanır. Çözüm: Linux'ta tesseract-ocr (tur) + pdftoppm veya ocrmypdf."),
        ("Kurulum & Servis (kurulum/baslat.command): ",
         "zsh ve open -ga Ollama yerine Linux için kurulum.sh (bash) + systemd birim dosyası eklenmelidir."),
    ], size=24, bullet_col=C_RED, line_gap=1.34, item_gap=28)

    draw_card(d, rx, 236, hw, 1004, fill=C_WHITE, border=C_TEAL, bw=2, radius=20, left_bar=C_TEAL)
    d.text((rx + 50, 272), "CPU Performans & Güvenlik İçin 5 Kod İyileştirmesi", font=F(30, bold=True), fill=C_DARK)
    draw_rich_bullets(d, rx + 50, 350, hw - 88, [
        ("Acil Durumda 0. Saniye 112 Akışı (app.py): ",
         "denetim.emergency_kind() <1 ms sürer; 112 uyarı satırını LLM prefill beklemeden hemen gönderin."),
        ("Kimlik Sorularını Arama Öncesine Al (hs/sohbet.py:266): ",
         "is_identity_question() şu an rag.search() sonrası çalışıyor; öne alındığında yanıt 6–24 sn → <5 ms iner."),
        ("Proxy Heartbeat (app.py): ",
         "Prefill ve verifying sırasında 15 sn'de bir NDJSON nabız satırı göndererek Cloudflare/Nginx timeout'unu önleyin."),
        ("Kaynak Etiketsiz Sayı Denetimi (hs/denetim.py:89): ",
         "mode=='dokuman' iken [Kaynak:] yoksa uyarı verin; VERIFY_PROMPT'ta genel uyarı cümlelerini muaf tutun."),
        ("Alaka Eşiği & İndeks Kaydı: ",
         "min_score = 0.45 → 0.52 yapın; build_index() kaydını dosya başı yerine toplu / ikili hale getirin."),
    ], size=23, bullet_col=C_TEAL, line_gap=1.32, item_gap=20)
    save_slide(img, "Slayt_11_Linux_ve_Kod_Iyilestirme.png")

    # ---- Slayt 12: Donanım & Sonuç ----
    img, d = new_slide("Önerilen CPU Sunucu Yapılandırması ve Sonuç",
                       "Canlı kurulum için donanım boyutlandırması, Ollama parametreleri ve yerinde doğrulama komutu", 12)
    draw_table(
        d, 96, 230, SW - 192,
        ["Sunucu Senaryosu", "Önerilen Model", "Minimum Donanım", "Önerilen Donanım", "Beklenen Yanıt (Sıcak)"],
        [
            ["Pilot / Küçük Birim (1–3 kullanıcı)", "gemma4:e2b-it-qat", "8 çekirdek, 16 GB RAM", "8–16 çekirdek AVX2/512, 16 GB RAM", "4–9 sn"],
            ["Standart Kurumsal — Önerilen (3–8 kullanıcı)", "gemma4:e4b-it-qat", "8–16 çekirdek, 16 GB RAM", "16–32 çekirdek Xeon/EPYC DDR5, 32 GB RAM", "8–20 sn (Xeon: ~6–12 sn)"],
            ["Yüksek Bant Genişliği / Maks. Kalite", "gemma4:12b-it-qat", "16+ çekirdek, 32 GB RAM", "32–64 çekirdek EPYC/Xeon AMX, 64 GB RAM", "25–45 sn (güçlü sunucu)"],
        ],
        col_fracs=[0.24, 0.16, 0.18, 0.25, 0.17],
        row_h=92, hdr_h=74, font_size=21, highlight_rows=(1,),
    )

    draw_card(d, 96, 620, hw, 616, fill=C_WHITE, border=C_TEAL, bw=2, radius=20)
    d.text((138, 654), "Önerilen Ollama & Admin Paneli Ayarları", font=F(28, bold=True), fill=C_DARK)
    draw_rich_bullets(d, 138, 722, hw - 80, [
        ("OLLAMA_KEEP_ALIVE=-1: ", "Modeli sürekli RAM'de tut (soğuk prefill'i sıfırla)."),
        ("OLLAMA_MAX_LOADED_MODELS=2: ", "Sohbet modeli + bge-m3 aynı anda bellekte kalsın."),
        ("OLLAMA_NUM_PARALLEL=1 & num_thread=fiziksel: ", "Tek isteğe tam bant genişliği, SMT/NUMA çakışması yok."),
        ("Admin Paneli: ", "chat_model=gemma4:e4b-it-qat, num_ctx=8192, min_score=0.52; hız önceliğinde strict_mode=True + verify_answers=False (11,5 sn)."),
    ], size=22.5, line_gap=1.32, item_gap=18)

    draw_card(d, rx, 620, hw, 616, fill=C_DARK, border=C_TEAL, bw=2, radius=20, shadow=False)
    d.text((rx + 42, 656), "Kurum CPU Sunucusunda Tek Komutla Doğrulama", font=F(28, bold=True), fill=C_MINT)
    draw_wrapped(d, rx + 42, 728, hw - 84,
                 "Proje hocanızın CPU sunucusuna kurulduğunda, sunucunun gerçek AVX2 / AVX-512 / DDR bant genişliği hızları aynı test aracıyla doğrudan ölçülebilir:",
                 F(22), fill=C_LIGHT_TXT, line_gap=1.36)
    draw_card(d, rx + 42, 895, hw - 84, 134, fill=C_DARK2, border=C_MINT, bw=2, radius=14, shadow=False)
    d.text((rx + 68, 922), ".venv/bin/python3 araclar/cpu_test.py --skip-gpu", font=F(22, mono=True), fill=C_MINT)
    d.text((rx + 68, 968), "--out veri/sunucu_cpu_sonuc.json", font=F(22, mono=True), fill=C_MINT)
    draw_wrapped(d, rx + 42, 1068, hw - 84,
                 "Sonuç: Halk Sağlığı AI Asistanı, gemma4:e4b-it-qat + Linux uyarlamaları ile CPU tabanlı kurum sunucusunda güvenli ve hızlı biçimde canlıya alınabilir.",
                 F(22, bold=True), fill=C_WHITE, line_gap=1.35)
    save_slide(img, "Slayt_12_Donanim_ve_Sonuc.png")


def copy_charts():
    for fname in sorted(os.listdir(CHART_DIR)):
        if fname.endswith(".png"):
            shutil.copy2(os.path.join(CHART_DIR, fname), os.path.join(GRAPH_COPY_DIR, fname))


if __name__ == "__main__":
    build_poster_1()
    build_poster_2()
    build_all_slides()
    copy_charts()
    print("TÜM GÖRSELLER TAMAMLANDI:", OUT_ROOT)
