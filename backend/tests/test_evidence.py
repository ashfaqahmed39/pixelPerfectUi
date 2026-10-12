"""Tests for evidence rendering and box preparation.

The behavioural contract these lock down: a box that cannot localize anything is
rejected (returning a reason), a heavily-clipped-but-real box is kept, and low
confidence downgrades provenance to ``approximate`` rather than drawing a confident
marker.
"""

from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from app.services import evidence as ev
from app.services.geometry import Box, Similarity, Space
from app.services.registration import Registration, SideMapping, RegistrationMethod


def solid_image(width=200, height=200, color=(128, 128, 128)) -> Image.Image:
    return Image.fromarray(np.full((height, width, 3), color, dtype=np.uint8))


def registration_with_confidence(conf: float) -> Registration:
    figma = SideMapping(
        Similarity.identity(Space.FIGMA_CANVAS, Space.FIGMA_IMAGE), conf, "export_scale", (200, 200)
    )
    website = SideMapping(
        Similarity.identity(Space.WEB_CSS, Space.WEB_IMAGE), conf, "capture_dpr", (200, 200)
    )
    return Registration(
        figma=figma,
        website=website,
        cross=Similarity.identity(Space.FIGMA_IMAGE, Space.WEB_IMAGE),
        cross_confidence=conf,
        method=RegistrationMethod.ANALYTIC,
    )


class TestPrepareBox:
    def test_none_box_rejected_with_reason(self):
        box, reason = ev.prepare_box(None, 100, 100)
        assert box is None and reason == "no_coordinates"

    def test_outside_canvas_rejected(self):
        box, reason = ev.prepare_box(Box(500, 500, 10, 10), 100, 100)
        assert box is None and reason == "outside_canvas"

    def test_tiny_box_rejected(self):
        box, reason = ev.prepare_box(Box(10, 10, 2, 2), 100, 100)
        assert box is None and reason == "box_too_small"

    def test_whole_canvas_box_rejected(self):
        box, reason = ev.prepare_box(Box(0, 0, 100, 100), 100, 100)
        assert box is None and reason == "box_covers_whole_canvas"

    def test_clipped_but_real_box_is_kept(self):
        """A heading running off the right edge is a finding, not noise.

        This is the case the old retained-area gate wrongly discarded.
        """
        box, reason = ev.prepare_box(Box(80, 40, 60, 20), 100, 100)
        assert reason is None
        assert box is not None
        assert box.right == 100  # clipped to the canvas
        assert box.x == 80


class TestCropMargin:
    def test_margin_widens_with_residual(self):
        box = Box(0, 0, 20, 20)
        tight = ev.crop_margin_for(box, residual_px=0.0)
        loose = ev.crop_margin_for(box, residual_px=50.0)
        assert loose > tight
        assert loose >= 3 * 50.0 - 1


class TestRenderEvidence:
    def test_writes_marker_and_crop(self, tmp_path):
        outcome = ev.render_evidence(
            difference_id="d1",
            figma_box=Box(40, 40, 40, 40),
            website_box=Box(40, 40, 40, 40),
            figma_img=solid_image(),
            website_img=solid_image(),
            registration=registration_with_confidence(0.9),
            issues_dir=tmp_path,
            job_id="job",
            label="#1",
            provenance="registered_dom",
        )
        assert outcome.provenance == "registered_dom"
        assert outcome.urls.figma_marker and outcome.urls.website_crop
        assert (tmp_path / "d1_figma_marked.png").exists()
        assert (tmp_path / "d1_website_crop.png").exists()

    def test_low_confidence_downgrades_to_approximate(self, tmp_path):
        outcome = ev.render_evidence(
            difference_id="d2",
            figma_box=Box(40, 40, 40, 40),
            website_box=None,
            figma_img=solid_image(),
            website_img=solid_image(),
            registration=registration_with_confidence(0.5),
            issues_dir=tmp_path,
            job_id="job",
            label="#2",
            provenance="registered_dom",
        )
        assert outcome.provenance == "approximate"
        assert outcome.urls.figma_marker

    def test_no_placeable_box_is_unavailable(self, tmp_path):
        outcome = ev.render_evidence(
            difference_id="d3",
            figma_box=Box(500, 500, 10, 10),  # outside canvas
            website_box=None,
            figma_img=solid_image(),
            website_img=solid_image(),
            registration=registration_with_confidence(0.9),
            issues_dir=tmp_path,
            job_id="job",
            label="#3",
            provenance="registered_dom",
        )
        assert outcome.provenance == "unavailable"
        assert outcome.skip_reason
        assert not outcome.urls.any_set()


class TestImageResolvers:
    def test_resolve_figma_from_dict(self):
        path = ev.resolve_figma_image_path({"image_exports": {"n1": "/a/b.png"}})
        assert path == Path("/a/b.png")

    def test_resolve_website_from_screenshot_key(self):
        assert ev.resolve_website_image_path({"screenshot": "/x/y.png"}) == Path("/x/y.png")

    def test_open_missing_image_returns_none(self):
        assert ev.open_image(Path("/does/not/exist.png")) is None
