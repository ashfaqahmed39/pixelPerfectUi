"""Link pixel-derived diff regions to semantic differences.

Why this matters: a semantic difference knows *what* is wrong ("font weight 400 vs
700") but locates itself through the DOM, so its box is only as good as the
registration. A region knows *where* pixels differ, measured directly from the
images, but cannot say why. Linking them gives each finding a location that no
coordinate transform can spoil.

The other half of the job is regions that match nothing. Previously the visual layer
emitted one synthetic ``VISUAL`` difference per similarity metric with no coordinates
at all -- "SSIM is 87%" is not something anyone can act on. A strong unlinked region
becomes a located finding instead.
"""

from __future__ import annotations

import logging
import uuid
from typing import Dict, List, Optional, Sequence, Tuple

from app.models.schemas import Difference, DifferenceType, SeverityLevel
from app.services.geometry import Box
from app.services.region_analyzer import (
    KIND_COLOR,
    KIND_CONTENT,
    KIND_GEOMETRY,
    KIND_TEXT,
    DiffRegion,
)
from app.services.registration import Registration

logger = logging.getLogger(__name__)

# A region and a difference must overlap this much to be considered the same thing.
MIN_LINK_IOU = 0.20
# Or, for small elements where IoU is unforgiving, be this close centre-to-centre
# relative to the region's diagonal.
MAX_LINK_CENTER_RATIO = 0.75

# Caps keep one large region from absorbing an entire report.
MAX_DIFFERENCES_PER_REGION = 3

# A region this large says "this whole area differs", which is true but does not
# pinpoint anything. Such a region may still explain a difference, but it must not
# replace that difference's tighter DOM-derived box.
MAX_LOCALIZING_AREA_RATIO = 0.08

# Only regions at least this severe are worth reporting on their own.
UNLINKED_MIN_SEVERITY = {SeverityLevel.CRITICAL, SeverityLevel.WARNING}

KIND_TO_TYPE = {
    KIND_TEXT: DifferenceType.TYPOGRAPHY,
    KIND_COLOR: DifferenceType.COLOR,
    KIND_GEOMETRY: DifferenceType.LAYOUT,
    KIND_CONTENT: DifferenceType.VISUAL,
}

KIND_DESCRIPTION = {
    KIND_TEXT: "Text renders differently from the design in this area",
    KIND_COLOR: "Fill color differs from the design across this area",
    KIND_GEOMETRY: "Element position or size differs from the design here",
    KIND_CONTENT: "This area does not visually match the design",
}


def link_regions_to_differences(
    regions: Sequence[DiffRegion],
    differences: List[Difference],
    registration: Registration,
) -> Tuple[List[DiffRegion], List[Difference]]:
    """Attach regions to differences and promote strong unlinked regions.

    Returns ``(regions, differences)`` with the region list annotated and the
    difference list extended.
    """
    if not regions:
        return list(regions), differences

    assigned: Dict[str, DiffRegion] = {}
    per_region: Dict[str, int] = {r.id: 0 for r in regions}

    # Best-first over all candidate pairs: a strong overlap should win the region
    # even if a weaker difference was considered earlier in list order.
    candidates: List[Tuple[float, str, DiffRegion]] = []
    for diff in differences:
        diff_box = _difference_box(diff)
        if diff_box is None:
            continue
        for region in regions:
            affinity = _affinity(diff_box, region.figma_box)
            if affinity > 0:
                candidates.append((affinity, diff.id, region))

    candidates.sort(key=lambda c: -c[0])

    for _affinity_value, diff_id, region in candidates:
        if diff_id in assigned:
            continue
        if per_region[region.id] >= MAX_DIFFERENCES_PER_REGION:
            continue
        assigned[diff_id] = region
        per_region[region.id] += 1
        region.matched_difference_ids.append(diff_id)

    for diff in differences:
        region = assigned.get(diff.id)
        if region is None:
            continue

        diff.region_id = region.id

        # Only a *tighter* region improves localization. A sprawling region that
        # happens to contain the element would replace a precise box with a vague
        # one -- the opposite of the point.
        dom_box = _difference_box(diff)
        region_is_tighter = (
            region.area_ratio <= MAX_LOCALIZING_AREA_RATIO
            and (dom_box is None or region.figma_box.area <= dom_box.area * 4)
        )
        if not region_is_tighter:
            continue

        diff.figma_image_coordinates = region.figma_box.to_int_dict()
        if region.website_box is not None:
            diff.website_image_coordinates = region.website_box.to_int_dict()
        diff.evidence_provenance = "diff_region"
        diff.evidence_confidence = max(diff.evidence_confidence, 0.9)
        diff.evidence_skip_reason = None

    promoted = _promote_unlinked(regions, registration)
    if promoted:
        differences = [*differences, *promoted]

    logger.info(
        "RegionMatcher regions=%d linked_differences=%d promoted=%d unlinked_regions=%d",
        len(regions),
        len(assigned),
        len(promoted),
        sum(1 for r in regions if not r.matched_difference_ids),
    )
    return list(regions), differences


def _promote_unlinked(
    regions: Sequence[DiffRegion], registration: Registration
) -> List[Difference]:
    """Turn strong unexplained regions into located findings."""
    out: List[Difference] = []
    for region in regions:
        if region.matched_difference_ids:
            continue
        if region.severity not in UNLINKED_MIN_SEVERITY:
            continue
        # A region covering a large fraction of the canvas produces a finding nobody
        # can act on ("this whole panel differs"). The structural layer already has
        # a Stage-0 gate for that class of problem.
        if region.area_ratio > MAX_LOCALIZING_AREA_RATIO:
            continue

        out.append(
            Difference(
                id=str(uuid.uuid4()),
                type=KIND_TO_TYPE.get(region.kind, DifferenceType.VISUAL),
                severity=region.severity,
                element_name=f"Unmatched visual region #{region.rank}",
                figma_value="design region",
                website_value="implementation region",
                delta=f"ΔE {region.mean_delta_e:.1f} over {region.diff_density * 100:.0f}% of the area",
                description=KIND_DESCRIPTION.get(region.kind, KIND_DESCRIPTION[KIND_CONTENT]),
                region_id=region.id,
                figma_image_coordinates=region.figma_box.to_int_dict(),
                website_image_coordinates=(
                    region.website_box.to_int_dict() if region.website_box else None
                ),
                evidence_provenance="diff_region",
                evidence_confidence=0.9,
            )
        )
    return out


def _difference_box(diff: Difference) -> Optional[Box]:
    """The difference's location in Figma image space, if it has one."""
    return Box.from_bounds(diff.figma_image_coordinates)


def _affinity(diff_box: Box, region_box: Box) -> float:
    """How strongly a difference and a region describe the same place.

    IoU alone is too strict for small elements: a 2px underline inside a 40px region
    scores near zero on IoU yet is obviously the same finding. So proximity relative
    to region size is accepted as a weaker signal.
    """
    iou = diff_box.iou(region_box)
    if iou >= MIN_LINK_IOU:
        return iou

    diagonal = max(region_box.diagonal, 1.0)
    center_ratio = diff_box.center_distance(region_box) / diagonal
    if center_ratio <= MAX_LINK_CENTER_RATIO:
        # Scaled below MIN_LINK_IOU so any genuine overlap always outranks proximity.
        return MIN_LINK_IOU * (1.0 - center_ratio / MAX_LINK_CENTER_RATIO) * 0.9
    return 0.0
