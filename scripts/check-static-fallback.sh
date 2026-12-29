#!/usr/bin/env bash
# Removing the route simulates the bypass Cloudflare performs at quota exhaustion.
set -euo pipefail

body=$(mktemp)
trap 'rm -f "$body"' EXIT
deadline=$((SECONDS + 180))
while IFS= read -r page; do
  url="https://staging.futro.dev/${page#public/}"
  url=${url%index.html}
  while true; do
    if result=$(curl --silent --show-error --compressed --max-time 15 \
      --header 'Accept-Encoding: br' --output "$body" \
      --write-out '%{http_code} %header{x-staging} %header{x-robots-tag} %header{content-encoding} %header{cache-control}' "$url") &&
      [[ "$result" == "200 static-$GITHUB_SHA noindex br "* && "$result" != *no-transform* ]] &&
      cmp -s "$body" "$page"; then
      echo "Static fallback OK $url"
      break
    fi
    if (( SECONDS >= deadline )); then
      echo "::error::Expected the static Brotli response matching $page at $url. Received $result"
      exit 1
    fi
    sleep 3
  done
done < <(find public -name index.html -type f)
