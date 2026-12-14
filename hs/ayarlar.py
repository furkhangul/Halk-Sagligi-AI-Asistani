"""Ayarlar.

İki katman vardır:
  * ayarlar.json  : sunucu başlarken okunan sabit ayarlar (port, Ollama adresi, embedding modeli)
  * veritabanı    : admin panelinden değiştirilen ayarlar (model, eşikler, e-posta, Google girişi...)
"""
import json
import os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS_DIR = os.path.join(BASE, "dokumanlar")
DATA_DIR = os.path.join(BASE, "veri")
WEB_DIR = os.path.join(BASE, "web")
INDEX_FILE = os.path.join(DATA_DIR, "indeks.json")
DB_FILE = os.path.join(DATA_DIR, "sistem.db")
PROMPT_FILE = os.path.join(BASE, "sistem_prompt.txt")
TOKENIZER_FILE = os.path.join(DATA_DIR, "tokenizer", "bge-m3.json")

STATIC_DEFAULTS = {
    "ollama_url": "http://127.0.0.1:11434",
    "embed_model": "bge-m3",
    "host": "127.0.0.1",  # İnternete Cloudflare Tunnel ile açılır; doğrudan dışarı dinlemeye gerek yok
    "port": 8765,
    "keep_alive": "60m",
    "max_upload_mb": 300,
}

# Admin panelinden değiştirilebilen ayarlar ve varsayılanları
PANEL_DEFAULTS = {
    "chat_model": "gemma4:12b-it-qat",
    "vision_model": "gemma4:12b-it-qat",  # cevap modeli fotoğraf okuyamıyorsa fotoğraflı sorular buna gider
    "strict_mode": False,        # True: dokümanda olmayan sorulara genel bilgiyle cevap verilmez
    "verify_answers": True,      # cevap bittikten sonra ikinci bir model geçişiyle kaynaklarla karşılaştır
    "top_k": 5,
    "min_score": 0.45,
    "rel_margin": 0.10,
    "chunk_tokens": 320,
    "chunk_overlap_tokens": 50,
    "num_ctx": 12288,
    "answer_tokens": 1200,
    "attachment_tokens": 3500,
    "temperature": 0.1,
    "guest_enabled": True,
    "guest_attachments": False,
    "login_notify": True,
    "public_url": "http://localhost:8765",
    "smtp_host": "smtp.gmail.com",
    "smtp_port": 465,
    "smtp_user": "",
    "smtp_password": "",
    "smtp_from_name": "Halk Sağlığı Asistanı",
    "google_client_id": "",
    "google_client_secret": "",
}

SECRET_KEYS = {"smtp_password", "google_client_secret"}

# Panelden gelen değerlerin türü ve sınırları (geçersiz değer kaydedilmez)
PANEL_RULES = {
    "top_k": (int, 1, 12),
    "min_score": (float, 0.0, 0.95),
    "rel_margin": (float, 0.0, 0.5),
    "chunk_tokens": (int, 120, 1000),
    "chunk_overlap_tokens": (int, 0, 300),
    "num_ctx": (int, 4096, 65536),
    "answer_tokens": (int, 200, 4000),
    "attachment_tokens": (int, 500, 20000),
    "temperature": (float, 0.0, 1.0),
    "smtp_port": (int, 1, 65535),
}


def load_static():
    cfg = dict(STATIC_DEFAULTS)
    path = os.path.join(BASE, "ayarlar.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        cfg.update({k: v for k, v in data.items() if k in STATIC_DEFAULTS})
    return cfg


STATIC = load_static()


def get(key):
    """Panel ayarını döndürür (veritabanında yoksa varsayılan)."""
    from . import vt
    return vt.setting(key, PANEL_DEFAULTS[key])


def all_panel(mask_secrets=True):
    from . import vt
    out = {}
    for k, d in PANEL_DEFAULTS.items():
        v = vt.setting(k, d)
        if mask_secrets and k in SECRET_KEYS:
            out[k] = ""
            out[k + "_set"] = bool(v)
        else:
            out[k] = v
    return out


def validate(key, value):
    """Panelden gelen bir değeri doğrular ve doğru türe çevirir. Geçersizse ValueError."""
    if key not in PANEL_DEFAULTS:
        raise ValueError("Bilinmeyen ayar: %s" % key)
    default = PANEL_DEFAULTS[key]
    if key in PANEL_RULES:
        typ, lo, hi = PANEL_RULES[key]
        if isinstance(value, bool):
            raise ValueError("%s sayı olmalı" % key)
        try:
            v = typ(value)
        except (TypeError, ValueError):
            raise ValueError("%s sayı olmalı" % key)
        if not lo <= v <= hi:
            raise ValueError("%s %s ile %s arasında olmalı" % (key, lo, hi))
        return v
    if isinstance(default, bool):
        if not isinstance(value, bool):
            raise ValueError("%s açık/kapalı olmalı" % key)
        return value
    if not isinstance(value, str) or len(value) > 500:
        raise ValueError("%s geçersiz" % key)
    value = value.strip()
    if key == "public_url":
        if not value.startswith(("http://", "https://")):
            raise ValueError("Genel adres http:// ya da https:// ile başlamalı")
        value = value.rstrip("/")
    return value


def system_prompt():
    try:
        with open(PROMPT_FILE, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""
