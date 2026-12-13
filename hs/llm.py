"""Ollama istemcisi."""
import json
import math
import urllib.error
import urllib.request

from . import ayarlar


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


def options():
    """Her istekte aynı seçenekler gönderilir: num_ctx değişirse Ollama modeli yeniden yükler."""
    return {
        "temperature": ayarlar.get("temperature"),
        "top_p": 0.85,
        "top_k": 30,
        "repeat_penalty": 1.05,
        "num_ctx": ayarlar.get("num_ctx"),
        "num_predict": ayarlar.get("answer_tokens"),
    }


def chat_stream(messages):
    return call("/api/chat", {"model": ayarlar.get("chat_model"), "messages": messages, "stream": True,
                              "think": False, "keep_alive": ayarlar.STATIC["keep_alive"],
                              "options": options()}, stream=True)


def chat_json(messages, num_predict=400):
    """Tek seferlik, JSON biçimli, sıcaklığı 0 olan çağrı (doğrulayıcı için)."""
    opts = dict(options(), temperature=0.0, num_predict=num_predict)
    r = call("/api/chat", {"model": ayarlar.get("chat_model"), "messages": messages, "stream": False,
                           "think": False, "format": "json", "keep_alive": ayarlar.STATIC["keep_alive"],
                           "options": opts})
    return r.get("message", {}).get("content", "")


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
    try:
        call("/api/chat", {"model": ayarlar.get("chat_model"), "keep_alive": ayarlar.STATIC["keep_alive"],
                           "messages": [{"role": "system", "content": system_prompt},
                                        {"role": "user", "content": "merhaba"}],
                           "stream": False, "think": False, "options": dict(options(), num_predict=1)})
        embed(["ısınma"])
        print("  Model belleğe yüklendi, hazır.")
    except OllamaError as e:
        print("  Ön yükleme yapılamadı:", e)
