"""Turn a diff mask into ranked, bounded regions.

Structure derives from the unmerged `f906fc5` prototype (connected components ->
morphological close -> merge -> classify), with two bugs in that version fixed:

1. **Merged stats described only the first component.** ``_merge_nearby_regions``
   expanded the bounding box but kept ``a``'s ``area_ratio``, ``diff_density`` and
   ``severity``. A region grown to cover a whole button was therefore classified on
   the strength of one letter inside it. Stats are now recomputed from the union.
2. **Merging was not transitive.** A single pass with a ``used`` set merges B into A,
   then never re-tests A's *grown* bounds against C -- so a row of characters merged
   into two or three fragments instead of one word. Now a union-find pass to a fixed
   point.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import cv2
import numpy as np

from app.config import get_settings
from app.models.schemas import SeverityLevel
from app.services.geometry import Box
from app.services.registration import Registration

logger = logging.getLogger(__name__)
settings = get_settings()

# Region kinds, inferred from shape and color statistics.
KIND_TEXT = "text"
KIND_COLOR = "color"
KIND_GEOMETRY = "geometry"
KIND_CONTENT = "content"

# Guards on merging. Transitive merging is necessary (a word must not fragment into
# three regions) but without limits it chains across a whole dense form: on the
# Novara login page, unguarded merging produced one 883x1838 region covering half the
# canvas, which localizes nothing.
MAX_MERGE_AREA_RATIO = 0.25
# A merge that mostly adds empty space between two distant blobs is not one finding.
MIN_MERGE_FILL_RATIO = 0.35


@dataclass
class DiffRegion:
    """A contiguous area of visual difference, in both image spaces."""

    id: str
    figma_box: Box
    website_box: Optional[Box]
    area_ratio: float
    diff_density: float
    mean_delta_e: float
    max_delta_e: float
    kind: str
    severity: SeverityLevel
    rank: int = 0
    overlaps_text: bool = False
    matched_difference_ids: List[str] = field(default_factory=list)

    @property
    def score(self) -> float:
        """Ranking weight: big *and* strongly different beats either alone."""
        return self.area_ratio * max(self.mean_delta_e, 0.1)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "figma_box": self.figma_box.to_int_dict(),
            "website_box": self.website_box.to_int_dict() if self.website_box else None,
            "area_ratio": round(self.area_ratio, 6),
            "diff_density": round(self.diff_density, 4),
            "mean_delta_e": round(self.mean_delta_e, 2),
            "max_delta_e": round(self.max_delta_e, 2),
            "kind": self.kind,
            "severity": self.severity.value,
            "rank": self.rank,
            "overlaps_text": self.overlaps_text,
            "matched_difference_ids": list(self.matched_difference_ids),
        }


class RegionAnalyzer:
    """Extract connected regions from a diff mask and classify them."""

    def __init__(
        self,
        min_area_ratio: Optional[float] = None,
        max_regions: Optional[int] = None,
        merge_proximity_px: Optional[int] = None,
    ):
        self.min_area_ratio = (
            settings.VISUAL_REGION_MIN_AREA_RATIO if min_area_ratio is None
            else max(0.0, float(min_area_ratio))
        )
        self.max_regions = max(
            1, settings.VISUAL_REGION_MAX_REGIONS if max_regions is None else int(max_regions)
        )
        self.merge_proximity_px = max(
            0,
            settings.VISUAL_REGION_MERGE_PROXIMITY_PX if merge_proximity_px is None
            else int(merge_proximity_px),
        )

    def analyze(
        self,
        mask: np.ndarray,
        delta_e: Optional[np.ndarray] = None,
        *,
        registration: Optional[Registration] = None,
        text_boxes: Sequence[Box] = (),
        job_id: str = "",
    ) -> List[DiffRegion]:
        if mask is None or mask.size == 0:
            return []

        height, width = mask.shape[:2]
        total_area = max(1, height * width)

        binary = (mask > 0).astype(np.uint8) * 255
        kernel = np.ones((3, 3), dtype=np.uint8)
        binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel, iterations=1)

        count, labels, stats, _centroids = cv2.connectedComponentsWithStats(binary, connectivity=8)

        boxes: List[Box] = []
        for component_id in range(1, count):
            x, y, w, h, area = (int(v) for v in stats[component_id])
            if area / total_area < self.min_area_ratio:
                continue
            boxes.append(Box(float(x), float(y), float(w), float(h)))

        if not boxes:
            return []

        merged = self._merge_transitively(boxes, total_area)

        regions: List[DiffRegion] = []
        for box in merged:
            # Every statistic is recomputed from the merged box, so a merged region
            # is described by what it actually contains.
            stats_for_box = self._measure(box, binary, delta_e)
            if stats_for_box is None:
                continue
            diff_density, mean_de, max_de = stats_for_box

            area_ratio = box.area / total_area
            overlaps_text = any(box.iou(t) > 0 for t in text_boxes)
            kind = self._classify_kind(box, diff_density, mean_de, overlaps_text)
            severity = self._classify_severity(area_ratio, diff_density, mean_de, overlaps_text)

            website_box = (
                registration.figma_to_website(box)
                if registration is not None and registration.cross is not None
                else None
            )

            regions.append(
                DiffRegion(
                    id=self._region_id(job_id, box),
                    figma_box=box,
                    website_box=website_box,
                    area_ratio=area_ratio,
                    diff_density=diff_density,
                    mean_delta_e=mean_de,
                    max_delta_e=max_de,
                    kind=kind,
                    severity=severity,
                    overlaps_text=overlaps_text,
                )
            )

        severity_order = {
            SeverityLevel.CRITICAL: 0,
            SeverityLevel.WARNING: 1,
            SeverityLevel.INFO: 2,
        }
        regions.sort(key=lambda r: (severity_order.get(r.severity, 3), -r.score))
        regions = regions[: self.max_regions]
        for rank, region in enumerate(regions, start=1):
            region.rank = rank

        logger.info(
            "RegionAnalyzer components=%d merged=%d kept=%d kinds=%s",
            max(0, count - 1),
            len(merged),
            len(regions),
            {k: sum(1 for r in regions if r.kind == k) for k in {r.kind for r in regions}},
        )
        return regions

    def _merge_transitively(self, boxes: List[Box], total_area: float) -> List[Box]:
        """Union nearby boxes repeatedly until nothing else can merge.

        Iterating to a fixed point is what makes merging transitive: a box grown by
        one merge gets re-tested against everything else on the next sweep. Merges
        that would produce an oversized or mostly-empty box are rejected, so a dense
        form does not chain into one useless mega-region.
        """
        if self.merge_proximity_px <= 0 or len(boxes) < 2:
            return boxes

        current = list(boxes)
        for _ in range(len(boxes)):
            merged, changed = self._merge_pass(current, total_area)
            current = merged
            if not changed:
                break
        return current

    def _merge_pass(self, boxes: List[Box], total_area: float) -> Tuple[List[Box], bool]:
        """One union-find sweep. Merges are applied greedily and validated."""
        result = list(boxes)
        changed = False

        i = 0
        while i < len(result):
            j = i + 1
            while j < len(result):
                a, b = result[i], result[j]
                if self._within_proximity(a, b):
                    candidate = a.union(b)
                    if self._merge_is_sane(candidate, a, b, total_area):
                        result[i] = candidate
                        result.pop(j)
                        changed = True
                        continue
                j += 1
            i += 1

        return result, changed

    def _merge_is_sane(self, merged: Box, a: Box, b: Box, total_area: float) -> bool:
        """Reject merges that trade localization for coverage."""
        if total_area > 0 and merged.area / total_area > MAX_MERGE_AREA_RATIO:
            return False
        if merged.area > 0 and (a.area + b.area) / merged.area < MIN_MERGE_FILL_RATIO:
            return False
        return True

    def _within_proximity(self, a: Box, b: Box) -> bool:
        gap_x = max(0.0, max(a.x, b.x) - min(a.right, b.right))
        gap_y = max(0.0, max(a.y, b.y) - min(a.bottom, b.bottom))
        return gap_x <= self.merge_proximity_px and gap_y <= self.merge_proximity_px

    @staticmethod
    def _measure(
        box: Box, binary: np.ndarray, delta_e: Optional[np.ndarray]
    ) -> Optional[Tuple[float, float, float]]:
        height, width = binary.shape[:2]
        clipped, _ = box.clipped_to(width, height)
        if clipped is None or clipped.area <= 0:
            return None

        y0, y1 = int(clipped.y), max(int(clipped.y) + 1, int(clipped.bottom))
        x0, x1 = int(clipped.x), max(int(clipped.x) + 1, int(clipped.right))

        patch = binary[y0:y1, x0:x1] > 0
        if patch.size == 0:
            return None
        diff_density = float(np.count_nonzero(patch)) / patch.size

        if delta_e is None or not patch.any():
            return diff_density, 0.0, 0.0

        values = delta_e[y0:y1, x0:x1][patch]
        if values.size == 0:
            return diff_density, 0.0, 0.0
        return diff_density, float(values.mean()), float(values.max())

    @staticmethod
    def _classify_kind(box: Box, diff_density: float, mean_delta_e: float, overlaps_text: bool) -> str:
        aspect = box.width / max(box.height, 1.0)

        # Text runs are wide, thin, densely different, and sit on known text boxes.
        if overlaps_text and diff_density >= 0.25 and aspect >= 1.5:
            return KIND_TEXT
        # A uniform fill shifted in hue differs almost everywhere at a consistent ΔE.
        if diff_density >= 0.75 and mean_delta_e >= 3.0:
            return KIND_COLOR
        # Sparse difference over a large box reads as an edge/offset, not a repaint.
        if diff_density < 0.30:
            return KIND_GEOMETRY
        return KIND_CONTENT

    @staticmethod
    def _classify_severity(
        area_ratio: float, diff_density: float, mean_delta_e: float, overlaps_text: bool
    ) -> SeverityLevel:
        if area_ratio >= settings.VISUAL_REGION_CRITICAL_AREA_RATIO or (
            overlaps_text and diff_density >= 0.45
        ):
            return SeverityLevel.CRITICAL
        if (
            area_ratio >= settings.VISUAL_REGION_WARNING_AREA_RATIO
            or diff_density >= 0.25
            or mean_delta_e >= 5.0
        ):
            return SeverityLevel.WARNING
        return SeverityLevel.INFO

    @staticmethod
    def _region_id(job_id: str, box: Box) -> str:
        """Stable across runs so a region keeps its identity between replays."""
        raw = f"{job_id}:{int(box.x)}:{int(box.y)}:{int(box.width)}:{int(box.height)}"
        return hashlib.sha1(raw.encode()).hexdigest()[:12]


def boxes_from_text_blocks(blocks: Iterable[Dict[str, Any]], transform) -> List[Box]:
    """Map text-block bounds into image space for the ``overlaps_text`` signal."""
    out: List[Box] = []
    for block in blocks:
        box = Box.from_bounds((block or {}).get("bounds"))
        if box is not None:
            out.append(transform.apply_box(box))
    return out
