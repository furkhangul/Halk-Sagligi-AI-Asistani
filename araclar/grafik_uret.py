#!/usr/bin/env python3
"""veri/cpu_test_sonuclari.json verisinden yüksek çözünürlüklü (300 DPI) CPU vs GPU grafikleri üretir.

Çalıştırma (sistem python3 + matplotlib ile):
  MPLCONFIGDIR=/tmp/mpl /usr/bin/python3 araclar/grafik_uret.py
"""
import json
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_PATH = os.path.join(KOK, "veri", "cpu_test_sonuclari.json")
OUT_DIR = os.path.join(KOK, "docs", "cpu_test_grafikler")
os.makedirs(OUT_DIR, exist_ok=True)

with open(DATA_PATH, encoding="utf-8") as f:
    D = json.load(f)

# Halk Sağlığı marka renk paleti
TEAL_DARK = "#0F4C5C"
TEAL = "#0D9488"
TEAL_LIGHT = "#5EEAD4"
BLUE = "#0284C7"
AMBER = "#D97706"
RED = "#DC2626"
SLATE = "#334155"
GRAY = "#94A3B8"
BG = "#FFFFFF"
GRID = "#E2E8F0"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 10.5,
    "axes.titlesize": 12.5,
    "axes.titleweight": "bold",
    "axes.labelsize": 10.5,
    "axes.edgecolor": "#CBD5E1",
    "axes.facecolor": BG,
    "figure.facecolor": BG,
    "xtick.color": SLATE,
    "ytick.color": SLATE,
    "text.color": "#0F172A",
    "axes.grid": True,
    "grid.color": GRID,
    "grid.linestyle": "--",
    "grid.alpha": 0.8,
})

MODELS = [
    ("gemma4:e2b-it-qat", "Gemma 4 E2B\n(4.6B PLE)"),
    ("gemma4:e4b-it-qat", "Gemma 4 E4B\n(7.5B PLE)"),
    ("bilge-9b-kivilcim:latest", "Bilge 9B\n(Qwen3)"),
    ("gemma4:12b-it-qat", "Gemma 4 12B\n(Varsayılan)"),
]
LABELS = [lbl for _, lbl in MODELS]
KEYS = [k for k, _ in MODELS]


def save(fig, name):
    p = os.path.join(OUT_DIR, name)
    fig.savefig(p, dpi=300, bbox_inches="tight", facecolor=BG)
    plt.close(fig)
    print("Grafik yazıldı:", p)


# ------------------------------------------------------------------ 01: CPU vs GPU RAG Süreleri
def chart_01():
    p2 = D["phase2_cpu_vs_gpu"]
    x = np.arange(len(KEYS))
    w = 0.36

    fig, axes = plt.subplots(1, 3, figsize=(14.5, 4.8))
    panels = [
        ("Soğuk RAG #1 (Toplam Süre)\n2.393–1.632 tok ilk prefill + yanıt", "rag_cold", "wall_s"),
        ("Sıcak Önek RAG #2 (Toplam Süre)\nKV-cache sistem promptu isabetli", "rag_warm_prefix", "wall_s"),
        ("LLM Doğrulama Geçişi (Verify)\nİkinci geçiş JSON doğrulama", "verify_pass", "wall_s"),
    ]
    for ax, (title, sub, metric) in zip(axes, panels):
        cpu_v = [p2[k]["cpu"][sub][metric] for k in KEYS]
        gpu_v = [p2[k]["gpu"][sub][metric] for k in KEYS]
        b1 = ax.bar(x - w / 2, cpu_v, w, label="%100 CPU (num_gpu=0)", color=AMBER, edgecolor="white")
        b2 = ax.bar(x + w / 2, gpu_v, w, label="GPU (Apple M1 Metal)", color=TEAL, edgecolor="white")
        ax.set_title(title, pad=10, fontsize=11)
        ax.set_xticks(x)
        ax.set_xticklabels(LABELS, fontsize=9)
        ax.set_ylabel("Süre (saniye) — Düşük daha iyi")
        ax.set_axisbelow(True)
        ymax = max(cpu_v + gpu_v) * 1.24
        ax.set_ylim(0, ymax)
        for rect in b1:
            h = rect.get_height()
            ax.text(rect.get_x() + rect.get_width() / 2, h + ymax * 0.015, f"{h:.1f}s",
                    ha="center", va="bottom", fontsize=8.5, fontweight="bold", color="#92400E")
        for rect, cv in zip(b2, cpu_v):
            h = rect.get_height()
            ratio = cv / max(h, 0.01)
            ax.text(rect.get_x() + rect.get_width() / 2, h + ymax * 0.015, f"{h:.1f}s\n({ratio:.1f}×)",
                    ha="center", va="bottom", fontsize=8, color=TEAL_DARK, fontweight="bold")
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    handles, leg_labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, leg_labels, loc="upper center", ncol=2, frameon=False,
               bbox_to_anchor=(0.5, 1.04), fontsize=11)
    fig.suptitle("CPU (%100) vs GPU (Metal) — Gerçek RAG ve Doğrulama Süre Kıyaslaması (num_ctx=8192)",
                 y=1.10, fontsize=13.5, fontweight="bold", color=TEAL_DARK)
    fig.tight_layout()
    save(fig, "01_cpu_vs_gpu_rag_sure.png")


