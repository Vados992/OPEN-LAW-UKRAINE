#!/usr/bin/env bash
# Isolated ephemeral CI container. Only public legal extracts are used.
set -euo pipefail
export OLLAMA_URL=http://127.0.0.1:11434 OLU_MODEL=qwen2.5:3b OLU_OFFLINE=1
image=ollama/ollama@sha256:668c3d617fb5909328accbb74eb435e2fde5573a6b8227636c6d90fa0abf52b5
server=$(docker run --rm -d -e OLLAMA_NO_CLOUD=1 -p 127.0.0.1:11434:11434 "$image")
trap 'docker stop "$server" >/dev/null' EXIT
for i in {1..45}; do
  if curl -sf "$OLLAMA_URL/api/version"; then break; fi
  sleep 1
done
curl -fsS --max-time 400 "$OLLAMA_URL/api/pull" -d '{"model":"qwen2.5:3b","stream":false}'
python -c 'from legal.worker import bootstrap; bootstrap()'
python -m legal.model_check
