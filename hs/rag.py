"""Doküman indeksi ve hibrit arama (anlamsal + BM25).

Parçalar token ile ölçülür (bkz. tokenlar.py). İndeks veri/indeks.json'da tutulur; her dosyadan sonra
kaydedilir, böylece uzun bir indeksleme sırasında bitmiş dokümanlar hemen kullanılabilir.
"""
import base64
import hashlib
import json
import math
import os
import re
import threading
import time
from array import array
from collections import Counter, defaultdict

from . import ayarlar, guvenlik, kaynak_filtre, llm, okuyucular, tokenlar
from .okuyucular import READERS, SUPPORTED

try:
    import numpy as np
except ImportError:  # numpy yoksa saf Python ile aranır (daha yavaş ama çalışır)
    np = None

INDEX_VERSION = 3

# ---------------------------------------------------------------- Okuma
def read_file(path, strict_limits=False):
    return okuyucular.read_file(path, strict_limits=strict_limits)


# ---------------------------------------------------------------- Parçalama (token bazlı)
SENT_SPLIT = re.compile(r"(?<=[.!?…])\s+(?=[\"'(«“]?[A-ZÇĞİÖŞÜ0-9•])")


def _tail(text, n_tokens):
    """Metnin sonundan en fazla n_tokens tokenlik kısmı (kelime sınırından) döndürür."""
    words, out = text.split(" "), []
    for w in reversed(words):
        cand = " ".join([w] + out)
        if tokenlar.count(cand) > n_tokens:
            break
        out.insert(0, w)
    return " ".join(out)


def split_long(unit, size):
    """Bir satır size tokenden uzunsa cümlelere, cümle de uzunsa kelime sınırına göre böler."""
    if tokenlar.count(unit) <= size:
        return [unit]
    out, cur = [], ""
    for s in SENT_SPLIT.split(unit):
        while tokenlar.count(s) > size:
            if cur:
                out.append(cur)
                cur = ""
            head, _ = tokenlar.truncate(s, size)
            if not head.strip():
                head = s[:size * 2]
            out.append(head.strip())
            s = s[len(head):].strip()
        if not s:
            continue
        cand = (cur + " " + s) if cur else s
        if cur and tokenlar.count(cand) > size:
            out.append(cur)
            cur = s
        else:
            cur = cand
    if cur:
        out.append(cur)
    return out


def chunk_segments(segs, size=None, overlap=None):
    """[(konum, metin)] -> [(konum, parça, token_sayısı)].

    Satır/cümle sınırlarına saygılıdır; her parça gerçekten sayılan token sınırını aşmaz.
    Örtüşme: önceki parçanın son satır(lar)ı, sığmıyorsa son satırın sonu sonraki parçaya taşınır."""
    size = size or ayarlar.get("chunk_tokens")
    overlap = ayarlar.get("chunk_overlap_tokens") if overlap is None else overlap
    out = []
    for loc, text in segs:
        text = re.sub(r"[ \t\u00a0]+", " ", text)
        units = []
        for line in text.split("\n"):
            line = line.strip()
            if line:
                units.extend(split_long(line, size))
        chunks, cur = [], []
        for u in units:
            if cur and tokenlar.count("\n".join(cur + [u])) > size:
                chunks.append(cur)
                tail = []
                for x in reversed(cur):
                    if tokenlar.count("\n".join([x] + tail)) > overlap:
                        break
                    tail.insert(0, x)
                if not tail and overlap:
                    piece = _tail(cur[-1], overlap)
                    tail = [piece] if piece else []
                if tail and tokenlar.count("\n".join(tail + [u])) > size:
                    tail = []
                cur = tail
            cur.append(u)
        if cur:
            if chunks and tokenlar.count("\n".join(cur)) < size * 0.2 and \
                    tokenlar.count("\n".join(chunks[-1] + cur)) <= size:
                chunks[-1] = chunks[-1] + [x for x in cur if x not in chunks[-1]]
            else:
                chunks.append(cur)
        for c in chunks:
            text_c = "\n".join(c)
            if len(text_c.strip()) >= 15:
                out.append((loc, text_c, tokenlar.count(text_c)))
    return out


# ---------------------------------------------------------------- BM25 (Türkçe'ye uyarlanmış)
STOP = set("ve veya ile de da mi mı mu mü bir bu şu o için gibi daha çok en ne nasıl hangi kaç "
           "midir mıdır nedir ise ki ama fakat her olan olarak ya the of and".split())


def tr_lower(s):
    return s.replace("I", "ı").replace("İ", "i").lower()


def terms(text):
    # Türkçe ekleri yaklaşık olarak atmak için kelimenin ilk 5 harfi kullanılır (aşıları -> aşıla)
    return [w[:5] for w in re.findall(r"\w+", tr_lower(text)) if w not in STOP and len(w) > 1]