# ------------------------------------------------------------------ 02: CPU vs GPU Prefill & Decode tok/s
def chart_02():
    p2 = D["phase2_cpu_vs_gpu"]
    x = np.arange(len(KEYS))
    w = 0.36

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.5, 4.8))

    # Sol: Soğuk RAG Prefill hızı (tok/sn)
    cpu_pf = [p2[k]["cpu"]["rag_cold"]["prompt_eval_tps"] for k in KEYS]
    gpu_pf = [p2[k]["gpu"]["rag_cold"]["prompt_eval_tps"] for k in KEYS]
    b1 = ax1.bar(x - w / 2, cpu_pf, w, label="%100 CPU", color=AMBER, edgecolor="white")
    b2 = ax1.bar(x + w / 2, gpu_pf, w, label="GPU (Metal)", color=TEAL, edgecolor="white")
    ax1.set_title("Soğuk RAG İstem İşleme (Prefill) Hızı", pad=10)
    ax1.set_xticks(x)
    ax1.set_xticklabels(LABELS, fontsize=9.5)
    ax1.set_ylabel("Token / saniye — Yüksek daha iyi")
    ax1.set_ylim(0, max(gpu_pf) * 1.18)
    ax1.set_axisbelow(True)
    for r in b1:
        h = r.get_height()
        ax1.text(r.get_x() + r.get_width() / 2, h + 8, f"{h:.0f}", ha="center", va="bottom",
                 fontsize=9, fontweight="bold", color="#92400E")
    for r, cv in zip(b2, cpu_pf):
        h = r.get_height()
        ax1.text(r.get_x() + r.get_width() / 2, h + 8, f"{h:.0f}\n({h/cv:.1f}×)", ha="center", va="bottom",
                 fontsize=8.5, fontweight="bold", color=TEAL_DARK)

    # Sağ: Sıcak RAG Yanıt Üretim (Decode) hızı (tok/sn)
    cpu_dc = [p2[k]["cpu"]["rag_warm_prefix"]["eval_tps"] for k in KEYS]
    gpu_dc = [p2[k]["gpu"]["rag_warm_prefix"]["eval_tps"] for k in KEYS]
    b3 = ax2.bar(x - w / 2, cpu_dc, w, label="%100 CPU", color=AMBER, edgecolor="white")
    b4 = ax2.bar(x + w / 2, gpu_dc, w, label="GPU (Metal)", color=TEAL, edgecolor="white")
    ax2.set_title("Sıcak RAG Cevap Üretim (Decode) Hızı", pad=10)
    ax2.set_xticks(x)
    ax2.set_xticklabels(LABELS, fontsize=9.5)
    ax2.set_ylabel("Token / saniye — Yüksek daha iyi")
    ax2.set_ylim(0, max(gpu_dc + cpu_dc) * 1.22)
    ax2.set_axisbelow(True)
    for r in b3:
        h = r.get_height()
        ax2.text(r.get_x() + r.get_width() / 2, h + 0.4, f"{h:.1f}", ha="center", va="bottom",
                 fontsize=9, fontweight="bold", color="#92400E")
    for r, cv in zip(b4, cpu_dc):
        h = r.get_height()
        ax2.text(r.get_x() + r.get_width() / 2, h + 0.4, f"{h:.1f}\n({h/cv:.2f}×)", ha="center", va="bottom",
                 fontsize=8.5, fontweight="bold", color=TEAL_DARK)

    for ax in (ax1, ax2):
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    handles, leg_labels = ax1.get_legend_handles_labels()
    fig.legend(handles, leg_labels, loc="upper center", ncol=2, frameon=False,
               bbox_to_anchor=(0.5, 1.04), fontsize=11)
    fig.suptitle("CPU vs GPU İşlem Verimi: Prefill (İstem Okuma) ve Decode (Token Üretimi)",
                 y=1.10, fontsize=13.5, fontweight="bold", color=TEAL_DARK)
    fig.tight_layout()
    save(fig, "02_cpu_vs_gpu_hiz_toks.png")


