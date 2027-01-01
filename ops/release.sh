#!/usr/bin/env bash
# Produce a Python component inventory and sign the release evidence offline.
set -euo pipefail
umask 077
dir=${1:?output directory}
mkdir -m 700 "$dir"
git diff --quiet HEAD
git rev-parse HEAD >"$dir/commit"
docker compose exec -T web python -m pip inspect --local >"$dir/python.json"
docker compose exec -T web python -m pip check >"$dir/dependencies.txt"
docker compose --profile ai config --images | sort -u >"$dir/images.txt"
docker compose images --format json >"$dir/running.json"
sha256sum Dockerfile requirements*.txt compose*.yaml .github/workflows/ci.yml >"$dir/build.sha256"
(cd "$dir" && sha256sum commit *.json *.txt build.sha256 >manifest)
openssl dgst -sha256 -sign "${OLU_RELEASE_KEY:?release signing key}" -out "$dir/manifest.sig" "$dir/manifest"
openssl dgst -sha256 -verify "${OLU_RELEASE_PUBLIC:?release public key}" -signature "$dir/manifest.sig" "$dir/manifest"