# ---------------------------------------------------------------- İndeks durumu
INDEX = {}  # dosya -> {hash, embed_model, size, added, pages?, warning, chunks:[{loc,text,tokens,vec}]}
INDEX_LOCK = threading.Lock()
SEARCH = {"meta": [], "mat": None, "vecs": [], "post": {}, "lens": [], "avg": 1.0}
STATUS = {"running": False, "file": "", "step": "", "done": 0, "total": 0, "errors": {}}
_JOB = {"pending": False, "force": False}
_JOB_COND = threading.Condition()


def _pack(v):
    return base64.b64encode(array("f", v).tobytes()).decode("ascii")


def _unpack(s):
    a = array("f")
    a.frombytes(base64.b64decode(s))
    return a


def save_index():
    os.makedirs(ayarlar.DATA_DIR, exist_ok=True)
    try:
        if os.path.abspath(ayarlar.DATA_DIR) == os.path.abspath(os.path.join(ayarlar.BASE, "veri")):
            os.chmod(ayarlar.DATA_DIR, 0o700)
    except OSError:
        pass
    with INDEX_LOCK:
        data = {"version": INDEX_VERSION, "files": {
            rel: dict({k: v for k, v in d.items() if k != "_stamp"},
                      chunks=[dict(c, vec=_pack(c["vec"])) for c in d["chunks"]])
            for rel, d in INDEX.items()}}
    tmp = ayarlar.INDEX_FILE + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, ayarlar.INDEX_FILE)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def load_index():
    INDEX.clear()
    if os.path.exists(ayarlar.INDEX_FILE):
        try:
            with open(ayarlar.INDEX_FILE, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {}
        if data.get("version") == INDEX_VERSION:  # eski biçim: dokümanlar yeniden indekslenir
            found = scan_docs()
            for rel, d in data["files"].items():
                path = found.get(rel)
                stamp = _stamp(path) if path else None
                try:
                    if not stamp or file_hash(path) != d["hash"] or stamp != _stamp(path):
                        continue
                except OSError:
                    continue
                d["_stamp"] = stamp
                for c in d["chunks"]:
                    c["vec"] = _unpack(c["vec"])
                INDEX[rel] = d
    refresh_search()


def refresh_search():
    """Bellekteki arama yapılarını (vektör matrisi + BM25) indeksten yeniden kurar."""
    with INDEX_LOCK:
        files = {rel: d for rel, d in sorted(INDEX.items()) if d["chunks"]}
        items = [(rel, c) for rel, d in files.items() for c in d["chunks"]]
    meta = [(rel, c["loc"], c["text"]) for rel, c in items]
    vecs = [c["vec"] for _, c in items]
    post, lens = defaultdict(list), []
    for i, (rel, loc, text) in enumerate(meta):
        tf = Counter(terms(os.path.splitext(os.path.basename(rel))[0] + " " + loc + " " + text))
        lens.append(sum(tf.values()))
        for t, n in tf.items():
            post[t].append((i, n))
    mat = np.array(vecs, dtype=np.float32) if (np is not None and vecs) else None
    # Tek atamayla değiştir: arama yapan iş parçacıkları hiçbir zaman yarım bir durum görmez
    globals()["SEARCH"] = {"files": files, "meta": meta, "mat": mat, "vecs": vecs, "post": dict(post), "lens": lens,
                           "avg": (sum(lens) / len(lens)) if lens else 1.0}


def _stamp(path):
    try:
        st = os.stat(path, follow_symlinks=False)
        return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    except OSError:
        return None


def current_files(snapshot):
    """Silinen veya değişen dosyayı, yeniden indeksleme beklerken de kullanma."""
    if not snapshot["meta"]:
        return {}
    with INDEX_LOCK:
        files = {rel: d for rel, d in snapshot["files"].items() if INDEX.get(rel) is d}
    return {rel: d for rel, d in files.items()
            if d.get("_stamp") and d["_stamp"] == _stamp(os.path.join(ayarlar.DOCS_DIR, rel))}


def catalog(snapshot=None):
    return kaynak_filtre.Catalog(current_files(SEARCH if snapshot is None else snapshot))


def approved_files(snapshot=None):
    """Aramanın tek giriş kapısı: güncel ve onayı, sürümü, dosya özeti geçerli belgeler."""
    files = current_files(SEARCH if snapshot is None else snapshot)
    return {rel: files[rel] for rel in kaynak_filtre.Catalog(files).items}


def has_docs():
    return bool(approved_files())


def _bm25(query, s, indices=None):
    n, post, lens, avg = len(s["meta"]), s["post"], s["lens"], s["avg"]
    if indices is not None:
        n = len(indices)
        avg = sum(lens[i] for i in indices) / n or 1.0
    scores = defaultdict(float)
    for t in set(terms(query)):
        plist = post.get(t)
        if plist and indices is not None:
            plist = [(i, tf) for i, tf in plist if i in indices]
        if not plist:
            continue
        idf = math.log(1 + (n - len(plist) + 0.5) / (len(plist) + 0.5))
        for i, tf in plist:
            scores[i] += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * lens[i] / avg))
    return scores


