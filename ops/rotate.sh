#!/usr/bin/env bash
# Rotate only the two runtime passwords. The operator's recovery credential stays separate.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
[[ -s .secrets/olu && -s .secrets/olu_web && -s .secrets/olu_worker ]]
tmp=$(mktemp -d .secrets-rotate.XXXXXXXX)
for role in olu_web olu_worker; do
  cp ".secrets/$role" "$tmp/$role"
  chmod 444 "$tmp/$role"
  openssl rand -hex 32 >"$tmp/$role.next"
  chmod 444 "$tmp/$role.next"
done
docker compose stop gateway web worker
echo "If interrupted, preserve $tmp and follow docs/RC3.md"
for role in olu_web olu_worker; do mv "$tmp/$role.next" ".secrets/$role"; done
if ! docker compose run --rm --no-deps migrate; then
  for role in olu_web olu_worker; do mv "$tmp/$role" ".secrets/$role"; done
  docker compose run --rm --no-deps migrate
  echo 'Previous credentials restored. Restart with the previous profile.' >&2
  exit 1
fi
docker compose up -d --force-recreate --no-deps web worker gateway
for role in web worker; do docker compose exec -T "$role" python -m ops.verify_roles; done
rm -rf "$tmp"
echo 'Credentials rotated. Check readiness and re-create any separate TLS gateway.'
