#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Cache only the pinned Node.js archive. Every job checks its bytes and extracts a private runtime.
set -eu
archive=node-v24.18.0-linux-x64.tar.gz
sha=783130984963db7ba9cbd01089eaf2c2efb055c7c1693c943174b967b3050cb8
cache="${XDG_CACHE_HOME:-$HOME/.cache}/protocol-emulator-asic/$sha"
mkdir -p "$cache" "$TMPDIR/asic"
valid() { printf '%s  %s\n' "$sha" "$1" | sha256sum --check --status; }
if [ ! -f "$cache/$archive" ] || ! valid "$cache/$archive"; then
  tmp=$(mktemp "$cache/download.XXXXXX")
  trap 'rm -f "$tmp"' EXIT
  curl -fsSL --retry 3 "https://nodejs.org/dist/v24.18.0/$archive" -o "$tmp"
  valid "$tmp"
  mv -f "$tmp" "$cache/$archive"
fi
rm -rf "$TMPDIR/asic/node"
tar -xzf "$cache/$archive" -C "$TMPDIR/asic"
mv "$TMPDIR/asic/node-v24.18.0-linux-x64" "$TMPDIR/asic/node"
"$TMPDIR/asic/node/bin/node" --version
