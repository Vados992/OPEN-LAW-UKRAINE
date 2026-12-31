#!/bin/sh
set -eu
cd "$(dirname "$0")"
docker compose version >/dev/null
if [ ! -e .env ]; then
  if docker volume inspect open-law-ukraine_database >/dev/null 2>&1; then
    echo 'Existing database found. Restore the matching .env from your previous installation before starting.' >&2
    exit 1
  fi
  umask 077
  command -v openssl >/dev/null
  file=$(mktemp ./.env.XXXXXX)
  trap 'rm -f "$file"' EXIT
  for key in POSTGRES_PASSWORD OLU_EDITOR_TOKEN OLU_REVIEWER_TOKEN; do
    value=$(openssl rand -hex 32)
    printf '%s=%s\n' "$key" "$value" >>"$file"
  done
  ln "$file" .env
fi
case "${1:-}" in
  --search-only) OLLAMA_URL=disabled docker compose up -d --build db web worker ;;
  --offline) OLU_OFFLINE=1 OLLAMA_URL=disabled docker compose up -d --build db web worker ;;
  "") docker compose --profile ai up -d --build ;;
  *) echo 'Usage: ./start.sh [--search-only|--offline]' >&2; exit 2 ;;
esac
docker compose port web 8000
echo 'Use /api/status for ingestion and /docs for API. Startup continues in the background.'
