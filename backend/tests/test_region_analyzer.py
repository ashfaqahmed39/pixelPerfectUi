"""Tests for region extraction and merging.

Focus on the two bugs the recovered `f906fc5` prototype had -- merged regions
describing only their first component, and non-transitive merging -- plus the merge
guards that stop a dense form collapsing into one useless mega-region.
"""

import numpy as np
import pytest

from app.models.schemas import SeverityLevel
from app.services.geometry import Box, Similarity, Space
from app.services.region_analyzer import (
    KIND_TEXT,
    DiffRegion,
    RegionAnalyzer,
)
from app.services.registration import Registration, SideMapping


def mask_with_boxes(shape, boxes, delta_e_value=20.0):
    """Build a (mask, delta_e) pair with the given boxes filled."""
    mask = np.zeros(shape, dtype=np.uint8)
    delta_e = np.zeros(shape, dtype=np.float32)
    for x, y, w, h in boxes:
        mask[y : y + h, x : x + w] = 255
        delta_e[y : y + h, x : x + w] = delta_e_value
    return mask, delta_e


class TestRegionExtraction:
    def test_extracts_a_single_component(self):
        mask, delta_e = mask_with_boxes((400, 400), [(50, 50, 80, 40)])
        regions = RegionAnalyzer(min_area_ratio=0.0, merge_proximity_px=0).analyze(mask, delta_e)

        assert len(regions) == 1
        box = regions[0].figma_box
        assert box.x == pytest.approx(50, abs=2)
        assert box.width == pytest.approx(80, abs=2)

    def test_min_area_ratio_filters_specks(self):
        # One large box and one 2x2 speck.
        mask, delta_e = mask_with_boxes((400, 400), [(20, 20, 120, 120), (300, 300, 2, 2)])
        regions = RegionAnalyzer(min_area_ratio=0.01, merge_proximity_px=0).analyze(mask, delta_e)

        assert len(regions) == 1
        assert regions[0].figma_box.width >= 100

    def test_merged_stats_describe_the_union_not_the_first_component(self):
        """The core f906fc5 bug: merged region kept the first component's stats.

        Two adjacent boxes with very different diff densities are merged; the merged
        region's density must reflect both, not just box A.
        """
        mask = np.zeros((200, 400), dtype=np.uint8)
        delta_e = np.zeros((200, 400), dtype=np.float32)
        # Box A: fully filled. Box B: fully filled, close by. After merge the bounding
        # box spans the gap between them, so density must drop below 1.0.
        mask[50:100, 20:70] = 255
        mask[50:100, 90:140] = 255
        delta_e[50:100, 20:70] = 10.0
        delta_e[50:100, 90:140] = 30.0

        regions = RegionAnalyzer(min_area_ratio=0.0, merge_proximity_px=40).analyze(mask, delta_e)

        assert len(regions) == 1
        region = regions[0]
        # The union box includes the empty gap, so density is strictly below 1.0.
        assert region.diff_density < 1.0
        # Mean ΔE is measured over the filled pixels of the union, between the two.
        assert 10.0 <= region.mean_delta_e <= 30.0

    def test_merging_is_transitive(self):
        """A-B and B-C within proximity but A-C far apart must still yield one region."""
        # Three boxes in a horizontal chain, each within 30px of the next but the
        # ends 120px apart.
        mask, delta_e = mask_with_boxes(
            (200, 400),
            [(20, 80, 40, 40), (90, 80, 40, 40), (160, 80, 40, 40)],
        )
        regions = RegionAnalyzer(
            min_area_ratio=0.0, merge_proximity_px=40
        ).analyze(mask, delta_e)

        assert len(regions) == 1
        assert regions[0].figma_box.x == pytest.approx(20, abs=2)
        assert regions[0].figma_box.right == pytest.approx(200, abs=2)

    def test_oversized_merge_is_rejected(self):
        """Two blobs on opposite corners must not merge into a canvas-covering box."""
        mask, delta_e = mask_with_boxes(
            (400, 400),
            [(10, 10, 60, 60), (330, 330, 60, 60)],
        )
        # Proximity large enough to touch, but the union would exceed the area cap.
        regions = RegionAnalyzer(
            min_area_ratio=0.0, merge_proximity_px=400
        ).analyze(mask, delta_e)

        assert len(regions) == 2

    def test_regions_ranked_by_severity_then_score(self):
        mask = np.zeros((1000, 1000), dtype=np.uint8)
        delta_e = np.zeros((1000, 1000), dtype=np.float32)
        # Big region -> critical by area.
        mask[0:300, 0:300] = 255
        delta_e[0:300, 0:300] = 30.0
        # Small region -> info.
        mask[900:915, 900:915] = 255
        delta_e[900:915, 900:915] = 5.0

        regions = RegionAnalyzer(min_area_ratio=0.0, merge_proximity_px=0).analyze(mask, delta_e)

        assert regions[0].severity == SeverityLevel.CRITICAL
        assert regions[0].rank == 1
        assert regions[-1].rank == len(regions)

    def test_empty_mask_returns_nothing(self):
        assert RegionAnalyzer().analyze(np.zeros((100, 100), dtype=np.uint8)) == []

    def test_region_id_is_stable(self):
        mask, delta_e = mask_with_boxes((200, 200), [(40, 40, 50, 50)])
        a = RegionAnalyzer(min_area_ratio=0.0).analyze(mask, delta_e, job_id="job1")
        b = RegionAnalyzer(min_area_ratio=0.0).analyze(mask, delta_e, job_id="job1")
        assert a[0].id == b[0].id
        # Different job -> different id.
        c = RegionAnalyzer(min_area_ratio=0.0).analyze(mask, delta_e, job_id="job2")
        assert c[0].id != a[0].id


