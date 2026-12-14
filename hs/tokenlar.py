"""Token sayımı.

Parçalama ve bağlam bütçesi karakterle değil tokenle ölçülür. Türkçe'de bir token ortalama 2,7-3,2
karakterdir; karakterle ölçmek parçaların gerçek boyutunu ve modelin bağlam penceresini yanlış hesaplar.

bge-m3 (XLM-RoBERTa) tokenizer'ı kullanılır: embedding modeli onunla çalışır. Sohbet modeli (Gemma)
benzer büyüklükte bir sözlük kullandığından bağlam bütçesi için %10 pay eklenerek tahmin edilir.
Tokenizer dosyası yoksa karakter sayısından muhafazakâr bir tahmin yapılır.
"""
import os
import threading

from . import ayarlar

_tok = None
_lock = threading.Lock()
_loaded = False
CHAT_MARGIN = 1.10  # sohbet modelinin tokenizer'ı ölçülmediyse kullanılan güvenlik payı
_ratios = {}        # model -> (modelin token sayısı / bge-m3 token sayısı), açılışta ölçülür


def set_model_ratio(model, ratio):
    _ratios[model] = ratio


def model_ratio(model):
    return _ratios.get(model)


def _tokenizer():
    global _tok, _loaded
    if _loaded:
        return _tok
    with _lock:
        if not _loaded:
            try:
                from tokenizers import Tokenizer
                if os.path.exists(ayarlar.TOKENIZER_FILE):
                    _tok = Tokenizer.from_file(ayarlar.TOKENIZER_FILE)
            except ImportError:
                _tok = None
            if _tok is None:
                print("  (Tokenizer bulunamadı: token sayıları tahmini hesaplanacak. kurulum.command'ı çalıştırın.)")
            _loaded = True
    return _tok


def available():
    return _tokenizer() is not None


def count(text):
    if not text:
        return 0
    t = _tokenizer()
    if t is None:
        return int(len(text) / 2.6) + 1  # Türkçe için kötümser tahmin
    return len(t.encode(text, add_special_tokens=False).ids)


def count_chat(text, model=None):
    """Sohbet modelinin harcayacağı token tahmini: ölçülen oran + %5 pay (ölçülmediyse %10 pay)."""
    r = _ratios.get(model)
    factor = r * 1.05 if r else CHAT_MARGIN
    return int(count(text) * factor) + 4


def truncate(text, max_tokens):
    """Metni en fazla max_tokens olacak şekilde, mümkünse satır/kelime sınırından keser."""
    if count(text) <= max_tokens:
        return text, False
    t = _tokenizer()
    if t is None:
        cut = int(max_tokens * 2.6)
    else:
        enc = t.encode(text, add_special_tokens=False)
        cut = enc.offsets[max_tokens - 1][1] if max_tokens > 0 else 0
    piece = text[:cut]
    nl = piece.rfind("\n")
    if nl > cut * 0.8:
        piece = piece[:nl]
    else:
        sp = piece.rfind(" ")
        if sp > cut * 0.9:
            piece = piece[:sp]
    return piece, True