def search(queries, k=None, *, allowed=None, snapshot=None):
    """Hibrit arama: anlamsal (bge-m3) + anahtar kelime (BM25), Reciprocal Rank Fusion ile birleşir.
    Dönüş: [(benzerlik, dosya, konum, metin)]"""
    s = SEARCH if snapshot is None else snapshot
    meta = s["meta"]
    if not meta:
        return []
    files = approved_files(s)
    selected = set(files) if allowed is None else set(files).intersection(allowed)
    if not selected:
        return []
    # Önce kapsamı daralt. İlk 30, BM25, en iyi skor ve eşikler aynı kümede hesaplanır.
    indices = None
    if len(selected) != len(s["files"]):
        indices = {i for i, (rel, _, _) in enumerate(meta) if rel in selected}
    candidates = range(len(meta)) if indices is None else sorted(indices)
    k = k or ayarlar.get("top_k")
    qv = llm.embed(queries)
    if s["mat"] is not None:
        mat = s["mat"] if indices is None else s["mat"][candidates]
        scores = (mat @ np.array(qv, dtype=np.float32).T).max(axis=1).tolist()
    else:
        scores = [max(sum(a * b for a, b in zip(q, s["vecs"][i])) for q in qv) for i in candidates]
    sims = scores if indices is None else dict(zip(candidates, scores))
    vec_rank = sorted(candidates, key=lambda i: sims[i], reverse=True)[:30]
    kw = _bm25(" ".join(queries), s, indices)
    kw_rank = sorted(kw, key=kw.get, reverse=True)[:30]
    fused = defaultdict(float)
    for r, i in enumerate(vec_rank):
        fused[i] += 1 / (60 + r)
    for r, i in enumerate(kw_rank):
        fused[i] += 1 / (60 + r)
    # Alakasız parçalar modele gitmesin: hem mutlak eşiği geçmeli hem de en iyi sonuca yakın olmalı
    # (anahtar kelimede ilk 5'teyse mutlak eşik biraz gevşer)
    floor, margin = ayarlar.get("min_score"), ayarlar.get("rel_margin")
    best, kw_top = sims[vec_rank[0]], set(kw_rank[:5])
    ok = [i for i in fused if sims[i] >= best - margin
          and (sims[i] >= floor or (i in kw_top and sims[i] >= floor - 0.08))]
    ok.sort(key=lambda i: fused[i], reverse=True)
    live = approved_files(s)
    return [(sims[i], *meta[i]) for i in ok[:k] if meta[i][0] in live]


# ---------------------------------------------------------------- İndeksleme
def scan_docs():
    found = {}
    root_real = os.path.realpath(ayarlar.DOCS_DIR)
    for root, dirs, names in os.walk(ayarlar.DOCS_DIR):
        dirs[:] = [d for d in dirs if not d.startswith(".") and not os.path.islink(os.path.join(root, d))]
        for n in sorted(names):
            if n.startswith((".", "~$")) or n.lower() == "beni_oku.md":
                continue
            if os.path.splitext(n)[1].lower() in SUPPORTED:
                path = os.path.join(root, n)
                if os.path.islink(path):
                    continue
                real_p = os.path.realpath(path)
                if not real_p.startswith(root_real + os.sep):
                    continue
                found[os.path.relpath(path, ayarlar.DOCS_DIR)] = path
    return found


