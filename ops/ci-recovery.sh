#!/usr/bin/env bash
# Disposable GitHub-hosted CI job only. No signing material or dumps are uploaded.
set -euo pipefail
[[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted ]]
umask 077
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
export OLU_SIGNER="$scratch/sign.pem" OLU_VERIFY_KEY="$scratch/verify.pem"
export OLU_RECOVERY_KEY="$scratch/recover.pem" OLU_RECIPIENT="$scratch/recover.crt"
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out "$OLU_SIGNER" 2>/dev/null
openssl pkey -in "$OLU_SIGNER" -pubout -out "$OLU_VERIFY_KEY"
openssl req -new -x509 -newkey rsa:3072 -nodes -days 1 -subj '/CN=Disposable CI recovery' \
  -keyout "$OLU_RECOVERY_KEY" -out "$OLU_RECIPIENT" 2>/dev/null
docker compose stop gateway web worker
ops/recovery.sh backup "$scratch/backup"
ops/recovery.sh drill "$scratch/backup"
