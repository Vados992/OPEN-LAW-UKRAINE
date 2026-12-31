#!/usr/bin/env bash
# Clean, disposable Linux CI runner. Fetch the official runtime, keep CPU libraries.
set -euo pipefail
runtime=$(mktemp -d)
curl -fLsS --retry 3 https://ollama.com/download/ollama-linux-amd64.tar.zst |
  tar --zstd -xf - -C "$runtime" --exclude='*/cuda*' --exclude='*/rocm*' --exclude='*/vulkan*'
export PATH="$runtime/bin:$PATH"
export OLLAMA_MODELS="$runtime/models"
export OLLAMA_HOST=127.0.0.1:11434
export OLLAMA_URL=http://127.0.0.1:11434
export OLU_MODEL=qwen2.5:3b
export OLU_OFFLINE=1
ollama serve > "$runtime/server.log" 2>&1 &
server=$!
trap 'kill "$server" 2>/dev/null || true; tail -n 25 "$runtime/server.log"' EXIT
for i in {1..30}; do
  if curl -sf "$OLLAMA_URL/api/version"; then break; fi
  sleep 1
done
curl -fsS --max-time 300 "$OLLAMA_URL/api/pull" -d '{"model":"qwen2.5:3b","stream":false}'
ollama list
python -c 'from legal.worker import bootstrap; bootstrap()'
python -m legal.model_check
