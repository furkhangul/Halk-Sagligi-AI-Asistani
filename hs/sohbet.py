"""Sohbet hazırlığı: arama, ekler (fotoğraf/doküman), token bütçesi ve modele gidecek mesajlar."""
import base64
import os
import re
import subprocess
import tempfile
import threading
import time
from collections import OrderedDict, defaultdict

from . import ayarlar, denetim, guvenlik, llm, rag, tokenlar
from .okuyucular import SUPPORTED

IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".gif", ".bmp", ".tif", ".tiff")
ATTACH_EXT = IMAGE_EXT + SUPPORTED
MAX_ATTACH_MB = 15
IMAGE_TOKENS = 300          # Gemma bir görseli yaklaşık bu kadar tokenle temsil eder
MAX_MESSAGE_CHARS = 8000
MAX_HISTORY = 30

# ---------------------------------------------------------------- Ekler (bellekte, 2 saat)
_ATT = OrderedDict()
_ATT_LOCK = threading.Lock()
ATT_TTL = 2 * 3600
ATT_MAX = 300


class ChatError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _gc():
    now = time.time()
    for k in [k for k, v in _ATT.items() if v["expires"] < now]:
        del _ATT[k]
    while len(_ATT) > ATT_MAX:
        _ATT.popitem(last=False)


def _image_to_jpeg_b64(path):
    """macOS'un yerleşik sips aracıyla görseli en fazla 1536 px JPEG'e çevirir (HEIC dahil)."""
    out = path + ".jpg"
    try:
        subprocess.run(["/usr/bin/sips", "-s", "format", "jpeg", "-s", "formatOptions", "85",
                        "-Z", "1536", path, "--out", out], capture_output=True, timeout=60, check=True)
        with open(out, "rb") as f:
            return base64.b64encode(f.read()).decode("ascii")
    except (OSError, subprocess.SubprocessError):
        raise ChatError("Görsel okunamadı. JPG, PNG ya da HEIC deneyin.")
    finally:
        if os.path.exists(out):
            os.remove(out)


def _looks_like_image(data):
    return (data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" or data[:4] == b"RIFF"
            or data[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1", b"ftyphevc") or data[:3] == b"GIF"
            or data[:2] == b"BM" or data[:4] in (b"II*\x00", b"MM\x00*"))


def add_attachment(name, data, owner):
    """Kullanıcının sohbete eklediği dosyayı işler. Dönüş: istemciye gösterilecek özet."""
    name = os.path.basename((name or "dosya").replace("\\", "/"))[:120]
    ext = os.path.splitext(name)[1].lower()
    if ext not in ATTACH_EXT:
        raise ChatError("Bu dosya türü eklenemez")
    if len(data) > MAX_ATTACH_MB * 1024 * 1024:
        raise ChatError("Dosya en fazla %d MB olabilir" % MAX_ATTACH_MB, 413)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "ek" + ext)
        with open(path, "wb") as f:
            f.write(data)
        if ext in IMAGE_EXT:
            if not _looks_like_image(data):
                raise ChatError("Dosya geçerli bir görsel değil")
            item = {"kind": "image", "image": _image_to_jpeg_b64(path), "tokens": IMAGE_TOKENS}
        else:
            segs, warn = rag.read_file(path)
            text = "\n\n".join(("[%s]\n%s" % (loc, t)) if loc else t for loc, t in segs).strip()
            if not text:
                raise ChatError(warn or "Dosyada okunabilir metin bulunamadı")
            text, cut = tokenlar.truncate(text, ayarlar.get("attachment_tokens"))
            item = {"kind": "doc", "text": text, "truncated": cut, "tokens": tokenlar.count_chat(text)}
    att_id = guvenlik.new_token(12)
    item.update(name=name, owner=owner, expires=time.time() + ATT_TTL)
    with _ATT_LOCK:
        _gc()
        _ATT[att_id] = item
    return {"id": att_id, "name": name, "kind": item["kind"], "truncated": item.get("truncated", False)}


def get_attachment(att_id, owner):
    with _ATT_LOCK:
        a = _ATT.get(att_id) if isinstance(att_id, str) else None
        if a and a["owner"] == owner and a["expires"] > time.time():
            return a
    return None


# ---------------------------------------------------------------- Mesajlar
STRICT_ADDENDUM = """

## KATI MOD AÇIK
Yalnızca KAYNAK DOKÜMANLAR ve kullanıcının eklediği dosyalardaki bilgilerle cevap ver. Genel bilgi ekleme.
Sorunun cevabı bu kaynaklarda yoksa yalnızca şunu yaz: "Bu konuda kurum dokümanlarında bilgi bulunmuyor. Aile hekiminize danışabilir ya da ALO 184'ü arayabilirsiniz." """

