#!/usr/bin/env python3
"""Halk Sağlığı AI Asistanı — Word Raporu (.docx) ve PowerPoint Sunumu (.pptx) Üretici.

Çalıştırma (.venv ile):
  .venv/bin/python3 araclar/rapor_ve_sunum_uret.py
"""
import json
import os
from PIL import Image

import docx
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Inches, Pt, RGBColor as DocxRGB

from pptx import Presentation
from pptx.dml.color import RGBColor as PptxRGB
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches as PIn, Pt as PPt

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_PATH = os.path.join(KOK, "veri", "cpu_test_sonuclari.json")
CHART_DIR = os.path.join(KOK, "docs", "cpu_test_grafikler")
DOCX_OUT = os.path.join(KOK, "Halk_Sagligi_AI_CPU_GPU_Test_Raporu.docx")
PPTX_OUT = os.path.join(KOK, "Halk_Sagligi_AI_CPU_GPU_Sunum.pptx")

with open(DATA_PATH, encoding="utf-8") as f:
    D = json.load(f)


def fmt_tr(val, dec=1):
    return f"{val:.{dec}f}".replace(".", ",")


# ==============================================================================
#  1. WORD RAPORU (.docx)
# ==============================================================================
HEX_TEAL_DARK = "0F4C5C"
HEX_TEAL = "0D9488"
HEX_TEAL_SOFT = "F0FDFA"
HEX_ZEBRA = "F8FAFC"
HEX_BORDER = "CBD5E1"
HEX_AMBER_BG = "FFFBEB"
HEX_AMBER_BORDER = "D97706"
HEX_RED_BG = "FEF2F2"
HEX_RED_BORDER = "DC2626"

C_DARK = DocxRGB(0x0F, 0x4C, 0x5C)
C_TEAL = DocxRGB(0x0D, 0x94, 0x88)
C_TEXT = DocxRGB(0x1E, 0x29, 0x3B)
C_MUTED = DocxRGB(0x47, 0x55, 0x69)
C_WHITE = DocxRGB(0xFF, 0xFF, 0xFF)


def _set_cell_shading(cell, hex_color):
    tcPr = cell._tc.get_or_add_tcPr()
    tcPr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>'))


def _set_cell_margins(cell, top=80, bottom=80, left=110, right=110):
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for m, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{m}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tcMar.append(node)
    tcPr.append(tcMar)


def _set_table_borders(table, color=HEX_BORDER):
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="6" w:space="0" w:color="{HEX_TEAL_DARK}"/>'
        f'<w:bottom w:val="single" w:sz="6" w:space="0" w:color="{HEX_TEAL_DARK}"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        f'<w:left w:val="none"/><w:right w:val="none"/><w:insideV w:val="none"/>'
        f'</w:tblBorders>'
    )
    tblPr.append(borders)


def _add_page_number(run):
    fldChar1 = parse_xml(r'<w:fldChar %s w:fldCharType="begin"/>' % nsdecls("w"))
    instrText = parse_xml(r'<w:instrText %s xml:space="preserve"> PAGE </w:instrText>' % nsdecls("w"))
    fldChar2 = parse_xml(r'<w:fldChar %s w:fldCharType="separate"/>' % nsdecls("w"))
    fldChar3 = parse_xml(r'<w:fldChar %s w:fldCharType="end"/>' % nsdecls("w"))
    run._r.append(fldChar1)
    run._r.append(instrText)
    run._r.append(fldChar2)
    run._r.append(fldChar3)


def _add_numpages(run):
    fldChar1 = parse_xml(r'<w:fldChar %s w:fldCharType="begin"/>' % nsdecls("w"))
    instrText = parse_xml(r'<w:instrText %s xml:space="preserve"> NUMPAGES </w:instrText>' % nsdecls("w"))
    fldChar2 = parse_xml(r'<w:fldChar %s w:fldCharType="separate"/>' % nsdecls("w"))
    fldChar3 = parse_xml(r'<w:fldChar %s w:fldCharType="end"/>' % nsdecls("w"))
    run._r.append(fldChar1)
    run._r.append(instrText)
    run._r.append(fldChar2)
    run._r.append(fldChar3)


