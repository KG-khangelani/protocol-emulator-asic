#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Cache only the pinned archive. Every job checks its bytes and extracts a private interpreter.
set -eu
archive=cpython-3.11.18+20261201-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz
sha=7fd4150a294393de06f419a5b4f4b76ade73ca6f8e976efc3363e7fe5a2044b2
cache="${XDG_CACHE_HOME:-$HOME/.cache}/protocol-emulator-asic/$sha"
mkdir -p "$cache" "$TMPDIR/asic"
valid() { printf '%s  %s\n' "$sha" "$1" | sha256sum --check --status; }
if [ ! -f "$cache/$archive" ] || ! valid "$cache/$archive"; then
  tmp=$(mktemp "$cache/download.XXXXXX")
  trap 'rm -f "$tmp"' EXIT
  curl -fsSL --retry 3 "https://github.com/astral-sh/python-build-standalone/releases/download/20261201/$archive" -o "$tmp"
  valid "$tmp"
  mv -f "$tmp" "$cache/$archive"
fi
tar -xzf "$cache/$archive" -C "$TMPDIR/asic"
"$TMPDIR/asic/python/bin/python3" --version
