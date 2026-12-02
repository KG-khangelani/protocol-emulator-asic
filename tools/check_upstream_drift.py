"""Report upstream physical-flow drift without changing qualified pins."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LOCK = ROOT / "tools/workbench/toolchain.lock.json"
DEFAULT_LOCK_KEY = "official_cmos5l_8x4"
SHA_RE = re.compile(r"^[0-9a-f]{40}$")


def validate_sha(value: str, label: str) -> str:
    lowered = value.lower()
    if not SHA_RE.fullmatch(lowered):
        raise ValueError(f"{label} is not a 40-character SHA")
    return lowered


def read_targets(lock_path: Path, lock_key: str = DEFAULT_LOCK_KEY) -> list[dict[str, str]]:
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    active = lock[lock_key]
    targets = [
        {
            "id": f"{lock_key}:outer_action",
            "role": "active" if lock_key == DEFAULT_LOCK_KEY else lock_key,
            "repository": active["outer_action_repository"],
            "upstream_ref": active["upstream_ref"],
            "qualified_commit": validate_sha(active["outer_action_commit"], "qualified action commit"),
        },
        {
            "id": f"{lock_key}:support_tools",
            "role": "active" if lock_key == DEFAULT_LOCK_KEY else lock_key,
            "repository": active["support_tools_repository"],
            "upstream_ref": "heads/main",
            "qualified_commit": validate_sha(active["support_tools_commit"], "qualified support-tools commit"),
        },
    ]
    if lock_key == DEFAULT_LOCK_KEY and "official_cmos5l_qualification" in lock:
        archived = lock["official_cmos5l_qualification"]
        targets.append(
            {
                "id": "official_cmos5l_qualification:outer_action",
                "role": "archived_m0",
                "repository": archived["outer_action_repository"],
                "upstream_ref": archived["upstream_ref"],
                "qualified_commit": validate_sha(archived["outer_action_commit"], "archived M0 action commit"),
            }
        )
    return targets


def read_candidate(lock_path: Path, lock_key: str = DEFAULT_LOCK_KEY) -> tuple[str, str, str]:
    primary = read_targets(lock_path, lock_key)[0]
    return primary["repository"], primary["upstream_ref"], primary["qualified_commit"]


def fetch_commit(repository: str, upstream_ref: str, token: str | None) -> tuple[str, str]:
    encoded_ref = quote(upstream_ref, safe="/")
    url = f"https://api.github.com/repos/{repository}/git/ref/{encoded_ref}"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "protocol-emulator-asic-upstream-canary",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(url, headers=headers)
    with urlopen(request, timeout=30) as response:
        payload = json.load(response)
    observed = validate_sha(payload["object"]["sha"], "GitHub returned commit SHA")
    return observed, url


def write_result(path: Path, result: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def append_summary(result: dict[str, object]) -> None:
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary_path:
        return
    state = result["state"]
    lines = [
        "## Tiny Tapeout upstream canary",
        "",
        f"- Overall state: **{state}**",
        f"- Primary watched ref: `{result['repository']}@{result['upstream_ref']}`",
        f"- Qualified pin: `{result['qualified_commit']}`",
        f"- Observed pin: `{result.get('observed_commit', 'NOT_OBSERVED')}`",
        "- Acceptance pins changed: **no**",
        "",
    ]
    checks = result.get("checks")
    if isinstance(checks, list) and checks:
        lines.extend(
            [
                "| Target | Role | Ref | Qualified | Observed | State |",
                "|---|---|---|---|---|---|",
            ]
        )
        for item in checks:
            lines.append(
                f"| `{item['id']}` | {item['role']} | `{item['repository']}@{item['upstream_ref']}` | "
                f"`{item['qualified_commit'][:10]}` | `{str(item.get('observed_commit', 'ERROR'))[:10]}` | **{item['state']}** |"
            )
        lines.append("")
    lines.extend(
        [
            "DRIFT means review is available; it does not update or invalidate the qualified flow.",
            "",
        ]
    )
    with Path(summary_path).open("a", encoding="utf-8") as summary:
        summary.write("\n".join(lines))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compare qualified Tiny Tapeout action and support-tool pins with live upstream refs."
    )
    parser.add_argument("--lock", type=Path, default=DEFAULT_LOCK)
    parser.add_argument(
        "--lock-key",
        default=DEFAULT_LOCK_KEY,
        choices=("official_cmos5l_8x4", "official_cmos5l_qualification"),
        help="Lock section to use as the primary target (default: official_cmos5l_8x4).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "build/upstream-canary/result.json",
    )
    parser.add_argument(
        "--observed-commit",
        help="Use a supplied SHA for the primary target instead of the network; intended for deterministic self-tests.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    checked_utc = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    targets = read_targets(args.lock, args.lock_key)
    primary = targets[0]
    base_result: dict[str, object] = {
        "schema": "protocol-emulator-upstream-canary-v2",
        "checked_utc": checked_utc,
        "lock_key": args.lock_key,
        "repository": primary["repository"],
        "upstream_ref": primary["upstream_ref"],
        "qualified_commit": primary["qualified_commit"],
        "acceptance_environment_changed": False,
    }

    try:
        checks: list[dict[str, object]] = []
        if args.observed_commit:
            observed_commit = validate_sha(args.observed_commit, "--observed-commit")
            state = "CURRENT" if observed_commit == primary["qualified_commit"] else "DRIFT"
            checks.append(
                {
                    **primary,
                    "observed_commit": observed_commit,
                    "source_url": "supplied-for-self-test",
                    "state": state,
                }
            )
        else:
            token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
            for target in targets:
                observed, source_url = fetch_commit(
                    target["repository"], target["upstream_ref"], token
                )
                target_state = "CURRENT" if observed == target["qualified_commit"] else "DRIFT"
                checks.append(
                    {
                        **target,
                        "observed_commit": observed,
                        "source_url": source_url,
                        "state": target_state,
                    }
                )
    except (HTTPError, URLError, TimeoutError, KeyError, ValueError) as exc:
        result = {
            **base_result,
            "state": "ERROR",
            "error": f"{type(exc).__name__}: {exc}",
        }
        write_result(args.output, result)
        append_summary(result)
        print(f"ERROR: could not observe upstream ref: {exc}", file=sys.stderr)
        return 2

    overall_state = "DRIFT" if any(item["state"] == "DRIFT" for item in checks) else "CURRENT"
    primary_check = checks[0]
    result = {
        **base_result,
        "state": overall_state,
        "observed_commit": primary_check["observed_commit"],
        "source_url": primary_check["source_url"],
        "checks": checks,
    }
    write_result(args.output, result)
    append_summary(result)

    for item in checks:
        if item["state"] == "CURRENT":
            print(
                f"CURRENT [{item['id']}]: {item['repository']}@{item['upstream_ref']} "
                f"remains {item['qualified_commit']}"
            )
        else:
            message = (
                f"DRIFT [{item['id']}]: {item['repository']}@{item['upstream_ref']} "
                f"is {item['observed_commit']}; qualified pin remains {item['qualified_commit']}"
            )
            if os.environ.get("GITHUB_ACTIONS") == "true":
                print(f"::warning title=Tiny Tapeout upstream drift ({item['id']})::{message}")
            print(message)
    print("UNCHANGED: the canary never edits the qualification lock or workflow pins")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