NO_DOC_NOTE = ("\n\n(Sistem notu: Kurum dokümanlarında bu soruyla ilgili bilgi bulunamadı. Genel bilginle "
               "cevap ver. İlk cümlede bunun kurum dokümanlarına değil genel bilgiye dayandığını belirt. "
               "Kesin olarak bilmediğin sayı, doz, yaş, tarih veya istatistik verme; emin değilsen "
               "\"bu konuda kesin bilgim yok\" de. [Kaynak: ...] etiketi kullanma.)")

STRICT_NO_DOC = ("Bu konuda kurum dokümanlarında bilgi bulunmuyor. Doğru bilgi için aile hekiminize "
                 "danışabilir ya da ALO 184 Sağlık Bakanlığı hattını arayabilirsiniz.")


def clean_history(raw):
    """İstemciden gelen geçmişi doğrular. Son mesaj kullanıcıya ait olmalı."""
    if not isinstance(raw, list):
        raise ChatError("Geçersiz istek")
    hist = []
    for m in raw[-MAX_HISTORY:]:
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant"):
            continue
        content = m.get("content")
        if not isinstance(content, str):
            continue
        att = m.get("attachments") if m.get("role") == "user" else None
        att = [a for a in att if isinstance(a, str)][:5] if isinstance(att, list) else []
        hist.append({"role": m["role"], "content": content[:MAX_MESSAGE_CHARS], "attachments": att})
    if not hist or hist[-1]["role"] != "user" or not (hist[-1]["content"].strip() or hist[-1]["attachments"]):
        raise ChatError("Mesaj boş")
    return hist


def source_labels(hits):
    grouped = defaultdict(list)
    for _, rel, loc, _ in hits:
        if loc not in grouped[rel]:
            grouped[rel].append(loc)
    labels = []
    for rel in sorted(grouped):
        name = os.path.basename(rel)
        locs = [l for l in grouped[rel] if l]
        pages = [l[3:] for l in locs if l.startswith("s. ")]
        if pages and len(pages) == len(locs):
            labels.append({"name": name, "where": "s. " + ", ".join(sorted(pages, key=int))})
        else:
            labels.append({"name": name, "where": "; ".join(locs[:3])})
    return labels


# Kimlik soruları modele gitmez: hangi model çalışırsa çalışsın aynı, doğru cevap verilir
IDENTITY_RE = re.compile(
    r"(^|\b)(sen|siz)\s+kimsin|kimsiniz\b|\b(adın|ismin|adınız|isminiz)\s+ne|"
    r"hangi\s+(yapay\s+zek[aâ]\s+|dil\s+)?model(i|in|le|e)?\s*(sin|siniz|kullan|ile|misin)|"
    r"hangi\s+modelsin|seni\s+kim\s+(yaptı|geliştirdi|eğitti|üretti|yarattı)|"
    r"(gemma|chatgpt|gpt|llama|qwen|bilge|gemini|claude)\s*(mı|mi|mısın|misin|musun|müsün)\b|"
    r"yapay\s+zek[aâ]\s+mısın|robot\s+musun|kendini\s+tanıt"
)
IDENTITY_ANSWER = ("Ben **Halk Sağlığı Asistanı**'yım: halk sağlığı sorularını kurum dokümanlarına dayanarak, "
                   "kaynağını göstererek cevaplayan bir yapay zekâ asistanıyım. Bu kurum için kuruldum ve "
                   "verileriniz dışarıya gönderilmeden yerel olarak çalışırım.\n\n"
                   "Hekim değilim; muayene, tanı ve tedavinin yerini tutmam. Aşılama, bulaşıcı hastalıklar, "
                   "taramalar, beslenme, anne-çocuk sağlığı ve çevre sağlığı gibi konularda size yardımcı olabilirim.")


def is_identity_question(text):
    t = rag.tr_lower(text or "")
    return len(t) <= 160 and bool(IDENTITY_RE.search(t))