# ------------------------------------------------------------------ 03: Uçtan Uca Süre Kırılımı (%100 CPU)
def chart_03():
    p5 = D["phase5_e2e_rag"]
    y = np.arange(len(KEYS))
    # Doküman modundaki (Q1, Q2, Q3) ortalamaları
    embed_search = []
    ttft_only = []
    decode_only = []
    verify_s = []
    notes = []

    for k in KEYS:
        doc_runs = [r for r in p5[k]["runs"] if r["query_id"] in ("Q1_asi", "Q2_kuduz", "Q3_tarama")]
        es = np.mean([r["embed_s"] + r["search_ms"] / 1000.0 for r in doc_runs])
        pf = np.mean([r["prompt_eval_s"] for r in doc_runs])
        dc = np.mean([max(0.0, r["gen_s"] - r["prompt_eval_s"]) for r in doc_runs])
        vr = np.mean([r["llm_verify_s"] for r in doc_runs])
        embed_search.append(es)
        ttft_only.append(pf)
        decode_only.append(dc)
        verify_s.append(vr)
        cites = sum(1 for r in doc_runs if r["has_citation"])
        llm_ok = sum(1 for r in doc_runs if (r["llm_verify"] or {}).get("status") == "ok")
        notes.append(f"Kaynak: {cites}/3 | LLM Verify: {llm_ok}/3")

    fig, ax = plt.subplots(figsize=(12.2, 4.6))
    h = 0.55
    p1 = ax.barh(y, embed_search, h, label="bge-m3 Gömme + Hibrit Arama (<0,3 sn)", color="#64748B")
    p2 = ax.barh(y, ttft_only, h, left=embed_search, label="LLM Prefill (İlk Kelimeye Kadar)", color=BLUE)
    l2 = np.array(embed_search) + np.array(ttft_only)
    p3 = ax.barh(y, decode_only, h, left=l2, label="LLM Cevap Üretimi (Decode)", color=TEAL)
    l3 = l2 + np.array(decode_only)
    p4 = ax.barh(y, verify_s, h, left=l3, label="LLM İkinci Geçiş Doğrulama (Verify)", color=AMBER)

    totals = l3 + np.array(verify_s)
    no_ver = l3
    ax.set_yticks(y)
    ax.set_yticklabels([lbl.replace("\n", " ") for lbl in LABELS], fontsize=10, fontweight="bold")
    ax.invert_yaxis()
    ax.set_xlabel("Ortalama Süre (saniye) — 3 Kurum Dokümanı Sorusu (Q1–Q3), %100 CPU")
    ax.set_title("%100 CPU Uçtan Uca RAG + Doğrulama Aşama Kırılımı (Sıcak Sunucu)", pad=14, color=TEAL_DARK)
    ax.set_xlim(0, max(totals) * 1.38)
    ax.set_axisbelow(True)

    for i, (tot, nv, note) in enumerate(zip(totals, no_ver, notes)):
        ax.text(tot + 1.0, i - 0.08, f"Toplam: {tot:.1f} sn  (Verify'sız: {nv:.1f} sn)",
                va="center", fontsize=9.5, fontweight="bold", color="#0F172A")
        ax.text(tot + 1.0, i + 0.16, note, va="center", fontsize=8.5, color=SLATE)

    ax.axvline(30, color=RED, linestyle=":", linewidth=1.4, alpha=0.8)
    ax.text(30.8, -0.36, "Etkileşimli hedef (~30 sn)", color=RED, fontsize=8.8, fontweight="bold")
    ax.legend(loc="upper right", frameon=True, facecolor="white", edgecolor=GRID, fontsize=9)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.tight_layout()
    save(fig, "03_e2e_sure_kirilimi.png")


