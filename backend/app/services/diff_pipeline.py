"""The asynchronous visual stage: mask -> regions -> linking -> evidence.

Single entry point for everything that needs to decode full-resolution screenshots,
so the synchronous ``compare()`` path stays fast and this can run on a background
thread after the report has already reached the client.

The stage reads a **pinned** ``Registration`` off the report rather than deriving its
own. That is the whole point: geometry is computed once, in the synchronous pass, and
every later consumer reuses it. Deriving it twice is what produced markers that
disagreed with the coordinates in the same report.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from app.config import get_settings
from app.models.schemas import Difference, DiffReport
from app.services import evidence as evidence_module
from app.services.diff_mask import MaskResult, build_mask
from app.services.geometry import Box
from app.services.region_analyzer import DiffRegion, RegionAnalyzer
from app.services.region_matcher import link_regions_to_differences
from app.services.registration import Registration

logger = logging.getLogger(__name__)
settings = get_settings()


@dataclass
class VisualStageResult:
    regions: List[DiffRegion] = field(default_factory=list)
    differences: List[Difference] = field(default_factory=list)
    mask: Optional[MaskResult] = None
    skipped_reason: Optional[str] = None

    @property
    def ran(self) -> bool:
        return self.skipped_reason is None


def run_visual_stage(
    *,
    report: DiffReport,
    figma_data: Dict[str, Any],
    website_data: Dict[str, Any],
    registration: Registration,
    output_dir: Path,
    job_id: str,
    text_boxes: Sequence[Box] = (),
) -> VisualStageResult:
    """Build the diff mask, extract regions, and relocate differences onto them."""
    figma_path = evidence_module.resolve_figma_image_path(figma_data)
    website_path = evidence_module.resolve_website_image_path(website_data)

    if figma_path is None or website_path is None or not figma_path.exists() or not website_path.exists():
        return VisualStageResult(
            differences=report.differences, skipped_reason="screenshots unavailable"
        )

    if registration.cross is None:
        # Without a trustworthy transform the two images cannot be overlaid, and a
        # mask built on a wrong transform is worse than no mask -- it would light up
        # the whole page and bury the real findings.
        return VisualStageResult(
            differences=report.differences,
            skipped_reason=f"registration degraded: {registration.degraded_reason}",
        )

    started = time.perf_counter()
    mask_result = build_mask(figma_path, website_path, registration)
    if mask_result is None or not mask_result.is_usable:
        reason = (
            "mask unavailable"
            if mask_result is None
            else f"insufficient overlap (coverage {mask_result.coverage:.2f})"
        )
        return VisualStageResult(
            differences=report.differences, mask=mask_result, skipped_reason=reason
        )

    regions = RegionAnalyzer().analyze(
        mask_result.mask,
        mask_result.delta_e,
        registration=registration,
        text_boxes=text_boxes,
        job_id=job_id,
    )

    regions, differences = link_regions_to_differences(regions, report.differences, registration)

    logger.info(
        "VisualStage job=%s regions=%d differences=%d->%d coverage=%.3f "
        "diff_ratio=%.4f elapsed_ms=%d",
        job_id,
        len(regions),
        len(report.differences),
        len(differences),
        mask_result.coverage,
        mask_result.diff_ratio,
        int((time.perf_counter() - started) * 1000),
    )

    return VisualStageResult(
        regions=regions, differences=differences, mask=mask_result
    )


def apply_to_report(report: DiffReport, result: VisualStageResult) -> DiffReport:
    """Write a stage result back onto the report."""
    report.differences = result.differences
    report.diff_regions = [region.to_dict() for region in result.regions]
    return report
