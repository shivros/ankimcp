"""Run the real-Anki lifecycle harness for the AnkiMCP add-on.

Positive mode proves an installed archive loads inside a disposable profile:
the profile lifecycle hook announces the server, the listener is loopback-only,
MCP discover/list/call returns the harness-created decks, and the legacy HTTP
surfaces still answer.

Negative mode runs the identical readiness assertion on a disposable profile
with no add-on in ``addons21`` and requires that assertion to fail while Anki
itself stays up. That is the sensitivity check for this CI venue.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from anki_lifecycle import (
    LifecycleError,
    assert_absent,
    assert_addon_loaded,
    assert_legacy_surfaces,
    assert_service_ready,
    install_addon,
    provision_profile,
    spawn_anki,
    stop_anki,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="built .ankiaddon archive")
    parser.add_argument("--base", type=Path, required=True, help="disposable ANKI_BASE")
    parser.add_argument(
        "--expect-addon",
        action="store_true",
        help="install the archive and require every assertion to pass",
    )
    parser.add_argument(
        "--expect-no-addon",
        action="store_true",
        help="require the readiness assertion to fail with no installed add-on",
    )
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument("--log", type=Path, help="Anki process log path")
    return parser.parse_args()


def run_positive(args: argparse.Namespace) -> None:
    if args.archive is None:
        raise LifecycleError("--archive is required with --expect-addon")
    created = provision_profile(args.base)
    install_addon(args.archive, args.base)
    log_path = args.log or (args.base / "anki-process.log")
    process, log_handle = spawn_anki(args.base, log_path)
    try:
        assert_service_ready(process, created, args.timeout)
        assert_addon_loaded(args.base, log_path)
        assert_legacy_surfaces()
    finally:
        stop_anki(process, log_handle)
    print(
        json.dumps(
            {
                "mode": "positive",
                "result": "passed",
                "decks": created,
                "log": str(log_path),
            },
            sort_keys=True,
        )
    )


def run_negative(args: argparse.Namespace) -> None:
    provision_profile(args.base)
    log_path = args.log or (args.base / "anki-process.log")
    process, log_handle = spawn_anki(args.base, log_path)
    try:
        assert_absent(process, args.timeout)
    finally:
        stop_anki(process, log_handle)
    print(
        json.dumps(
            {"mode": "negative", "result": "passed", "log": str(log_path)},
            sort_keys=True,
        )
    )


def main() -> int:
    args = parse_args()
    if not args.expect_addon and not args.expect_no_addon:
        print("choose --expect-addon or --expect-no-addon", file=sys.stderr)
        return 2
    if args.expect_addon and args.expect_no_addon:
        print("--expect-addon and --expect-no-addon are exclusive", file=sys.stderr)
        return 2
    if args.base.exists():
        raise LifecycleError(f"refusing to reuse a non-disposable base: {args.base}")
    try:
        if args.expect_addon:
            run_positive(args)
        else:
            run_negative(args)
    except LifecycleError as error:
        print(f"lifecycle assertion failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