# ------------------------------------------------------------------ 04: Thread Ölçekleme
def chart_04():
    p3 = D["phase3_threads"]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 4.4))

    for model, label, color, marker in [
        ("gemma4:e4b-it-qat", "Gemma 4 E4B (7.5B PLE)", TEAL, "o"),
        ("bilge-9b-kivilcim:latest", "Bilge 9B (Qwen3 Dense)", BLUE, "s"),
    ]:
        rows = p3[model]
        ts = [r["num_thread"] for r in rows]
        dec = [r["eval_tps"] for r in rows]
        wall = [r["wall_s"] for r in rows]
        ax1.plot(ts, dec, marker=marker, linewidth=2.4, markersize=8, color=color, label=label)
        ax2.plot(ts, wall, marker=marker, linewidth=2.4, markersize=8, color=color, label=label)
        for t, d, w in zip(ts, dec, wall):
            dy_d = -14 if (model == "bilge-9b-kivilcim:latest" and t == 6) else 8
            dy_w = -15 if (model == "gemma4:e4b-it-qat" and t in (2, 4, 6)) else 8
            ax1.annotate(f"{d:.1f}", (t, d), textcoords="offset points", xytext=(0, dy_d),
                         ha="center", fontsize=8.5, fontweight="bold", color=color)
            ax2.annotate(f"{w:.1f}s", (t, w), textcoords="offset points", xytext=(0, dy_w),
                         ha="center", fontsize=8.5, fontweight="bold", color=color)

    ax1.axvspan(2, 4.5, color=TEAL_LIGHT, alpha=0.22, label="Optimum bölge (Fiziksel P-çekirdek)")
    ax2.axvspan(2, 4.5, color=TEAL_LIGHT, alpha=0.22)
    ax1.annotate("4,9× düşüş!\n(E-çekirdek bariyeri)", xy=(8, 2.54), xytext=(5.5, 4.2),
                 arrowprops=dict(arrowstyle="->", color=RED, lw=1.6),
                 fontsize=9, fontweight="bold", color=RED)

    ax1.set_title("Üretim Hızı (Decode tok/sn) vs Thread Sayısı")
    ax1.set_xlabel("num_thread")
    ax1.set_ylabel("Token / saniye — Yüksek daha iyi")
    ax1.set_xticks([1, 2, 4, 6, 8])
    ax1.set_ylim(0, 15.5)

    ax2.set_title("Toplam Yanıt Süresi (sn) vs Thread Sayısı")
    ax2.set_xlabel("num_thread")
    ax2.set_ylabel("Süre (saniye) — Düşük daha iyi")
    ax2.set_xticks([1, 2, 4, 6, 8])
    ax2.set_ylim(0, 48)

    for ax in (ax1, ax2):
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    ax1.legend(loc="upper right", fontsize=8.5, frameon=True, facecolor="white")
    fig.suptitle("CPU İş Parçacığı (num_thread) Ölçekleme Analizi (%100 CPU, 4P + 4E Çekirdek)",
                 y=1.03, fontsize=13, fontweight="bold", color=TEAL_DARK)
    fig.tight_layout()
    save(fig, "04_thread_olcekleme.png")


