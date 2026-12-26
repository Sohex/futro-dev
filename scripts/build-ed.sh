#!/bin/sh
# Rebuild the vendored browser editor with clang, wasm-ld, wasm-opt and brotli.
set -eu
cd "$(dirname "$0")/../tools/ed"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

# No --export-dynamic (it pins every ed function) and no --allow-undefined
# (a missing syscall should fail the link, not become a surprise import).
clang --target=wasm32 -std=gnu89 -Oz -flto -ffreestanding -nostdlib -nostdinc -Iinc \
  -Wno-implicit-int -Wno-implicit-function-declaration -Wno-deprecated-non-prototype \
  -Wno-return-type -Wno-int-conversion -Wno-parentheses -Wno-missing-declarations \
  -Wl,--no-entry -Wl,--export=__stack_pointer -Wl,--fatal-warnings \
  -o "$tmp/ed.raw.wasm" ed.c shim.c

wasm-opt -Oz --strip-debug --strip-producers --strip-target-features \
  "$tmp/ed.raw.wasm" -o "$tmp/ed.wasm"
base64 -w0 "$tmp/ed.wasm" > "$tmp/ed.b64"
brotli -q 11 "$tmp/ed.b64" -o "$tmp/ed.b64.br"
printf 'ed.wasm: %s B\nbase64: %s B\nbase64 + brotli-11: %s B\n' \
  "$(wc -c < "$tmp/ed.wasm")" "$(wc -c < "$tmp/ed.b64")" "$(wc -c < "$tmp/ed.b64.br")"
cp "$tmp/ed.wasm" ../../assets/ed.wasm