class TestKindClassification:
    def test_wide_dense_text_overlap_is_text(self):
        mask = np.zeros((200, 800), dtype=np.uint8)
        delta_e = np.zeros((200, 800), dtype=np.float32)
        mask[50:90, 40:600] = 255  # wide, thin
        delta_e[50:90, 40:600] = 40.0
        text_box = Box(40, 50, 560, 40)

        regions = RegionAnalyzer(min_area_ratio=0.0, merge_proximity_px=0).analyze(
            mask, delta_e, text_boxes=[text_box]
        )
        assert regions[0].kind == KIND_TEXT
        assert regions[0].overlaps_text


class TestWebsiteBoxProjection:
    def test_region_carries_website_box_when_registered(self):
        mask, delta_e = mask_with_boxes((400, 400), [(50, 50, 80, 40)])
        figma = SideMapping(
            Similarity.isotropic(2.0, 0, 0, Space.FIGMA_CANVAS, Space.FIGMA_IMAGE),
            1.0, "export_scale", (400, 400),
        )
        website = SideMapping(
            Similarity.isotropic(2.0, 0, 0, Space.WEB_CSS, Space.WEB_IMAGE),
            1.0, "capture_dpr", (400, 400),
        )
        reg = Registration(
            figma=figma,
            website=website,
            cross=Similarity.isotropic(1.0, 10, 20, Space.FIGMA_IMAGE, Space.WEB_IMAGE),
            cross_confidence=0.85,
            method=reg_method(),
        )
        regions = RegionAnalyzer(min_area_ratio=0.0).analyze(mask, delta_e, registration=reg)

        assert regions[0].website_box is not None
        # cross applies +10/+20 translation.
        assert regions[0].website_box.x == pytest.approx(regions[0].figma_box.x + 10, abs=2)


def reg_method():
    from app.services.registration import RegistrationMethod
    return RegistrationMethod.ANALYTIC


class TestDiffRegionSerialization:
    def test_to_dict_round_trips_boxes(self):
        region = DiffRegion(
            id="abc",
            figma_box=Box(10, 20, 30, 40),
            website_box=Box(11, 21, 30, 40),
            area_ratio=0.01,
            diff_density=0.5,
            mean_delta_e=12.3,
            max_delta_e=40.0,
            kind=KIND_TEXT,
            severity=SeverityLevel.WARNING,
            rank=1,
        )
        d = region.to_dict()
        assert d["figma_box"] == {"x": 10, "y": 20, "width": 30, "height": 40}
        assert d["severity"] == "warning"
        assert d["kind"] == "text"