# ------------------------------------------------------------------ 05: RAM & Bağlam Penceresi
def chart_05():
    p4 = D["phase4_context_ram"]
    bge_gb = p4["bge-m3:latest"]["ps"]["size_mb"] / 1000.0
    x = np.arange(len(KEYS))
    w = 0.25

    fig, ax = plt.subplots(figsize=(11.5, 4.8))
    ctxs = [(4096, "num_ctx = 4.096", "#99F6E4"),
            (8192, "num_ctx = 8.192", TEAL),
            (12288, "num_ctx = 12.288 (Varsayılan)", TEAL_DARK)]

    for idx, (ctx, lbl, col) in enumerate(ctxs):
        vals = []
        for k in KEYS:
            row = [r for r in p4[k] if r["num_ctx"] == ctx][0]
            vals.append(row["ollama_size_mb"] / 1000.0 + bge_gb)
        bars = ax.bar(x + (idx - 1) * w, vals, w, label=lbl, color=col, edgecolor="white")
        for r in bars:
            h = r.get_height()
            ax.text(r.get_x() + r.get_width() / 2, h + 0.16, f"{h:.2f}\nGB",
                    ha="center", va="bottom", fontsize=8, fontweight="bold", color=SLATE)

    ax.axhline(8.0, color=AMBER, linestyle="--", linewidth=1.4)
    ax.text(-0.42, 8.18, "8 GB RAM sınırı", color="#92400E", fontsize=8.8, fontweight="bold", ha="left")
    ax.axhline(12.0, color=RED, linestyle="--", linewidth=1.4)
    ax.text(3.38, 12.18, "16 GB sunucuda güvenli üst sınır (~12 GB)", color=RED, fontsize=8.8, fontweight="bold", ha="right")

    # KV-cache fark notu
    ax.annotate("Qwen3 KV-cache:\n+1,30 GB artış!", xy=(2 + w, 9.35), xytext=(1.35, 10.65),
                arrowprops=dict(arrowstyle="->", color=RED, lw=1.4),
                fontsize=9, fontweight="bold", color=RED,
                bbox=dict(boxstyle="round,pad=0.3", fc="#FEF2F2", ec=RED, lw=0.8))

    ax.set_xticks(x)
    ax.set_xticklabels(LABELS, fontsize=10)
    ax.set_ylabel("Toplam Ollama RAM (Sohbet Modeli + bge-m3 1,19 GB)")
    ax.set_title("Bağlam Penceresine Göre Toplam CPU RAM Gereksinimi (%100 CPU, VRAM = 0)",
                 pad=12, color=TEAL_DARK)
    ax.set_ylim(0, 13.6)
    ax.set_axisbelow(True)
    ax.legend(loc="upper left", frameon=True, facecolor="white", fontsize=9)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.tight_layout()
    save(fig, "05_ram_ve_baglam.png")


