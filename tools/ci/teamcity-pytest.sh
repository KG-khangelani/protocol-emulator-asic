#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Reusable TeamCity pytest runner: installs pinned pure-Python pytest + TeamCity reporter
# into the private interpreter and runs whichever test path(s) the caller passes ("$@").
set -eu
if [ "$#" -lt 1 ]; then
  echo "Usage: sh tools/ci/teamcity-pytest.sh <test_path> [test_path...]" >&2
  exit 2
fi
python="$TMPDIR/asic/python/bin/python3"
"$python" -m pip install --disable-pip-version-check --require-hashes --only-binary=:all: --no-deps -r /dev/stdin <<'EOF'
iniconfig==2.3.1 --hash=sha256:9121e2c1fdb355232495be3194c8dfe87ccc2d5dee45947b78e68f499790d7a7
packaging==26.4 --hash=sha256:81383611a09c1bc0b08b76e0fd5829d7c6824c65b27a6aee339da133f4233ea2
pluggy==1.7.0 --hash=sha256:7dd7b0d8832ba3cb632c306926ded123429211b83641b35dc5c41ad2d34f9bec
Pygments==2.21.0 --hash=sha256:2363c69b61c4a97c838da3b130dcd6468f4848992b21a82f2a63ec34377137d9
pytest==9.2.0 --hash=sha256:07acdcf88ec174f907dc01af70bf52d49b014bbab03faeeade31c96b18c2e588
teamcity-messages==1.33 --hash=sha256:74ab9cdf8f86acd42b15fae7f8eaf6c8d7b65f694c232ca209943c288fe5daad
EOF
if [ -d "$TMPDIR/asic/node/bin" ]; then
  export PATH="$TMPDIR/asic/node/bin:$PATH"
fi
exec "$python" -B -m pytest -v -p no:cacheprovider "$@"