def add_h1(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(14)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.keep_with_next = True
    pPr = p._p.get_or_add_pPr()
    pPr.append(parse_xml(
        f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="8" w:space="3" w:color="{HEX_TEAL}"/></w:pBdr>'
    ))
    r = p.add_run(text)
    r.bold = True
    r.font.name = "Calibri"
    r.font.size = Pt(14)
    r.font.color.rgb = C_DARK
    return p


def add_h2(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.keep_with_next = True
    r = p.add_run(text)
    r.bold = True
    r.font.name = "Calibri"
    r.font.size = Pt(11.5)
    r.font.color.rgb = C_TEAL
    return p


def add_body(doc, text, bold_prefix=None, space_after=5):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.line_spacing = 1.15
    if bold_prefix:
        rb = p.add_run(bold_prefix)
        rb.bold = True
        rb.font.name = "Calibri"
        rb.font.size = Pt(10)
        rb.font.color.rgb = C_TEXT
    r = p.add_run(text)
    r.font.name = "Calibri"
    r.font.size = Pt(10)
    r.font.color.rgb = C_TEXT
    return p


def add_bullet(doc, bold_prefix, text):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.line_spacing = 1.12
    rb = p.add_run(bold_prefix)
    rb.bold = True
    rb.font.name = "Calibri"
    rb.font.size = Pt(9.8)
    rb.font.color.rgb = C_TEXT
    r = p.add_run(text)
    r.font.name = "Calibri"
    r.font.size = Pt(9.8)
    r.font.color.rgb = C_TEXT
    return p


def add_callout(doc, title, body_lines, bg_hex=HEX_TEAL_SOFT, border_hex=HEX_TEAL):
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = tbl.cell(0, 0)
    _set_cell_shading(cell, bg_hex)
    _set_cell_margins(cell, top=110, bottom=110, left=180, right=150)
    tcPr = cell._tc.get_or_add_tcPr()
    tcPr.append(parse_xml(
        f'<w:tcBorders {nsdecls("w")}>'
        f'<w:left w:val="single" w:sz="24" w:space="0" w:color="{border_hex}"/>'
        f'<w:top w:val="none"/><w:right w:val="none"/><w:bottom w:val="none"/>'
        f'</w:tcBorders>'
    ))
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(4)
    rt = p.add_run(title)
    rt.bold = True
    rt.font.name = "Calibri"
    rt.font.size = Pt(10.5)
    rt.font.color.rgb = C_DARK
    for line in body_lines:
        pl = cell.add_paragraph()
        pl.paragraph_format.space_after = Pt(2)
        pl.paragraph_format.line_spacing = 1.12
        rl = pl.add_run(line)
        rl.font.name = "Calibri"
        rl.font.size = Pt(9.5)
        rl.font.color.rgb = C_TEXT
    sp = doc.add_paragraph()
    sp.paragraph_format.space_after = Pt(4)


def add_styled_table(doc, headers, rows, right_cols=(), col_widths=None, font_size=8.6, highlight_rows=()):
    tbl = doc.add_table(rows=len(rows) + 1, cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(tbl)

    # Başlık satırı
    hdr_row = tbl.rows[0]
    trPr = hdr_row._tr.get_or_add_trPr()
    trPr.append(parse_xml(f'<w:tblHeader {nsdecls("w")}/>'))
    trPr.append(parse_xml(f'<w:cantSplit {nsdecls("w")}/>'))
    for j, h in enumerate(headers):
        c = hdr_row.cells[j]
        _set_cell_shading(c, HEX_TEAL_DARK)
        _set_cell_margins(c, top=75, bottom=75, left=80, right=80)
        c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        p = c.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT if j in right_cols else WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run(h)
        r.bold = True
        r.font.name = "Calibri"
        r.font.size = Pt(font_size)
        r.font.color.rgb = C_WHITE

    for i, row_data in enumerate(rows):
        row = tbl.rows[i + 1]
        r_trPr = row._tr.get_or_add_trPr()
        r_trPr.append(parse_xml(f'<w:cantSplit {nsdecls("w")}/>'))
        bg = HEX_TEAL_SOFT if i in highlight_rows else (HEX_ZEBRA if i % 2 == 1 else "FFFFFF")
        for j, val in enumerate(row_data):
            c = row.cells[j]
            _set_cell_shading(c, bg)
            _set_cell_margins(c, top=60, bottom=60, left=80, right=80)
            c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            p = c.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT if j in right_cols else WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_after = Pt(0)
            r = p.add_run(str(val))
            r.font.name = "Calibri"
            r.font.size = Pt(font_size)
            r.bold = (j == 0) or (i in highlight_rows)
            r.font.color.rgb = C_TEXT

    if col_widths:
        for row in tbl.rows:
            for j, w in enumerate(col_widths):
                row.cells[j].width = Cm(w)

    sp = doc.add_paragraph()
    sp.paragraph_format.space_after = Pt(3)
    return tbl


def add_chart(doc, filename, caption, width_cm=16.5):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.keep_with_next = True
    p.add_run().add_picture(os.path.join(CHART_DIR, filename), width=Cm(width_cm))

    pc = doc.add_paragraph()
    pc.alignment = WD_ALIGN_PARAGRAPH.CENTER
    pc.paragraph_format.space_after = Pt(8)
    rc = pc.add_run(caption)
    rc.italic = True
    rc.font.name = "Calibri"
    rc.font.size = Pt(8.8)
    rc.font.color.rgb = C_MUTED


def build_docx():
    doc = docx.Document()
    sec = doc.sections[0]
    sec.page_width = Cm(21.0)
    sec.page_height = Cm(29.7)
    sec.top_margin = Cm(1.8)
    sec.bottom_margin = Cm(1.8)
    sec.left_margin = Cm(1.8)
    sec.right_margin = Cm(1.8)
    sec.different_first_page_header_footer = True

    # Üstbilgi / Altbilgi (2. sayfadan itibaren)
    hp = sec.header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    hr = hp.add_run("Halk Sağlığı AI Asistanı  |  CPU vs GPU Performans ve Sunucu Hazırlık Raporu")
    hr.font.name = "Calibri"
    hr.font.size = Pt(8.5)
    hr.font.color.rgb = C_MUTED

    fp = sec.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fr1 = fp.add_run("Sayfa ")
    fr1.font.name = "Calibri"
    fr1.font.size = Pt(8.5)
    fr1.font.color.rgb = C_MUTED
    _add_page_number(fp.add_run())
    fr2 = fp.add_run(" / ")
    fr2.font.name = "Calibri"
    fr2.font.size = Pt(8.5)
    fr2.font.color.rgb = C_MUTED
    _add_numpages(fp.add_run())

    # Kapak Banner
    banner = doc.add_table(rows=1, cols=1)
    banner.alignment = WD_TABLE_ALIGNMENT.CENTER
    bc = banner.cell(0, 0)
    _set_cell_shading(bc, HEX_TEAL_DARK)
    _set_cell_margins(bc, top=220, bottom=220, left=240, right=240)
    bp1 = bc.paragraphs[0]
    bp1.paragraph_format.space_after = Pt(4)
    r_tag = bp1.add_run("TEKNİK PERFORMANS VE MİMARİ DEĞERLENDİRME RAPORU")
    r_tag.font.name = "Calibri"
    r_tag.font.size = Pt(9.5)
    r_tag.bold = True
    r_tag.font.color.rgb = DocxRGB(0x5E, 0xEA, 0xD4)

    bp2 = bc.add_paragraph()
    bp2.paragraph_format.space_after = Pt(6)
    r_title = bp2.add_run("Halk Sağlığı AI Asistanı\nCPU Tabanlı Sunucu Testi ve GPU vs CPU Kıyaslaması")
    r_title.font.name = "Calibri"
    r_title.font.size = Pt(20)
    r_title.bold = True
    r_title.font.color.rgb = C_WHITE

    bp3 = bc.add_paragraph()
    bp3.paragraph_format.space_after = Pt(0)
    r_meta = bp3.add_run(
        "Depo: github.com/furkhangul/Halk-Sagligi-AI-Asistani (main @ c711bcb)  |  Tarih: 25 Aralık 2026\n"
        "Yöntem: Ollama 0.40.19 (llamacpp) — Doğrulanmış %100 CPU (num_gpu=0) vs GPU (Apple M1 Metal)"
    )
    r_meta.font.name = "Calibri"
    r_meta.font.size = Pt(9.5)
    r_meta.font.color.rgb = DocxRGB(0xCB, 0xD5, 0xE1)

    doc.add_paragraph().paragraph_format.space_after = Pt(4)

    # 1. Yönetici Özeti
    add_h1(doc, "1. Yönetici Özeti ve Temel Karar")
    add_body(
        doc,
        "Bu rapor, kurum içi (on-premise) çalışan Halk Sağlığı AI Asistanı'nın GPU bulunmayan CPU tabanlı bir kurum "
        "sunucusunda çalıştırılabilirliğini ölçmek amacıyla yürütülen 8 aşamalı testlerin sonuçlarını ve aynı donanımda "
        "GPU (Metal) vs %100 CPU kıyaslamasını sunmaktadır. Tüm CPU ölçümlerinde Ollama API'sine num_gpu=0 gönderilmiş "
        "ve /api/ps üzerinden VRAM kullanımının 0 MB (%100 CPU) olduğu doğrulanmıştır. Ayrıca projenin mevcut 46 birim "
        "ve entegrasyon testi çalıştırılmış ve tamamı (46/46 OK, 12,27 sn) hatasız geçmiştir."
    )

    add_callout(
        doc,
        "Özet Karar: CPU Tabanlı Sunucu İçin Önerilen Model — gemma4:e4b-it-qat (7.5B PLE)",
        [
            "• Varsayılan gemma4:12b-it-qat modeli doğrulukta %100 (LLM doğrulama 4/4) olmakla birlikte %100 CPU üzerinde soru başına ortalama 72,8 sn (soğuk önbellekte 128,8–159 sn) sürdüğünden etkileşimli CPU sunucu kullanımı için yavaştır.",
            "• gemma4:e4b-it-qat, 12B'ye göre 3,7× daha hızlıdır (ilk yanıt 1,7–2,8 sn, doğrulamasız 11,5 sn, doğrulamalı 19,6 sn), doküman sorularında %100 olgu doğruluğu ve 3/3 doğru [Kaynak: ...] etiketi üretir, yerleşik fotoğraf (Vision) desteğine sahiptir ve bge-m3 ile toplam yalnızca 7,05 GB RAM tüketir.",
            "• Düşük RAM / yüksek eşzamanlılık senaryosunda gemma4:e2b-it-qat (5,02 GB RAM, 5,5–8,1 sn, 27,5 tok/sn) 9× daha hızlı bir alternatiftir.",
            "• bilge-9b-kivilcim Türkçe tokenizer'da %35,2 daha az token harcamasına rağmen hiçbir doküman cevabında [Kaynak: ...] etiketi üretmemiş (kod tabanlı sayı denetimi baypas olmuştur) ve LLM doğrulayıcı olarak %100 yanlış pozitif vermiştir."
        ],
    )

    # Yönetici özet tablosu
    add_styled_table(
        doc,
        ["Model", "Parametre", "RAM (+bge)", "CPU Sıcak TTFT", "CPU Decode", "Uçtan Uca (Ver. Yok/Var)", "Olgu / Kaynak", "Vision", "CPU Önerisi"],
        [
            ["gemma4:e2b-it-qat", "4.6B PLE", "5,02 GB", "0,6–1,3 sn", "27,5 tok/sn", "5,5 / 8,1 sn", "%100 / 3/3", "Var", "Düşük kaynak / Çoklu kullanıcı"],
            ["gemma4:e4b-it-qat ★", "7.5B PLE", "7,05 GB", "1,7–2,8 sn", "14,7 tok/sn", "11,5 / 19,6 sn", "%100 / 3/3", "Var", "En dengeli CPU önerisi"],
            ["bilge-9b-kivilcim", "9.0B Dense", "7,87 GB", "4,3–7,8 sn", "7,3 tok/sn", "16,6 / 32,0 sn", "%100 / 0/3 ⚠", "Yok", "Prompt uyumu düzeltilmeli"],
            ["gemma4:12b-it-qat", "11.9B Dense", "9,59 GB", "8,0–15,2 sn", "4,5 tok/sn", "43,0 / 72,8 sn", "%100 / 3/3", "Var", "GPU veya güçlü Xeon/EPYC"],
        ],
        right_cols=(2, 3, 4, 5, 6),
        highlight_rows=(1,),
        font_size=8.2,
    )

    # 2. GPU vs CPU Kıyaslaması (Doğrudan Öne Çıkan Bölüm)
    add_h1(doc, "2. GPU vs CPU Test Kıyaslaması (Aynı Donanım, Doğrudan Karşılaştırma)")
    add_body(
        doc,
        "Aynı Apple M1 (8 çekirdek, 16 GB RAM) üzerinde 4 sohbet modeli ve bge-m3 gömme modeli hem GPU (Metal) hem "
        "%100 CPU (num_gpu=0) modlarında birebir aynı istemlerle (gerçek sistem_prompt.txt + kurum dokümanları, "
        "num_ctx=8192, temperature=0.1) ölçülmüştür. Aşağıdaki tablo CPU'ya geçişte ortaya çıkan kesin yavaşlama "
        "çarpanlarını (CPU süresi / GPU süresi) özetlemektedir:"
    )

    p2 = D["phase2_cpu_vs_gpu"]
    gpu_cpu_rows = []
    for k, lbl in [
        ("gemma4:e2b-it-qat", "Gemma 4 E2B (4.6B)"),
        ("gemma4:e4b-it-qat", "Gemma 4 E4B (7.5B) ★"),
        ("bilge-9b-kivilcim:latest", "Bilge 9B (Qwen3)"),
        ("gemma4:12b-it-qat", "Gemma 4 12B (Varsayılan)"),
    ]:
        c = p2[k]["cpu"]
        g = p2[k]["gpu"]
        r_cold = c["rag_cold"]["wall_s"] / g["rag_cold"]["wall_s"]
        r_warm = c["rag_warm_prefix"]["wall_s"] / g["rag_warm_prefix"]["wall_s"]
        r_ver = c["verify_pass"]["wall_s"] / g["verify_pass"]["wall_s"]
        r_pf = g["rag_cold"]["prompt_eval_tps"] / max(c["rag_cold"]["prompt_eval_tps"], 0.01)
        gpu_cpu_rows.append([
            lbl,
            f"{fmt_tr(c['rag_cold']['prompt_eval_tps'],0)} / {fmt_tr(g['rag_cold']['prompt_eval_tps'],0)} ({fmt_tr(r_pf,1)}×)",
            f"{fmt_tr(c['rag_warm_prefix']['eval_tps'])} / {fmt_tr(g['rag_warm_prefix']['eval_tps'])}",
            f"{fmt_tr(c['rag_cold']['wall_s'])}s / {fmt_tr(g['rag_cold']['wall_s'])}s ({fmt_tr(r_cold,1)}×)",
            f"{fmt_tr(c['rag_warm_prefix']['wall_s'])}s / {fmt_tr(g['rag_warm_prefix']['wall_s'])}s ({fmt_tr(r_warm,1)}×)",
            f"{fmt_tr(c['verify_pass']['wall_s'])}s / {fmt_tr(g['verify_pass']['wall_s'])}s ({fmt_tr(r_ver,1)}×)",
        ])

    add_styled_table(
        doc,
        ["Model", "Prefill CPU / GPU (tok/s)", "Decode CPU / GPU (tok/s)", "Soğuk RAG CPU / GPU", "Sıcak RAG CPU / GPU", "LLM Verify CPU / GPU"],
        gpu_cpu_rows,
        right_cols=(1, 2, 3, 4, 5),
        highlight_rows=(1,),
        font_size=8.0,
    )

    add_chart(doc, "01_cpu_vs_gpu_rag_sure.png",
              "Şekil 1: 4 modelde %100 CPU vs GPU (Metal) gerçek RAG (soğuk/sıcak) ve LLM doğrulama süreleri (çarpanlar CPU/GPU oranıdır).")
    add_chart(doc, "02_cpu_vs_gpu_hiz_toks.png",
              "Şekil 2: CPU vs GPU istem işleme (Prefill) ve token üretim (Decode) hızları. Gemma 4 PLE mimarisi CPU'da belirgin avantaj sağlar.")

    add_bullet(doc, "En Büyük CPU Cezası Prefill (İstem Okuma) Aşamasındadır: ",
               "Dense modellerde (Bilge 9B ve Gemma 4 12B) ~1.632–2.397 token'lık sistem_prompt.txt + RAG bağlamını ilk kez işlemek GPU'ya göre 2,0×–2,9× daha yavaştır (12B CPU soğuk TTFT: 107,7 sn vs GPU: 54,7 sn; Bilge 9B CPU: 74,0 sn vs GPU: 25,4 sn).")
    add_bullet(doc, "KV-Cache Önek Önbelleği Farkı Kapatır: ",
               "Sistem promptu sunucu açılışında warm_up() ile önbelleğe alındığında sonraki sorularda TTFT 12×–16× hızlanır (Gemma 4 E4B: 27,5 sn → 2,1 sn; Bilge 9B: 74,0 sn → 4,5 sn; 12B: 107,7 sn → 9,1 sn). Bu nedenle CPU sunucuda OLLAMA_KEEP_ALIVE=-1 ayarı zorunludur.")
    add_bullet(doc, "Gemma 4 PLE Mimarisi CPU Dostudur: ",
               "Per-Layer Embeddings (PLE) kullanan E2B ve E4B modellerinde aktif hesaplama yükü düşük olduğundan CPU prefill hızı (293 ve 87 tok/sn) dense 9B/12B modellerin (22 tok/sn) 4×–13× üzerindedir.")
    add_bullet(doc, "Embedding (bge-m3) Kıyaslaması: ",
               "Tek sorgu gömmesi CPU'da 86,3 ms vs GPU'da 50,1 ms (1,7× fark — sohbet anında hissedilmez). Toplu indekslemede CPU 2,33 parça/sn, GPU 5,82 parça/sn (2,5× fark) vermiştir.")

    # 3. Proje Mimarisi ve Test Ortamı
    add_h1(doc, "3. Proje Mimarisi, Test Ortamı ve x86_64 Sunucu Projeksiyonu")
    add_body(
        doc,
        "Halk Sağlığı AI Asistanı; Python standart kütüphanesi tabanlı ThreadingHTTPServer (app.py), SQLite WAL veritabanı, "
        "bge-m3 + Türkçe BM25 hibrit RAG motoru (hs/rag.py) ve 3 katmanlı halüsinasyon denetiminden (hs/denetim.py: "
        "kod tabanlı kaynak kontrolü, kod tabanlı sayı kontrolü ve ikinci geçiş sıcaklık-0 LLM doğrulama) oluşur. "
        "Veritabanındaki geçmiş 29 gerçek sohbet kaydı (M1 GPU, gemma4:12b) incelendiğinde doküman sorularının GPU'da "
        "medyan 27,7 sn (ort. 35,6 sn, maks. 83,0 sn) sürdüğü görülmüştür."
    )

    add_styled_table(
        doc,
        ["Test Parametresi", "Değer / Yapılandırma", "x86_64 Kurum Sunucusuna Yansıması"],
        [
            ["Test İşlemcisi", "Apple M1 (8 çekirdek: 4P + 4E, ARM64)", "Standart 8–16 vCPU DDR4 (2 kanal, AVX2) sunucu: ~0,75–0,95× hız"],
            ["Bellek ve Bant Genişliği", "16 GB RAM (~68 GB/sn toplam, CPU ~45–55 GB/sn)", "Kurumsal 16–32 çekirdekli Xeon/EPYC (4–8 kanal DDR4/DDR5, AVX-512): ~1,8–3,5× daha hızlı"],
            ["Çıkarım Motoru", "Ollama 0.40.19 (llamacpp), num_gpu=0 doğrulandı", "Aynı araclar/cpu_test.py --skip-gpu betiği sunucuda birebir çalışır"],
            ["Türkçe Tokenizer (SAMPLE_TR)", "Bilge 9B: 0,744 (5,61 kar/tok) | Gemma 4: 1,149 (3,63 kar/tok)", "Bilge 9B aynı Türkçe metni %35,2 daha az tokenla işler (sistem promptu 1.344 vs 2.076 tok)"],
        ],
        font_size=8.6,
    )

    # 4. Uçtan Uca RAG + Doğrulama
    add_h1(doc, "4. %100 CPU Uçtan Uca Pipeline, Doğruluk ve Doğrulama Analizi")
    add_body(
        doc,
        "Projenin gerçek modülleri (hs.rag, hs.sohbet, hs.denetim) ile 5 gerçekçi Türkçe halk sağlığı sorusu "
        "(Q1: KKK aşısı ve soğuk zincir, Q2: kuduz ısırığı ilk yardım, Q3: meme/serviks taramaları, Q4: göğüs ağrısı acil durum, "
        "Q5: dokümanda bulunmayan günlük tuz tüketimi) hem bge-m3 hem sohbet modeli %100 CPU'da çalıştırılarak ölçülmüştür."
    )

    add_chart(doc, "03_e2e_sure_kirilimi.png",
              "Şekil 3: Kurum dokümanı sorularında (Q1–Q3) %100 CPU uçtan uca aşama süre kırılımı. Gecikmenin >%98'i LLM çıkarımından kaynaklanır.")

    add_styled_table(
        doc,
        ["Model", "warm_up", "Q1 (Aşı) Ver.Yok/Var", "Q2 (Kuduz) Ver.Yok/Var", "Q3 (Tarama) Ver.Yok/Var", "Q4 (Acil) TTFT / Top.", "Q5 (Tuz) Ver.Yok/Var", "Kod / LLM Doğrulama"],
        [
            ["gemma4:e2b-it-qat", "7,9 sn", "4,1 / 5,6 sn", "5,1 / 7,2 sn", "6,7 / 8,8 sn", "3,3 / 8,5 sn", "6,0 / 10,8 sn", "4/4 ok · 1/4 ok"],
            ["gemma4:e4b-it-qat ★", "23,0 sn", "12,0 / 21,4 sn", "12,9 / 20,4 sn", "14,1 / 20,2 sn", "11,9 / 21,1 sn", "7,1 / 16,4 sn", "4/4 ok · 1/4 ok*"],
            ["bilge-9b-kivilcim", "62,5 sn", "14,0 / 33,1 sn", "8,1 / 14,8 sn", "18,2 / 28,9 sn", "7,2 / 11,9 sn", "25,9 / 51,1 sn", "4/4† · 0/4 ok"],
            ["gemma4:12b-it-qat", "98,6 sn", "33,7 / 62,0 sn", "46,7 / 74,8 sn", "49,8 / 79,8 sn", "58,5 / 81,3 sn", "41,8 / 74,5 sn", "4/4 ok · 4/4 ok"],
        ],
        right_cols=(1, 2, 3, 4, 5, 6),
        highlight_rows=(1,),
        font_size=8.0,
    )

    add_callout(
        doc,
        "Uçtan Uca Testte Ortaya Çıkan 4 Kritik Kalite ve Güvenlik Bulgusu",
        [
            "1. Bilge 9B Kaynak Etiketi & Sayı Denetimi Baypası: bilge-9b olgusal olarak doğru yanıt verse de 0/3 doküman sorusunda [Kaynak: ...] etiketi koymamıştır. hs/denetim.py:89 yalnızca [Kaynak: ...] geçen cümleleri denetlediği için kod tabanlı sayı denetimi çalışmadan sahte 'ok' dönmüştür.",
            "2. Acil Durum (Q4) 58,5 sn TTFT Gecikmesi: Acil durum yönergesi sistem promptuna dinamik eklendiğinde KV-cache önek kaybı yaşanmış, 12B CPU'da ilk 112 metni 58,5 sn sonra gelmiştir. app.py acil durum algıladığında 112 satırını 0. saniyede akışa vermelidir.",
            "3. RAG Alaka Eşiği (min_score=0.45) Yanlış Pozitifi: Kurum dokümanlarında tuz bilgisi olmadığı hâlde Q5 (tuz) tüm modellerde asi_proseduru.docx + kuduz.pdf ile eşleşip dokuman moduna girmiş ve 12B CPU'da +32,7 sn boşa doğrulama çalıştırmıştır.",
            "4. VERIFY_PROMPT Yanlış Pozitifleri: gemma4:e4b cevapları %100 doğru olmasına karşın doğrulayıcı geçişi 'bilgiler güncellenebilir / hekime danışın' uyarılarını desteklenmeyen iddia olarak işaretlemiştir; VERIFY_PROMPT'a bu cümlelerin istisna olduğu eklenmelidir."
        ],
        bg_hex=HEX_AMBER_BG,
        border_hex=HEX_AMBER_BORDER,
    )

    # 5. Thread ve RAM Analizi
    add_h1(doc, "5. CPU İş Parçacığı (num_thread) ve Bellek (RAM / num_ctx) Analizi")
    add_chart(doc, "04_thread_olcekleme.png",
              "Şekil 4: num_thread ölçeklemesi. Fiziksel performans çekirdekleri aşıldığında (thread=8) E4B'de 4,9× performans düşüşü oluşmaktadır.")

    add_body(
        doc,
        "Gemma 4 E4B modeli 2–4 çekirdekte zirve performansına (11,7–12,3 tok/sn, 11,1 sn toplam) ulaşırken, "
        "num_thread=8 verildiğinde decode hızı 2,5 tok/sn'ye ve toplam süre 42,0 sn'ye bozulmuştur. Benzer biçimde "
        "x86_64 sunucularda Hyper-Threading (SMT) sanal çekirdeklerini veya çok soketli NUMA sınırlarını aşan thread "
        "sayıları matris bariyerlerini yavaşlatır; num_thread mutlaka fiziksel çekirdek sayısına sabitlenmelidir."
    )

    add_chart(doc, "05_ram_ve_baglam.png",
              "Şekil 5: Bağlam penceresine (4K/8K/12K) göre toplam CPU RAM (sohbet modeli + bge-m3 1,19 GB). Gemma 4 KV-cache artışı çok düşüktür.")

    add_styled_table(
        doc,
        ["Model (%100 CPU)", "num_ctx=4096", "num_ctx=8192", "num_ctx=12288", "4K → 12K Artış", "+ bge-m3 Toplam (12K)"],
        [
            ["gemma4:e2b-it-qat", "3.735 MB", "3.835 MB", "3.843 MB", "+108 MB", "5,03 GB"],
            ["gemma4:e4b-it-qat ★", "5.724 MB", "5.866 MB", "5.874 MB", "+150 MB", "7,06 GB"],
            ["bilge-9b-kivilcim", "5.974 MB", "6.686 MB", "7.270 MB", "+1.296 MB ⚠", "8,46 GB"],
            ["gemma4:12b-it-qat", "8.098 MB", "8.400 MB", "8.408 MB", "+310 MB", "9,59 GB"],
            ["bge-m3:latest (Embed)", "1.187 MB", "—", "—", "—", "(dahil edildi)"],
        ],
        right_cols=(1, 2, 3, 4, 5),
        highlight_rows=(1,),
        font_size=8.6,
    )

    # 6. Büyük Ölçekli RAG (296 Belge / 50K Parça)
    add_h1(doc, "6. bge-m3 (CPU vs GPU) ve 296 Belgelik (~50.138 Parça) RAG Ölçekleme")
    add_body(
        doc,
        "Yerel veri/kaynak_metin klasöründeki 296 gerçek halk sağlığı mevzuat/rehber belgesi (20.333 sayfa, 43,76 MB metin) "
        "üzerinde yapılan 20-belgelik temsili parçalama ölçümü (326.137 kar/sn), tüm arşivin ~50.138 parça üreteceğini "
        "ve parçalamanın CPU'da yalnızca ~2,2 dakika süreceğini göstermiştir."
    )

    add_chart(doc, "06_bge_m3_ve_rag_olcek.png",
              "Şekil 6: Sol — bge-m3 CPU vs GPU sorgu ve 296 belge indeksleme süresi. Sağ — 50.000 parçaya kadar saf CPU hibrit arama (69,6 ms).")

    add_styled_table(
        doc,
        ["Parça Sayısı", "refresh_search", "Vektör (NumPy CPU)", "BM25 (Python CPU)", "Toplam Arama", "Vektör RAM", "indeks.json", "Kaydet / Yükle"],
        [
            ["5 (örnek)", "3 ms", "0,02 ms", "0,05 ms", "0,07 ms", "<0,1 MB", "0,03 MB", "1 / 1 ms"],
            ["1.000", "93 ms", "0,15 ms", "0,77 ms", "0,92 ms", "3,9 MB", "5,8 MB", "24 / 21 ms"],
            ["10.000", "492 ms", "3,00 ms", "11,06 ms", "14,11 ms", "39,1 MB", "58,0 MB", "240 / 198 ms"],
            ["50.000 (296 belge)", "2,43 sn", "15,56 ms", "54,20 ms", "69,63 ms", "195,3 MB", "~290 MB*", "~1,20 / 0,99 sn*"],
        ],
        right_cols=(0, 1, 2, 3, 4, 5, 6, 7),
        highlight_rows=(3,),
        font_size=8.4,
    )

    add_bullet(doc, "Sorgu Anı Çok Hızlı: ",
               "50.000 parçalık tam kurumsal arşivde dahi bge-m3 CPU gömmesi (86,3 ms) + hibrit arama (69,6 ms) toplam ~156 ms sürer.")
    add_bullet(doc, "İlk İndeksleme Planlaması (~6 Saat CPU vs ~2,4 Saat GPU): ",
               "bge-m3 CPU toplu verimi 2,33 parça/sn (637 tok/sn) olduğundan 50.138 parçanın ilk indekslemesi ~359 dk (~6,0 saat) sürer; bu işlem bir kez çevrimdışı (gece) veya GPU'lu geliştirme makinesinde üretilip veri/indeks.json kopyalanarak sunucuya aktarılabilir.")
    add_bullet(doc, "indeks.json O(N²) Disk Yazımı Darboğazı (hs/rag.py:336): ",
               "build_index() her dosyadan sonra tüm indeks.json'ı yeniden yazar; 296 belgede ~43 GB gereksiz disk yazımı oluşur. Toplu kayıt veya SQLite BLOB / .npy yapısına geçilmesi önerilir.")

    # 7. Eşzamanlılık ve Güvenlik
    add_h1(doc, "7. Eşzamanlı Kullanıcı Kapasitesi ve Uygulama Güvenliği (CPU)")
    add_chart(doc, "07_eszamanlilik_kapasite.png",
              "Şekil 7: Sol — 1/2/4 paralel istek kuyruklanma davranışı. Sağ — Tek CPU sunucu için saatlik gerçek RAG soru kapasitesi.")

    add_styled_table(
        doc,
        ["Model (%100 CPU)", "Ort. RAG Süresi (Ver. Yok / Var)", "Kapasite (Ver. Yok)", "Kapasite (Ver. Var)", "4 Paralel Son Kişi (Ver. Var)", "180 sn Kuyruk / Proxy Riski"],
        [
            ["gemma4:e2b-it-qat", "5,5 / 8,1 sn", "~650 soru/saat", "~440 soru/saat", "~32 sn", "Çok düşük"],
            ["gemma4:e4b-it-qat ★", "11,5 / 19,6 sn", "~310 soru/saat", "~180 soru/saat", "~78 sn", "Düşük (10+ paralelde)"],
            ["bilge-9b-kivilcim", "16,6 / 32,0 sn", "~215 soru/saat", "~110 soru/saat", "~128 sn", "Orta (6+ paralelde)"],
            ["gemma4:12b-it-qat", "43,0 / 72,8 sn", "~84 soru/saat", "~49 soru/saat", "~291 sn ⚠", "Yüksek (3+ paralelde aşım!)"],
        ],
        right_cols=(1, 2, 3, 4),
        highlight_rows=(1,),
        font_size=8.3,
    )

    add_body(
        doc,
        "Uygulama ve güvenlik katmanı CPU'da son derece hafiftir: PBKDF2-HMAC-SHA256 (600.000 tur) tekli doğrulamada "
        "medyan 181,0 ms, 4 eşzamanlı girişte (_PW_SLOTS=4) toplam 258,8 ms sürmüştür. Örnek doküman okuyucular "
        "(DOCX 53,6 ms, XLSX 69,4 ms, PDF 95,9 ms, PPTX 131,7 ms) anlıktır. Dikkat edilmesi gereken tek ağ riski, "
        "Cloudflare Tunnel (100 sn) ve Nginx (60 sn) varsayılan idle timeout değerleridir; yavaş CPU prefill sırasında "
        "bağlantının kopmaması için app.py akışına 15 sn'de bir nabız (heartbeat) satırı eklenmelidir."
    )

    # 8. Linux Uyumluluğu ve Kurulum Önerileri
    add_h1(doc, "8. Linux CPU Sunucu Uyumluluğu, Kod İyileştirmeleri ve Donanım Önerisi")
    add_h2(doc, "8.1. Linux Sunucuya Taşımada Düzeltilmesi Gereken macOS Bağımlılıkları")
    add_styled_table(
        doc,
        ["Dosya ve Satır", "Mevcut macOS Bağımlılığı", "Linux Sunucudaki Etki", "Önerilen Linux Çözümü"],
        [
            ["hs/sohbet.py:79–118", "/usr/bin/sips (görsel boyut & JPEG)", "Fotoğraf yükleme tamamen hata verir", "Pillow (PIL.Image) ile platform bağımsız dönüşüm"],
            ["hs/okuyucular.py:399–413", "/usr/bin/textutil (.doc/.rtf/.odt)", "Bu 3 belge biçimi okunamaz", "libreoffice --headless veya odfpy + striprtf"],
            ["hs/okuyucular.py:153–166", "araclar/pdf_ocr.swift (macOS Vision)", "Taranmış PDF'lerde OCR çalışmaz", "tesseract-ocr (tur) + pdftoppm / ocrmypdf"],
            ["kurulum/baslat.command", "zsh, open -ga Ollama, MacOSX SDK", "Betikler Linux'ta çalışmaz", "kurulum.sh (bash) + systemd servis dosyası"],
        ],
        font_size=8.4,
    )

    doc.add_page_break()
    add_h2(doc, "8.2. Önerilen CPU Sunucu Donanım Profilleri ve Yapılandırma")
    add_styled_table(
        doc,
        ["Kullanım Profili", "Önerilen Model", "Minimum Donanım", "Önerilen Donanım", "Beklenen Yanıt (Sıcak)"],
        [
            ["Pilot / Küçük Birim (1–3 kullanıcı)", "gemma4:e2b-it-qat", "8 çekirdek, 16 GB RAM, 30 GB SSD", "8–16 çekirdek AVX2/AVX-512, 16 GB RAM", "4–9 sn"],
            ["Standart Kurumsal ★ (3–8 kullanıcı)", "gemma4:e4b-it-qat", "8–16 çekirdek, 16 GB RAM, 50 GB NVMe", "16–32 çekirdek Xeon/EPYC (DDR5), 32 GB RAM", "8–20 sn (Xeon'da ~6–12 sn)"],
            ["Yüksek Bant Genişliği / Maks. Doğruluk", "gemma4:12b-it-qat", "16+ çekirdek (4+ kanal), 32 GB RAM", "32–64 çekirdek EPYC/Xeon (AMX), 64 GB RAM", "25–45 sn (güçlü sunucu)"],
        ],
        font_size=8.3,
        highlight_rows=(1,),
    )

    add_callout(
        doc,
        "Önerilen Sunucu Ayarları ve Sunucuda Doğrudan Test Komutu",
        [
            "• Ollama systemd ortamı: OLLAMA_NUM_PARALLEL=1, OLLAMA_MAX_LOADED_MODELS=2 (sohbet + bge-m3 birlikte bellekte), OLLAMA_KEEP_ALIVE=-1 (soğuk prefill'i engelle), OLLAMA_FLASH_ATTENTION=1.",
            "• Admin Paneli: chat_model = gemma4:e4b-it-qat, num_ctx = 8192, min_score = 0.52. Maksimum hız için verify_answers=False + strict_mode=True (kod doğrulama <1 ms, yanıt 11,5 sn); maksimum denetim için VERIFY_PROMPT güncellemesiyle verify_answers=True (~19,6 sn).",
            "• Kod yamaları: (1) is_identity_question() kontrolünü rag.search() öncesine alma, (2) acil durumda 112 satırını 0. sn akışa verme, (3) prefill sırasında 15 sn heartbeat gönderme, (4) [Kaynak:] yoksa sayı kontrolü uyarısı.",
            "• Kurum sunucusunda kesin ölçüm komutu:  .venv/bin/python3 araclar/cpu_test.py --skip-gpu --out veri/sunucu_cpu_sonuc.json"
        ],
    )

    doc.save(DOCX_OUT)
    print("Word raporu yazıldı:", DOCX_OUT)


# ==============================================================================
#  2. POWERPOINT SUNUMU (.pptx — 16:9, 12 Slayt)
# ==============================================================================
P_DARK = PptxRGB(0x0F, 0x4C, 0x5C)
P_TEAL = PptxRGB(0x0D, 0x94, 0x88)
P_MINT = PptxRGB(0x5E, 0xEA, 0xD4)
P_MINT_BG = PptxRGB(0xF0, 0xFD, 0xFA)
P_BLUE = PptxRGB(0x02, 0x84, 0xC7)
P_AMBER = PptxRGB(0xD9, 0x77, 0x06)
P_AMBER_BG = PptxRGB(0xFF, 0xFB, 0xEB)
P_RED = PptxRGB(0xDC, 0x26, 0x26)
P_RED_BG = PptxRGB(0xFE, 0xF2, 0xF2)
P_BG = PptxRGB(0xF8, 0xFA, 0xFC)
P_WHITE = PptxRGB(0xFF, 0xFF, 0xFF)
P_TEXT = PptxRGB(0x0F, 0x17, 0x2A)
P_SLATE = PptxRGB(0x47, 0x55, 0x69)
P_BORDER = PptxRGB(0xCB, 0xD5, 0xE1)


def _set_slide_bg(slide, rgb):
    bg = slide.background
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = rgb


def _add_rect(slide, left, top, width, height, fill_rgb, line_rgb=None, line_pt=1.0, rounded=False):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    sh = slide.shapes.add_shape(shape_type, PIn(left), PIn(top), PIn(width), PIn(height))
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill_rgb
    if line_rgb is not None:
        sh.line.color.rgb = line_rgb
        sh.line.width = PPt(line_pt)
    else:
        sh.line.fill.background()
    if rounded:
        sh.adjustments[0] = 0.06
    return sh


def _add_textbox(slide, left, top, width, height, text="", size=13, bold=False, color=P_TEXT,
                 align=PP_ALIGN.LEFT, valign=MSO_ANCHOR.TOP):
    tb = slide.shapes.add_textbox(PIn(left), PIn(top), PIn(width), PIn(height))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = PIn(0.05)
    tf.margin_right = PIn(0.05)
    tf.margin_top = PIn(0.03)
    tf.margin_bottom = PIn(0.03)
    if text:
        p = tf.paragraphs[0]
        p.alignment = align
        r = p.add_run()
        r.text = text
        r.font.name = "Calibri"
        r.font.size = PPt(size)
        r.font.bold = bold
        r.font.color.rgb = color
    return tb


def _add_bullets(slide, left, top, width, height, items, size=12, color=P_TEXT, space_after=6):
    tb = slide.shapes.add_textbox(PIn(left), PIn(top), PIn(width), PIn(height))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = PIn(0.06)
    tf.margin_right = PIn(0.06)
    tf.margin_top = PIn(0.04)
    tf.margin_bottom = PIn(0.04)
    for idx, (lead, rest) in enumerate(items):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.space_after = PPt(space_after)
        p.line_spacing = 1.15
        r0 = p.add_run()
        r0.text = "▪  "
        r0.font.name = "Calibri"
        r0.font.size = PPt(size)
        r0.font.bold = True
        r0.font.color.rgb = P_TEAL
        if lead:
            r1 = p.add_run()
            r1.text = lead
            r1.font.name = "Calibri"
            r1.font.size = PPt(size)
            r1.font.bold = True
            r1.font.color.rgb = color
        r2 = p.add_run()
        r2.text = rest
        r2.font.name = "Calibri"
        r2.font.size = PPt(size)
        r2.font.color.rgb = color
    return tb


def _add_picture_fit(slide, img_path, box_left, box_top, box_w, box_h):
    """Görseli en-boy oranını bozmadan kutu içine tam ortalayarak yerleştirir."""
    with Image.open(img_path) as im:
        iw, ih = im.size
    ratio = iw / ih
    if box_w / box_h > ratio:
        h = box_h
        w = h * ratio
    else:
        w = box_w
        h = w / ratio
    left = box_left + (box_w - w) / 2.0
    top = box_top + (box_h - h) / 2.0
    slide.shapes.add_picture(img_path, PIn(left), PIn(top), width=PIn(w), height=PIn(h))


def _slide_chrome(slide, title, subtitle, page_num, total_pages=12):
    _set_slide_bg(slide, P_BG)
    # Üst koyu teal başlık şeridi
    _add_rect(slide, 0, 0, 13.333, 1.02, P_DARK)
    _add_rect(slide, 0, 1.02, 13.333, 0.05, P_TEAL)
    _add_textbox(slide, 0.55, 0.14, 11.8, 0.45, title, size=22, bold=True, color=P_WHITE)
    _add_textbox(slide, 0.55, 0.60, 11.8, 0.34, subtitle, size=11.5, color=P_MINT)
    # Alt bilgi şeridi
    _add_rect(slide, 0, 7.12, 13.333, 0.38, P_WHITE, line_rgb=P_BORDER, line_pt=0.5)
    _add_textbox(slide, 0.55, 7.17, 9.5, 0.28,
                 "Halk Sağlığı AI Asistanı  ·  CPU Tabanlı Sunucu Performans ve GPU vs CPU Kıyaslama Sunumu",
                 size=9.5, color=P_SLATE)
    _add_textbox(slide, 11.6, 7.17, 1.2, 0.28, f"{page_num} / {total_pages}",
                 size=9.5, bold=True, color=P_DARK, align=PP_ALIGN.RIGHT)


def _add_kpi_card(slide, left, top, w, h, big_val, label, sub, accent=P_TEAL):
    _add_rect(slide, left, top, w, h, P_WHITE, line_rgb=P_BORDER, line_pt=0.8, rounded=True)
    _add_rect(slide, left, top, w, 0.09, accent)
    _add_textbox(slide, left + 0.14, top + 0.18, w - 0.28, 0.55, big_val, size=26, bold=True, color=accent)
    _add_textbox(slide, left + 0.14, top + 0.74, w - 0.28, 0.34, label, size=12, bold=True, color=P_TEXT)
    _add_textbox(slide, left + 0.14, top + 1.08, w - 0.28, 0.42, sub, size=9.8, color=P_SLATE)


def _add_ppt_table(slide, left, top, w, h, headers, rows, col_widths=None, font_size=10.5, highlight_rows=()):
    tbl_shape = slide.shapes.add_table(len(rows) + 1, len(headers), PIn(left), PIn(top), PIn(w), PIn(h))
    tbl = tbl_shape.table
    if col_widths:
        for j, cw in enumerate(col_widths):
            tbl.columns[j].width = PIn(cw)

    for j, htxt in enumerate(headers):
        c = tbl.cell(0, j)
        c.fill.solid()
        c.fill.fore_color.rgb = P_DARK
        c.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = c.text_frame.paragraphs[0]
        p.alignment = PP_ALIGN.LEFT if j == 0 else PP_ALIGN.CENTER
        r = p.add_run()
        r.text = htxt
        r.font.name = "Calibri"
        r.font.size = PPt(font_size)
        r.font.bold = True
        r.font.color.rgb = P_WHITE

    for i, rdata in enumerate(rows):
        bg = P_MINT_BG if i in highlight_rows else (P_WHITE if i % 2 == 0 else PptxRGB(0xF1, 0xF5, 0xF9))
        for j, val in enumerate(rdata):
            c = tbl.cell(i + 1, j)
            c.fill.solid()
            c.fill.fore_color.rgb = bg
            c.vertical_anchor = MSO_ANCHOR.MIDDLE
            p = c.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT if j == 0 else PP_ALIGN.CENTER
            r = p.add_run()
            r.text = str(val)
            r.font.name = "Calibri"
            r.font.size = PPt(font_size)
            r.font.bold = (j == 0) or (i in highlight_rows)
            r.font.color.rgb = P_DARK if (i in highlight_rows and j == 0) else P_TEXT
    return tbl


def build_pptx():
    prs = Presentation()
    prs.slide_width = PIn(13.333)
    prs.slide_height = PIn(7.5)
    blank = prs.slide_layouts[6]

    # ---- SLAYT 1: KAPAK ----
    s1 = prs.slides.add_slide(blank)
    _set_slide_bg(s1, P_DARK)
    _add_rect(s1, 0, 0, 0.28, 7.5, P_TEAL)
    _add_rect(s1, 0.28, 5.75, 13.053, 0.04, P_MINT)

    _add_textbox(s1, 0.9, 1.05, 11.5, 0.45,
                 "HALK SAĞLIĞI AI ASİSTANI  ·  SUNUCU PERFORMANS DEĞERLENDİRMESİ",
                 size=13, bold=True, color=P_MINT)
    _add_textbox(s1, 0.9, 1.65, 11.5, 1.8,
                 "CPU Tabanlı Sunucu Testi ve\nGPU vs CPU Kıyaslama Raporu",
                 size=40, bold=True, color=P_WHITE)
    _add_textbox(s1, 0.9, 3.65, 11.2, 0.9,
                 "4 Yerel Dil Modeli (Gemma 4 E2B / E4B / 12B, Bilge 9B) + bge-m3 RAG Motoru\n"
                 "Doğrulanmış %100 CPU (num_gpu=0) vs GPU (Metal) Ölçümleri · 50.000 Parça Ölçekleme · Linux Hazırlık Denetimi",
                 size=15, color=PptxRGB(0xE2, 0xE8, 0xF0))

    for idx, (k, v) in enumerate([
        ("PROJE DEPOSU", "github.com/furkhangul/Halk-Sagligi-AI-Asistani"),
        ("TEST YÖNTEMİ", "Ollama 0.40 (llamacpp) · 8 Aşama · 46/46 Birim Testi OK"),
        ("TARİH & VERİ", "25 Aralık 2026 · araclar/cpu_test.py (Tekrarlanabilir)"),
    ]):
        lx = 0.9 + idx * 3.95
        _add_textbox(s1, lx, 6.0, 3.7, 0.28, k, size=9.5, bold=True, color=P_MINT)
        _add_textbox(s1, lx, 6.28, 3.7, 0.55, v, size=11, color=P_WHITE)

    # ---- SLAYT 2: YÖNETİCİ ÖZETİ & KARAR ----
    s2 = prs.slides.add_slide(blank)
    _slide_chrome(s2, "Yönetici Özeti ve CPU Sunucu Kararı",
                  "Halk Sağlığı AI Asistanı GPU olmadan %100 CPU sunucuda çalışabilir mi?", 2)

    _add_kpi_card(s2, 0.55, 1.32, 2.9, 1.62, "3,7× Hızlı", "Gemma 4 E4B (Önerilen)",
                  "12B CPU (72,8 sn) yerine 19,6 sn (verify'sız 11,5 sn), %100 olgu doğruluğu", P_TEAL)
    _add_kpi_card(s2, 3.66, 1.32, 2.9, 1.62, "7,05 GB", "Toplam RAM (+bge-m3)",
                  "E4B + bge-m3 @ 12K bağlam; 16 GB RAM CPU sunucuda rahat çalışır", P_BLUE)
    _add_kpi_card(s2, 6.77, 1.32, 2.9, 1.62, "69,6 ms", "50.000 Parça RAG (CPU)",
                  "296 gerçek mevzuat belgesinde NumPy + Türkçe BM25 saf CPU'da çok hızlı", P_DARK)
    _add_kpi_card(s2, 9.88, 1.32, 2.9, 1.62, "46 / 46 OK", "Mevcut Test Sağlığı",
                  "Tüm güvenlik, CSRF, RAG, sayı ve acil durum testleri 12,3 sn'de geçti", P_AMBER)

    _add_rect(s2, 0.55, 3.18, 12.23, 3.72, P_WHITE, line_rgb=P_BORDER, line_pt=0.8, rounded=True)
    _add_rect(s2, 0.55, 3.18, 0.12, 3.72, P_TEAL)
    _add_textbox(s2, 0.85, 3.32, 11.7, 0.4, "Temel Sonuçlar ve Stratejik Tavsiye", size=15, bold=True, color=P_DARK)
    _add_bullets(s2, 0.85, 3.78, 11.65, 2.95, [
        ("Varsayılan gemma4:12b-it-qat CPU'da yavaştır: ",
         "Kalitede lider (%100, LLM verify 4/4) ancak CPU'da soğuk prefill 107,7 sn, sıcak uçtan uca yanıt 72,8 sn; 3+ eşzamanlı kullanıcıda 180 sn kuyruk aşımı ve proxy timeout riski taşır."),
        ("Önerilen ana CPU modeli — gemma4:e4b-it-qat: ",
         "PLE mimarisi sayesinde CPU'da 14,7 tok/sn, 1,7–2,8 sn ilk yanıt (TTFT), 3/3 doğru [Kaynak:] atıfı ve yerleşik Vision (fotoğraf okuma) desteği sunar."),
        ("Düşük kaynaklı / yüksek trafik alternatifi — gemma4:e2b-it-qat: ",
         "5,02 GB RAM ile 27,5 tok/sn (5,5–8,1 sn toplam yanıt); 12B CPU'dan 9× daha hızlıdır."),
        ("bilge-9b-kivilcim uyarısı: ",
         "Türkçe tokenizer'da %35,2 daha az token harcar ancak doküman cevaplarında [Kaynak:] koymadığı için kod tabanlı sayı denetimini baypas etmiş ve LLM doğrulamada 0/4 false positive vermiştir."),
        ("Linux CPU sunucusu ön koşulu: ",
         "sips, textutil ve Swift pdf_ocr gibi macOS bağımlılıkları Linux eşdeğerleriyle (Pillow, LibreOffice/odfpy, Tesseract) değiştirilmelidir."),
    ], size=12, space_after=8)

    # ---- SLAYT 3: MİMARİ & METODOLOJİ ----
    s3 = prs.slides.add_slide(blank)
    _slide_chrome(s3, "Proje Mimarisi, Test Metodolojisi ve Sunucu Projeksiyonu",
                  "Gerçek uygulama modülleri ve %100 CPU izolasyonuyla (VRAM = 0 MB) ölçüldü", 3)

    _add_rect(s3, 0.55, 1.32, 6.0, 5.55, P_WHITE, line_rgb=P_BORDER, line_pt=0.8, rounded=True)
    _add_textbox(s3, 0.8, 1.48, 5.5, 0.4, "Proje Akışı ve CPU Maliyet Noktaları", size=15, bold=True, color=P_DARK)
    _add_bullets(s3, 0.8, 1.95, 5.5, 4.75, [
        ("1. Sorgu Gömme (bge-m3, 566M F16): ", "Soruyu 1024-boyut vektöre çevirir (CPU'da 86,3 ms — hafif)."),
        ("2. Hibrit Arama (hs/rag.py): ", "NumPy kosinüs + Türkçe 5-harf gövdelemeli BM25 + RRF (50K parçada 69,6 ms — hafif)."),
        ("3. Bağlam ve Prompt (hs/sohbet.py): ", "sistem_prompt.txt (~2.076 tok Gemma / 1.344 tok Bilge) + top_k=5 parça. CPU'da en pahalı adım prefill'dir."),
        ("4. Akışlı Üretim (app.py, LLM_SLOTS=2): ", "Ollama üzerinden NDJSON akışı; decode hızı RAM bant genişliğine bağlıdır."),
        ("5. 3 Katmanlı Doğrulama (hs/denetim.py): ", "Kod kaynak+sayı kontrolü (<1 ms) + ikinci geçiş LLM Verify (T=0, CPU'da +8–30 sn ek maliyet)."),
        ("6. Güvenlik ve Depolama: ", "PBKDF2 600k (181 ms), SQLite WAL, CSRF/CSP, ZIP/XXE koruması — CPU'da ihmal edilebilir."),
    ], size=11.5, space_after=8)

    _add_rect(s3, 6.78, 1.32, 6.0, 2.7, P_WHITE, line_rgb=P_BORDER, line_pt=0.8, rounded=True)
    _add_textbox(s3, 7.03, 1.48, 5.5, 0.4, "Kontrollü Test Ortamı & Doğrulama", size=15, bold=True, color=P_DARK)
    _add_bullets(s3, 7.03, 1.93, 5.5, 2.0, [
        ("Donanım: ", "Apple M1 (4P + 4E = 8 çekirdek), 16 GB RAM, Ollama 0.40.19."),
        ("%100 CPU İzolasyonu: ", "num_gpu=0 zorlaması; her testte /api/ps → size_vram=0 doğrulandı."),
        ("Temiz Bellek: ", "Her model geçişinde keep_alive=0 boşaltma (%78 serbest RAM, 0 swap baskısı)."),
        ("Geçmiş Baz Çizgisi: ", "veri/sistem.db (29 GPU sohbet): doküman medyan 27,7 sn, maks 83,0 sn."),
    ], size=11, space_after=5)

    _add_rect(s3, 6.78, 4.22, 6.0, 2.65, P_MINT_BG, line_rgb=P_TEAL, line_pt=1.0, rounded=True)
    _add_textbox(s3, 7.03, 4.38, 5.5, 0.4, "Kurumsal x86_64 CPU Sunucuya Projeksiyon", size=15, bold=True, color=P_DARK)
    _add_bullets(s3, 7.03, 4.82, 5.5, 1.95, [
        ("Decode = Bellek Bant Genişliği Bağımlı: ", "M1 CPU ~45–55 GB/sn efektif bant genişliği sunar."),
        ("Standart VM / 2-Kanal DDR4 (8–16 vCPU): ", "M1 CPU sonuçlarının ~0,75×–0,95× hızı beklenir."),
        ("Xeon / EPYC (4–8 Kanal DDR5, AVX-512/AMX): ", "M1 CPU'dan 1,8×–3,5× daha hızlı decode ve 2×–4× hızlı prefill."),
        ("Kesin Ölçüm: ", "araclar/cpu_test.py --skip-gpu doğrudan kurum sunucusunda koşar."),
    ], size=11, space_after=5)

    # ---- SLAYT 4: GPU vs CPU HIZ (PREFILL & DECODE) ----
    s4 = prs.slides.add_slide(blank)
    _slide_chrome(s4, "GPU vs CPU Kıyaslaması — İşlem Hızı (Prefill ve Decode)",
                  "Aynı makinede %100 CPU (num_gpu=0) vs Apple M1 GPU (Metal) — num_ctx=8192", 4)
    _add_picture_fit(s4, os.path.join(CHART_DIR, "02_cpu_vs_gpu_hiz_toks.png"), 0.55, 1.20, 12.23, 4.45)

    for idx, (title, body, col) in enumerate([
        ("PLE Mimarisi (E2B / E4B) CPU'da Parlıyor",
         "Gemma 4 E2B CPU'da 293 tok/sn prefill ve 17,8–29,1 tok/sn decode ile GPU'ya çok yakın; E4B ise 87 tok/sn prefill ile Bilge/12B'nin 4× üzerinde.", P_TEAL),
        ("Dense 9B / 12B'de CPU Prefill Cezası: 2,0×–2,9×",
         "Bilge 9B (22 vs 64 tok/sn) ve Gemma 4 12B (22 vs 44 tok/sn) CPU prefill'de ciddi dar boğaza giriyor; uzun sistem promptları doğrudan gecikmeye dönüyor.", P_AMBER),
        ("Türkçe Tokenizer Farkı (-%35,2 Token)",
         "Bilge 9B aynı sistem_prompt.txt + RAG metnini 1.632 tok ile işlerken Gemma 4 2.393 tok harcar — ancak PLE hız avantajı E4B'yi yine de çok daha hızlı kılar.", P_BLUE),
    ]):
        lx = 0.55 + idx * 4.14
        _add_rect(s4, lx, 5.78, 3.95, 1.22, P_WHITE, line_rgb=col, line_pt=1.2, rounded=True)
        _add_textbox(s4, lx + 0.14, 5.84, 3.68, 0.32, title, size=11, bold=True, color=col)
        _add_textbox(s4, lx + 0.14, 6.16, 3.68, 0.8, body, size=9.6, color=P_TEXT)

    # ---- SLAYT 5: GPU vs CPU SÜRELER & KV-CACHE ----
    s5 = prs.slides.add_slide(blank)
    _slide_chrome(s5, "GPU vs CPU Kıyaslaması — Gerçek RAG ve Doğrulama Süreleri",
                  "Soğuk ilk istek, KV-cache önek önbellekli sıcak istek ve ikinci geçiş LLM doğrulama süreleri", 5)
    _add_picture_fit(s5, os.path.join(CHART_DIR, "01_cpu_vs_gpu_rag_sure.png"), 0.55, 1.18, 12.23, 4.35)

    _add_rect(s5, 0.55, 5.66, 12.23, 1.32, P_MINT_BG, line_rgb=P_TEAL, line_pt=1.0, rounded=True)
    _add_bullets(s5, 0.78, 5.74, 11.8, 1.18, [
        ("KV-Cache Önek Önbelleği 12×–16× Hızlanma Sağlıyor: ",
         "sistem_prompt.txt bir kez işlendikten sonra TTFT: E2B 8,2→0,66 sn | E4B 27,5→2,07 sn | Bilge 9B 74,0→4,50 sn | 12B 107,7→9,06 sn. CPU sunucuda OLLAMA_KEEP_ALIVE=-1 ve warm_up() kritik öneme sahiptir."),
        ("LLM Doğrulama (Verify) Maliyeti ve Önbellek Etkisi: ",
         "Doğrulama geçişi CPU'da GPU'ya göre 1,6×–2,8× uzun sürer (E4B +10,7 sn, Bilge +19,7 sn, 12B +30,1 sn) ve sonraki sorunun prefill süresini %16–%126 artırır."),
    ], size=11.2, space_after=5)

    # ---- SLAYT 6: UÇTAN UCA CPU SÜRE KIRILIMI ----
    s6 = prs.slides.add_slide(blank)
    _slide_chrome(s6, "%100 CPU Uçtan Uca RAG + Doğrulama Aşama Kırılımı",
                  "Gerçek proje modülleriyle (hs.rag + hs.sohbet + hs.denetim) 3 kurum dokümanı sorusu (Q1–Q3) ortalaması", 6)
    _add_picture_fit(s6, os.path.join(CHART_DIR, "03_e2e_sure_kirilimi.png"), 0.55, 1.18, 12.23, 4.45)

    _add_rect(s6, 0.55, 5.76, 6.0, 1.24, P_WHITE, line_rgb=P_TEAL, line_pt=1.0, rounded=True)
    _add_textbox(s6, 0.75, 5.83, 5.6, 0.3, "Gecikmenin >%98'i LLM Çıkarımındadır", size=11.5, bold=True, color=P_TEAL)
    _add_textbox(s6, 0.75, 6.14, 5.6, 0.8,
                 "bge-m3 CPU gömme (0,10–0,31 sn) + hibrit RAG arama (6–29 ms) + kod tabanlı kaynak/sayı denetimi (<1 ms) toplamda yarım saniyenin altındadır. E4B'de LLM verify kapatıldığında yanıt 11,5–13,0 sn'ye iner.",
                 size=10, color=P_TEXT)

    _add_rect(s6, 6.78, 5.76, 6.0, 1.24, P_RED_BG, line_rgb=P_RED, line_pt=1.0, rounded=True)
    _add_textbox(s6, 6.98, 5.83, 5.6, 0.3, "Kritik Bulgu: Acil Durum (Q4) 58,5 sn TTFT (12B CPU)", size=11.5, bold=True, color=P_RED)
    _add_textbox(s6, 6.98, 6.14, 5.6, 0.8,
                 "Göğüs ağrısı sorusunda sistem promptuna dinamik acil notu eklendiği için KV-cache kaybı oluştu (12B TTFT 58,5 sn, E4B 11,9 sn). Çözüm: app.py acil durumda 112 satırını 0. sn'de anında akışa vermelidir.",
                 size=10, color=P_TEXT)

    # ---- SLAYT 7: KALİTE, KAYNAK ATIFI & DOĞRULAMA MATRİSİ ----
    s7 = prs.slides.add_slide(blank)
    _slide_chrome(s7, "Model Kalitesi, Kaynak Atıfı ve Doğrulama Güvenilirliği (%100 CPU)",
                  "5 gerçekçi halk sağlığı test sorusunda (aşı, kuduz, kanser tarama, acil 112, tuz) niteliksel denetim", 7)

    _add_ppt_table(
        s7, 0.55, 1.30, 12.23, 2.75,
        ["Model", "Q1–Q3 Olgu", "[Kaynak:] Uyumu", "Q4 Acil 112", "Q5 (Tuz / Dok. Dışı)", "Kod Doğrulama", "LLM Doğrulama", "Genel Kalite"],
        [
            ["gemma4:e2b-it-qat", "12/12 (%100)", "3/3 ✓", "✓ Doğru", "Genel bilgi verdi", "4/4 ok ✓", "1/4 ok (3 FP)", "Hızlı, üslup orta"],
            ["gemma4:e4b-it-qat ★", "12/12 (%100)", "3/3 ✓", "✓ Doğru", "Bilgim yok + ALO 184", "4/4 ok ✓", "1/4 ok (3 FP*)", "Yüksek & güvenli"],
            ["bilge-9b-kivilcim", "12/12 (%100)", "0/3 ✗", "✓ Doğru", "Doğru (5 g / DSÖ)", "4/4 (BAYPAS!)", "0/4 ok (4 FP) ✗", "Türkçe iyi, RAG eksik"],
            ["gemma4:12b-it-qat", "12/12 (%100)", "3/3 ✓", "✓ Doğru", "Dok. yok + Genel 5 g", "4/4 ok ✓", "4/4 ok ✓", "Mükemmel (yavaş)"],
        ],
        col_widths=[2.15, 1.35, 1.45, 1.2, 2.0, 1.45, 1.55, 1.08],
        font_size=10.0,
        highlight_rows=(1,),
    )

    _add_rect(s7, 0.55, 4.30, 12.23, 2.62, P_AMBER_BG, line_rgb=P_AMBER, line_pt=1.0, rounded=True)
    _add_textbox(s7, 0.8, 4.44, 11.7, 0.36, "Testte Yakalanan 3 Somut Doğrulama Bulgusu", size=14, bold=True, color=P_DARK)
    _add_bullets(s7, 0.8, 4.86, 11.7, 1.95, [
        ("Bilge 9B [Kaynak:] İhlali → Sayı Denetimi Baypası: ",
         "hs/denetim.py yalnızca [Kaynak: ...] etiketi içeren cümlelerdeki sayıları kontrol eder. Bilge 9B hiç etiket koymadığı için yanlış sayı üretse bile kod denetimi 'ok' döndürür; ayrıca LLM doğrulayıcı olarak doğru cümleleri bile reddetmiştir."),
        ("Gemma 4 E4B Yanlış Pozitifleri Kolayca Giderilebilir (*): ",
         "E4B'nin 3/4 LLM verify uyarısının tamamı 'Bu bilgiler genel bilgilendirme amaçlıdır / güncellenebilir' gibi standart sorumluluk cümlelerinden kaynaklandı; VERIFY_PROMPT'a 1 satır istisna eklenmesi sorunu çözer."),
        ("RAG Eşiği (min_score = 0.45) Çok Gevşek: ",
         "Q5 (tuz) sorusu dokümanlarda hiç geçmediği hâlde bge-m3'te 0,45'i geçerek alakasız kuduz/aşı belgelerini çekti ve 12B'de +32,7 sn boşa doğrulama çalıştırdı → 0,52–0,58 bandına çekilmelidir."),
    ], size=11, space_after=6)

    # ---- SLAYT 8: THREAD ÖLÇEKLEME & RAM ----
    s8 = prs.slides.add_slide(blank)
    _slide_chrome(s8, "CPU İş Parçacığı (num_thread) ve Bellek (num_ctx / RAM) Analizi",
                  "Yanlış thread ayarı performansı 4,9× düşürebilir; Gemma 4 KV-cache RAM'de 4× daha tasarrufludur", 8)
    _add_picture_fit(s8, os.path.join(CHART_DIR, "04_thread_olcekleme.png"), 0.45, 1.22, 6.25, 4.35)
    _add_picture_fit(s8, os.path.join(CHART_DIR, "05_ram_ve_baglam.png"), 6.75, 1.22, 6.15, 4.35)

    _add_rect(s8, 0.55, 5.72, 6.0, 1.25, P_RED_BG, line_rgb=P_RED, line_pt=1.0, rounded=True)
    _add_textbox(s8, 0.75, 5.80, 5.6, 0.3, "Kural 1: num_thread = Fiziksel Çekirdek (Asla Tüm vCPU Değil)", size=11, bold=True, color=P_RED)
    _add_textbox(s8, 0.75, 6.12, 5.6, 0.78,
                 "E4B 2–4 çekirdekte 12,3 tok/sn iken thread=8'de 2,5 tok/sn'ye çöktü (41,97 sn). x86_64 sunucularda SMT/HT ve çapraz NUMA soketleri aynı bariyer etkisini yaratır.",
                 size=9.8, color=P_TEXT)

    _add_rect(s8, 6.78, 5.72, 6.0, 1.25, P_MINT_BG, line_rgb=P_TEAL, line_pt=1.0, rounded=True)
    _add_textbox(s8, 6.98, 5.80, 5.6, 0.3, "Kural 2: 16 GB RAM'de E4B + bge-m3 Güvenli Sınırda", size=11, bold=True, color=P_DARK)
    _add_textbox(s8, 6.98, 6.12, 5.6, 0.78,
                 "4K→12K bağlamda Gemma 4 yalnızca +108..310 MB artarken Bilge 9B (Qwen3) +1.296 MB artar. 12K bağlamda toplam RAM: E2B 5,0 GB · E4B 7,1 GB · Bilge 8,5 GB · 12B 9,6 GB.",
                 size=9.8, color=P_TEXT)

    # ---- SLAYT 9: bge-m3 & 50.000 PARÇA RAG ÖLÇEKLEME ----
    s9 = prs.slides.add_slide(blank)
    _slide_chrome(s9, "bge-m3 (CPU vs GPU) ve 296 Belgelik (~50.000 Parça) RAG Ölçekleme",
                  "Gerçek mevzuat arşivinin (43,76 MB, 20.333 sayfa) CPU'da indeksleme ve arama performansı", 9)
    _add_picture_fit(s9, os.path.join(CHART_DIR, "06_bge_m3_ve_rag_olcek.png"), 0.55, 1.18, 12.23, 4.42)

    for idx, (title, body, col) in enumerate([
        ("Sorgu Anı RAG: ~156 ms (Çok Hızlı)",
         "50.000 parçada bile bge-m3 CPU gömme (86,3 ms) + NumPy vektör (15,6 ms) + BM25 (54,2 ms) toplam 156 ms. Vektör matrisi RAM'de yalnızca 195 MB.", P_TEAL),
        ("İlk İndeksleme: ~6,0 Saat CPU (GPU: 2,4 Saat)",
         "296 belge (~50.138 parça) parçalama yalnızca 2,2 dk sürer, fakat bge-m3 CPU (2,33 parça/sn) ~359 dk gerektirir. İlk indeks bir kez çevrimdışı veya GPU'da hazırlanabilir.", P_AMBER),
        ("Mimari Darboğaz: indeks.json O(N²) Yazım",
         "50K parçada indeks.json ~290 MB olur. rag.py her dosyadan sonra tüm JSON'ı baştan yazdığı için 296 belgede ~43 GB disk yazımı yapar → toplu kayıt / SQLite BLOB önerilir.", P_RED),
    ]):
        lx = 0.55 + idx * 4.14
        _add_rect(s9, lx, 5.74, 3.95, 1.24, P_WHITE, line_rgb=col, line_pt=1.2, rounded=True)
        _add_textbox(s9, lx + 0.14, 5.80, 3.68, 0.30, title, size=10.8, bold=True, color=col)
        _add_textbox(s9, lx + 0.14, 6.12, 3.68, 0.82, body, size=9.5, color=P_TEXT)

    # ---- SLAYT 10: EŞZAMANLILIK & KAPASİTE ----
    s10 = prs.slides.add_slide(blank)
    _slide_chrome(s10, "Eşzamanlı Kullanıcı Stres Testi ve Saatlik Kapasite",
                  "CPU'da paralel istekler bellek bant genişliği nedeniyle kuyruklanır (OLLAMA_NUM_PARALLEL=1)", 10)
    _add_picture_fit(s10, os.path.join(CHART_DIR, "07_eszamanlilik_kapasite.png"), 0.55, 1.18, 12.23, 4.42)

    _add_rect(s10, 0.55, 5.74, 12.23, 1.24, P_WHITE, line_rgb=P_BORDER, line_pt=0.8, rounded=True)
    _add_bullets(s10, 0.78, 5.82, 11.8, 1.1, [
        ("Kapasite Karşılaştırması (Verify Açık / Kapalı): ",
         "Gemma 4 E2B: ~440 / 650 soru-saat  |  Gemma 4 E4B: ~180 / 310 soru-saat  |  Bilge 9B: ~110 / 215 soru-saat  |  Gemma 4 12B: ~49 / 84 soru-saat."),
        ("Zaman Aşımı (Timeout) Uyarısı: ",
         "12B CPU'da 4 eşzamanlı kullanıcı geldiğinde son kişi ~291 sn bekler → app.py'deki 180 sn LLM_SLOTS kuyruk sınırı ve Cloudflare (100 sn) / Nginx (60 sn) idle timeout'u tetiklenir. E4B'de 4 paralel son kullanıcı ~78 sn'de yanıt alır."),
    ], size=11, space_after=5)

    # ---- SLAYT 11: LİNUX TAŞINABİLİRLİK & KOD YAMALARI ----
    s11 = prs.slides.add_slide(blank)
    _slide_chrome(s11, "Linux CPU Sunucu Uyumluluğu ve Öncelikli Kod İyileştirmeleri",
                  "Mevcut kod tabanı macOS üzerinde geliştirildiği için Linux sunucuda 4 taşınabilirlik uyarlaması gerekir", 11)

    _add_rect(s11, 0.55, 1.32, 6.0, 5.55, P_WHITE, line_rgb=P_RED, line_pt=1.0, rounded=True)
    _add_textbox(s11, 0.8, 1.48, 5.5, 0.4, "Linux Sunucu İçin Zorunlu 4 Uyarlama", size=15, bold=True, color=P_RED)
    _add_bullets(s11, 0.8, 1.98, 5.5, 4.7, [
        ("Fotoğraf İşleme (hs/sohbet.py:79–118): ",
         "/usr/bin/sips yalnızca macOS'tadır → Linux'ta fotoğraf ekleme hata verir. Çözüm: Pillow (PIL.Image)."),
        ("Eski Ofis Belgeleri (hs/okuyucular.py:399–413): ",
         "/usr/bin/textutil (.doc, .rtf, .odt) yalnızca macOS'tadır. Çözüm: libreoffice --headless veya odfpy/striprtf."),
        ("Taranmış PDF OCR (araclar/pdf_ocr.swift): ",
         "macOS Vision + PDFKit kullanır. Çözüm: Linux'ta tesseract-ocr (tur) + pdftoppm veya ocrmypdf."),
        ("Kurulum & Servis (kurulum/baslat.command): ",
         "zsh ve open -ga Ollama yerine Linux için kurulum.sh (bash) + systemd birim dosyası eklenmelidir."),
    ], size=11.5, space_after=10)

    _add_rect(s11, 6.78, 1.32, 6.0, 5.55, P_WHITE, line_rgb=P_TEAL, line_pt=1.0, rounded=True)
    _add_textbox(s11, 7.03, 1.48, 5.5, 0.4, "CPU Performans & Güvenlik İçin 5 Kod İyileştirmesi", size=15, bold=True, color=P_DARK)
    _add_bullets(s11, 7.03, 1.98, 5.5, 4.7, [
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
    ], size=11.5, space_after=8)

    # ---- SLAYT 12: DONANIM ÖNERİSİ & SONUÇ ----
    s12 = prs.slides.add_slide(blank)
    _slide_chrome(s12, "Önerilen CPU Sunucu Yapılandırması ve Sonuç",
                  "Canlı kurulum için donanım boyutlandırması, Ollama parametreleri ve yerinde doğrulama komutu", 12)

    _add_ppt_table(
        s12, 0.55, 1.28, 12.23, 2.25,
        ["Sunucu Senaryosu", "Önerilen Model", "Minimum Donanım", "Önerilen Donanım", "Beklenen Yanıt (Sıcak)"],
        [
            ["Pilot / Küçük Birim (1–3 kullanıcı)", "gemma4:e2b-it-qat", "8 çekirdek, 16 GB RAM", "8–16 çekirdek AVX2/512, 16 GB RAM", "4–9 sn"],
            ["Standart Kurumsal ★ (3–8 kullanıcı)", "gemma4:e4b-it-qat", "8–16 çekirdek, 16 GB RAM", "16–32 çekirdek Xeon/EPYC DDR5, 32 GB RAM", "8–20 sn (Xeon: ~6–12 sn)"],
            ["Yüksek Bant Genişliği / Maks. Kalite", "gemma4:12b-it-qat", "16+ çekirdek, 32 GB RAM", "32–64 çekirdek EPYC/Xeon AMX, 64 GB RAM", "25–45 sn (güçlü sunucu)"],
        ],
        col_widths=[2.95, 2.05, 2.25, 3.05, 1.93],
        font_size=10.2,
        highlight_rows=(1,),
    )

    _add_rect(s12, 0.55, 3.78, 6.0, 3.08, P_WHITE, line_rgb=P_TEAL, line_pt=1.0, rounded=True)
    _add_textbox(s12, 0.8, 3.92, 5.5, 0.36, "Önerilen Ollama & Admin Paneli Ayarları", size=14, bold=True, color=P_DARK)
    _add_bullets(s12, 0.8, 4.34, 5.5, 2.4, [
        ("OLLAMA_KEEP_ALIVE=-1: ", "Modeli sürekli RAM'de tut (soğuk prefill'i sıfırla)."),
        ("OLLAMA_MAX_LOADED_MODELS=2: ", "Sohbet modeli + bge-m3 aynı anda bellekte kalsın."),
        ("OLLAMA_NUM_PARALLEL=1 & num_thread=fiziksel: ", "Tek isteğe tam bant genişliği, SMT/NUMA çakışması yok."),
        ("Admin Paneli: ", "chat_model=gemma4:e4b-it-qat, num_ctx=8192, min_score=0.52; hız önceliğinde strict_mode=True + verify_answers=False (11,5 sn)."),
    ], size=11, space_after=6)

    _add_rect(s12, 6.78, 3.78, 6.0, 3.08, P_DARK, rounded=True)
    _add_textbox(s12, 7.03, 3.94, 5.5, 0.38, "Kurum CPU Sunucusunda Tek Komutla Doğrulama", size=14, bold=True, color=P_MINT)
    _add_textbox(s12, 7.03, 4.38, 5.5, 0.9,
                 "Proje hocanızın CPU sunucusuna kurulduğunda, sunucunun gerçek AVX2 / AVX-512 / DDR bant genişliği hızları aynı test aracıyla doğrudan ölçülebilir:",
                 size=11, color=PptxRGB(0xE2, 0xE8, 0xF0))
    _add_rect(s12, 7.03, 5.34, 5.5, 0.65, PptxRGB(0x0B, 0x2F, 0x3A), line_rgb=P_MINT, line_pt=0.8, rounded=True)
    _add_textbox(s12, 7.15, 5.42, 5.26, 0.5,
                 ".venv/bin/python3 araclar/cpu_test.py --skip-gpu\n--out veri/sunucu_cpu_sonuc.json",
                 size=10.5, bold=True, color=P_MINT)
    _add_textbox(s12, 7.03, 6.14, 5.5, 0.62,
                 "Sonuç: Halk Sağlığı AI Asistanı, gemma4:e4b-it-qat + Linux uyarlamaları ile CPU tabanlı kurum sunucusunda güvenli ve hızlı biçimde canlıya alınabilir.",
                 size=10.5, bold=True, color=P_WHITE)

    prs.save(PPTX_OUT)
    print("PowerPoint sunumu yazıldı:", PPTX_OUT)


if __name__ == "__main__":
    build_docx()
    build_pptx()
