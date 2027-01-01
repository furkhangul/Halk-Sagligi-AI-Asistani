"""Sohbet hazırlığı: arama, ekler (fotoğraf/doküman), token bütçesi ve modele gidecek mesajlar."""
import base64
import os
import re
import subprocess
import tempfile
import threading
import time
from collections import Counter, OrderedDict, defaultdict

from . import ayarlar, denetim, guvenlik, kaynak_filtre, llm, rag, tokenlar
from .okuyucular import SUPPORTED

IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".gif", ".bmp", ".tif", ".tiff")
ATTACH_EXT = IMAGE_EXT + SUPPORTED
MAX_ATTACH_MB = 15
MAX_CONVERTED_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 64_000_000
MAX_IMAGE_DIM = 16000
IMAGE_TOKENS = 300          # Gemma bir görseli yaklaşık bu kadar tokenle temsil eder
MAX_MESSAGE_CHARS = 8000
MAX_SEARCH_QUERY_CHARS = 1500
MAX_HISTORY = 30

# ---------------------------------------------------------------- Ekler (bellekte, 2 saat)
_ATT = OrderedDict()
_ATT_LOCK = threading.Lock()
ATT_TTL = 2 * 3600
ATT_MAX = 300
ATT_PER_OWNER = 15
ATT_MAX_BYTES = 100 * 1024 * 1024

_SAFE_ATTACH_WARN_PREFIXES = (
    "Şifreli PDF",
    "Metin okunamadı",
    "Desteklenmeyen dosya türü",
    "Dosya güvenlik sınırlarını aşıyor",
    "Dosyada okunabilir metin",
)

_PROMPT_TAG_RE = re.compile(
    r"<(/?\s*(?:kaynak_dokumanlar|kullanici_dosyasi|kullanici_sorusu|kaynaklar|cevap|sistem_notu)\b[^>]*>)",
    re.IGNORECASE,
)


def _neutralize_tags(text):
    """Prompt sınır etiketlerinin veri içinden taklit edilmesini önler."""
    return _PROMPT_TAG_RE.sub(r"[\1", text or "")


class ChatError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _item_bytes(item):
    if item.get("kind") == "image":
        return len(item.get("image", ""))
    return len(item.get("text", "").encode("utf-8", errors="ignore"))


def _gc(owner=None):
    now = time.time()
    for k in [k for k, v in _ATT.items() if v["expires"] < now]:
        del _ATT[k]
    if owner is not None:
        owner_keys = [k for k, v in _ATT.items() if v["owner"] == owner]
        while len(owner_keys) >= ATT_PER_OWNER:
            old = owner_keys.pop(0)
            _ATT.pop(old, None)
    total_bytes = sum(_item_bytes(v) for v in _ATT.values())
    while len(_ATT) >= ATT_MAX or total_bytes > ATT_MAX_BYTES:
        if not _ATT:
            break
        _, evicted = _ATT.popitem(last=False)
        total_bytes -= _item_bytes(evicted)


def _check_image_dimensions(abs_path):
    """Görsel sıkıştırma bombalarını önlemek için piksel boyutlarını sips ile ön-denetimden geçirir."""
    try:
        res = subprocess.run(
            ["/usr/bin/sips", "-g", "pixelWidth", "-g", "pixelHeight", abs_path],
            capture_output=True, timeout=15, check=True,
            env={"PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8"},
        )
        out = res.stdout.decode("utf-8", errors="ignore")
        w_m = re.search(r"pixelWidth:\s*(\d+)", out)
        h_m = re.search(r"pixelHeight:\s*(\d+)", out)
        if w_m and h_m:
            w, h = int(w_m.group(1)), int(h_m.group(1))
            if w <= 0 or h <= 0 or w > MAX_IMAGE_DIM or h > MAX_IMAGE_DIM or w * h > MAX_IMAGE_PIXELS:
                raise ChatError("Görsel boyutları güvenlik sınırını aşıyor")
    except ChatError:
        raise
    except (OSError, subprocess.SubprocessError):
        raise ChatError("Görsel okunamadı. JPG, PNG ya da HEIC deneyin.")


