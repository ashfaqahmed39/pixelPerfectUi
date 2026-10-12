"""Replay a cached comparison job and emit a stable, diffable digest.

Promoted from an ad-hoc ``/tmp/replay2.py`` so engine changes can be measured
rather than eyeballed. The digest is deliberately normalized -- UUIDs and absolute
paths are stripped, entries are sorted -- so two runs of the same engine produce
byte-identical output and a real behaviour change shows up as a clean diff.

Usage (inside the backend container):

    PYTHONPATH=/app python -m scripts.replay_job <job_id_prefix> \\
        --refresh-cache-mtime --out /app/outputs/<job>/digest.v2.json

    PYTHONPATH=/app python -m scripts.replay_job --diff digest.v1.json digest.v2.json

``--refresh-cache-mtime`` touches the Figma disk cache. Those entries have a TTL,
so after a few idle days a replay would otherwise fail with a 403 while trying to
re-fetch with a dummy token.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

OUTPUT_ROOT = Path(os.getenv("REPLAY_OUTPUT_ROOT", "/app/outputs"))
FIGMA_CACHE_DIRS = [Path("/app/backend/cache/figma"), Path("/app/cache/figma")]


def refresh_cache_mtime() -> int:
    """Reset Figma cache mtimes so TTL expiry does not force a network fetch."""
    now = time.time()
    touched = 0
    for directory in FIGMA_CACHE_DIRS:
        if not directory.exists():
            continue
        for path in directory.glob("*.json"):
            os.utime(path, (now, now))
            touched += 1
    return touched


def resolve_job_dir(job_id: str) -> Path:
    """Accept a prefix -- job ids are long UUIDs and nobody types them in full."""
    exact = OUTPUT_ROOT / job_id
    if exact.is_dir():
        return exact
    matches = sorted(p for p in OUTPUT_ROOT.glob(f"{job_id}*") if p.is_dir())
    if not matches:
        raise SystemExit(f"no job directory matching {job_id!r} under {OUTPUT_ROOT}")
    if len(matches) > 1:
        raise SystemExit(f"ambiguous job id {job_id!r}: {[m.name for m in matches]}")
    return matches[0]


def load_website_data(job_dir: Path) -> Dict[str, Any]:
    path = job_dir / "website" / "website_analysis.json"
    if not path.exists():
        raise SystemExit(f"missing {path}")
    data = json.loads(path.read_text())

    # The analysis JSON stores whatever path the original run used; rebase it onto
    # this job directory so the replay reads the screenshot that actually exists.
    screenshot = job_dir / "website" / "website_screenshot.png"
    if screenshot.exists():
        data["screenshot"] = str(screenshot)
    return data


def load_figma_data(job_dir: Path) -> Dict[str, Any]:
    """Reconstruct extractor output from the cached API response plus the export PNG.

    Replaying through ``FigmaExtractor`` would need a live token; the cache holds
    the raw node payload, which is all the comparator consumes.
    """
    from app.services.figma_extractor import FigmaExtractor

    figma_dir = job_dir / "figma"
    exports = sorted(figma_dir.glob("*.png"))
    if not exports:
        raise SystemExit(f"no Figma export PNG under {figma_dir}")

    export_png = exports[0]
    node_id = export_png.stem.replace("_", ":")

    payload, source = _find_cached_node_payload(node_id)
    if payload is None:
        raise SystemExit(
            f"no cached Figma payload for node {node_id}; "
            f"looked in {[str(d) for d in FIGMA_CACHE_DIRS]}"
        )

    extractor = FigmaExtractor()
    document = payload["document"]
    tokens = extractor.traverse_and_extract(document)

    return {
        "file_key": "replay",
        "file_name": source,
        "design_tokens": tokens,
        "image_exports": {node_id: str(export_png)},
        "selected_node_id": node_id,
        "selected_node_bounds": document.get("absoluteBoundingBox"),
        "image_export_settings": {"scale": 2, "format": "png"},
        "metadata": {"version": "replay", "last_modified": None},
    }


def _find_cached_node_payload(node_id: str) -> Tuple[Optional[Dict[str, Any]], str]:
    """Find the cached node wrapper, preferring an exact node-id match."""
    fallback: Tuple[Optional[Dict[str, Any]], str] = (None, "")
    for directory in FIGMA_CACHE_DIRS:
        if not directory.exists():
            continue
        for path in sorted(directory.glob("*.json")):
            try:
                data = json.loads(path.read_text())
            except (ValueError, OSError):
                continue
            nodes = data.get("nodes") if isinstance(data, dict) else None
            if not isinstance(nodes, dict):
                continue
            if node_id in nodes and isinstance(nodes[node_id], dict):
                return nodes[node_id], path.name
            for candidate in nodes.values():
                if isinstance(candidate, dict) and "document" in candidate and fallback[0] is None:
                    fallback = (candidate, path.name)
    return fallback


def replay(
    job_id: str,
    *,
    include_visual: bool = False,
    previews: bool = True,
    engine: str = "v2",
) -> Dict[str, Any]:
    comparator_cls = _load_comparator(engine)

    job_dir = resolve_job_dir(job_id)
    figma_data = load_figma_data(job_dir)
    website_data = load_website_data(job_dir)

    # Each engine writes into its own issues dir so an A/B does not leave the two
    # runs' crops interleaved in one directory.
    issues_root = job_dir if engine == "v2" else job_dir / f"_replay_{engine}"
    issues_root.mkdir(parents=True, exist_ok=True)

    comparator = comparator_cls()
    started = time.perf_counter()

    # Mirror production ordering exactly: the synchronous structural pass runs with
    # include_visual=False, then the background stages run in sequence. Calling
    # compare(include_visual=True) instead would skip enrich_report_with_visual --
    # and with it the whole region engine, which is what we are here to measure.
    report = comparator.compare(
        figma_data,
        website_data,
        output_dir=issues_root,
        job_id=job_dir.name,
        include_visual=False,
    )

    if include_visual:
        report = comparator.enrich_report_with_visual(
            report, figma_data, website_data, issues_root, job_dir.name
        )
    if previews:
        comparator.enrich_report_with_issue_previews(
            report, figma_data, website_data, issues_root, job_dir.name
        )
    elapsed_ms = int((time.perf_counter() - started) * 1000)

    return build_digest(report, elapsed_ms=elapsed_ms)


def _load_comparator(engine: str):
    """Return the UIComparator class for the requested engine.

    ``v1`` loads a snapshot of the pre-registration comparator kept alongside the
    live one, so the A/B baseline does not require checking out an old commit.
    """
    if engine == "v2":
        from app.services.comparator import UIComparator

        return UIComparator
    if engine == "v1":
        try:
            from app.services._comparator_v1_baseline import UIComparator as V1
        except ImportError as exc:
            raise SystemExit(
                "v1 baseline snapshot missing; regenerate with:\n"
                "  git show HEAD:backend/app/services/comparator.py "
                "> backend/app/services/_comparator_v1_baseline.py"
            ) from exc
        return V1
    raise SystemExit(f"unknown engine {engine!r} (expected v1 or v2)")


def build_digest(report: Any, *, elapsed_ms: int = 0) -> Dict[str, Any]:
    """Normalize a report into something two runs can be diffed on.

    Field access is defensive so the same digest format can be produced from a v1
    report (which has no image-space coordinates or provenance) as from a v2 one --
    otherwise there would be nothing to diff the new engine against.
    """
    entries: List[Dict[str, Any]] = []
    for diff in report.differences:
        entries.append(
            {
                "type": _enum_value(diff.type),
                "severity": _enum_value(diff.severity),
                "element_name": diff.element_name,
                "element_selector": diff.element_selector,
                "description": diff.description,
                "delta": diff.delta,
                "figma_value": _stringify(diff.figma_value),
                "website_value": _stringify(diff.website_value),
                "figma_coordinates": diff.figma_coordinates,
                "website_coordinates": diff.website_coordinates,
                "figma_image_coordinates": getattr(diff, "figma_image_coordinates", None),
                "website_image_coordinates": getattr(diff, "website_image_coordinates", None),
                "evidence_provenance": getattr(diff, "evidence_provenance", None),
                "evidence_confidence": getattr(diff, "evidence_confidence", None),
                "evidence_skip_reason": getattr(diff, "evidence_skip_reason", None),
                "has_figma_crop": bool(diff.figma_crop_image_url),
                "has_website_crop": bool(diff.website_crop_image_url),
            }
        )

    entries.sort(key=lambda e: json.dumps(e, sort_keys=True, default=str))

    provenance_counts: Dict[str, int] = {}
    for entry in entries:
        key = entry["evidence_provenance"] or "unset"
        provenance_counts[key] = provenance_counts.get(key, 0) + 1

    type_counts: Dict[str, int] = {}
    for entry in entries:
        type_counts[entry["type"]] = type_counts.get(entry["type"], 0) + 1

    return {
        "engine_version": getattr(report, "engine_version", "v1"),
        "report_mode": report.report_mode,
        "counts": {
            "total": len(entries),
            "critical": report.summary.critical,
            "warning": report.summary.warnings,
            "info": report.summary.info,
            "by_type": dict(sorted(type_counts.items())),
            "by_provenance": dict(sorted(provenance_counts.items())),
            "with_website_crop": sum(1 for e in entries if e["has_website_crop"]),
            "diff_regions": len(getattr(report, "diff_regions", []) or []),
        },
        "scores": {
            "match_score": round(report.summary.match_score, 2),
            "stage_0": round(report.stage_0_basic_match_score or 0.0, 2),
            "stage_1": round(report.stage_1_detail_score or 0.0, 2),
        },
        "registration": getattr(report, "registration", None),
        "diff_regions": getattr(report, "diff_regions", []) or [],
        "differences": entries,
        "_elapsed_ms": elapsed_ms,
    }


def _enum_value(value: Any) -> str:
    return getattr(value, "value", str(value))


def _stringify(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = str(value)
    return text[:200]


def diff_digests(left_path: Path, right_path: Path) -> int:
    """Print a human-readable comparison of two digests. Returns an exit code."""
    left = json.loads(left_path.read_text())
    right = json.loads(right_path.read_text())

    print(f"=== {left_path.name}  ->  {right_path.name} ===\n")
    print(f"engine:       {left.get('engine_version')} -> {right.get('engine_version')}")
    print(f"total diffs:  {left['counts']['total']} -> {right['counts']['total']}")
    print(f"match score:  {left['scores']['match_score']} -> {right['scores']['match_score']}")
    print(f"with crops:   {left['counts'].get('with_website_crop')} -> {right['counts'].get('with_website_crop')}")

    print("\nby severity:")
    for key in ("critical", "warning", "info"):
        print(f"  {key:9} {left['counts'][key]} -> {right['counts'][key]}")

    print("\nby type:")
    for key in sorted(set(left["counts"]["by_type"]) | set(right["counts"]["by_type"])):
        print(f"  {key:18} {left['counts']['by_type'].get(key, 0)} -> {right['counts']['by_type'].get(key, 0)}")

    print("\nby evidence provenance:")
    lp, rp = left["counts"].get("by_provenance", {}), right["counts"].get("by_provenance", {})
    for key in sorted(set(lp) | set(rp)):
        print(f"  {key:18} {lp.get(key, 0)} -> {rp.get(key, 0)}")

    if right.get("registration"):
        reg = right["registration"]
        print(
            f"\nregistration: method={reg.get('method')} "
            f"confidence={reg.get('cross_confidence')} "
            f"anchors={reg.get('anchor_count')} inliers={reg.get('inlier_count')} "
            f"residual_p95={reg.get('residual_px_p95')}px"
        )
        if reg.get("degraded_reason"):
            print(f"              degraded: {reg['degraded_reason']}")

    left_keys = {_identity(d) for d in left["differences"]}
    right_keys = {_identity(d) for d in right["differences"]}

    removed = sorted(left_keys - right_keys)
    added = sorted(right_keys - left_keys)

    if removed:
        print(f"\n--- gone in right ({len(removed)}):")
        for key in removed:
            print(f"  - {key}")
    if added:
        print(f"\n+++ new in right ({len(added)}):")
        for key in added:
            print(f"  + {key}")
    if not removed and not added:
        print("\nfinding set identical (coordinates/evidence may still differ)")

    return 0


def _identity(entry: Dict[str, Any]) -> str:
    return f"{entry['type']}/{entry['severity']}/{entry.get('element_name')}/{entry['description']}"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("job_id", nargs="?", help="job id or unique prefix")
    parser.add_argument("--out", type=Path, help="write the digest JSON here")
    parser.add_argument("--refresh-cache-mtime", action="store_true",
                        help="touch Figma cache files so their TTL does not expire")
    parser.add_argument("--include-visual", action="store_true",
                        help="also run the visual pass (slow)")
    parser.add_argument("--no-previews", action="store_true",
                        help="skip marker/crop rendering")
    parser.add_argument("--engine", choices=("v1", "v2"), default="v2",
                        help="which comparison engine to replay (default v2)")
    parser.add_argument("--diff", nargs=2, type=Path, metavar=("LEFT", "RIGHT"),
                        help="compare two digest files instead of replaying")
    args = parser.parse_args(argv)

    if args.diff:
        return diff_digests(*args.diff)

    if not args.job_id:
        parser.error("job_id is required unless --diff is used")

    if args.refresh_cache_mtime:
        print(f"touched {refresh_cache_mtime()} Figma cache files", file=sys.stderr)

    digest = replay(
        args.job_id,
        include_visual=args.include_visual,
        previews=not args.no_previews,
        engine=args.engine,
    )

    payload = json.dumps(digest, indent=2, sort_keys=True, default=str)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(payload)
        print(f"wrote {args.out}", file=sys.stderr)
    else:
        print(payload)

    counts = digest["counts"]
    print(
        f"\n{counts['total']} differences "
        f"({counts['critical']}C/{counts['warning']}W/{counts['info']}I), "
        f"match {digest['scores']['match_score']}%, "
        f"{counts.get('with_website_crop', 0)} with crops, "
        f"{digest['_elapsed_ms']}ms",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
