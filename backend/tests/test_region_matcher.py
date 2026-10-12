"""Tests for linking diff regions to semantic differences."""

import pytest

from app.models.schemas import Difference, DifferenceType, SeverityLevel
from app.services.geometry import Box, Similarity, Space
from app.services.region_analyzer import KIND_COLOR, KIND_GEOMETRY, DiffRegion
from app.services.region_matcher import link_regions_to_differences
from app.services.registration import Registration, SideMapping, RegistrationMethod


def registration() -> Registration:
    return Registration(
        figma=SideMapping(
            Similarity.identity(Space.FIGMA_CANVAS, Space.FIGMA_IMAGE), 1.0, "export_scale", (1000, 1000)
        ),
        website=SideMapping(
            Similarity.identity(Space.WEB_CSS, Space.WEB_IMAGE), 1.0, "capture_dpr", (1000, 1000)
        ),
        cross=Similarity.identity(Space.FIGMA_IMAGE, Space.WEB_IMAGE),
        cross_confidence=0.85,
        method=RegistrationMethod.ANALYTIC,
    )


def make_region(rid, box, *, kind=KIND_GEOMETRY, severity=SeverityLevel.WARNING, area_ratio=0.01):
    return DiffRegion(
        id=rid,
        figma_box=box,
        website_box=box,
        area_ratio=area_ratio,
        diff_density=0.5,
        mean_delta_e=15.0,
        max_delta_e=40.0,
        kind=kind,
        severity=severity,
        rank=1,
    )


def make_diff(did, image_box):
    return Difference(
        id=did,
        type=DifferenceType.COLOR,
        severity=SeverityLevel.WARNING,
        description="d",
        figma_image_coordinates=image_box.to_int_dict(),
    )


class TestLinking:
    def test_overlapping_region_relocates_difference(self):
        region = make_region("r1", Box(100, 100, 40, 40), area_ratio=0.005)
        diff = make_diff("d1", Box(105, 105, 30, 30))

        regions, diffs = link_regions_to_differences([region], [diff], registration())

        linked = diffs[0]
        assert linked.region_id == "r1"
        assert linked.evidence_provenance == "diff_region"
        assert "d1" in regions[0].matched_difference_ids

    def test_large_region_links_but_does_not_relocate(self):
        """A sprawling region may explain a diff but must not replace its tight box."""
        big = make_region("big", Box(0, 0, 900, 900), area_ratio=0.81)
        diff = make_diff("d1", Box(100, 100, 30, 30))
        original = dict(diff.figma_image_coordinates)

        _regions, diffs = link_regions_to_differences([big], [diff], registration())

        assert diffs[0].region_id == "big"          # association recorded
        assert diffs[0].figma_image_coordinates == original  # box unchanged
        assert diffs[0].evidence_provenance != "diff_region"

    def test_unlinked_strong_region_becomes_a_finding(self):
        region = make_region(
            "r2", Box(200, 200, 60, 60), kind=KIND_COLOR, severity=SeverityLevel.CRITICAL, area_ratio=0.02
        )
        _regions, diffs = link_regions_to_differences([region], [], registration())

        assert len(diffs) == 1
        promoted = diffs[0]
        assert promoted.region_id == "r2"
        assert promoted.type == DifferenceType.COLOR
        assert promoted.evidence_provenance == "diff_region"

    def test_unlinked_info_region_is_not_promoted(self):
        region = make_region("r3", Box(10, 10, 20, 20), severity=SeverityLevel.INFO)
        _regions, diffs = link_regions_to_differences([region], [], registration())
        assert diffs == []

    def test_oversized_unlinked_region_is_not_promoted(self):
        region = make_region(
            "r4", Box(0, 0, 950, 950), severity=SeverityLevel.CRITICAL, area_ratio=0.9
        )
        _regions, diffs = link_regions_to_differences([region], [], registration())
        assert diffs == []

    def test_region_caps_differences(self):
        region = make_region("r5", Box(0, 0, 100, 100), area_ratio=0.01)
        diffs_in = [make_diff(f"d{i}", Box(10 * i, 10, 8, 8)) for i in range(6)]
        _regions, out = link_regions_to_differences([region], diffs_in, registration())
        linked = [d for d in out if d.region_id == "r5"]
        assert len(linked) <= 3
