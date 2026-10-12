"""Programmatic marker-placement check.

A marker drawn over empty whitespace is the visible symptom of a coordinate bug, and
it is detectable without a human: the region inside the box should carry some pixel
variance, because UI elements are not flat expanses of background.

Run against a replayed job's ``issues/`` directory:

    PYTHONPATH=/app python -m scripts.check_markers <job_id_prefix>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

OUTPUT_ROOT = Path("/app/outputs")

# Std-dev floor inside a crop. Real UI content (text, borders, icons) comfortably
# exceeds this; a patch of uniform background does not.
MIN_INTERIOR_STDDEV = 4.0


def analyze_crop(path: Path) -> Tuple[float, float]:
    """Return (interior stddev, non-background fraction) for a crop image.

    The marker rectangle itself is drawn on the crop, so the border pixels are
    excluded before measuring -- otherwise every crop would pass on the strength of
    its own red outline.
    """
    with Image.open(path) as img:
        arr = np.asarray(img.convert("L"), dtype=np.float32)

    if arr.size == 0:
        return 0.0, 0.0

    inset = max(3, int(min(arr.shape) * 0.12))
    if arr.shape[0] > 2 * inset and arr.shape[1] > 2 * inset:
        arr = arr[inset:-inset, inset:-inset]

    if arr.size == 0:
        return 0.0, 0.0

    stddev = float(arr.std())
    modal = float(np.median(arr))
    non_background = float(np.mean(np.abs(arr - modal) > 8.0))
    return stddev, non_background


def check_job(job_dir: Path, digest_path: Optional[Path] = None) -> int:
    issues_dir = job_dir / "issues"
    if not issues_dir.is_dir():
        print(f"no issues directory at {issues_dir}", file=sys.stderr)
        return 1

    crops = sorted(issues_dir.glob("*_crop.png"))
    if not crops:
        print("no crop images found", file=sys.stderr)
        return 1

    empty: List[Tuple[str, float, float]] = []
    stats: List[float] = []

    for crop in crops:
        stddev, non_background = analyze_crop(crop)
        stats.append(stddev)
        if stddev < MIN_INTERIOR_STDDEV:
            empty.append((crop.name, stddev, non_background))

    print(f"checked {len(crops)} crops in {job_dir.name}")
    print(f"  interior stddev: min={min(stats):.1f} median={float(np.median(stats)):.1f} max={max(stats):.1f}")

    if digest_path and digest_path.exists():
        digest = json.loads(digest_path.read_text())
        provenance: Dict[str, int] = digest["counts"].get("by_provenance", {})
        print(f"  provenance: {provenance}")
        reg = digest.get("registration") or {}
        print(
            f"  registration: method={reg.get('method')} "
            f"confidence={reg.get('cross_confidence')} "
            f"residual_p95={reg.get('residual_px_p95')}px"
        )

    if empty:
        print(f"\n{len(empty)} crop(s) look like empty background:")
        for name, stddev, non_background in empty:
            print(f"  {name}: stddev={stddev:.2f} non_background={non_background:.3f}")
        return 1

    print("\nall markers landed on non-empty content")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("job_id", help="job id or unique prefix")
    parser.add_argument("--digest", type=Path, help="digest JSON for extra context")
    args = parser.parse_args(argv)

    matches = sorted(p for p in OUTPUT_ROOT.glob(f"{args.job_id}*") if p.is_dir())
    if not matches:
        raise SystemExit(f"no job directory matching {args.job_id!r}")
    job_dir = matches[0]

    digest = args.digest or (job_dir / "digest.v2.json")
    return check_job(job_dir, digest)


if __name__ == "__main__":
    raise SystemExit(main())
