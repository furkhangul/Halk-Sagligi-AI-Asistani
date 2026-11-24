#!/usr/bin/env python3
"""Halk Sağlığı LLM: yerel, dokümanlara dayalı (RAG) sohbet uygulaması.

Ollama'yı kullanır. Ek kütüphane gerektirmez; PDF okumak için `pypdf` kuruluysa onu kullanır.
Çalıştırma:  python3 app.py            -> http://localhost:8765
             python3 app.py --reindex  -> dokümanları sıfırdan indeksle
"""
import hashlib
import json
import math
import os
import re
import sys
import threading
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))
DOCS_DIR = os.path.join(BASE, "dokumanlar")
INDEX_FILE = os.path.join(BASE, "veri", "indeks.json")
CONFIG_FILE = os.path.join(BASE, "ayarlar.json")

DEFAULTS = {
    "ollama_url": "http://127.0.0.1:11434",
    "chat_model": "halk-sagligi",
    "embed_model": "bge-m3",
    "port": 8765,
    "chunk_chars": 1200,
    "chunk_overlap": 200,
    "top_k": 5,
    "min_score": 0.45,
    "keep_alive": "60m",  # model bu süre boyunca bellekte kalır (yeniden yükleme beklemesi olmaz)
    "think": False,  # Gemma 4'ün gizli "düşünme" adımı: kapalıyken cevaplar ~3,5 kat hızlı
}


def load_config():
    cfg = dict(DEFAULTS)
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, encoding="utf-8") as f:
            cfg.update(json.load(f))
    return cfg


CFG = load_config()