# ------------------------------------------------------------------ 06: bge-m3 CPU vs GPU & 50K RAG Ölçekleme
def chart_06():
    bge = D["phase6_rag_scale"]["bge_m3"]
    sc = D["phase6_rag_scale"]["rag_search_scale"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.2, 4.7))

    # Sol: bge-m3 CPU vs GPU (296 belge indeksleme süresi & sorgu ms)
    cats = ["Tekli Sorgu\n(ms)", "Takip 2'li Sorgu\n(ms)", "296 Belge İndeksleme\n(dakika, ~50.138 parça)"]
    cpu_vals = [bge["cpu"]["single_query_median_ms"], bge["cpu"]["followup_2q_ms"], bge["cpu"]["est_index_296_docs_min"]]
    gpu_vals = [bge["gpu"]["single_query_median_ms"], bge["gpu"]["followup_2q_ms"], bge["gpu"]["est_index_296_docs_min"]]
    x1 = np.arange(len(cats))
    w = 0.35
    b1 = ax1.bar(x1 - w / 2, cpu_vals, w, label="%100 CPU", color=AMBER, edgecolor="white")
    b2 = ax1.bar(x1 + w / 2, gpu_vals, w, label="GPU (Metal)", color=TEAL, edgecolor="white")
    ax1.set_xticks(x1)
    ax1.set_xticklabels(cats, fontsize=9)
    ax1.set_ylabel("ms (sorgu)  /  dakika (296 belge indeksleme)")
    ax1.set_title("bge-m3 Embedding: CPU vs GPU", pad=10)
    ax1.set_ylim(0, 420)
    ax1.set_axisbelow(True)
    units = ["ms", "ms", "dk"]
    for rect, u in zip(b1, units):
        h = rect.get_height()
        ax1.text(rect.get_x() + rect.get_width() / 2, h + 6, f"{h:.0f} {u}", ha="center", va="bottom",
                 fontsize=8.5, fontweight="bold", color="#92400E")
    for rect, cv, u in zip(b2, cpu_vals, units):
        h = rect.get_height()
        ax1.text(rect.get_x() + rect.get_width() / 2, h + 6, f"{h:.0f} {u}\n({cv/h:.1f}×)",
                 ha="center", va="bottom", fontsize=8, fontweight="bold", color=TEAL_DARK)
    ax1.legend(loc="upper left", frameon=True, facecolor="white", fontsize=9)

    # Sağ: RAG Hibrit Arama (5 -> 50.000 parça, CPU)
    x2 = np.arange(len(sc))
    xlbl = [f"{r['chunks']:,}\nparça".replace(",", ".") for r in sc]
    vec_ms = [r["vec_search_median_ms"] for r in sc]
    bm25_ms = [r["bm25_median_ms"] for r in sc]
    j_mb = [r["json_size_mb"] for r in sc]

    ax2.bar(x2, vec_ms, 0.48, label="Vektör Arama (NumPy CPU)", color=TEAL)
    ax2.bar(x2, bm25_ms, 0.48, bottom=vec_ms, label="Türkçe BM25 (Python CPU)", color=BLUE)
    ax2.set_xticks(x2)
    ax2.set_xticklabels(xlbl, fontsize=9.5)
    ax2.set_ylabel("Sorgu Arama Süresi (ms) — Saf CPU")
    ax2.set_title("Büyük Arşiv Ölçekleme (5 → 50.000 Parça, Saf CPU)", pad=10)
    ax2.set_ylim(0, 86)
    ax2.set_axisbelow(True)
    for i, (v, b, mb) in enumerate(zip(vec_ms, bm25_ms, j_mb)):
        tot = v + b
        ax2.text(i, tot + 1.8, f"{tot:.1f} ms\n(JSON: {mb:.0f} MB)" if mb >= 1 else f"{tot:.2f} ms\n(<0,1 MB)",
                 ha="center", va="bottom", fontsize=8.5, fontweight="bold", color=SLATE)
    ax2.legend(loc="upper left", frameon=True, facecolor="white", fontsize=9)

    for ax in (ax1, ax2):
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    fig.suptitle("Embedding (bge-m3) ve 296 Belgelik (~50.000 Parça) Kurumsal RAG Ölçekleme",
                 y=1.03, fontsize=13, fontweight="bold", color=TEAL_DARK)
    fig.tight_layout()
    save(fig, "06_bge_m3_ve_rag_olcek.png")


