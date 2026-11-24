#!/bin/zsh
# Halk Sağlığı LLM: kurulum (ilk sefer ve sistem_prompt.txt'yi her değiştirdiğinizde çalıştırın)
cd "$(dirname "$0")"
set -e
OLLAMA=$(command -v ollama || echo /Applications/Ollama.app/Contents/Resources/ollama)
if [ ! -x "$OLLAMA" ]; then
  echo "Ollama bulunamadı. Lütfen önce Ollama uygulamasını /Applications klasörüne kurup açın."; read -k1; exit 1
fi
open -ga Ollama 2>/dev/null || true
echo "Ollama bekleniyor..."
for i in {1..30}; do curl -s http://127.0.0.1:11434/api/version >/dev/null && break; sleep 1; done

BASE=$(/usr/bin/python3 -c 'import json;print(json.load(open("ayarlar.json")).get("base_model","gemma4:12b-it-qat"))')
EMBED=$(/usr/bin/python3 -c 'import json;print(json.load(open("ayarlar.json")).get("embed_model","bge-m3"))')
NAME=$(/usr/bin/python3 -c 'import json;print(json.load(open("ayarlar.json")).get("chat_model","halk-sagligi"))')

echo "1/4 Ana model indiriliyor: $BASE (~7 GB, ilk sefer biraz sürer)"
"$OLLAMA" pull "$BASE"
echo "2/4 Doküman arama modeli indiriliyor: $EMBED (~1.2 GB)"
"$OLLAMA" pull "$EMBED"

echo "3/4 '$NAME' modeli sistem prompt ile oluşturuluyor"
{
  echo "FROM $BASE"
  echo "PARAMETER temperature 0.3"
  echo "PARAMETER top_p 0.9"
  echo "PARAMETER num_ctx 8192"
  echo "PARAMETER repeat_penalty 1.1"
  echo 'SYSTEM """'
  cat sistem_prompt.txt
  echo '"""'
} > Modelfile
"$OLLAMA" create "$NAME" -f Modelfile

echo "4/4 PDF/Word okuma kütüphaneleri kuruluyor"
[ -d .venv ] || /usr/bin/python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip >/dev/null 2>&1 || true
.venv/bin/pip install -q pypdf python-docx

echo "\nKurulum tamam! Artık 'baslat.command' dosyasına çift tıklayabilirsiniz."
echo "Terminalden doğrudan sohbet için: ollama run $NAME"
