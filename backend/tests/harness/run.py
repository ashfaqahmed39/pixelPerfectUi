"""CLI entry point for the mutation harness.

    PYTHONPATH=/app python -m tests.harness.run --pages all --out reports/harness.json

Runs from ``file://`` fixtures, so no dev server is needed. Deselected from the
default pytest run (marked ``harness``); invoke explicitly with ``-m harness``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import mutations
from .runner import run_harness

DEFAULT_OUT = Path("/app/outputs/_harness/harness.json")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="CSS-mutation ground-truth harness")
    parser.add_argument("--pages", default="all", help="comma-separated page names or 'all'")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--targets", type=Path, help="targets JSON to check against")
    args = parser.parse_args(argv)

    pages = mutations.all_pages() if args.pages == "all" else args.pages.split(",")
    work_dir = args.out.parent / "work"

    result = run_harness(pages, work_dir)
    payload = result.to_dict()

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, sort_keys=True))

    print(json.dumps(payload, indent=2), file=sys.stderr)
    print(
        f"\nrecall={result.recall:.2f} precision={result.precision:.2f} "
        f"fp/null={result.fp_per_null:.2f} loc_p95={result.localization_p95:.2f} "
        f"inversions={result.severity_inversions} reg_conf={result.registration_confidence:.2f}",
        file=sys.stderr,
    )

    if args.targets and args.targets.exists():
        return _check_targets(payload, json.loads(args.targets.read_text()))
    return 0


def _check_targets(result: dict, targets: dict) -> int:
    failures = []
    for key, bound in targets.items():
        if key.startswith("min_"):
            metric = key[4:]
            if result.get(metric, 0) < bound:
                failures.append(f"{metric} {result.get(metric)} < {bound}")
        elif key.startswith("max_"):
            metric = key[4:]
            if result.get(metric, 0) > bound:
                failures.append(f"{metric} {result.get(metric)} > {bound}")

    if failures:
        print("HARNESS TARGETS FAILED:", file=sys.stderr)
        for f in failures:
            print(f"  - {f}", file=sys.stderr)
        return 1
    print("all harness targets met", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
