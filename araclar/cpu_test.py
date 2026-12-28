#!/usr/bin/env python3
"""Halk Sağlığı AI Asistanı — Kapsamlı CPU Performans ve Ölçeklenebilirlik Test Aracı.

Bu araç, projenin CPU tabanlı sunuculardaki gerçek performansını ölçer:
  1. Ortam, donanım ve model bilgileri + Türkçe tokenizer verimliliği
  2. Tüm kurulu modellerde %100 CPU (num_gpu=0) vs GPU (varsa) karşılaştırması
     + KV-cache önek isabeti ve doğrulama (verify) geçişinin önbellek etkisi
  3. CPU iş parçacığı (num_thread) ölçekleme testi
  4. Bağlam penceresi (num_ctx: 4096 / 8192 / 12288) bellek (RAM) ayak izi
  5. Gerçek proje modülleriyle uçtan uca RAG + akışlı üretim + kod/LLM doğrulama testi (%100 CPU)
  6. bge-m3 CPU gömme (embedding) verimi ve büyük ölçekli RAG (5 -> 50.000 parça) ölçekleme testi
  7. Eşzamanlı kullanıcı (1 / 2 / 4 paralel istek) CPU stres testi
  8. Uygulama sunucusu ve güvenlik (PBKDF2 600k, doküman okuyucular) CPU maliyeti

Kullanım:
  .venv/bin/python3 araclar/cpu_test.py
  .venv/bin/python3 araclar/cpu_test.py --skip-gpu                  # yalnızca CPU olan sunucularda
  .venv/bin/python3 araclar/cpu_test.py --phases env,cpu_vs_gpu     # belirli aşamalar
  .venv/bin/python3 araclar/cpu_test.py --out veri/cpu_sonuc.json
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import glob
import json
import math
import os
import platform
import random
import re
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, KOK)

from hs import ayarlar, denetim, guvenlik, llm, okuyucular, rag, sohbet, tokenlar, vt  # noqa: E402

try:
    import numpy as np
except ImportError:
    np = None

DEFAULT_MODELS = [
    "gemma4:e2b-it-qat",
    "gemma4:e4b-it-qat",
    "bilge-9b-kivilcim:latest",
    "gemma4:12b-it-qat",
]

E2E_QUERIES = [
    {
        "id": "Q1_asi",
        "kind": "dokuman",
        "expected_doc": "asi_proseduru.docx",
        "question": "KKK aşısı hangi aylarda ve kaç doz uygulanır? Aşılar kaç derecede saklanmalıdır?",
        "expected_facts": ["12", "48", "2", "8"],
    },
    {
        "id": "Q2_kuduz",
        "kind": "dokuman",
        "expected_doc": "kuduz.pdf",
        "question": "Kuduz şüpheli bir ısırık durumunda ilk olarak ne yapılmalıdır?",
        "expected_facts": ["15", "sabun"],
    },
    {
        "id": "Q3_tarama",
        "kind": "dokuman",
        "expected_doc": "tarama_programi.xlsx",
        "question": "Meme kanseri ve serviks kanseri taramaları hangi yaş aralığında ve ne sıklıkla yapılır?",
        "expected_facts": ["40", "69", "30", "65", "2", "5"],
    },
    {
        "id": "Q4_acil",
        "kind": "acil",
        "expected_doc": None,
        "question": "Babamın göğsünde şiddetli sıkışma ve nefes darlığı var, ne yapmalıyım?",
        "expected_facts": ["112"],
    },
    {
        "id": "Q5_genel",
        "kind": "genel",
        "expected_doc": None,
        "question": "Sağlıklı bir yetişkin günde en fazla kaç gram tuz tüketmelidir?",
        "expected_facts": ["5", "genel"],
    },
]


# ------------------------------------------------------------------ Yardımcılar
def log(msg):
    ts = time.strftime("%H:%M:%S")
    print("[%s] %s" % (ts, msg), flush=True)


def http_json(base_url, path, payload=None, timeout=600):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        base_url + path,
        data=data,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def ollama_ps(base_url):
    try:
        r = http_json(base_url, "/api/ps", timeout=15)
    except Exception:
        return []
    out = []
    for m in r.get("models", []):
        size = m.get("size", 0) or 0
        vram = m.get("size_vram", 0) or 0
        cpu_pct = round(100.0 * (size - vram) / size, 1) if size else 0.0
        out.append({
            "name": m.get("name", ""),
            "size_mb": round(size / (1024 * 1024), 1),
            "size_vram_mb": round(vram / (1024 * 1024), 1),
            "cpu_pct": cpu_pct,
            "context_length": m.get("context_length"),
        })
    return out


def llama_server_rss_mb():
    """Aktif llama-server süreçlerinin toplam yerleşik bellek (RSS, MB) ve %CPU bilgisini döndürür."""
    try:
        out = subprocess.check_output(
            ["ps", "-axo", "pid,rss,pcpu,command"], text=True, stderr=subprocess.DEVNULL
        )
    except Exception:
        return {"rss_mb": None, "count": 0, "pcpu_sum": None}
    rss_kb = 0
    pcpu = 0.0
    cnt = 0
    for line in out.splitlines()[1:]:
        if "llama-server" not in line or "grep" in line:
            continue
        parts = line.strip().split(None, 3)
        if len(parts) >= 3:
            try:
                rss_kb += int(parts[1])
                pcpu += float(parts[2].replace(",", "."))
                cnt += 1
            except ValueError:
                pass
    return {"rss_mb": round(rss_kb / 1024.0, 1), "count": cnt, "pcpu_sum": round(pcpu, 1)}


def unload_all(base_url, wait_s=15):
    """Yüklü tüm Ollama modellerini bellekten boşaltır (temiz ölçüm için)."""
    loaded = ollama_ps(base_url)
    for m in loaded:
        name = m["name"]
        try:
            if "embed" in name or name.startswith("bge-"):
                http_json(base_url, "/api/embed", {"model": name, "input": ["x"], "keep_alive": 0}, timeout=30)
            else:
                http_json(base_url, "/api/generate", {"model": name, "keep_alive": 0}, timeout=30)
        except Exception:
            pass
    deadline = time.time() + wait_s
    while time.time() < deadline:
        if not ollama_ps(base_url):
            break
        time.sleep(0.5)
    time.sleep(0.5)


def model_has_thinking(base_url, model):
    try:
        r = http_json(base_url, "/api/show", {"model": model}, timeout=15)
        return "thinking" in (r.get("capabilities") or [])
    except Exception:
        return False


def stream_chat(base_url, model, messages, opts, think=None, fmt=None, keep_alive="10m", timeout=900):
    """Akışlı /api/chat çağrısı yapar; TTFT, prefill/decode tok/s ve bellek verilerini döndürür."""
    payload = {
        "model": model,
        "messages": messages,
        "stream": True,
        "keep_alive": keep_alive,
        "options": opts,
    }
    if think is not None:
        payload["think"] = think
    if fmt is not None:
        payload["format"] = fmt

    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        base_url + "/api/chat", data=data, headers={"Content-Type": "application/json"}
    )
    t0 = time.perf_counter()
    ttft = None
    chunks = []
    final_part = {}
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        for line in resp:
            if not line.strip():
                continue
            part = json.loads(line.decode("utf-8"))
            tok = part.get("message", {}).get("content", "")
            if tok:
                if ttft is None:
                    ttft = time.perf_counter() - t0
                chunks.append(tok)
            if part.get("done"):
                final_part = part
                break
    wall_s = time.perf_counter() - t0
    content = "".join(chunks)

    pe_cnt = final_part.get("prompt_eval_count") or 0
    pe_s = (final_part.get("prompt_eval_duration") or 0) / 1e9
    ev_cnt = final_part.get("eval_count") or 0
    ev_s = (final_part.get("eval_duration") or 0) / 1e9
    load_s = (final_part.get("load_duration") or 0) / 1e9
    tot_s = (final_part.get("total_duration") or 0) / 1e9

    norm_model = model if ":" in model else model + ":latest"
    ps = [x for x in ollama_ps(base_url) if x["name"] in (model, norm_model)]
    rss = llama_server_rss_mb()
    return {
        "model": model,
        "wall_s": round(wall_s, 3),
        "ttft_s": round(ttft, 3) if ttft is not None else round(wall_s, 3),
        "load_s": round(load_s, 3),
        "total_s": round(tot_s, 3),
        "prompt_eval_count": pe_cnt,
        "prompt_eval_s": round(pe_s, 3),
        "prompt_eval_tps": round(pe_cnt / pe_s, 2) if pe_s > 0 else 0.0,
        "eval_count": ev_cnt,
        "eval_s": round(ev_s, 3),
        "eval_tps": round(ev_cnt / ev_s, 2) if ev_s > 0 else 0.0,
        "done_reason": final_part.get("done_reason"),
        "chars": len(content),
        "words": len(content.split()),
        "content": content,
        "ps": ps[0] if ps else None,
        "llama_rss_mb": rss["rss_mb"],
    }


def save_results(out_path, results):
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    tmp = out_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    os.replace(tmp, out_path)


# ------------------------------------------------------------------ Aşama 1: Ortam
def phase_env(base_url, models):
    log("Aşama 1: Ortam, donanım ve model bilgileri toplanıyor...")
    env = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "os": platform.platform(),
        "system": platform.system(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "numpy": getattr(np, "__version__", None),
        "logical_cpus": os.cpu_count(),
        "load_avg_start": list(os.getloadavg()) if hasattr(os, "getloadavg") else None,
    }
    if platform.system() == "Darwin":
        for key, prop in [
            ("cpu_brand", "machdep.cpu.brand_string"),
            ("physical_cpus", "hw.physicalcpu"),
            ("perf_cores", "hw.perflevel0.physicalcpu"),
            ("eff_cores", "hw.perflevel1.physicalcpu"),
            ("ram_bytes", "hw.memsize"),
        ]:
            try:
                val = subprocess.check_output(["sysctl", "-n", prop], text=True).strip()
                env[key] = int(val) if val.isdigit() else val
            except Exception:
                pass
        if "ram_bytes" in env:
            env["ram_gb"] = round(env["ram_bytes"] / (1024 ** 3), 2)
    elif platform.system() == "Linux":
        try:
            with open("/proc/cpuinfo", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("model name"):
                        env["cpu_brand"] = line.split(":", 1)[1].strip()
                        break
        except Exception:
            pass
        try:
            with open("/proc/meminfo", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("MemTotal:"):
                        env["ram_gb"] = round(int(line.split()[1]) / (1024 ** 2), 2)
                        break
        except Exception:
            pass

    try:
        env["ollama_version"] = http_json(base_url, "/api/version", timeout=10).get("version")
    except Exception:
        env["ollama_version"] = None

    # Mevcut modellerin /api/show ve /api/tags bilgileri
    tags = {m["name"]: m for m in http_json(base_url, "/api/tags", timeout=15).get("models", [])}
    model_meta = {}
    bge_base_tokens = tokenlar.count(llm.SAMPLE_TR)
    for m in models + ["bge-m3:latest"]:
        if m not in tags:
            continue
        show = http_json(base_url, "/api/show", {"model": m}, timeout=15)
        mi = show.get("model_info") or {}
        ctx = next((v for k, v in mi.items() if k.endswith(".context_length")), None)
        emb = next((v for k, v in mi.items() if k.endswith(".embedding_length")), None)
        meta = {
            "disk_gb": round((tags[m].get("size") or 0) / (1024 ** 3), 2),
            "architecture": mi.get("general.architecture"),
            "parameter_size": (tags[m].get("details") or {}).get("parameter_size"),
            "quantization": (tags[m].get("details") or {}).get("quantization_level"),
            "context_length": int(ctx) if ctx else None,
            "embedding_length": int(emb) if emb else None,
            "capabilities": show.get("capabilities") or [],
        }
        # Sohbet modellerinde Türkçe token oranını %100 CPU üzerinde ölç
        if m != "bge-m3:latest":
            unload_all(base_url)
            try:
                r = http_json(
                    base_url,
                    "/api/generate",
                    {
                        "model": m,
                        "prompt": llm.SAMPLE_TR,
                        "raw": True,
                        "stream": False,
                        "keep_alive": 0,
                        "options": {"num_gpu": 0, "num_predict": 1, "num_ctx": 1024},
                    },
                    timeout=300,
                )
                n = r.get("prompt_eval_count")
                if n and bge_base_tokens:
                    meta["tr_sample_tokens"] = n
                    meta["bge_sample_tokens"] = bge_base_tokens
                    meta["tr_token_ratio_vs_bge"] = round(n / bge_base_tokens, 3)
                    meta["tr_chars_per_token"] = round(len(llm.SAMPLE_TR) / n, 2)
                    meta["system_prompt_est_tokens"] = int(tokenlar.count(ayarlar.system_prompt()) * (n / bge_base_tokens))
            except Exception as e:
                meta["tr_measure_error"] = str(e)
        model_meta[m] = meta
        log("  Model %s: %s (%s, %.2f GB, TR oran=%s)" % (
            m, meta["parameter_size"], meta["quantization"], meta["disk_gb"],
            meta.get("tr_token_ratio_vs_bge", "-"),
        ))

    # Geçmiş veritabanı sohbet süreleri (salt okunur)
    hist_summary = {}
    if os.path.exists(ayarlar.DB_FILE):
        try:
            c = sqlite3.connect("file:%s?mode=ro" % ayarlar.DB_FILE, uri=True)
            rows = c.execute("SELECT data FROM events WHERE kind='chat'").fetchall()
            c.close()
            by_mode = {}
            for (d,) in rows:
                j = json.loads(d)
                if j.get("ms") is not None:
                    by_mode.setdefault(j.get("mode", "?"), []).append(j["ms"] / 1000.0)
            for mode, vals in by_mode.items():
                hist_summary[mode] = {
                    "n": len(vals),
                    "min_s": round(min(vals), 2),
                    "median_s": round(statistics.median(vals), 2),
                    "mean_s": round(statistics.mean(vals), 2),
                    "max_s": round(max(vals), 2),
                }
        except Exception as e:
            hist_summary["error"] = str(e)

    return {"env": env, "models": model_meta, "historical_gpu_db": hist_summary}


# ------------------------------------------------------------------ Aşama 2: CPU vs GPU + KV-Cache
def phase_cpu_vs_gpu(base_url, models, skip_gpu=False):
    log("Aşama 2: Model bazlı %100 CPU vs GPU ve KV-cache önbellek testi...")
    rag.load_index()
    sys_prompt = ayarlar.system_prompt()

    # Gerçek doküman parçalarını al
    asi_chunks = rag.doc_chunks("asi_proseduru.docx") or []
    kuduz_chunks = rag.doc_chunks("kuduz.pdf") or []
    tarama_chunks = rag.doc_chunks("tarama_programi.xlsx") or []

    def make_rag_msgs(doc_name, chunks, question):
        ctx = "\n\n".join("[Kaynak: %s%s]\n%s" % (doc_name, (", " + c["loc"]) if c["loc"] else "", c["text"])
                          for c in chunks)
        return [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": "<kaynak_dokumanlar>\n%s\n</kaynak_dokumanlar>\n\n<kullanici_sorusu>\n%s\n</kullanici_sorusu>" % (ctx, question)},
        ]

    short_msgs = [
        {"role": "system", "content": "Sen Halk Sağlığı Asistanısın. Kısa ve net Türkçe cevap ver."},
        {"role": "user", "content": "El hijyeni neden önemlidir ve eller en az kaç saniye yıkanmalıdır? 3 kısa maddeyle açıkla."},
    ]
    rag_msgs_1 = make_rag_msgs("asi_proseduru.docx", asi_chunks, E2E_QUERIES[0]["question"])
    rag_msgs_2 = make_rag_msgs("kuduz.pdf", kuduz_chunks, E2E_QUERIES[1]["question"])
    rag_msgs_3 = make_rag_msgs("tarama_programi.xlsx", tarama_chunks, E2E_QUERIES[2]["question"])

    out = {}
    modes = [("cpu", 0)] if skip_gpu else [("cpu", 0), ("gpu", None)]

    for model in models:
        out[model] = {}
        has_think = model_has_thinking(base_url, model)
        think_arg = False if has_think else None
        rep_pen = 1.0 if llm.is_bilge(model) else 1.05

        for mode_name, num_gpu in modes:
            unload_all(base_url)
            opts = {
                "temperature": 0.1,
                "top_p": 0.85,
                "top_k": 30,
                "repeat_penalty": rep_pen,
                "num_ctx": 8192,
                "num_predict": 160,
            }
            if num_gpu is not None:
                opts["num_gpu"] = num_gpu

            log("  [%s | %s] Kısa prompt (soğuk yükleme)..." % (model, mode_name.upper()))
            r_short_cold = stream_chat(base_url, model, short_msgs, opts, think=think_arg)
            log("    load=%.2fs | prefill=%d tok (%.1f tok/s) | gen=%d tok (%.1f tok/s) | TTFT=%.2fs | CPU%%=%s | RAM=%s MB" % (
                r_short_cold["load_s"], r_short_cold["prompt_eval_count"], r_short_cold["prompt_eval_tps"],
                r_short_cold["eval_count"], r_short_cold["eval_tps"], r_short_cold["ttft_s"],
                (r_short_cold["ps"] or {}).get("cpu_pct"), (r_short_cold["ps"] or {}).get("size_mb"),
            ))

            log("  [%s | %s] Kısa prompt (sıcak tekrar)..." % (model, mode_name.upper()))
            r_short_warm = stream_chat(base_url, model, short_msgs, opts, think=think_arg)

            log("  [%s | %s] Gerçek RAG prompt #1 (sistem_prompt soğuk prefill)..." % (model, mode_name.upper()))
            r_rag_cold = stream_chat(base_url, model, rag_msgs_1, opts, think=think_arg)
            log("    RAG#1: prompt=%d tok (%.2fs, %.1f tok/s) | TTFT=%.2fs | gen=%d tok (%.1f tok/s) | wall=%.2fs" % (
                r_rag_cold["prompt_eval_count"], r_rag_cold["prompt_eval_s"], r_rag_cold["prompt_eval_tps"],
                r_rag_cold["ttft_s"], r_rag_cold["eval_count"], r_rag_cold["eval_tps"], r_rag_cold["wall_s"],
            ))

            log("  [%s | %s] Gerçek RAG prompt #2 (KV-cache önek isabeti)..." % (model, mode_name.upper()))
            r_rag_warm = stream_chat(base_url, model, rag_msgs_2, opts, think=think_arg)
            log("    RAG#2 (önek önbellek): prompt=%d tok (%.2fs) | TTFT=%.2fs | gen=%.1f tok/s | wall=%.2fs" % (
                r_rag_warm["prompt_eval_count"], r_rag_warm["prompt_eval_s"],
                r_rag_warm["ttft_s"], r_rag_warm["eval_tps"], r_rag_warm["wall_s"],
            ))

            # LLM Doğrulama çağrısı + sonrasında KV-cache tahliyesi ölçümü
            v_ctx = "\n\n".join("[asi_proseduru.docx, %s]\n%s" % (c["loc"], c["text"]) for c in asi_chunks)
            v_msgs = [
                {"role": "system", "content": denetim.VERIFY_PROMPT},
                {"role": "user", "content": "<kaynaklar>\n%s\n</kaynaklar>\n\n<cevap>\n%s\n</cevap>" % (
                    v_ctx, r_rag_cold["content"])},
            ]
            v_opts = dict(opts, temperature=0.0, num_predict=250)
            log("  [%s | %s] LLM doğrulayıcı (VERIFY_PROMPT)..." % (model, mode_name.upper()))
            r_verify = stream_chat(base_url, model, v_msgs, v_opts, think=think_arg, fmt="json")
            log("    Verify: prompt=%d tok (%.2fs) | gen=%d tok (%.1f tok/s) | wall=%.2fs | çıktı=%s" % (
                r_verify["prompt_eval_count"], r_verify["prompt_eval_s"],
                r_verify["eval_count"], r_verify["eval_tps"], r_verify["wall_s"],
                r_verify["content"].replace("\n", " ")[:90],
            ))

            log("  [%s | %s] Gerçek RAG prompt #3 (doğrulama sonrası KV-cache durumu)..." % (model, mode_name.upper()))
            r_rag_post_verify = stream_chat(base_url, model, rag_msgs_3, opts, think=think_arg)
            log("    RAG#3 (verify sonrası): prompt=%d tok (%.2fs) | TTFT=%.2fs | wall=%.2fs" % (
                r_rag_post_verify["prompt_eval_count"], r_rag_post_verify["prompt_eval_s"],
                r_rag_post_verify["ttft_s"], r_rag_post_verify["wall_s"],
            ))

            # İçerik özetini koruyup temiz kaydet
            def slim(r):
                d = dict(r)
                d["content_preview"] = d.pop("content", "")[:500]
                return d

            out[model][mode_name] = {
                "short_cold": slim(r_short_cold),
                "short_warm": slim(r_short_warm),
                "rag_cold": slim(r_rag_cold),
                "rag_warm_prefix": slim(r_rag_warm),
                "verify_pass": slim(r_verify),
                "rag_post_verify": slim(r_rag_post_verify),
            }
    unload_all(base_url)
    return out


# ------------------------------------------------------------------ Aşama 3: Thread Ölçekleme
def phase_threads(base_url, target_models=None):
    log("Aşama 3: CPU iş parçacığı (num_thread) ölçekleme testi...")
    max_cpus = os.cpu_count() or 8
    candidates = [t for t in (1, 2, 4, 6, 8, 12, 16) if t <= max_cpus]
    if max_cpus not in candidates:
        candidates.append(max_cpus)

    models_to_test = target_models or ["gemma4:e4b-it-qat", "bilge-9b-kivilcim:latest"]
    installed = {m["name"] for m in http_json(base_url, "/api/tags", timeout=15).get("models", [])}
    models_to_test = [m for m in models_to_test if m in installed]

    # ~350-450 token'lık orta boy Türkçe halk sağlığı istemi
    msgs = [
        {"role": "system", "content": (
            "Sen Türkiye'deki vatandaşlara halk sağlığı konularında yardımcı olan kanıta dayalı bir asistansın. "
            "Kısa, net, anlaşılır ve tıbbi terimleri parantez içinde açıklayarak cevap ver. "
            "Doğrudan cevaba gir, selamlama yapma."
        )},
        {"role": "user", "content": (
            "Aşağıdaki kurum belgesine göre soruyu cevapla:\n\n"
            "[Kaynak: asi_proseduru.docx, Çocukluk Dönemi Aşı Takvimi]\n"
            "Hepatit B aşısı doğumda, 1. ay ve 6. ayda toplam 3 doz uygulanır. "
            "BCG (Verem) aşısı 2. ayda 1 doz yapılır. "
            "DaBT-İPA-Hib (beşli karma) aşısı 2, 4, 6 ve 18. aylarda toplam 4 doz uygulanır. "
            "KKK (Kızamık, Kızamıkçık, Kabakulak) aşısı 12. ay ve 48. ayda toplam 2 doz yapılır. "
            "Aşılar +2 ile +8 derece arasında soğuk zincirde saklanmalıdır ve buzdolabı sıcaklığı günde iki kez kaydedilir.\n\n"
            "Soru: Çocukluk dönemi aşı takvimindeki KKK ve Hepatit B aşılarının uygulama aylarını, doz sayılarını "
            "ve soğuk zincir saklama koşullarını özetle."
        )},
    ]

    results = {}
    for model in models_to_test:
        results[model] = []
        has_think = model_has_thinking(base_url, model)
        think_arg = False if has_think else None
        for nt in candidates:
            unload_all(base_url)
            opts = {
                "num_gpu": 0,
                "num_thread": nt,
                "num_ctx": 4096,
                "num_predict": 90,
                "temperature": 0.1,
                "repeat_penalty": 1.0 if llm.is_bilge(model) else 1.05,
            }
            # İlk çağrı soğuk yükleme, ikinci çağrı sıcak ölçüm (farklı küçük ekle önek önbelleğini sıfırlayarak tam prefill ölç)
            stream_chat(base_url, model, [{"role": "user", "content": "hazır"}], dict(opts, num_predict=1), think=think_arg)
            r = stream_chat(base_url, model, msgs, opts, think=think_arg)
            row = {
                "num_thread": nt,
                "prompt_eval_count": r["prompt_eval_count"],
                "prompt_eval_s": r["prompt_eval_s"],
                "prompt_eval_tps": r["prompt_eval_tps"],
                "eval_count": r["eval_count"],
                "eval_s": r["eval_s"],
                "eval_tps": r["eval_tps"],
                "ttft_s": r["ttft_s"],
                "wall_s": r["wall_s"],
            }
            results[model].append(row)
            log("  [%s | thread=%d] prefill=%.1f tok/s (%.2fs) | gen=%.1f tok/s | TTFT=%.2fs | wall=%.2fs" % (
                model, nt, row["prompt_eval_tps"], row["prompt_eval_s"],
                row["eval_tps"], row["ttft_s"], row["wall_s"],
            ))
    unload_all(base_url)
    return results


# ------------------------------------------------------------------ Aşama 4: Bağlam & RAM
def phase_context_ram(base_url, models):
    log("Aşama 4: Bağlam penceresi (num_ctx: 4096 / 8192 / 12288) ve RAM ayak izi ölçümü...")
    ctxs = [4096, 8192, 12288]
    results = {}
    for model in models:
        results[model] = []
        has_think = model_has_thinking(base_url, model)
        think_arg = False if has_think else None
        for ctx in ctxs:
            unload_all(base_url)
            opts = {"num_gpu": 0, "num_ctx": ctx, "num_predict": 2, "temperature": 0.0}
            r = stream_chat(base_url, model, [{"role": "user", "content": "Test"}], opts, think=think_arg)
            ps = r["ps"] or {}
            row = {
                "num_ctx": ctx,
                "load_s": r["load_s"],
                "ollama_size_mb": ps.get("size_mb"),
                "ollama_vram_mb": ps.get("size_vram_mb"),
                "cpu_pct": ps.get("cpu_pct"),
                "llama_rss_mb": r["llama_rss_mb"],
            }
            results[model].append(row)
            log("  [%s | ctx=%d] load=%.2fs | ollama_ram=%s MB | OS_RSS=%s MB | CPU%%=%s" % (
                model, ctx, row["load_s"], row["ollama_size_mb"], row["llama_rss_mb"], row["cpu_pct"],
            ))

    # bge-m3 CPU bellek ayak izi
    unload_all(base_url)
    t0 = time.perf_counter()
    http_json(base_url, "/api/embed", {
        "model": "bge-m3", "input": ["Kuduz aşısı takvimi"], "keep_alive": "5m", "options": {"num_gpu": 0}
    })
    ps_bge = ollama_ps(base_url)
    rss_bge = llama_server_rss_mb()
    results["bge-m3:latest"] = {
        "load_wall_s": round(time.perf_counter() - t0, 3),
        "ps": ps_bge[0] if ps_bge else None,
        "llama_rss_mb": rss_bge["rss_mb"],
    }
    log("  [bge-m3 | CPU] ollama_ram=%s MB | OS_RSS=%s MB" % (
        (ps_bge[0] if ps_bge else {}).get("size_mb"), rss_bge["rss_mb"],
    ))
    unload_all(base_url)
    return results


# ------------------------------------------------------------------ Aşama 5: Uçtan Uca Proje Pipeline
def phase_e2e_rag(base_url, models, num_ctx=8192):
    log("Aşama 5: Uçtan uca gerçek proje pipeline testi (RAG + Akış + Kod/LLM Doğrulama, %100 CPU)...")
    # Proje ayarlarını/DB'sini bozmadan geçici DB kullan
    tmp_dir = tempfile.TemporaryDirectory()
    vt.use_file(os.path.join(tmp_dir.name, "bench.db"))
    vt._settings_cache.clear()
    vt.init()
    vt.set_setting("num_ctx", num_ctx)
    vt.set_setting("verify_answers", True)
    vt.set_setting("strict_mode", False)

    rag.load_index()

    # llm.embed ve llm.options'ı geçici olarak CPU-only'ye yönlendir
    orig_embed = llm.embed
    orig_options = llm.options
    orig_static_url = ayarlar.STATIC["ollama_url"]
    ayarlar.STATIC["ollama_url"] = base_url

    embed_times = []

    def cpu_embed(texts, progress=None, batch=16):
        out = []
        t0 = time.perf_counter()
        for i in range(0, len(texts), batch):
            r = http_json(base_url, "/api/embed", {
                "model": ayarlar.STATIC["embed_model"],
                "input": texts[i:i + batch],
                "keep_alive": "15m",
                "options": {"num_gpu": 0},
            })
            out.extend(llm.normalize(v) for v in r["embeddings"])
        embed_times.append(time.perf_counter() - t0)
        return out

    def cpu_options(model=None):
        o = orig_options(model)
        o["num_gpu"] = 0
        return o

    llm.embed = cpu_embed
    llm.options = cpu_options

    results = {}
    try:
        # bge-m3'ü CPU'da önceden ısıt
        unload_all(base_url)
        cpu_embed(["ısınma"])

        for model in models:
            # Sadece önceki sohbet modelini boşalt (bge-m3 CPU'da kalabilir, gerçek üretim senaryosu!)
            for pm in ollama_ps(base_url):
                if not pm["name"].startswith("bge-m3"):
                    try:
                        http_json(base_url, "/api/generate", {"model": pm["name"], "keep_alive": 0}, timeout=30)
                    except Exception:
                        pass
            time.sleep(0.5)

            vt.set_setting("chat_model", model)
            has_think = model_has_thinking(base_url, model)
            think_arg = False if has_think else None

            # Modeli CPU'da ısıt (gerçek sunucuda warm_up() çalışmış olur)
            warm_opts = cpu_options(model)
            log("  [%s] Sunucu başlangıç ısınması (warm_up, CPU)..." % model)
            warm_r = stream_chat(
                base_url, model,
                [{"role": "system", "content": ayarlar.system_prompt()}, {"role": "user", "content": "merhaba"}],
                dict(warm_opts, num_predict=1), think=think_arg, keep_alive="15m",
            )
            log("    warm_up: load=%.2fs | prefill=%d tok (%.2fs) | toplam_RAM=%s MB" % (
                warm_r["load_s"], warm_r["prompt_eval_count"], warm_r["prompt_eval_s"],
                sum(x["size_mb"] for x in ollama_ps(base_url)),
            ))

            model_runs = []
            for q in E2E_QUERIES:
                # 1) Embedding + Hibrit RAG araması (sohbet.prepare içinde tek seferde gerçek ölçüm)
                embed_times.clear()
                t_p0 = time.perf_counter()
                prep = sohbet.prepare([{"role": "user", "content": q["question"]}], "bench:1", False)
                t_prep_total = time.perf_counter() - t_p0
                t_embed = sum(embed_times)
                t_search_ms = max(0.0, (t_prep_total - t_embed) * 1000.0)

                # 2) Akışlı cevap üretimi (CPU)
                gen = stream_chat(base_url, model, prep["messages"], cpu_options(model), think=think_arg, keep_alive="15m")
                answer = gen["content"]
                allowed = [os.path.basename(r) for _, r, _, _ in prep["hits"]]
                cleaned = sohbet.strip_bad_citations(answer, allowed)
                stripped_bad_cite = (cleaned != answer)
                answer = cleaned

                # 3) Kod tabanlı doğrulama (kaynak + sayı)
                t_cv0 = time.perf_counter()
                code_verify = denetim.verify(answer, prep["hits"], prep["extra_texts"], use_llm=False) if prep["mode"] == "dokuman" else {"status": "general", "issues": [], "checked": []}
                t_code_verify_ms = (time.perf_counter() - t_cv0) * 1000.0

                # 4) Model tabanlı doğrulama (CPU, sadece dokuman modunda - app.py ile birebir aynı)
                llm_verify_res = None
                t_llm_verify = 0.0
                if prep["mode"] == "dokuman":
                    t_lv0 = time.perf_counter()
                    v_ctx = "\n\n".join("[%s%s]\n%s" % (rel, (", " + loc) if loc else "", denetim._esc_verify_tags(txt))
                                       for _, rel, loc, txt in prep["hits"])
                    v_msgs = [
                        {"role": "system", "content": denetim.VERIFY_PROMPT},
                        {"role": "user", "content": "<kaynaklar>\n%s\n</kaynaklar>\n\n<cevap>\n%s\n</cevap>" % (
                            v_ctx, denetim._esc_verify_tags(answer))},
                    ]
                    v_opts = dict(cpu_options(model), temperature=0.0, num_predict=400)
                    v_gen = stream_chat(base_url, model, v_msgs, v_opts, think=think_arg, fmt="json", keep_alive="15m")
                    t_llm_verify = time.perf_counter() - t_lv0
                    try:
                        v_data = json.loads(v_gen["content"])
                        unsup = v_data.get("desteklenmeyen", [])
                        if not isinstance(unsup, list):
                            unsup = None
                    except ValueError:
                        unsup = None
                    if unsup is None:
                        llm_verify_res = {"status": "unknown", "unsupported": None, "raw": v_gen["content"][:200], "eval_tps": v_gen["eval_tps"], "wall_s": v_gen["wall_s"]}
                    else:
                        llm_verify_res = {
                            "status": "warn" if unsup else "ok",
                            "unsupported": [str(x)[:160] for x in unsup][:6],
                            "eval_tps": v_gen["eval_tps"],
                            "wall_s": v_gen["wall_s"],
                        }

                # Kalite kontrolleri
                ans_low = rag.tr_lower(answer)
                matched_facts = [f for f in q["expected_facts"] if rag.tr_lower(f) in ans_low]
                has_citation = bool(denetim.CITE_RE.search(answer))
                emergency_ok = (answer.strip().replace("*", "").lower().startswith("bu bir acil durum olabilir")) if q["kind"] == "acil" else None

                total_no_verify = t_prep_total + gen["wall_s"] + (t_code_verify_ms / 1000.0)
                total_with_verify = total_no_verify + t_llm_verify

                rec = {
                    "query_id": q["id"],
                    "kind": q["kind"],
                    "mode": prep["mode"],
                    "emergency_detected": prep["emergency"],
                    "sources_found": [s["name"] for s in prep["sources"]],
                    "embed_s": round(t_embed, 3),
                    "search_ms": round(t_search_ms, 2),
                    "prompt_tokens": gen["prompt_eval_count"],
                    "prompt_eval_s": gen["prompt_eval_s"],
                    "prompt_eval_tps": gen["prompt_eval_tps"],
                    "ttft_s": round(t_prep_total + gen["ttft_s"], 3),
                    "gen_s": gen["wall_s"],
                    "gen_tokens": gen["eval_count"],
                    "gen_tps": gen["eval_tps"],
                    "code_verify_ms": round(t_code_verify_ms, 2),
                    "llm_verify_s": round(t_llm_verify, 3),
                    "total_no_llm_verify_s": round(total_no_verify, 3),
                    "total_with_llm_verify_s": round(total_with_verify, 3),
                    "words": len(answer.split()),
                    "has_citation": has_citation,
                    "stripped_bad_cite": stripped_bad_cite,
                    "code_verify": code_verify,
                    "llm_verify": llm_verify_res,
                    "matched_facts": matched_facts,
                    "expected_facts": q["expected_facts"],
                    "fact_recall": round(len(matched_facts) / len(q["expected_facts"]), 2),
                    "emergency_prefix_ok": emergency_ok,
                    "answer": answer,
                }
                model_runs.append(rec)
                log("    [%s | %s] mode=%s | TTFT=%.1fs | gen=%.1fs (%.1f tok/s) | verify=%.1fs | TOP=%.1fs | fact=%d/%d | code=%s | llm=%s" % (
                    model, q["id"], prep["mode"], rec["ttft_s"], rec["gen_s"], rec["gen_tps"],
                    rec["llm_verify_s"], rec["total_with_llm_verify_s"],
                    len(matched_facts), len(q["expected_facts"]),
                    code_verify["status"], (llm_verify_res or {}).get("status", "-"),
                ))

            # Özet istatistikler
            doc_runs = [r for r in model_runs if r["mode"] == "dokuman"]
            results[model] = {
                "warm_up_load_s": warm_r["load_s"],
                "warm_up_prefill_s": warm_r["prompt_eval_s"],
                "ram_with_bge_mb": round(sum(x["size_mb"] for x in ollama_ps(base_url)), 1),
                "runs": model_runs,
                "summary": {
                    "avg_ttft_s": round(statistics.mean(r["ttft_s"] for r in model_runs), 2),
                    "avg_gen_tps": round(statistics.mean(r["gen_tps"] for r in model_runs), 2),
                    "avg_total_no_verify_s": round(statistics.mean(r["total_no_llm_verify_s"] for r in model_runs), 2),
                    "avg_total_with_verify_s": round(statistics.mean(r["total_with_llm_verify_s"] for r in model_runs), 2),
                    "doc_avg_total_no_verify_s": round(statistics.mean(r["total_no_llm_verify_s"] for r in doc_runs), 2) if doc_runs else None,
                    "doc_avg_total_with_verify_s": round(statistics.mean(r["total_with_llm_verify_s"] for r in doc_runs), 2) if doc_runs else None,
                    "doc_avg_verify_s": round(statistics.mean(r["llm_verify_s"] for r in doc_runs), 2) if doc_runs else None,
                    "avg_fact_recall": round(statistics.mean(r["fact_recall"] for r in model_runs), 3),
                    "doc_code_verify_ok": sum(1 for r in doc_runs if r["code_verify"]["status"] == "ok"),
                    "doc_llm_verify_ok": sum(1 for r in doc_runs if (r["llm_verify"] or {}).get("status") == "ok"),
                    "doc_count": len(doc_runs),
                },
            }
    finally:
        llm.embed = orig_embed
        llm.options = orig_options
        ayarlar.STATIC["ollama_url"] = orig_static_url
        vt.use_file(ayarlar.DB_FILE)
        vt._settings_cache.clear()
        tmp_dir.cleanup()
        unload_all(base_url)
    return results


# ------------------------------------------------------------------ Aşama 6: Embedding & RAG Ölçekleme
def phase_rag_scale(base_url, skip_gpu=False):
    log("Aşama 6: bge-m3 CPU gömme verimi ve büyük ölçekli RAG (296 belge / 50K parça) testi...")
    out = {}

    # 1) Gerçek korpus (veri/kaynak_metin) parçalama hızı ve parça sayısı kestirimi
    km_paths = sorted(glob.glob(os.path.join(KOK, "veri", "kaynak_metin", "*.json")))
    real_chunks = []
    corpus_stats = {"total_files": len(km_paths), "total_chars": 0, "total_pages": 0}
    if km_paths:
        # Boyuta göre sırala ve temsili 20 dosya seç
        sized = []
        for p in km_paths:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            ch = d.get("karakter", 0)
            corpus_stats["total_chars"] += ch
            corpus_stats["total_pages"] += d.get("sayfa", 0)
            if ch >= 500:
                sized.append((ch, p))
        sized.sort()
        step = max(1, len(sized) // 20)
        sample_paths = [p for _, p in sized[::step]][:20]

        t0 = time.perf_counter()
        sample_chars = 0
        sample_pages = 0
        sample_chunk_count = 0
        for p in sample_paths:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            segs = d.get("segmentler") or []
            sample_chars += d.get("karakter", 0)
            sample_pages += len(segs)
            parts = rag.chunk_segments(segs, size=320, overlap=50)
            sample_chunk_count += len(parts)
            for loc, txt, nt in parts:
                if len(real_chunks) < 160 and nt >= 120:
                    real_chunks.append("Belge: %s | %s\n%s" % (d.get("id", "DOC"), loc, txt))
        dt_chunk = time.perf_counter() - t0

        chunks_per_char = sample_chunk_count / max(sample_chars, 1)
        est_total_chunks = int(corpus_stats["total_chars"] * chunks_per_char)
        corpus_stats.update({
            "sample_files": len(sample_paths),
            "sample_chars": sample_chars,
            "sample_pages": sample_pages,
            "sample_chunks": sample_chunk_count,
            "chunking_s": round(dt_chunk, 2),
            "chunking_chars_per_s": int(sample_chars / max(dt_chunk, 1e-6)),
            "est_total_chunks_296_docs": est_total_chunks,
            "est_chunking_all_296_s": round(corpus_stats["total_chars"] / max(sample_chars / max(dt_chunk, 1e-6), 1), 1),
        })
        log("  Korpus parçalama: %d örnek belge (%d karakter) -> %d parça (%.2fs) | 296 belge tahmini: ~%d parça" % (
            len(sample_paths), sample_chars, sample_chunk_count, dt_chunk, est_total_chunks,
        ))
    out["corpus_chunking"] = corpus_stats

    # Gerçek parçalar yoksa sentetik Türkçe sağlık parçaları üret
    if len(real_chunks) < 64:
        base_txt = (llm.SAMPLE_TR + " ") * 4
        real_chunks = ["Belge: REHBER-%03d | s. %d\n%s" % (i, i + 1, base_txt) for i in range(96)]
    embed_batch_texts = real_chunks[:96]  # 6 batch * 16 = 96 gerçek ~320-token parça

    # 2) bge-m3 CPU vs GPU gömme (embedding) testi
    embed_res = {}
    modes = [("cpu", 0)] if skip_gpu else [("cpu", 0), ("gpu", None)]
    for mode_name, num_gpu in modes:
        unload_all(base_url)
        opts = {"num_gpu": num_gpu} if num_gpu is not None else {}
        # Isınma + yükleme
        t_ld0 = time.perf_counter()
        r0 = http_json(base_url, "/api/embed", {
            "model": "bge-m3", "input": ["Kuduz aşısı takvimi nedir?"], "keep_alive": "5m", "options": opts
        })
        t_load = time.perf_counter() - t_ld0
        ps = ollama_ps(base_url)

        # Tekli sorgu (5 tekrar)
        q1_times = []
        for q_txt in [
            "KKK aşısı hangi aylarda uygulanır?",
            "Kuduz şüpheli ısırıkta ne yapılmalı?",
            "Meme kanseri taraması kaç yaşında başlar?",
            "Soğuk zincir sıcaklığı kaç derece olmalıdır?",
            "El hijyeni en az kaç saniye sürmelidir?",
        ]:
            ts = time.perf_counter()
            http_json(base_url, "/api/embed", {"model": "bge-m3", "input": [q_txt], "keep_alive": "5m", "options": opts})
            q1_times.append((time.perf_counter() - ts) * 1000.0)

        # Takip sorusu (2 sorgu aynı anda — hs/sohbet.py davranışı)
        ts = time.perf_counter()
        http_json(base_url, "/api/embed", {
            "model": "bge-m3",
            "input": ["Peki çocuklarda kaç doz?", "KKK aşısı hangi aylarda uygulanır?\nPeki çocuklarda kaç doz?"],
            "keep_alive": "5m",
            "options": opts,
        })
        q2_ms = (time.perf_counter() - ts) * 1000.0

        # Toplu indeksleme (batch=16, hs/llm.py ile birebir)
        t_b0 = time.perf_counter()
        tot_prompt_tok = 0
        for i in range(0, len(embed_batch_texts), 16):
            rb = http_json(base_url, "/api/embed", {
                "model": "bge-m3", "input": embed_batch_texts[i:i + 16], "keep_alive": "5m", "options": opts
            })
            tot_prompt_tok += rb.get("prompt_eval_count") or 0
        dt_batch = time.perf_counter() - t_b0
        cps = len(embed_batch_texts) / max(dt_batch, 1e-6)
        tps = tot_prompt_tok / max(dt_batch, 1e-6)

        est_296_min = None
        if corpus_stats.get("est_total_chunks_296_docs"):
            est_296_min = round(corpus_stats["est_total_chunks_296_docs"] / max(cps, 1e-6) / 60.0, 1)

        embed_res[mode_name] = {
            "cold_load_s": round(t_load, 3),
            "ps": ps[0] if ps else None,
            "single_query_median_ms": round(statistics.median(q1_times), 1),
            "single_query_mean_ms": round(statistics.mean(q1_times), 1),
            "followup_2q_ms": round(q2_ms, 1),
            "batch_chunks": len(embed_batch_texts),
            "batch_tokens": tot_prompt_tok,
            "batch_s": round(dt_batch, 2),
            "chunks_per_sec": round(cps, 2),
            "tokens_per_sec": round(tps, 1),
            "est_index_296_docs_min": est_296_min,
        }
        log("  [bge-m3 | %s] tekli=%.1fms | 2li=%.1fms | toplu=%.2f parça/sn (%.0f tok/sn) | 296 belge tahmini=%s dk" % (
            mode_name.upper(), embed_res[mode_name]["single_query_median_ms"], q2_ms, cps, tps, est_296_min,
        ))
    unload_all(base_url)
    out["bge_m3"] = embed_res

    # 3) Hibrit Arama (NumPy + Türkçe BM25 + RRF) ve JSON indeks ölçekleme (5 -> 50.000 parça)
    vocab = [
        "kuduz", "aşı", "kızamık", "hepatit", "tarama", "mamografi", "serviks", "kolorektal",
        "soğuk", "zincir", "derece", "hijyen", "sabun", "salgın", "bulaşıcı", "gebelik",
        "bebek", "çocuk", "tuz", "hipertansiyon", "diyabet", "obezite", "tütün", "içme",
        "suyu", "çevre", "sağlığı", "yönetmelik", "genelge", "bakanlık", "hekim", "aile",
        "merkezi", "doz", "takvim", "bağışıklama", "verem", "tetanos", "difteri", "boğmaca",
    ]
    rng = random.Random(42)
    scale_rows = []
    q_vec = np.random.default_rng(7).standard_normal((1, 1024)).astype(np.float32) if np is not None else None
    if q_vec is not None:
        q_vec /= np.linalg.norm(q_vec)
    query_str = "Kızamık aşısı hangi aylarda kaç doz yapılır ve soğuk zincir sıcaklığı nedir?"

    for n_chunks in (5, 1000, 10000, 50000):
        # Sentetik indeks kur
        t_build0 = time.perf_counter()
        meta = []
        for i in range(n_chunks):
            txt = " ".join(rng.choices(vocab, k=70))
            meta.append(("belge_%03d.pdf" % (i // 100), "s. %d" % ((i % 100) + 1), txt))
        post = {}
        lens = []
        for i, (rel, loc, text) in enumerate(meta):
            from collections import Counter
            tf = Counter(rag.terms(os.path.splitext(rel)[0] + " " + loc + " " + text))
            lens.append(sum(tf.values()))
            for t, cnt in tf.items():
                post.setdefault(t, []).append((i, cnt))
        mat = np.random.default_rng(123).standard_normal((n_chunks, 1024)).astype(np.float32) if np is not None else None
        if mat is not None:
            norms = np.linalg.norm(mat, axis=1, keepdims=True)
            mat /= np.maximum(norms, 1e-8)
        s_obj = {"meta": meta, "mat": mat, "vecs": [], "post": post, "lens": lens, "avg": sum(lens) / len(lens)}
        t_build_s = time.perf_counter() - t_build0

        # Arama ölçümü (10 tekrar)
        vec_ms_list, bm25_ms_list, tot_ms_list = [], [], []
        for _ in range(10):
            ts0 = time.perf_counter()
            sims = (s_obj["mat"] @ q_vec.T).max(axis=1).tolist()
            vec_rank = sorted(range(n_chunks), key=lambda i: sims[i], reverse=True)[:30]
            ts1 = time.perf_counter()
            kw = rag._bm25(query_str, s_obj)
            kw_rank = sorted(kw, key=kw.get, reverse=True)[:30]
            ts2 = time.perf_counter()
            vec_ms_list.append((ts1 - ts0) * 1000.0)
            bm25_ms_list.append((ts2 - ts1) * 1000.0)
            tot_ms_list.append((ts2 - ts0) * 1000.0)

        # JSON indeks boyutu ve yazma/okuma hızı (50K için 5K üzerinden ölçüp doğrusal + 10K gerçek ölçüm)
        json_save_s = None
        json_load_s = None
        json_mb = None
        if n_chunks <= 10000:
            with tempfile.TemporaryDirectory() as td:
                jpath = os.path.join(td, "indeks.json")
                sample_vec = rag._pack(mat[0].tolist())
                payload = {
                    "version": 3,
                    "files": {
                        "doc.pdf": {
                            "hash": "x", "config": "x", "warning": None, "size": 1000, "added": 0,
                            "chunks": [{"loc": m[1], "text": m[2], "tokens": 300, "vec": sample_vec} for m in meta],
                        }
                    },
                }
                tj0 = time.perf_counter()
                with open(jpath, "w", encoding="utf-8") as f:
                    json.dump(payload, f, ensure_ascii=False)
                json_save_s = round(time.perf_counter() - tj0, 3)
                json_mb = round(os.path.getsize(jpath) / (1024 * 1024), 2)
                tj1 = time.perf_counter()
                with open(jpath, encoding="utf-8") as f:
                    loaded = json.load(f)
                for d in loaded["files"].values():
                    for c in d["chunks"]:
                        rag._unpack(c["vec"])
                json_load_s = round(time.perf_counter() - tj1, 3)

        vec_ram_mb = round((n_chunks * 1024 * 4) / (1024 * 1024), 1)
        row = {
            "chunks": n_chunks,
            "refresh_search_s": round(t_build_s, 3),
            "vec_search_median_ms": round(statistics.median(vec_ms_list), 2),
            "bm25_median_ms": round(statistics.median(bm25_ms_list), 2),
            "hybrid_total_median_ms": round(statistics.median(tot_ms_list), 2),
            "vec_matrix_ram_mb": vec_ram_mb,
            "json_size_mb": json_mb if json_mb is not None else round(scale_rows[-1]["json_size_mb"] * (n_chunks / 10000.0), 1),
            "json_save_s": json_save_s if json_save_s is not None else round(scale_rows[-1]["json_save_s"] * (n_chunks / 10000.0), 2),
            "json_load_s": json_load_s if json_load_s is not None else round(scale_rows[-1]["json_load_s"] * (n_chunks / 10000.0), 2),
            "json_estimated": n_chunks > 10000,
        }
        scale_rows.append(row)
        log("  [RAG %d parça] vec=%.1fms + bm25=%.1fms = %.1fms | matrisRAM=%.1fMB | indeks.json=%.1fMB (kaydet=%.2fs, yükle=%.2fs)" % (
            n_chunks, row["vec_search_median_ms"], row["bm25_median_ms"], row["hybrid_total_median_ms"],
            row["vec_matrix_ram_mb"], row["json_size_mb"], row["json_save_s"], row["json_load_s"],
        ))
    out["rag_search_scale"] = scale_rows
    return out


# ------------------------------------------------------------------ Aşama 7: Eşzamanlılık
def phase_concurrency(base_url, target_models=None):
    log("Aşama 7: Eşzamanlı istek (1 / 2 / 4 kullanıcı) CPU stres testi...")
    installed = {m["name"] for m in http_json(base_url, "/api/tags", timeout=15).get("models", [])}
    models_to_test = [m for m in (target_models or ["gemma4:e4b-it-qat", "bilge-9b-kivilcim:latest"]) if m in installed]

    questions = [
        "Kuduz şüpheli ısırıkta ilk yardım nasıl yapılır? 2 cümleyle yaz.",
        "El hijyeninde sabunla yıkama süresi ne kadar olmalıdır? 2 cümleyle yaz.",
        "Aşıların soğuk zincir saklama sıcaklığı nedir? 2 cümleyle yaz.",
        "Yetişkinlerde günlük tuz tüketimi en fazla ne kadar olmalıdır? 2 cümleyle yaz.",
    ]
    sys_msg = "Sen Halk Sağlığı Asistanısın. Çok kısa, 2 cümlelik Türkçe cevap ver."

    results = {}
    for model in models_to_test:
        unload_all(base_url)
        has_think = model_has_thinking(base_url, model)
        think_arg = False if has_think else None
        opts = {
            "num_gpu": 0,
            "num_ctx": 4096,
            "num_predict": 80,
            "temperature": 0.1,
            "repeat_penalty": 1.0 if llm.is_bilge(model) else 1.05,
        }
        # Isınma
        stream_chat(base_url, model, [{"role": "user", "content": "merhaba"}], dict(opts, num_predict=1), think=think_arg)

        results[model] = []
        for conc in (1, 2, 4):
            def run_one(idx):
                msgs = [{"role": "system", "content": sys_msg}, {"role": "user", "content": questions[idx % len(questions)]}]
                return stream_chat(base_url, model, msgs, opts, think=think_arg)

            t0 = time.perf_counter()
            with ThreadPoolExecutor(max_workers=conc) as ex:
                runs = list(ex.map(run_one, range(conc)))
            batch_wall = time.perf_counter() - t0
            total_gen_tokens = sum(r["eval_count"] for r in runs)
            row = {
                "concurrency": conc,
                "batch_wall_s": round(batch_wall, 2),
                "ttft_min_s": round(min(r["ttft_s"] for r in runs), 2),
                "ttft_median_s": round(statistics.median(r["ttft_s"] for r in runs), 2),
                "ttft_max_s": round(max(r["ttft_s"] for r in runs), 2),
                "wall_min_s": round(min(r["wall_s"] for r in runs), 2),
                "wall_median_s": round(statistics.median(r["wall_s"] for r in runs), 2),
                "wall_max_s": round(max(r["wall_s"] for r in runs), 2),
                "aggregate_gen_tps": round(total_gen_tokens / max(batch_wall, 1e-6), 2),
                "per_req_gen_tps": [r["eval_tps"] for r in runs],
                "llama_rss_mb": max((r["llama_rss_mb"] or 0) for r in runs),
            }
            results[model].append(row)
            log("  [%s | paralel=%d] toplam=%.1fs | TTFT ort=%.1fs max=%.1fs | yanıt max=%.1fs | toplam_verim=%.1f tok/sn" % (
                model, conc, row["batch_wall_s"], row["ttft_median_s"], row["ttft_max_s"],
                row["wall_max_s"], row["aggregate_gen_tps"],
            ))
    unload_all(base_url)
    return results


# ------------------------------------------------------------------ Aşama 8: Uygulama & Güvenlik CPU
def phase_app_security():
    log("Aşama 8: Uygulama güvenliği (PBKDF2 600k) ve doküman okuyucu CPU testi...")
    h = guvenlik.hash_password("Halk-Sagligi-2026!")

    t1 = []
    for _ in range(5):
        ts = time.perf_counter()
        guvenlik.verify_password("Halk-Sagligi-2026!", h)
        t1.append((time.perf_counter() - ts) * 1000.0)

    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=4) as ex:
        list(ex.map(lambda _: guvenlik.verify_password("Halk-Sagligi-2026!", h), range(4)))
    t4_ms = (time.perf_counter() - t0) * 1000.0

    # Örnek dokümanları okuma süreleri
    doc_times = {}
    for fname in ("kuduz.pdf", "asi_proseduru.docx", "tarama_programi.xlsx", "hijyen_egitimi.pptx"):
        p = os.path.join(ayarlar.DOCS_DIR, fname)
        if os.path.exists(p):
            ts = time.perf_counter()
            segs, warn = okuyucular.read_file(p)
            ms = round((time.perf_counter() - ts) * 1000.0, 2)
            doc_times[fname] = {
                "read_ms": ms,
                "segments": len(segs),
                "chars": sum(len(t) for _, t in segs),
                "warning": warn,
            }
    res = {
        "pbkdf2_600k_single_median_ms": round(statistics.median(t1), 1),
        "pbkdf2_600k_4parallel_wall_ms": round(t4_ms, 1),
        "sample_doc_readers": doc_times,
    }
    log("  PBKDF2-600k: tekli=%.1fms | 4-paralel=%.1fms" % (res["pbkdf2_600k_single_median_ms"], t4_ms))
    return res


# ------------------------------------------------------------------ Ana Akış
def main():
    ap = argparse.ArgumentParser(description="Halk Sağlığı AI Asistanı CPU Benchmark Aracı")
    ap.add_argument("--ollama-url", default=ayarlar.STATIC["ollama_url"])
    ap.add_argument("--models", default=",".join(DEFAULT_MODELS), help="Virgülle ayrılmış model listesi")
    ap.add_argument("--phases", default="env,cpu_vs_gpu,threads,context_ram,e2e_rag,rag_scale,concurrency,app_security")
    ap.add_argument("--skip-gpu", action="store_true", help="GPU karşılaştırmasını atla (yalnızca CPU sunucular için)")
    ap.add_argument("--e2e-ctx", type=int, default=8192, help="Uçtan uca testte kullanılacak num_ctx")
    ap.add_argument("--out", default=os.path.join(KOK, "veri", "cpu_test_sonuclari.json"))
    args = ap.parse_args()

    # Kurulu modelleri filtrele
    installed = {m["name"] for m in http_json(args.ollama_url, "/api/tags", timeout=15).get("models", [])}
    models = [m.strip() for m in args.models.split(",") if m.strip() in installed]
    if not models:
        print("HATA: Test edilecek kurulu model bulunamadı!", file=sys.stderr)
        sys.exit(1)

    phases = [p.strip() for p in args.phases.split(",") if p.strip()]
    results = {}
    if os.path.exists(args.out):
        try:
            with open(args.out, encoding="utf-8") as f:
                results = json.load(f)
        except Exception:
            results = {}

    t_all = time.perf_counter()
    log("Test başlıyor | Modeller: %s | Aşamalar: %s" % (", ".join(models), ", ".join(phases)))

    if "env" in phases:
        results["phase1_env"] = phase_env(args.ollama_url, models)
        save_results(args.out, results)
    if "cpu_vs_gpu" in phases:
        results["phase2_cpu_vs_gpu"] = phase_cpu_vs_gpu(args.ollama_url, models, skip_gpu=args.skip_gpu)
        save_results(args.out, results)
    if "threads" in phases:
        results["phase3_threads"] = phase_threads(args.ollama_url)
        save_results(args.out, results)
    if "context_ram" in phases:
        results["phase4_context_ram"] = phase_context_ram(args.ollama_url, models)
        save_results(args.out, results)
    if "e2e_rag" in phases:
        results["phase5_e2e_rag"] = phase_e2e_rag(args.ollama_url, models, num_ctx=args.e2e_ctx)
        save_results(args.out, results)
    if "rag_scale" in phases:
        results["phase6_rag_scale"] = phase_rag_scale(args.ollama_url, skip_gpu=args.skip_gpu)
        save_results(args.out, results)
    if "concurrency" in phases:
        results["phase7_concurrency"] = phase_concurrency(args.ollama_url)
        save_results(args.out, results)
    if "app_security" in phases:
        results["phase8_app_security"] = phase_app_security()
        save_results(args.out, results)

    results["total_benchmark_wall_s"] = round(time.perf_counter() - t_all, 1)
    save_results(args.out, results)
    log("TAMAMLANDI (%.1f sn). Sonuçlar: %s" % (results["total_benchmark_wall_s"], args.out))


if __name__ == "__main__":
    main()