def prepare(raw_history, owner, allow_attachments):
    """Modele gidecek mesajları hazırlar. Dönüş sözlüğü:
    messages, sources, mode ('dokuman'|'genel'|'yok'|'ek'), hits, emergency, extra_texts, fixed_answer"""
    hist = clean_history(raw_history)
    question = hist[-1]["content"].strip()
    strict = ayarlar.get("strict_mode")

    # Ekler: son mesajdakiler her zaman, önceki mesajlardakiler bütçe kalırsa
    att_per_msg = []
    for m in hist:
        items = []
        for att_id in m["attachments"]:
            if not allow_attachments:
                raise ChatError("Dosya eklemek için giriş yapın", 403)
            a = get_attachment(att_id, owner)
            if a:
                items.append(a)
        att_per_msg.append(items)
    last_atts = att_per_msg[-1]
    extra_texts = [a["text"] for a in last_atts if a["kind"] == "doc"]

    # Arama: takip soruları ("peki çocuklarda?") için önceki soruyla birlikte de aranır
    users = [m["content"] for m in hist if m["role"] == "user" and m["content"].strip()]
    queries = [question] if question else []
    if len(users) >= 2 and question:
        queries.append(users[-2][-400:] + "\n" + question)
    for t in extra_texts:  # eklenen dokümanla ilgili kurum dokümanı da aranır
        queries.append((question + "\n" + t[:600]).strip())
    hits = rag.search(queries) if (rag.has_docs() and queries) else []

    emergency = denetim.emergency_kind(question) or False
    system = ayarlar.system_prompt() + (STRICT_ADDENDUM if strict else "")

    if not emergency and not last_atts and is_identity_question(question):
        return {"messages": None, "sources": [], "mode": "kimlik", "hits": [], "emergency": False,
                "extra_texts": [], "fixed_answer": IDENTITY_ANSWER, "fixed_status": "identity"}

    if hits:
        mode = "dokuman"
    elif last_atts:
        mode = "ek"
    elif rag.has_docs():
        mode = "genel"
    else:
        mode = "yok"

    if strict and mode in ("genel", "yok"):
        answer = (denetim.EMERGENCY_LINE + "\n\n" if emergency else "") + STRICT_NO_DOC
        return {"messages": None, "sources": [], "mode": "bulunamadi", "hits": [], "emergency": emergency,
                "extra_texts": [], "fixed_answer": answer}

    # Model: fotoğraf eklendiyse ve cevap modeli göremiyorsa fotoğraf modeli
    model = llm.pick_model(has_images=any(a["kind"] == "image" for a in last_atts))
    cc = lambda t: tokenlar.count_chat(t, model)  # noqa: E731

    # Token bütçesi: bağlam = sistem + geçmiş + kaynaklar + ekler + soru + cevap payı
    budget = llm.effective_ctx(model) - ayarlar.get("answer_tokens") - 200
    budget -= cc(system)

    parts = []
    if last_atts:
        for a in last_atts:
            if a["kind"] == "doc":
                parts.append("KULLANICININ EKLEDİĞİ DOSYA (%s)%s:\n%s" % (
                    a["name"], " [uzun olduğu için kısaltıldı]" if a.get("truncated") else "", a["text"]))
    hits_used = list(hits)
    while True:
        ctx_parts = list(parts)
        if hits_used:
            ctx = "\n\n".join("[Kaynak: %s%s]\n%s" % (os.path.basename(rel), (", " + loc) if loc else "", txt)
                              for _, rel, loc, txt in hits_used)
            ctx_parts.insert(0, "KAYNAK DOKÜMANLAR:\n" + ctx)
        q_text = question or "Eklediğim dosyayı incele ve halk sağlığı açısından açıkla."
        if ctx_parts:
            content = "\n\n---\n".join(ctx_parts) + "\n\n---\nKULLANICI SORUSU: " + q_text
        else:
            content = q_text
        if mode == "genel" and emergency != "ruh":  # kriz anında "genel bilgi" girişi yapılmaz
            content += NO_DOC_NOTE
        if emergency:
            content += "\n\n(Sistem notu: %s)" % denetim.EMERGENCY_NOTES[emergency]
        need = cc(content) + sum(a["tokens"] for a in last_atts if a["kind"] == "image")
        if need <= budget or len(hits_used) <= 1:
            break
        hits_used = hits_used[:-1]  # sığmıyorsa en zayıf kaynağı çıkar
    if need > budget:
        raise ChatError("Mesaj ve eklenen dosyalar çok uzun. Lütfen kısaltın.", 413)
    budget -= need

    last = {"role": "user", "content": content}
    images = [a["image"] for a in last_atts if a["kind"] == "image"]
    if images:
        last["images"] = images

    # Geçmiş: en yeniden eskiye, bütçe bitene kadar
    older = []
    for m, atts in zip(reversed(hist[:-1]), reversed(att_per_msg[:-1])):
        text = m["content"]
        if m["role"] == "user":
            names = [a["name"] for a in atts]
            if names:
                text += "\n(Bu mesaja eklenen dosya: %s)" % ", ".join(names)
        n = cc(text)
        if n > budget:
            break
        budget -= n
        older.insert(0, {"role": m["role"], "content": text})
    messages = [{"role": "system", "content": system}] + older + [last]
    return {"messages": messages, "sources": source_labels(hits_used), "mode": mode, "hits": hits_used,
            "emergency": emergency, "extra_texts": extra_texts, "fixed_answer": None,
            "has_images": bool(images), "model": model}


def cited_sources(answer, sources):
    """Cevapta atıf yapılan kaynakları döndürür; hiç atıf yoksa hepsini."""
    low = answer.lower()
    cited = [s for s in sources if s["name"].lower() in low]
    return cited or sources


def strip_bad_citations(answer, allowed):
    """Verilmemiş bir kaynağa yapılan atıfları metinden çıkarır (uydurma kaynak gösterilmez)."""
    allowed_l = {a.lower() for a in allowed}

    def fix(m):
        return m.group(0) if m.group(1).strip().lower() in allowed_l else ""
    return re.sub(r"\s?\[Kaynak:\s*([^\],]+?)\s*(?:,[^\]]*)?\]", fix, answer)
