"""Ollama istemcisi."""
import json
import math
import threading
import urllib.error
import urllib.request

from . import ayarlar, tokenlar


class OllamaError(Exception):
    pass


def call(path, payload=None, stream=False, timeout=600, method=None):
    url = ayarlar.STATIC["ollama_url"] + path
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method=method)
    try:
        resp = urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "ignore")[:300]
        raise OllamaError("Ollama hatası (%s): %s" % (e.code, detail))
    except (urllib.error.URLError, OSError) as e:
        raise OllamaError("Ollama'ya ulaşılamadı: %s" % e)
    if stream:
        return resp
    with resp:
        return json.loads(resp.read().decode("utf-8"))


def normalize(v):
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def embed(texts, progress=None, batch=16):
    out = []
    for i in range(0, len(texts), batch):
        r = call("/api/embed", {"model": ayarlar.STATIC["embed_model"], "input": texts[i:i + batch],
                                "keep_alive": ayarlar.STATIC["keep_alive"]})
        out.extend(normalize(v) for v in r["embeddings"])
        if progress:
            progress(len(out), len(texts))
    return out


# ---------------------------------------------------------------- Model bilgisi
_info = {}
_info_lock = threading.Lock()


def model_info(model):
    """Modelin yetenekleri ve eğitildiği bağlam uzunluğu (Ollama /api/show), önbellekli."""
    with _info_lock:
        if model in _info:
            return _info[model]
    try:
        r = call("/api/show", {"model": model}, timeout=10)
    except OllamaError:
        return {"caps": [], "ctx": None}
    ctx = next((v for k, v in (r.get("model_info") or {}).items() if k.endswith(".context_length")), None)
    info = {"caps": r.get("capabilities", []), "ctx": int(ctx) if ctx else None}
    with _info_lock:
        _info[model] = info
    return info


def is_bilge(model):
    return "bilge" in (model or "").lower()


def effective_ctx(model):
    """Panel ayarı, modelin eğitildiği bağlamdan uzunsa modelinkine indirilir (uzun bağlamda kalite düşer)."""
    ctx = ayarlar.get("num_ctx")
    trained = model_info(model)["ctx"]
    return min(ctx, trained) if trained else ctx


def pick_model(has_images=False):
    """Metin soruları cevap modeline gider. Fotoğraf varsa ve cevap modeli göremiyorsa fotoğraf modeline."""
    model = ayarlar.get("chat_model")
    if has_images and "vision" not in model_info(model)["caps"]:
        vm = ayarlar.get("vision_model")
        if vm and "vision" in model_info(vm)["caps"]:
            return vm
    return model


def options(model=None):
    """Her istekte aynı seçenekler gönderilir: num_ctx değişirse Ollama modeli yeniden yükler."""
    model = model or ayarlar.get("chat_model")
    return {
        "temperature": ayarlar.get("temperature"),
        "top_p": 0.85,
        "top_k": 30,
        # Bilge topluluk modelleri 1.0 önerir: daha yüksek değer tablo ve sayı çıktılarını bozabilir
        "repeat_penalty": 1.0 if is_bilge(model) else 1.05,
        "num_ctx": effective_ctx(model),
        "num_predict": ayarlar.get("answer_tokens"),
    }


def _think(model):
    return {"think": False} if "thinking" in model_info(model)["caps"] else {}


def chat_stream(messages, model=None):
    model = model or ayarlar.get("chat_model")
    return call("/api/chat", dict({"model": model, "messages": messages, "stream": True,
                                   "keep_alive": ayarlar.STATIC["keep_alive"], "options": options(model)},
                                  **_think(model)), stream=True)


def chat_json(messages, num_predict=400, model=None):
    """Tek seferlik, JSON biçimli, sıcaklığı 0 olan çağrı (doğrulayıcı için)."""
    model = model or ayarlar.get("chat_model")
    opts = dict(options(model), temperature=0.0, num_predict=num_predict)
    r = call("/api/chat", dict({"model": model, "messages": messages, "stream": False, "format": "json",
                                "keep_alive": ayarlar.STATIC["keep_alive"], "options": opts}, **_think(model)))
    return r.get("message", {}).get("content", "")


# ---------------------------------------------------------------- Türkçe token ölçümü
# Bağlam bütçesi bge-m3 tokenizer'ıyla sayılır; sohbet modelinin tokenizer'ı farklıdır. Örnek bir Türkçe
# metni modele gerçekten saydırıp oranı ölçeriz: Türkçe için eğitilmiş tokenizer (Bilge) daha az token harcar,
# böylece aynı bağlama daha fazla kaynak sığar.
SAMPLE_TR = ("Kızamık, kabakulak ve kızamıkçık aşısı çocukluk döneminde iki doz olarak uygulanır. Aşılama, "
             "toplumda bulaşıcı hastalıkların yayılmasını önlemenin en etkili yollarından biridir. Gebelikte "
             "düzenli kontroller, anne ve bebeğin sağlığını korumak için önemlidir. Sağlıklı bir yetişkinin günlük "
             "tuz tüketimi beş gramı geçmemelidir. Kuduz riskli temastan sonra yara bol su ve sabunla yıkanmalı, "
             "en kısa sürede bir sağlık kuruluşuna başvurulmalıdır. İçme suyunun güvenliği, çevre sağlığının "
             "temel konularındandır.")


def measure_tokens(model):
    """Örnek Türkçe metnin modeldeki gerçek token sayısını ölçer ve tokenlar modülüne bildirir."""
    try:
        r = call("/api/generate", {"model": model, "prompt": SAMPLE_TR, "raw": True, "stream": False,
                                   "keep_alive": ayarlar.STATIC["keep_alive"],
                                   "options": {"num_predict": 1, "num_ctx": 1024}}, timeout=300)
    except OllamaError:
        return None
    n = r.get("prompt_eval_count")
    base = tokenlar.count(SAMPLE_TR)
    if not n or not base:
        return None
    tokenlar.set_model_ratio(model, n / base)
    return {"model_tokens": n, "bge_tokens": base, "chars": len(SAMPLE_TR)}


def models():
    try:
        r = call("/api/tags", timeout=10)
    except OllamaError:
        return []
    out = []
    for m in r.get("models", []):
        name = m.get("name", "")
        if "embed" in name or name.startswith(ayarlar.STATIC["embed_model"]):
            continue
        out.append({"name": name, "size": m.get("size", 0),
                    "params": m.get("details", {}).get("parameter_size", "")})
    return out


def capabilities(model):
    try:
        return call("/api/show", {"model": model}, timeout=10).get("capabilities", [])
    except OllamaError:
        return []


def warm_up(system_prompt):
    model = ayarlar.get("chat_model")
    try:
        measure_tokens(model)
        call("/api/chat", dict({"model": model, "keep_alive": ayarlar.STATIC["keep_alive"],
                                "messages": [{"role": "system", "content": system_prompt},
                                             {"role": "user", "content": "merhaba"}],
                                "stream": False, "options": dict(options(model), num_predict=1)}, **_think(model)))
        embed(["ısınma"])
        print("  Model belleğe yüklendi, hazır.")
    except OllamaError as e:
        print("  Ön yükleme yapılamadı:", e)
