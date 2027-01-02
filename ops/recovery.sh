#!/usr/bin/env bash
# Run from the repository root. Operator private keys never enter a container.
set -euo pipefail
umask 077
action=${1:?backup, audit or drill}
dir=${2:?use a protected path outside the project}

db() {
  if [[ ${OLU_NATIVE_PG:-0} == 1 ]]; then "$@"; else docker compose exec -T db "$@"; fi
}
sql() { db psql -X -v ON_ERROR_STOP=1 -U olu -d "$1" -At; }
seal() {
  openssl cms -encrypt -binary -stream -outform DER -aes-256-cbc \
    -out "$dir/$1.cms" -recip "${OLU_RECIPIENT:?RSA encryption certificate}" -keyopt rsa_padding_mode:oaep -keyopt rsa_oaep_md:sha256
}
open_checked() {
  openssl cms -decrypt -binary -inform DER -in "$dir/$2.cms" -out "$1" \
    -inkey "${OLU_RECOVERY_KEY:?offline recovery key}" -recip "${OLU_RECIPIENT:?RSA certificate}"
}
audit_sql="SELECT row_to_json(a)::text FROM audit a ORDER BY id"
case "$action" in
  audit|backup)
    mkdir -m 700 "$dir"
    dir=$(cd "$dir" && pwd)
    case "$dir/" in "$PWD/"*) echo 'Use storage outside the checkout' >&2; exit 2 ;; esac
    if [[ $action == backup ]]; then
      # Volatile credentials, opted-in identifiers and private journals are never replayed.
      db pg_dump -U olu -d olu --format=custom --no-owner --no-acl \
        --exclude-table-data=public.staff_accounts --exclude-table-data=public.staff_sessions \
        --exclude-table-data=public.citizen_sessions --exclude-table-data=public.dossiers \
        --exclude-table-data=public.feed_optins --exclude-table-data=public.subscriptions | seal database
    fi
    sql olu <<<"$audit_sql" | seal audit
    (
      cd "$dir"
      date -u +%FT%TZ >created
      sha256sum created *.cms >manifest
    )
    openssl dgst -sha256 -sign "${OLU_SIGNER:?external RSA signing key}" -out "$dir/manifest.sig" "$dir/manifest"
    ;;
  drill)
    openssl dgst -sha256 -verify "${OLU_VERIFY_KEY:?trusted verification key}" -signature "$dir/manifest.sig" "$dir/manifest"
    (cd "$dir" && sha256sum created audit.cms database.cms | cmp - manifest)
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    open_checked "$tmp/dump" database
    open_checked "$tmp/audit" audit
    target="olu_drill_$(date +%s)_$RANDOM"
    db createdb -U olu -T template0 "$target"
    trap 'db dropdb -U olu --if-exists "$target"; rm -rf "$tmp"' EXIT
    db pg_restore -U olu --no-owner --no-acl --exit-on-error --single-transaction -d "$target" <"$tmp/dump"
    sql "$target" <<<"$audit_sql" >"$tmp/restored"
    cmp "$tmp/audit" "$tmp/restored"
    sql "$target" <ops/quarantine.sql
    echo "Verified audit match and isolation of restored records"
    echo "Restored, reconciled, quarantined. Elapsed ${SECONDS}s. Removing disposable database."
    ;;
  *) exit 2 ;;
esac
