#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
set -eu
python="$TMPDIR/asic/python/bin/python3"
echo 'teamcity-messages==1.33 --hash=sha256:74ab9cdf8f86acd42b15fae7f8eaf6c8d7b65f694c232ca209943c288fe5daad' |
  "$python" -m pip install --disable-pip-version-check --require-hashes --only-binary=:all: --no-deps -r /dev/stdin
PYTHONPATH="$PWD/test:$PWD/experiments/spi_target/watchdog" exec "$python" -B -m teamcity.unittestpy -v "$@"