# ---------------------------------------------------------------- Ollama API
def ollama(path, payload, stream=False):
    req = urllib.request.Request(
        CFG["ollama_url"] + path,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    resp = urllib.request.urlopen(req, timeout=600)
    if stream:
        return resp
    with resp:
        return json.loads(resp.read().decode("utf-8"))


def embed(texts):
    out = []
    for i in range(0, len(texts), 16):
        r = ollama("/api/embed", {"model": CFG["embed_model"], "input": texts[i:i + 16],
                                  "keep_alive": CFG["keep_alive"]})
        out.extend(normalize(v) for v in r["embeddings"])
    return out


def normalize(v):
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


# ---------------------------------------------------------------- Dokümanlar
def read_file(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".txt", ".md"):
        with open(path, encoding="utf-8", errors="ignore") as f:
            return f.read()
    if ext == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            print("  ! PDF atlandı (pypdf kurulu değil, kurulum.command'ı çalıştırın):", path)
            return ""
        reader = PdfReader(path)
        return "\n".join((p.extract_text() or "") for p in reader.pages)
    if ext == ".docx":
        try:
            import docx  # python-docx
        except ImportError:
            print("  ! DOCX atlandı (python-docx kurulu değil):", path)
            return ""
        return "\n".join(p.text for p in docx.Document(path).paragraphs)
    return ""


def chunk(text):
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    size, overlap = CFG["chunk_chars"], CFG["chunk_overlap"]
    paras = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks, cur = [], ""
    for p in paras:
        while len(p) > size:  # çok uzun paragrafı böl
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(p[:size])
            p = p[size - overlap:]
        if len(cur) + len(p) + 2 <= size:
            cur = (cur + "\n\n" + p) if cur else p
        else:
            if cur:
                chunks.append(cur)
            tail = cur[-overlap:] if cur else ""
            cur = (tail + "\n\n" + p) if tail else p
    if cur:
        chunks.append(cur)
    return chunks


def file_hash(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def build_index(force=False):
    os.makedirs(os.path.dirname(INDEX_FILE), exist_ok=True)
    old = {}
    if os.path.exists(INDEX_FILE) and not force:
        with open(INDEX_FILE, encoding="utf-8") as f:
            old = json.load(f).get("files", {})
    files = {}
    for root, _, names in os.walk(DOCS_DIR):
        for n in sorted(names):
            if n.startswith(".") or n.lower() == "beni_oku.md":
                continue
            path = os.path.join(root, n)
            rel = os.path.relpath(path, DOCS_DIR)
            if os.path.splitext(n)[1].lower() not in (".txt", ".md", ".pdf", ".docx"):
                continue
            hsh = file_hash(path)
            if rel in old and old[rel]["hash"] == hsh and old[rel].get("embed_model") == CFG["embed_model"]:
                files[rel] = old[rel]
                continue
            print("  İndeksleniyor:", rel)
            parts = chunk(read_file(path))
            if not parts:
                continue
            vecs = embed(parts)
            files[rel] = {"hash": hsh, "embed_model": CFG["embed_model"],
                          "chunks": [{"text": t, "vec": v} for t, v in zip(parts, vecs)]}
    with open(INDEX_FILE, "w", encoding="utf-8") as f:
        json.dump({"files": files}, f, ensure_ascii=False)
    total = sum(len(v["chunks"]) for v in files.values())
    print("  İndeks hazır: %d dosya, %d parça" % (len(files), total))
    return files


INDEX = {}
INDEX_LOCK = threading.Lock()


def search(query, k):
    with INDEX_LOCK:
        items = [(rel, c) for rel, d in INDEX.items() for c in d["chunks"]]
    if not items:
        return []
    q = embed([query])[0]
    scored = [(sum(a * b for a, b in zip(q, c["vec"])), rel, c["text"]) for rel, c in items]
    scored.sort(key=lambda x: x[0], reverse=True)
    return [s for s in scored[:k] if s[0] >= CFG["min_score"]]


def build_messages(history):
    question = history[-1]["content"]
    hits = search(question, CFG["top_k"])
    msgs = list(history[:-1])
    if hits:
        ctx = "\n\n".join("[Kaynak: %s]\n%s" % (rel, txt) for _, rel, txt in hits)
        content = ("KAYNAK DOKÜMANLAR:\n%s\n\n---\nKULLANICI SORUSU: %s" % (ctx, question))
    else:
        content = question
    msgs.append({"role": "user", "content": content})
    sources = sorted({rel for _, rel, _ in hits})
    return msgs, sources


# ---------------------------------------------------------------- Web arayüzü
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/":
            with open(os.path.join(BASE, "arayuz.html"), encoding="utf-8") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        if self.path == "/api/info":
            with INDEX_LOCK:
                docs = sorted(INDEX.keys())
            return self._send(200, json.dumps({"model": CFG["chat_model"], "docs": docs}),
                              "application/json")
        self._send(404, "yok", "text/plain")

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if self.path == "/api/reindex":
            global INDEX
            files = build_index(force=False)
            with INDEX_LOCK:
                INDEX = files
            return self._send(200, json.dumps({"docs": sorted(files.keys())}), "application/json")
        if self.path != "/api/chat":
            return self._send(404, "yok", "text/plain")
        history = [m for m in body.get("messages", []) if m.get("role") in ("user", "assistant")][-12:]
        if not history:
            return self._send(400, "mesaj yok", "text/plain")
        try:
            msgs, sources = build_messages(history)
            resp = ollama("/api/chat", {"model": CFG["chat_model"], "messages": msgs, "stream": True,
                                        "think": CFG["think"], "keep_alive": CFG["keep_alive"]}, stream=True)
        except Exception as e:  # Ollama kapalı vb.
            return self._send(500, "Ollama'ya ulaşılamadı: %s" % e, "text/plain; charset=utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.end_headers()
        self.wfile.write((json.dumps({"sources": sources}) + "\n").encode("utf-8"))
        self.wfile.flush()
        with resp:  # kullanıcı "Durdur"a basarsa bağlantı kopar; resp kapanınca Ollama da üretimi keser
            try:
                for line in resp:
                    if not line.strip():
                        continue
                    part = json.loads(line)
                    tok = part.get("message", {}).get("content", "")
                    if tok:
                        self.wfile.write((json.dumps({"t": tok}) + "\n").encode("utf-8"))
                        self.wfile.flush()
                    if part.get("done"):
                        break
            except (BrokenPipeError, ConnectionResetError):
                pass


def warm_up():
    """Modeli ve sistem prompt'unu önceden belleğe al; ilk soru beklemeden cevaplansın."""
    try:
        ollama("/api/chat", {"model": CFG["chat_model"], "keep_alive": CFG["keep_alive"],
                             "messages": [{"role": "user", "content": "merhaba"}],
                             "stream": False, "think": CFG["think"], "options": {"num_predict": 1}})
        ollama("/api/embed", {"model": CFG["embed_model"], "input": ["ısınma"],
                              "keep_alive": CFG["keep_alive"]})
        print("  Model belleğe yüklendi, hazır.")
    except Exception as e:
        print("  Ön yükleme yapılamadı:", e)


def main():
    global INDEX
    print("Halk Sağlığı LLM başlatılıyor...")
    try:
        ollama("/api/show", {"model": CFG["chat_model"]})
    except Exception:
        print("\n HATA: Ollama çalışmıyor ya da '%s' modeli yok.\n"
              " Ollama uygulamasını açın ve kurulum.command'ı çalıştırın.\n" % CFG["chat_model"])
        sys.exit(1)
    INDEX = build_index(force="--reindex" in sys.argv)
    threading.Thread(target=warm_up, daemon=True).start()
    url = "http://localhost:%d" % CFG["port"]
    srv = ThreadingHTTPServer(("127.0.0.1", CFG["port"]), Handler)
    print("Hazır:", url, "(kapatmak için Ctrl+C)")
    if "--no-browser" not in sys.argv:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nKapatıldı.")


if __name__ == "__main__":
    main()