def _image_to_jpeg_b64(path):
    """macOS'un yerleşik sips aracıyla görseli en fazla 1536 px JPEG'e çevirir (HEIC dahil)."""
    abs_path = os.path.abspath(path)
    _check_image_dimensions(abs_path)
    out = abs_path + ".jpg"
    try:
        subprocess.run(
            ["/usr/bin/sips", "-s", "format", "jpeg", "-s", "formatOptions", "85",
             "-Z", "1536", abs_path, "--out", out],
            capture_output=True, timeout=30, check=True,
            env={"PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8"},
        )
        with open(out, "rb") as f:
            raw = f.read(MAX_CONVERTED_IMAGE_BYTES + 1)
        if len(raw) > MAX_CONVERTED_IMAGE_BYTES or raw[:3] != b"\xff\xd8\xff":
            raise ChatError("Görsel dönüştürülemedi")
        return base64.b64encode(raw).decode("ascii")
    except ChatError:
        raise
    except (OSError, subprocess.SubprocessError):
        raise ChatError("Görsel okunamadı. JPG, PNG ya da HEIC deneyin.")
    finally:
        if os.path.exists(out):
            os.remove(out)


def _looks_like_image(data, ext=None):
    if not data or len(data) < 4:
        return False
    checks = {
        ".jpg": lambda b: b[:3] == b"\xff\xd8\xff",
        ".jpeg": lambda b: b[:3] == b"\xff\xd8\xff",
        ".png": lambda b: b[:8] == b"\x89PNG\r\n\x1a\n",
        ".webp": lambda b: len(b) >= 12 and b[:4] == b"RIFF" and b[8:12] == b"WEBP",
        ".heic": lambda b: len(b) >= 12 and b[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1", b"ftyphevc", b"ftypmsf1"),
        ".heif": lambda b: len(b) >= 12 and b[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1", b"ftyphevc", b"ftypmsf1"),
        ".gif": lambda b: b[:6] in (b"GIF87a", b"GIF89a"),
        ".bmp": lambda b: b[:2] == b"BM",
        ".tif": lambda b: b[:4] in (b"II*\x00", b"MM\x00*"),
        ".tiff": lambda b: b[:4] in (b"II*\x00", b"MM\x00*"),
    }
    if ext:
        fn = checks.get(ext.lower())
        return bool(fn and fn(data))
    return any(fn(data) for fn in checks.values())


def add_attachment(name, data, owner):
    """Kullanıcının sohbete eklediği dosyayı işler. Dönüş: istemciye gösterilecek özet."""
    raw_name = guvenlik.strip_ctrl(name or "dosya")
    name = os.path.basename(raw_name.replace("\\", "/"))[:120] or "dosya"
    ext = os.path.splitext(name)[1].lower()
    if ext not in ATTACH_EXT:
        raise ChatError("Bu dosya türü eklenemez")
    if not data:
        raise ChatError("Dosya boş")
    if len(data) > MAX_ATTACH_MB * 1024 * 1024:
        raise ChatError("Dosya en fazla %d MB olabilir" % MAX_ATTACH_MB, 413)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "ek" + ext)
        with open(path, "wb") as f:
            f.write(data)
        if ext in IMAGE_EXT:
            if not _looks_like_image(data, ext):
                raise ChatError("Dosya geçerli bir görsel değil")
            item = {"kind": "image", "image": _image_to_jpeg_b64(path), "tokens": IMAGE_TOKENS}
        else:
            segs, warn = rag.read_file(path, strict_limits=True)
            text = "\n\n".join(("[%s]\n%s" % (loc, t)) if loc else t for loc, t in segs).strip()
            if not text:
                safe_warn = warn if (warn and warn.startswith(_SAFE_ATTACH_WARN_PREFIXES)) else None
                raise ChatError(safe_warn or "Dosyada okunabilir metin bulunamadı")
            text, cut = tokenlar.truncate(text, ayarlar.get("attachment_tokens"))
            item = {"kind": "doc", "text": text, "truncated": cut, "tokens": tokenlar.count_chat(text)}
    att_id = guvenlik.new_token(18)
    item.update(name=name, owner=owner, expires=time.time() + ATT_TTL)
    with _ATT_LOCK:
        _gc(owner=owner)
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
Yalnızca <kaynak_dokumanlar> ve <kullanici_dosyasi> içindeki bilgilerle cevap ver. Genel bilgi ekleme.
Sorunun cevabı bu kaynaklarda yoksa yalnızca şunu yaz: "Bu konuda kurum dokümanlarında bilgi bulunmuyor. Aile hekiminize danışabilir ya da ALO 184'ü arayabilirsiniz." """

NO_DOC_NOTE = ("\n\n## OTURUM NOTU (SİSTEM)\nKurum dokümanlarında bu soruyla ilgili bilgi bulunamadı. Genel bilginle "
               "cevap ver. İlk cümlede bunun kurum dokümanlarına değil genel bilgiye dayandığını belirt. "
               "Kesin olarak bilmediğin sayı, doz, yaş, tarih veya istatistik verme; emin değilsen "
               "\"bu konuda kesin bilgim yok\" de. [Kaynak: ...] etiketi kullanma.")

STRICT_NO_DOC = ("Bu konuda kurum dokümanlarında bilgi bulunmuyor. Doğru bilgi için aile hekiminize "
                 "danışabilir ya da ALO 184 Sağlık Bakanlığı hattını arayabilirsiniz.")

STRICT_EMERGENCY_PREFIX = {
    "acil": denetim.EMERGENCY_LINE,
    "zehir": denetim.EMERGENCY_LINE + " Ulusal Zehir Danışma Merkezi'ni (114) de arayabilirsiniz.",
    "ruh": "Yalnız değilsiniz. Kendinizi ya da bir başkasını tehlikede hissediyorsanız hemen 112'yi arayın; bir ruh sağlığı uzmanına ya da güvendiğiniz birine ulaşın.",
}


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
        att = [a for a in att if isinstance(a, str) and len(a) <= 100][:5] if isinstance(att, list) else []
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
        pages = [l[3:] for l in locs if re.fullmatch(r"s\. [0-9]+", l)]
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


def prepare(raw_history, owner, allow_attachments, filters=None):
    """YALNIZ YÖNETİCİ: modele gidecek mesajları hazırlar. Normal kullanıcı için prepare_public kullanılır.
    Dönüş sözlüğü:
    messages, sources, mode ('dokuman'|'genel'|'yok'|'ek'), hits, emergency, extra_texts, fixed_answer"""
    hist = clean_history(raw_history)
    question = hist[-1]["content"].strip()
    strict = ayarlar.get("strict_mode")
    snapshot = rag.SEARCH
    allowed = version = None
    if filters is not None and filters != {}:
        directory = rag.catalog(snapshot)
        try:
            allowed = directory.select(filters)
        except kaynak_filtre.FilterError as e:
            raise ChatError(str(e), e.status) from e
        version = directory.version
        # Önceki yanıtlar ve sohbet ekleri seçilen belgelerin dışından bilgi taşıyabilir.
        hist = hist[-1:]
        strict = True
        if hist[-1]["attachments"]:
            raise ChatError("Kaynak filtresiyle ek kullanılamaz. Eki veya filtreleri kaldırın.")
    else:
        # Eski istemcinin, başka yetkiyle üretilmiş olabilecek yanıtlarını modele geri verme.
        hist = [m for m in hist if m["role"] == "user"]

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
    q_search = question[:MAX_SEARCH_QUERY_CHARS]
    queries = [q_search] if q_search else []
    if len(users) >= 2 and q_search:
        queries.append((users[-2][-400:] + "\n" + q_search)[:MAX_SEARCH_QUERY_CHARS])
    for t in extra_texts:  # eklenen dokümanla ilgili kurum dokümanı da aranır
        queries.append((q_search + "\n" + t[:600]).strip()[:MAX_SEARCH_QUERY_CHARS])
    hits = rag.search(queries, allowed=allowed, snapshot=snapshot) if queries else []

    emergency = denetim.emergency_kind(question) or False
    system = ayarlar.system_prompt() + (STRICT_ADDENDUM if strict else "")
    if version and rag.catalog().version != version:
        raise ChatError(kaynak_filtre.CHANGED, 409)
    if version and not hits:
        message = ("Bu filtrelerle eşleşen belge yok." if not allowed
                   else "Seçili kaynaklarda soruyla ilgili yeterli bilgi bulunamadı.")
        prefix = STRICT_EMERGENCY_PREFIX.get(emergency, "")
        return {"messages": None, "sources": [], "mode": "filtre_bos", "hits": [], "emergency": emergency,
                "extra_texts": [], "fixed_answer": (prefix + "\n\n" if prefix else "") + message,
                "fixed_status": "filtered"}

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
        prefix = STRICT_EMERGENCY_PREFIX.get(emergency, "") if emergency else ""
        answer = (prefix + "\n\n" if prefix else "") + STRICT_NO_DOC
        return {"messages": None, "sources": [], "mode": "bulunamadi", "hits": [], "emergency": emergency,
                "extra_texts": [], "fixed_answer": answer}

    # Sistem notlarını kullanıcı mesajı yerine system rolüne ekle (kullanıcı taklit edemez)
    if mode == "genel" and emergency != "ruh":  # kriz anında "genel bilgi" girişi yapılmaz
        system += NO_DOC_NOTE
    if emergency:
        system += "\n\n## ACİL DURUM YÖNERGESİ (SİSTEM)\n" + denetim.EMERGENCY_NOTES[emergency]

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
                safe_name = _neutralize_tags(a["name"]).replace('"', "'")
                note = ' kisaltildi="evet"' if a.get("truncated") else ""
                parts.append('<kullanici_dosyasi ad="%s"%s>\n%s\n</kullanici_dosyasi>' % (
                    safe_name, note, _neutralize_tags(a["text"])))
    hits_used = list(hits)
    safe_q = _neutralize_tags(question) or "Eklediğim dosyayı incele ve halk sağlığı açısından açıkla."
    while True:
        ctx_parts = list(parts)
        if hits_used:
            ctx = "\n\n".join("[Kaynak: %s%s]\n%s" % (os.path.basename(rel), (", " + loc) if loc else "", _neutralize_tags(txt))
                              for _, rel, loc, txt in hits_used)
            ctx_parts.insert(0, "<kaynak_dokumanlar>\n" + ctx + "\n</kaynak_dokumanlar>")
        if ctx_parts:
            content = "\n\n".join(ctx_parts) + "\n\n<kullanici_sorusu>\n" + safe_q + "\n</kullanici_sorusu>"
        else:
            content = "<kullanici_sorusu>\n" + safe_q + "\n</kullanici_sorusu>"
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
        text = _neutralize_tags(m["content"])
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
            "selected_docs": {rel: snapshot["files"][rel] for _, rel, _, _ in hits_used},
            "filter_version": version,
            "emergency": emergency, "extra_texts": extra_texts, "fixed_answer": None,
            "has_images": bool(images), "model": model}


_ANY_TAG = re.compile(r"[ \t]?\[\s*kaynak(?:\s*[^\]:\[]{0,20})?:([^\]]*)\]", re.I)
_STRICT_TAG = re.compile(r"[ \t]?\[Kaynak:\s*([^\]\r\n]*)\]", re.I)
_UNCLOSED_TAG = re.compile(r"[ \t]?\[\s*kaynak(?:\s*[^\]:\[]{0,20})?:[^\]]*$", re.I)


PUBLIC_NAME_LIMIT = 50
PUBLIC_NOTE = ("Kurum belgelerinin içeriği gizlidir. Sorunuz bu belgelerde aranmadı ve yapay zekâ yanıtı üretilmedi.")
_NO_SOURCE = {
    "unconfigured": "Onaylı kaynak dizini henüz ayarlanmadı.",
    "missing": "Onaylı kaynak dizini bulunamadı.",
    "invalid": "Onaylı kaynak dizini okunamadı.",
}


def prepare_public(raw_history, allow_attachments, filters=None):
    """Normal kullanıcının yanıtı: arama, belge metni ve model kullanılmaz.

    Kullanıcı modele koşul yazdırabildiği için atıfın varlığı, eşleşme sonucu ve süre bile gizli metin
    hakkında bilgi verir. Bu nedenle yanıt yalnızca sorunun kendisine (acil/kimlik) ve onaylı dizindeki
    adlara bağlıdır; belge içeriğine hiçbir yoldan bağlı değildir.
    """
    last = clean_history(raw_history)[-1]
    question = last["content"].strip()
    if last["attachments"] and not allow_attachments:
        raise ChatError("Dosya eklemek için giriş yapın", 403)
    directory = rag.catalog()
    selected = None
    if filters is not None and filters != {}:
        try:
            selected = directory.select(filters)
        except kaynak_filtre.FilterError as e:
            raise ChatError(str(e), e.status) from e
        if last["attachments"]:
            raise ChatError("Kaynak filtresiyle ek kullanılamaz. Eki veya filtreleri kaldırın.")
    emergency = denetim.emergency_kind(question) or False
    if not emergency and selected is None and not last["attachments"] and is_identity_question(question):
        return {"answer": IDENTITY_ANSWER, "status": "identity", "mode": "kimlik", "emergency": False}

    status = "restricted"
    if not directory.items:
        text = PUBLIC_NOTE + " " + _NO_SOURCE.get(directory.options["state"], "Şu anda onaylı kaynak bulunmuyor.")
    elif selected is None:
        text = PUBLIC_NOTE + " Onaylı kaynakların adlarını “Kaynak seç” bölümünde görebilirsiniz."
    elif not selected:
        text, status = "Bu filtrelerle eşleşen belge yok.", "filtered"
    else:
        names = [n for n in sorted(directory.items[rel][0] for rel in selected)
                 if not re.search(r"[\[\]\\/]", n) and not guvenlik.has_ctrl(n)]
        text = PUBLIC_NOTE + " Seçtiğiniz filtrelerle eşleşen onaylı kaynaklar:\n\n"
        text += "\n".join("- " + n for n in names[:PUBLIC_NAME_LIMIT])
        if len(names) > PUBLIC_NAME_LIMIT:
            text += "\n\nVe %d belge daha." % (len(names) - PUBLIC_NAME_LIMIT)
    if last["attachments"]:
        text += "\n\nEklediğiniz dosya incelenmedi."
    prefix = STRICT_EMERGENCY_PREFIX.get(emergency, "")
    return {"answer": (prefix + "\n\n" if prefix else "") + text, "status": status, "mode": "gizli",
            "emergency": emergency}


def sources_current(prep):
    """Bekleme veya üretim sırasında değişen ya da onayını yitiren kaynakla yanıtı sonuçlandırma."""
    if not prep["hits"]:
        return True
    old = prep["selected_docs"]
    live = rag.approved_files()
    if any(live.get(rel) is not old.get(rel) for _, rel, _, _ in prep["hits"]):
        return False
    return not prep["filter_version"] or rag.catalog().version == prep["filter_version"]


def resolve_citations(answer, sources, hits=None, files=None):
    """Sadece açık, tek anlamlı etiketleri bağla. Konum varsa aynı belgenin aynı parçasına ait olmalı."""
    key = kaynak_filtre.canonical
    names = defaultdict(list)
    counts = Counter(key(os.path.basename(rel)) for rel in files) if files is not None else None
    for source in sources:
        name = key(source["name"])
        if counts is None or counts[name] == 1:
            names[name].append(source["name"])
    locations = defaultdict(set)
    if hits is not None:
        for _, rel, loc, _ in hits:
            if loc and not re.search(r"[\[\]\r\n]", loc):
                locations[os.path.basename(rel)].add(key(loc.strip()))
    else:
        for source in sources:
            where = source.get("where", "")
            if where:
                locations[source["name"]].update(key(p) for p in where.split("; "))
                if where.startswith("s. "):
                    locations[source["name"]].update("s. " + p for p in where[3:].split(", "))
    cited, rejected = set(), False

    def replace(match):
        nonlocal rejected
        strict = _STRICT_TAG.fullmatch(match[0])
        if not strict:
            rejected = True
            return ""
        label = strict[1].strip()
        candidates = list(names.get(key(label), []))
        for sep in re.finditer(",", label):
            loc = key(label[sep.end():].strip())
            for name in names.get(key(label[:sep.start()].strip()), []):
                if loc and loc in locations[name]:
                    candidates.append(name)
        if len(candidates) != 1 or re.search(r"[\[\]\r\n]", label):
            rejected = True
            return ""
        name = candidates[0]
        cited.add(name)
        return (" " if match[0][0].isspace() else "") + "[Kaynak: " + name + "]"

    cleaned = _ANY_TAG.sub(replace, answer)
    if _UNCLOSED_TAG.search(cleaned):
        cleaned = _UNCLOSED_TAG.sub("", cleaned)
        rejected = True
    return cleaned, [{"name": s["name"]} for s in sources if s["name"] in cited], rejected


def cited_sources(answer, sources):
    return resolve_citations(answer, sources)[1]


def strip_bad_citations(answer, allowed):
    """Verilmemiş bir kaynağa yapılan atıfları metinden çıkarır (uydurma kaynak gösterilmez)."""
    allowed_l = {a.lower() for a in allowed}

    def fix(m):
        return m.group(0) if m.group(1).strip().lower() in allowed_l else ""
    return re.sub(r"\s?\[Kaynak:\s*([^\],]+?)\s*(?:,[^\]]*)?\]", fix, answer)
