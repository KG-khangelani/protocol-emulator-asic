#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Reusable TeamCity goal verifier wrapper driven by docs/programme/goal-graph.json.
# Usage: sh tools/ci/teamcity-goal.sh <GOAL_ID> <OUTPUT_JSON> [--upstream <goal-receipt> ...]
set -eu
if [ "$#" -lt 2 ]; then
  echo "Usage: sh tools/ci/teamcity-goal.sh <GOAL_ID> <OUTPUT_JSON> [--upstream <goal-receipt> ...]" >&2
  exit 2
fi
goal_id="$1"
output_json="$2"
shift 2
if [ -d "$TMPDIR/asic/node/bin" ]; then
  export PATH="$TMPDIR/asic/node/bin:$PATH"
fi
exec "$TMPDIR/asic/python/bin/python3" -B tools/ci/run_goal_ci.py "$goal_id" --output "$output_json" "$@"
