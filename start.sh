#!/bin/sh
set -eu
cd "$(dirname "$0")"
docker compose version >/dev/null
umask 077
if [ ! -e .secrets ]; then
  old=
  if docker volume inspect open-law-ukraine_database >/dev/null 2>&1; then
    if [ "${OLU_BACKUP_CONFIRMED:-}" != 1 ] || [ ! -f .env ]; then
      echo 'Existing volume. Back up RC2 and follow docs/RC3.md before migration.' >&2
      exit 1
    fi
    old=$(sed -n 's/^POSTGRES_PASSWORD=//p' .env | tr -d '\r')
    [ "${#old}" -eq 64 ] && echo "$old" | grep -Eq '^[0-9a-f]{64}$' || exit 1
  fi
  tmp=$(mktemp -d ./.secrets.XXXXXXXX)
  trap 'rm -rf "$tmp"' EXIT
  for role in olu olu_web olu_worker; do
    if [ "$role" = olu ] && [ -n "$old" ]; then
      printf '%s\n' "$old" >"$tmp/$role"
    else
      openssl rand -hex 32 >"$tmp/$role"
    fi
    chmod 444 "$tmp/$role"
  done
  mv "$tmp" .secrets
fi
chmod 700 .secrets
for role in olu olu_web olu_worker; do
  grep -Eq '^[0-9a-f]{64}$' ".secrets/$role" || exit 1
done
case "${1:-}" in
  --search-only) OLLAMA_URL=disabled docker compose up -d --build db web worker gateway ;;
  --offline) OLU_OFFLINE=1 OLLAMA_URL=disabled docker compose up -d --build db web worker gateway ;;
  "") docker compose --profile ai up -d --build ;;
  *) echo 'Usage: ./start.sh [--search-only|--offline]' >&2; exit 2 ;;
esac
docker compose port gateway 8080
echo 'Use /api/status for ingestion and /docs for API. Startup continues in the background.'
