#!/bin/zsh
# Halk Sağlığı Asistanı: kurulum (ilk sefer). Güncellemelerden sonra tekrar çalıştırmak güvenlidir.
cd "$(dirname "$0")"
set -e
OLLAMA=$(command -v ollama || echo /Applications/Ollama.app/Contents/Resources/ollama)
if [ ! -x "$OLLAMA" ]; then
  echo "Ollama bulunamadı. Lütfen önce Ollama uygulamasını (https://ollama.com) /Applications klasörüne kurup açın."; read -k1; exit 1
fi
open -ga Ollama 2>/dev/null || true
echo "Ollama bekleniyor..."
for i in {1..30}; do curl -s http://127.0.0.1:11434/api/version >/dev/null && break; sleep 1; done

BASE=$(/usr/bin/python3 -c 'import json;print(json.load(open("ayarlar.json")).get("base_model","gemma4:12b-it-qat"))')
EMBED=$(/usr/bin/python3 -c 'import json;print(json.load(open("ayarlar.json")).get("embed_model","bge-m3"))')
NAME=$(/usr/bin/python3 -c 'import json;print(json.load(open("ayarlar.json")).get("terminal_model","halk-sagligi"))')

echo "1/5 Cevap modeli indiriliyor: $BASE (~8 GB, ilk sefer biraz sürer)"
"$OLLAMA" pull "$BASE"
echo "2/5 Doküman arama modeli indiriliyor: $EMBED (~1.2 GB)"
"$OLLAMA" pull "$EMBED"

echo "3/5 Python kütüphaneleri kuruluyor (PDF, Word, Excel, PowerPoint okuma; token sayımı)"
[ -d .venv ] || /usr/bin/python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip >/dev/null 2>&1 || true
.venv/bin/pip install -q -r requirements.txt

echo "4/5 Tokenizer indiriliyor (parçaları token ile ölçmek için, ~17 MB)"
mkdir -p veri/tokenizer dokumanlar
chmod 700 veri dokumanlar
if [ ! -s veri/tokenizer/bge-m3.json ]; then
  curl -fsSL --proto '=https' --tlsv1.2 -o veri/tokenizer/bge-m3.json.tmp https://huggingface.co/BAAI/bge-m3/resolve/main/tokenizer.json \
    && /usr/bin/python3 -c 'import json; json.load(open("veri/tokenizer/bge-m3.json.tmp", encoding="utf-8"))' \
    && mv veri/tokenizer/bge-m3.json.tmp veri/tokenizer/bge-m3.json \
    || { rm -f veri/tokenizer/bge-m3.json.tmp; echo "  ! Tokenizer indirilemedi; tahmini token sayımı kullanılacak."; }
fi

echo "    Taranmış PDF'ler için OCR aracı derleniyor (macOS Vision)"
SDK=$(ls -d /Library/Developer/CommandLineTools/SDKs/MacOSX26*.sdk 2>/dev/null | tail -1)
{ swiftc -O araclar/pdf_ocr.swift -o veri/pdf_ocr 2>/dev/null \
  || { [ -n "$SDK" ] && swiftc -O -sdk "$SDK" araclar/pdf_ocr.swift -o veri/pdf_ocr 2>/dev/null; }; } \
  || echo "  ! OCR aracı derlenemedi (Xcode komut satırı araçları gerekli); taranmış PDF'ler okunamayabilir."

echo "5/5 Terminal için '$NAME' modeli oluşturuluyor (web arayüzü bunu kullanmaz)"
{
  echo "FROM $BASE"
  echo "PARAMETER temperature 0.1"
  echo "PARAMETER num_ctx 12288"
  echo 'SYSTEM """'
  cat sistem_prompt.txt
  echo '"""'
} > Modelfile
"$OLLAMA" create "$NAME" -f Modelfile >/dev/null

echo "\nKurulum tamam! Artık 'baslat.command' dosyasına çift tıklayabilirsiniz."
echo "Yönetim paneli: http://localhost:8765/admin  (ilk giriş admin / admin, ardından şifre değiştirme zorunlu)"
