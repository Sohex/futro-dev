#!/usr/bin/env bash
# Wrangler deploys the route but doesn't expose the dashboard's quota failure mode.
set -euo pipefail

api() {
  curl --silent --show-error --fail-with-body \
    --header "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
    --header 'Content-Type: application/json' \
    "https://api.cloudflare.com/client/v4/$1" "${@:2}" |
    jq -e 'if .success then .result else error(.errors | tostring) end'
}

zone=$(api 'zones?name=futro.dev' | jq -er '.[0].id')
routes="zones/$zone/workers/routes"
current=$(api "$routes")
case "$1" in
  production) config=$(cat wrangler.jsonc) ;;
  staging) config=$(jq -ce '.env.staging' wrangler.jsonc) ;;
  *) exit 2 ;;
esac
pattern=$(jq -er '.routes[0].pattern' <<< "$config")
worker=$(jq -er '.name' <<< "$config")
id=$(jq -er --arg pattern "$pattern" --arg worker "$worker" \
  '.[] | select(.pattern == $pattern and .script == $worker) | .id' <<< "$current")

# This dashboard field is undocumented. Check the persisted value in case
# Cloudflare accepts the update but ignores the flag.
payload=$(jq -c '{pattern:.routes[0].pattern, script:.name, request_limit_fail_open:true}' <<< "$config")
api "$routes/$id" --request PUT --data "$payload" >/dev/null
api "$routes" | jq -e --arg id "$id" \
  'any(.[]; .id == $id and .request_limit_fail_open == true)' >/dev/null || {
    echo "::error::Check Failure mode for $pattern in Cloudflare Workers Routes. Could not verify fail open."
    exit 1
  }

[[ "$1" == production ]] || exit 0

# Keep these static downloads outside the Worker quota. A route without a
# script takes precedence over the wildcard. Leave other Workers' routes alone.
for path in resume.pdf favicon.svg; do
  pattern="futro.dev/$path"
  if ! jq -e --arg pattern "$pattern" 'any(.[]; .pattern == $pattern)' <<< "$current" >/dev/null; then
    api "$routes" --request POST --data "$(jq -cn --arg pattern "$pattern" '{pattern:$pattern}')" >/dev/null
  fi
done
