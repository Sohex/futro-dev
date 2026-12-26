#!/usr/bin/env bash
# Installs the pinned toolchain from versions.env into ~/.local/bin (or $TOOLS_BIN).
# --update: resolve latest releases, rewrite versions.env, then install.
set -euo pipefail
cd "$(dirname "$0")/.."
BIN="${TOOLS_BIN:-$HOME/.local/bin}"
mkdir -p "$BIN"
CLEANUP_DIRS=()
trap 'rm -rf "${CLEANUP_DIRS[@]:-}"' EXIT

latest_tag() {
  curl -fsSL "https://api.github.com/repos/$1/releases/latest" | jq -r .tag_name
}

if [[ "${1:-}" == "--update" ]]; then
  hugo_tag=$(latest_tag gohugoio/hugo)
  typst_tag=$(latest_tag typst/typst)
  lychee_tag=$(latest_tag lycheeverse/lychee)
  htmltest_tag=$(latest_tag wjdp/htmltest)
  sass_tag=$(latest_tag sass/dart-sass)
  cat > versions.env <<EOF
HUGO_VERSION=$hugo_tag
TYPST_VERSION=$typst_tag
LYCHEE_VERSION=$lychee_tag
HTMLTEST_VERSION=$htmltest_tag
SASS_VERSION=$sass_tag
EOF
  echo "wrote versions.env:" && cat versions.env
fi

# shellcheck source=/dev/null
source versions.env

install_release() { # repo tag asset_regex binary_name [bundle_directory]
  local repo=$1 tag=$2 regex=$3 name=$4 bundle=${5:-}
  local version_str="${tag/#v/}"      # v0.162.1 -> 0.162.1
  version_str="${version_str##*-v}"   # lychee-v0.24.2 -> 0.24.2
  if [[ -x "$BIN/$name" ]] && { "$BIN/$name" --version 2>/dev/null || "$BIN/$name" version 2>/dev/null; } | grep -qF "$version_str"; then
    echo "$name $tag already installed"
    return
  fi
  local release asset url filename checksum_url checksum
  release=$(curl -fsSL "https://api.github.com/repos/$repo/releases/tags/$tag")
  asset=$(jq -c --arg regex "$regex" 'first(.assets[] | select(.name | test($regex))) // {}' <<< "$release")
  url=$(jq -r '.browser_download_url // empty' <<< "$asset")
  [[ -n "$url" ]] || { echo "ERROR: no asset for $repo $tag matching $regex" >&2; exit 1; }
  filename=$(jq -r '.name' <<< "$asset")
  checksum_url=$(jq -r --arg sidecar "$filename.sha256" --arg manifest "${name}_${version_str}_checksums.txt" '
    first(.assets[] | select(.name == $sidecar or .name == $manifest) | .browser_download_url) // empty
  ' <<< "$release")
  if [[ -n "$checksum_url" ]]; then
    checksum=$(curl -fsSL "$checksum_url" | awk -v filename="$filename" '
      NF == 2 && ($2 == filename || $2 == "*" filename) { print $1 }
    ')
  else
    # Typst and Dart Sass publish SHA-256 in GitHub release asset metadata.
    checksum=$(jq -r '.digest // "" | select(startswith("sha256:")) | ltrimstr("sha256:")' <<< "$asset")
  fi
  [[ "$checksum" =~ ^[[:xdigit:]]{64}$ ]] || {
    echo "ERROR: missing or invalid SHA-256 for $repo $tag asset $filename" >&2
    exit 1
  }
  local tmp
  tmp=$(mktemp -d)
  CLEANUP_DIRS+=("$tmp")
  curl -fsSL "$url" -o "$tmp/pkg"
  (cd "$tmp" && printf '%s  pkg\n' "$checksum" | sha256sum --check --status) || {
    echo "ERROR: SHA-256 verification failed for $repo $tag asset $filename" >&2
    exit 1
  }
  case "$url" in
    *.tar.gz|*.tgz) tar -xzf "$tmp/pkg" -C "$tmp" ;;
    *.tar.xz)       tar -xJf "$tmp/pkg" -C "$tmp" ;;
    *)              mv "$tmp/pkg" "$tmp/$name" ;;
  esac
  local bin_path
  bin_path=$(find "$tmp" -type f -name "$name" | head -1)
  [[ -n "$bin_path" ]] || { echo "ERROR: binary '$name' not found in extracted archive from $url" >&2; exit 1; }
  if [[ -n "$bundle" ]]; then
    # Dart Sass's launcher expects its bundled runtime and snapshot beside it.
    local bundle_path="$BIN/$bundle-$version_str"
    if [[ ! -d "$bundle_path" ]]; then
      mv -T "$tmp/$bundle" "$bundle_path"
    fi
    ln -sfn "$bundle-$version_str/$name" "$BIN/$name"
  else
    install -m 0755 "$bin_path" "$BIN/$name"
  fi
  echo "installed $name $tag -> $BIN/$name"
}

install_release gohugoio/hugo      "$HUGO_VERSION"     'hugo_extended_.*_linux-amd64\.tar\.gz$'    hugo
install_release typst/typst        "$TYPST_VERSION"    'typst-x86_64-unknown-linux-musl\.tar\.xz$' typst
install_release lycheeverse/lychee "$LYCHEE_VERSION"   'x86_64-unknown-linux-gnu\.tar\.gz$'        lychee
install_release wjdp/htmltest      "$HTMLTEST_VERSION" 'linux_amd64\.tar\.gz$'                     htmltest
install_release sass/dart-sass     "$SASS_VERSION"     '^dart-sass-.*-linux-x64\.tar\.gz$'         sass dart-sass