def file_hash(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _config_key():
    """Parçalama ayarları değişirse dokümanlar yeniden indekslenir."""
    return "%s|%s|%s|%s" % (ayarlar.STATIC["embed_model"], ayarlar.get("chunk_tokens"),
                            ayarlar.get("chunk_overlap_tokens"), tokenlar.available())


def build_index(force=False):
    """Yeni/değişen dosyaları indeksler, silinenleri çıkarır. Her dosyadan sonra indeks kullanılabilir."""
    found = scan_docs()
    key = _config_key()
    with INDEX_LOCK:
        if force:
            INDEX.clear()
        for rel in [r for r in INDEX if r not in found]:
            del INDEX[rel]
    todo = []
    for rel, path in found.items():
        stamp = _stamp(path)
        try:
            hsh = file_hash(path)
        except OSError:
            continue
        d = INDEX.get(rel)
        if not stamp or stamp != _stamp(path):
            continue
        if not d or d["hash"] != hsh or d.get("config") != key:
            with INDEX_LOCK:
                INDEX.pop(rel, None)
            todo.append((rel, path, hsh, stamp))
        elif d.get("_stamp") != stamp:
            with INDEX_LOCK:
                INDEX[rel] = dict(d, _stamp=stamp)
    STATUS.update(running=bool(todo), done=0, total=len(todo), file="", step="", errors={})
    refresh_search()
    for n, (rel, path, hsh, stamp) in enumerate(todo):
        STATUS.update(file=rel, step="okunuyor", done=n)
        print("  İndeksleniyor:", rel)
        segs, warn = read_file(path)
        parts = chunk_segments(segs)
        entry = {"hash": hsh, "config": key, "warning": warn, "size": stamp[2],
                 "added": stamp[3] / 1e9, "_stamp": stamp, "chunks": []}
        if path.lower().endswith(".pdf") and segs:
            entry["pages"] = int(segs[-1][0][3:])
        if parts:
            title = os.path.splitext(os.path.basename(rel))[0]

            def prog(a, b):
                STATUS["step"] = "%d/%d parça" % (a, b)
            try:
                # Parçalar belge adı ve konumla birlikte vektöre çevrilir: arama bağlamı daha iyi anlar
                vecs = llm.embed(["Belge: %s%s\n%s" % (title, (" | " + loc) if loc else "", t)
                                  for loc, t, _ in parts], prog)
            except llm.OllamaError as e:
                STATUS["errors"][rel] = "Vektörleme hatası (Ollama açık mı?): %s" % e
                print("  ! Atlandı:", rel, e)
                continue
            entry["chunks"] = [{"loc": loc, "text": t, "tokens": nt, "vec": v}
                               for (loc, t, nt), v in zip(parts, vecs)]
        elif not warn:
            entry["warning"] = "Dosyada okunabilir metin bulunamadı"
        if entry["warning"]:
            print("  !", rel + ":", entry["warning"])
        if stamp != _stamp(path):
            continue
        with INDEX_LOCK:
            INDEX[rel] = entry
        save_index()
        refresh_search()
    save_index()
    STATUS.update(running=False, file="", step="", done=len(todo))
    print("  İndeks hazır: %d dosya, %d parça" % (len(INDEX), sum(len(v["chunks"]) for v in INDEX.values())))


def _worker():
    while True:
        with _JOB_COND:
            while not _JOB["pending"]:
                _JOB_COND.wait()
            force = _JOB["force"]
            _JOB.update(pending=False, force=False)
        try:
            build_index(force)
        except Exception as e:
            print("  ! İndeksleme hatası:", e)
            STATUS.update(running=False)


def start_worker():
    threading.Thread(target=_worker, daemon=True, name="indeksleyici").start()


def request_index(force=False):
    with _JOB_COND:
        _JOB["pending"] = True
        _JOB["force"] = _JOB["force"] or force
        STATUS["running"] = True
        _JOB_COND.notify()


# ---------------------------------------------------------------- Listeleme
def public_docs(directory=None):
    """Dizin yolları ve belge içeriği dahil hiçbir ek alan döndürme."""
    directory = directory or catalog()
    return [{"name": name} for name, _, _ in directory.items.values()]


def admin_docs():
    with INDEX_LOCK:
        items = [{"name": rel, "type": os.path.splitext(rel)[1].lstrip(".").lower(),
                  "chunks": len(d["chunks"]), "tokens": sum(c.get("tokens", 0) for c in d["chunks"]),
                  "pages": d.get("pages"), "warning": d.get("warning"), "size": d.get("size"),
                  "added": d.get("added")} for rel, d in sorted(INDEX.items())]
        known = set(INDEX)
    for rel, err in list(STATUS["errors"].items()):
        if rel not in known:
            items.append({"name": rel, "type": os.path.splitext(rel)[1].lstrip("."), "chunks": 0, "warning": err})
    return items


def doc_chunks(rel):
    with INDEX_LOCK:
        d = INDEX.get(rel)
        if not d:
            return None
        return [{"loc": c["loc"], "text": c["text"], "tokens": c.get("tokens")} for c in d["chunks"]]


def safe_doc_path(name):
    """Dışarıdan gelen dosya adını dokumanlar/ içinde güvenli bir yola çevirir; değilse None."""
    if not isinstance(name, str) or not name or len(name) > 255 or guvenlik.has_ctrl(name):
        return None
    parts = [p for p in name.replace("\\", "/").split("/") if p not in ("", ".", "..")]
    if not parts or any(p.startswith(".") or p.startswith("~$") or len(p) > 200 for p in parts):
        return None
    if parts[-1].lower() == "beni_oku.md" or os.path.splitext(parts[-1])[1].lower() not in SUPPORTED:
        return None
    root = os.path.realpath(ayarlar.DOCS_DIR)
    candidate = os.path.join(root, *parts)
    if os.path.islink(candidate):
        return None
    path = os.path.realpath(candidate)
    return path if path.startswith(root + os.sep) else None