# ------------------------------------------------------------------ 07: Eşzamanlılık & Kapasite
def chart_07():
    p7 = D["phase7_concurrency"]
    p5 = D["phase5_e2e_rag"]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.8, 4.6))

    # Sol: 1 / 2 / 4 paralel istek maks yanıt süresi
    concs = [1, 2, 4]
    for model, lbl, col, mk in [
        ("gemma4:e4b-it-qat", "Gemma 4 E4B (CPU)", TEAL, "o"),
        ("bilge-9b-kivilcim:latest", "Bilge 9B (CPU)", BLUE, "s"),
    ]:
        rows = p7[model]
        wmax = [r["wall_max_s"] for r in rows]
        tmax = [r["ttft_max_s"] for r in rows]
        ax1.plot(concs, wmax, marker=mk, lw=2.4, ms=8, color=col, label=f"{lbl} — Maks. Yanıt")
        ax1.plot(concs, tmax, marker=mk, lw=1.7, ms=6, ls="--", color=col, alpha=0.7, label=f"{lbl} — Maks. TTFT")
        for c, v in zip(concs, wmax):
            ax1.annotate(f"{v:.1f}s", (c, v), textcoords="offset points", xytext=(0, 7),
                         ha="center", fontsize=8.5, fontweight="bold", color=col)

    ax1.set_title("Eşzamanlı İstek Kuyruklanması (Kısa Sorgu, CPU)")
    ax1.set_xlabel("Aynı Anda Gönderilen İstek Sayısı")
    ax1.set_ylabel("Süre (saniye)")
    ax1.set_xticks(concs)
    ax1.set_ylim(0, 24)
    ax1.legend(loc="upper left", fontsize=8.2, frameon=True, facecolor="white")

    # Sağ: Saatlik gerçek RAG soru kapasitesi (Verify Yok vs Verify Var)
    x = np.arange(len(KEYS))
    w = 0.36
    qph_nv = [3600.0 / p5[k]["summary"]["doc_avg_total_no_verify_s"] for k in KEYS]
    qph_v = [3600.0 / p5[k]["summary"]["doc_avg_total_with_verify_s"] for k in KEYS]
    b1 = ax2.bar(x - w / 2, qph_nv, w, label="Kod Doğrulamalı (LLM Verify Kapalı)", color=TEAL, edgecolor="white")
    b2 = ax2.bar(x + w / 2, qph_v, w, label="Tam Doğrulamalı (LLM Verify Açık)", color=AMBER, edgecolor="white")
    ax2.set_xticks(x)
    ax2.set_xticklabels(LABELS, fontsize=9)
    ax2.set_ylabel("Soru / Saat (Tek CPU Sunucu)")
    ax2.set_title("Gerçek RAG Saatlik Kapasite Kestirimi (%100 CPU)")
    ax2.set_ylim(0, max(qph_nv) * 1.18)
    ax2.set_axisbelow(True)
    for r in b1:
        h = r.get_height()
        ax2.text(r.get_x() + r.get_width() / 2, h + 12, f"{h:.0f}", ha="center", va="bottom",
                 fontsize=8.5, fontweight="bold", color=TEAL_DARK)
    for r in b2:
        h = r.get_height()
        ax2.text(r.get_x() + r.get_width() / 2, h + 12, f"{h:.0f}", ha="center", va="bottom",
                 fontsize=8.5, fontweight="bold", color="#92400E")
    ax2.legend(loc="upper right", fontsize=8.5, frameon=True, facecolor="white")

    for ax in (ax1, ax2):
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    fig.suptitle("Eşzamanlı Kullanım Stres Testi ve Saatlik Kapasite Projeksiyonu (%100 CPU)",
                 y=1.03, fontsize=13, fontweight="bold", color=TEAL_DARK)
    fig.tight_layout()
    save(fig, "07_eszamanlilik_kapasite.png")


if __name__ == "__main__":
    chart_01()
    chart_02()
    chart_03()
    chart_04()
    chart_05()
    chart_06()
    chart_07()
    print("Tüm grafikler tamamlandı.")
