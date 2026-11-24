#!/bin/zsh
# Halk Sağlığı LLM: başlat (tarayıcıda sohbet arayüzünü açar)
cd "$(dirname "$0")"
open -ga Ollama 2>/dev/null || true
for i in {1..30}; do curl -s http://127.0.0.1:11434/api/version >/dev/null && break; sleep 1; done
PY=.venv/bin/python3; [ -x "$PY" ] || PY=/usr/bin/python3
"$PY" app.py "$@"
