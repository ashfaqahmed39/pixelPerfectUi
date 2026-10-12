"""Tests for geometric registration.

Covers the analytic side mappings (which must trust the declared scale rather than
re-derive it), the robust estimators, and the confidence tiers that decide whether
we place a marker at all.
"""

import json
from pathlib import Path

import pytest

from app.services.geometry import Box, Similarity, Space
from app.services.registration import (
    Anchor,
    RegistrationMethod,
    SideMapping,
    anchors_from_text_matches,
    build_figma_mapping,
    build_website_mapping,
    derive_canvas_height_from_dom,
    estimate_cross,
    fit_axis,
    ransac_fit,
    register,
    theil_sen_fit,
)


def make_anchors(transform, boxes, weight=10.0):
    """Build exact anchors by pushing figma boxes through a known transform."""
    return [
        Anchor(figma_image=b, web_image=transform.apply_box(b), weight=weight, label=f"a{i}")
        for i, b in enumerate(boxes)
    ]


SPREAD_BOXES = [
    Box(40, 60, 220, 40),
    Box(40, 200, 180, 32),
    Box(500, 210, 140, 28),
    Box(60, 640, 300, 48),
    Box(520, 900, 200, 36),
    Box(80, 1200, 260, 44),
    Box(560, 1480, 160, 30),
    Box(100, 1800, 240, 52),
]


class TestFigmaMapping:
    def test_uses_declared_export_scale(self):
        figma_data = {
            "selected_node_bounds": {"x": 100, "y": 250, "width": 1440, "height": 1024},
            "image_export_settings": {"scale": 2},
        }
        mapping = build_figma_mapping(figma_data, 2880, 2048)

        assert mapping.source == "export_scale"
        assert mapping.confidence == 1.0
        assert mapping.transform.sx == mapping.transform.sy == 2.0
        # The frame origin must be subtracted before scaling.
        assert mapping.transform.apply_box(Box(100, 250, 10, 10)) == Box(0, 0, 20, 20)

    def test_declared_scale_survives_export_padding(self):
        """Figma bleeding effect padding must not change the scale, only the origin."""
        figma_data = {
            "selected_node_bounds": {"x": 0, "y": 0, "width": 1000, "height": 500},
            "image_export_settings": {"scale": 2},
        }
        # 40px of padding on each axis in image space (2% surplus).
        mapping = build_figma_mapping(figma_data, 2040, 1040)

        assert mapping.source == "export_scale_padded"
        assert "figma_export_padding" in mapping.warnings
        assert mapping.transform.sx == 2.0
        assert mapping.transform.tx == pytest.approx(20.0)
        assert mapping.transform.ty == pytest.approx(20.0)

    def test_gross_scale_mismatch_falls_back_to_isotropic_extent_fit(self):
        figma_data = {
            "selected_node_bounds": {"x": 0, "y": 0, "width": 1000, "height": 500},
            "image_export_settings": {"scale": 2},
            "design_tokens": [
                {"bounds": {"x": 0, "y": 0, "width": 400, "height": 100}},
                {"bounds": {"x": 0, "y": 100, "width": 1000, "height": 400}},
            ],
        }
        mapping = build_figma_mapping(figma_data, 500, 900)

        assert mapping.source == "extent_ratio"
        assert mapping.confidence == pytest.approx(0.6)
        # The critical property: never per-axis, no matter how badly it fits.
        assert mapping.transform.sx == mapping.transform.sy
        assert mapping.transform.anisotropy == 0.0

    def test_uploaded_design_is_identity(self):
        mapping = build_figma_mapping({"metadata": {"source": "upload"}}, 800, 600)
        assert mapping.source == "upload_identity"
        assert mapping.confidence == 1.0
        assert mapping.transform.is_identity

    def test_missing_image_yields_zero_confidence(self):
        mapping = build_figma_mapping({}, 0, 0)
        assert mapping.confidence == 0.0
        assert "figma_image_missing" in mapping.warnings


class TestWebsiteMapping:
    def test_uses_capture_dpr(self):
        website_data = {
            "screenshot_metadata": {
                "capture_dpr": 2,
                "mode": "fullpage",
                "page_metrics": {"page_width": 1440, "page_height": 3000, "scroll_x": 0, "scroll_y": 0},
            }
        }
        mapping = build_website_mapping(website_data, 2880, 6000)

        assert mapping.source == "capture_dpr"
        assert mapping.confidence == 1.0
        assert mapping.transform.sx == mapping.transform.sy == 2.0
        assert mapping.transform.apply_box(Box(10, 20, 100, 50)) == Box(20, 40, 200, 100)

    def test_honours_scroll_offset(self):
        """Previously ignored, which offset every marker on a mid-scroll capture."""
        website_data = {
            "screenshot_metadata": {
                "capture_dpr": 2,
                "mode": "viewport",
                "page_metrics": {"page_width": 1440, "page_height": 3000, "scroll_x": 0, "scroll_y": 500},
            }
        }
        mapping = build_website_mapping(website_data, 2880, 2048)

        assert "nonzero_scroll_at_capture" in mapping.warnings
        assert mapping.transform.ty == pytest.approx(-1000.0)
        # An element 500 CSS px down the document sits at the top of the capture.
        assert mapping.transform.apply_box(Box(0, 500, 10, 10)).y == pytest.approx(0.0)

    def test_component_mode_uses_component_box_origin(self):
        website_data = {
            "screenshot_metadata": {
                "capture_dpr": 2,
                "mode": "component",
                "component_box_css": {"x": 120, "y": 340, "width": 400, "height": 200},
                "page_metrics": {},
            }
        }
        mapping = build_website_mapping(website_data, 800, 400)

        assert mapping.source == "component_box"
        assert mapping.transform.apply_box(Box(120, 340, 10, 10)) == Box(0, 0, 20, 20)

    def test_detects_fullpage_truncation(self):
        """Chromium clamps very tall captures; an isotropic map cannot absorb that."""
        website_data = {
            "screenshot_metadata": {
                "capture_dpr": 2,
                "mode": "fullpage",
                "page_metrics": {"page_width": 1440, "page_height": 20000},
            }
        }
        mapping = build_website_mapping(website_data, 2880, 16384)

        assert "fullpage_truncated" in mapping.warnings
        assert mapping.confidence < 1.0

    def test_missing_dpr_assumes_one(self):
        mapping = build_website_mapping({"screenshot_metadata": {}}, 800, 600)
        assert mapping.source == "assumed_dpr"
        assert mapping.confidence == pytest.approx(0.7)
        assert "assumed_dpr_1" in mapping.warnings

    def test_derive_canvas_height_from_dom(self):
        tree = {
            "bounds": {"y": 0, "height": 100},
            "children": [
                {"bounds": {"y": 50, "height": 200}},
                {"bounds": {"y": 100, "height": 40}, "children": [{"bounds": {"y": 300, "height": 90}}]},
            ],
        }
        assert derive_canvas_height_from_dom(tree) == 390


class TestEstimators:
    def test_theil_sen_recovers_exact_line(self):
        pairs = [(x, 2.0 * x + 30.0) for x in range(0, 200, 20)]
        scale, translation = theil_sen_fit(pairs)
        assert scale == pytest.approx(2.0)
        assert translation == pytest.approx(30.0)

    def test_theil_sen_survives_thirty_percent_outliers(self):
        pairs = [(x, 2.0 * x + 30.0) for x in range(0, 300, 10)]
        for i in range(0, len(pairs), 3):  # ~33% corrupted
            f, w = pairs[i]
            pairs[i] = (f, w + 900.0)

        scale, translation = theil_sen_fit(pairs)
        assert scale == pytest.approx(2.0, rel=0.005)
        assert translation == pytest.approx(30.0, abs=6.0)

    def test_ransac_recovers_line_with_gross_outliers(self):
        pairs = [(x, 1.5 * x - 12.0) for x in range(0, 200, 5)]
        pairs += [(10.0, 5000.0), (50.0, -4000.0), (120.0, 9999.0)]
        scale, translation = ransac_fit(pairs, inlier_px=2.0)
        assert scale == pytest.approx(1.5, rel=1e-3)
        assert translation == pytest.approx(-12.0, abs=0.5)

    def test_ransac_is_deterministic(self):
        pairs = [(x, 1.25 * x + 7.0) for x in range(0, 150, 7)] + [(3.0, 900.0)]
        assert ransac_fit(pairs, 2.0) == ransac_fit(pairs, 2.0)

    def test_fit_axis_reports_inliers_and_residuals(self):
        pairs = [(x, 2.0 * x) for x in range(0, 100, 10)] + [(50.0, 800.0)]
        fit = fit_axis(pairs, inlier_px=3.0)
        assert fit is not None
        assert fit.scale == pytest.approx(2.0, rel=1e-6)
        assert fit.inlier_count == 10  # the outlier is excluded
        assert fit.residual_p50 < 1.0

    def test_estimators_reject_insufficient_data(self):
        assert theil_sen_fit([(1.0, 2.0)]) is None
        assert ransac_fit([(1.0, 2.0)], 2.0) is None
        # All points share an x: no slope is determinable.
        assert theil_sen_fit([(5.0, 1.0), (5.0, 2.0), (5.0, 3.0)]) is None


class TestEstimateCross:
    def test_recovers_exact_similarity(self):
        truth = Similarity.isotropic(0.5, 30.0, -12.0, Space.FIGMA_IMAGE, Space.WEB_IMAGE)
        estimate = estimate_cross(make_anchors(truth, SPREAD_BOXES))

        assert estimate.transform is not None
        assert estimate.method is RegistrationMethod.ANCHOR_ONLY
        assert estimate.transform.sx == pytest.approx(0.5, rel=1e-6)
        assert estimate.transform.tx == pytest.approx(30.0, abs=0.1)
        assert estimate.transform.ty == pytest.approx(-12.0, abs=0.1)
        assert estimate.confidence > 0.75

    def test_survives_gross_outlier_anchors(self):
        truth = Similarity.isotropic(1.0, 0.0, 0.0, Space.FIGMA_IMAGE, Space.WEB_IMAGE)
        anchors = make_anchors(truth, SPREAD_BOXES * 2)
        # Corrupt a third of them with wildly wrong correspondences.
        for i in range(0, len(anchors), 3):
            a = anchors[i]
            anchors[i] = Anchor(a.figma_image, Box(3000, 4000, 50, 50), a.weight, "bad")

        estimate = estimate_cross(anchors)
        assert estimate.transform is not None
        assert estimate.transform.mean_scale == pytest.approx(1.0, rel=0.005)

    def test_anisotropy_is_collapsed(self):
        stretched = Similarity(1.0, 1.4, 0.0, 0.0, Space.FIGMA_IMAGE, Space.WEB_IMAGE)
        estimate = estimate_cross(make_anchors(stretched, SPREAD_BOXES))

        assert "anisotropy_collapsed" in estimate.warnings
        assert estimate.transform is not None
        assert estimate.transform.sx == estimate.transform.sy
        # The measured anisotropy is still reported even though it was collapsed.
        assert estimate.anisotropy > 0.08

    def test_too_few_anchors_without_prior_is_degraded(self):
        truth = Similarity.identity(Space.FIGMA_IMAGE, Space.WEB_IMAGE)
        estimate = estimate_cross(make_anchors(truth, SPREAD_BOXES[:3]))

        assert estimate.transform is None
        assert estimate.method is RegistrationMethod.DEGRADED
        assert "3 anchors" in (estimate.degraded_reason or "")

    def test_too_few_anchors_with_prior_uses_prior(self):
        """Anchor starvation must not blind an icon-only frame with a known DPR."""
        prior = Similarity.isotropic(1.0, 0.0, 0.0, Space.FIGMA_IMAGE, Space.WEB_IMAGE)
        estimate = estimate_cross(make_anchors(prior, SPREAD_BOXES[:2]), prior)

        assert estimate.transform == prior
        assert estimate.method is RegistrationMethod.ANALYTIC
        assert estimate.confidence == pytest.approx(0.70)
        assert "anchor_starved_using_prior" in estimate.warnings

    def test_prior_confidence_is_configurable(self):
        prior = Similarity.isotropic(1.0, 0.0, 0.0, Space.FIGMA_IMAGE, Space.WEB_IMAGE)
        estimate = estimate_cross(
            make_anchors(prior, SPREAD_BOXES[:2]), prior, prior_confidence=0.85
        )
        assert estimate.confidence == pytest.approx(0.85)

    def test_prior_wins_when_estimate_disagrees(self):
        """Six noisy text anchors must never override a browser-reported DPR."""
        prior = Similarity.isotropic(1.0, 0.0, 0.0, Space.FIGMA_IMAGE, Space.WEB_IMAGE)
        wrong = Similarity.isotropic(0.4, 0.0, 0.0, Space.FIGMA_IMAGE, Space.WEB_IMAGE)
        estimate = estimate_cross(make_anchors(wrong, SPREAD_BOXES), prior)

        assert estimate.transform == prior
        assert estimate.method is RegistrationMethod.ANALYTIC
        assert any(w.startswith("prior_override:") for w in estimate.warnings)
        # The rejected fit's residuals are still retained as evidence.
        assert estimate.inlier_count > 0

    def test_agreeing_estimate_refines_prior(self):
        truth = Similarity.isotropic(1.0, 4.0, 6.0, Space.FIGMA_IMAGE, Space.WEB_IMAGE)
        prior = Similarity.isotropic(1.0, 0.0, 0.0, Space.FIGMA_IMAGE, Space.WEB_IMAGE)
        estimate = estimate_cross(make_anchors(truth, SPREAD_BOXES), prior)

        assert estimate.method is RegistrationMethod.ANCHOR_REFINED
        assert estimate.transform is not None
        assert estimate.transform.tx == pytest.approx(4.0, abs=0.5)
        assert estimate.confidence >= 0.75


class TestRegister:
    def _mappings(self, figma_conf=1.0, web_conf=1.0):
        figma = SideMapping(
            Similarity.isotropic(2.0, 0.0, 0.0, Space.FIGMA_CANVAS, Space.FIGMA_IMAGE),
            figma_conf,
            "export_scale",
            (2880, 4000),
        )
        website = SideMapping(
            Similarity.isotropic(2.0, 0.0, 0.0, Space.WEB_CSS, Space.WEB_IMAGE),
            web_conf,
            "capture_dpr",
            (2880, 4000),
        )
        return figma, website

    def test_analytic_prior_is_identity_when_scales_match(self):
        """A 1440px frame rendering at 1440 CSS px means figma image px == web image px.

        Critically the prior carries NO translation: both side mappings already put
        their own origin at the image's top-left, so dragging the frame's canvas
        offset in would invent a bogus shift.
        """
        figma, website = self._mappings()
        reg = register(figma, website, [])

        assert reg.cross is not None
        assert reg.cross.sx == pytest.approx(1.0)
        assert reg.cross.tx == pytest.approx(0.0)
        assert reg.cross.ty == pytest.approx(0.0)
        assert reg.cross.src is Space.FIGMA_IMAGE and reg.cross.dst is Space.WEB_IMAGE

    def test_prior_ignores_frame_canvas_origin(self):
        """A frame parked far from the canvas origin must not offset the cross map."""
        figma = SideMapping(
            # Real Novara frame: canvas origin (80, 428), exported at 2x.
            Similarity.isotropic(2.0, -160.0, -856.0, Space.FIGMA_CANVAS, Space.FIGMA_IMAGE),
            1.0, "export_scale", (2880, 1920),
        )
        website = SideMapping(
            Similarity.isotropic(2.0, 0.0, 0.0, Space.WEB_CSS, Space.WEB_IMAGE),
            1.0, "capture_dpr", (2880, 2048),
        )
        reg = register(figma, website, [])

        assert reg.cross is not None
        assert reg.cross.tx == pytest.approx(0.0)
        assert reg.cross.ty == pytest.approx(0.0)

    def test_two_declared_scales_earn_trustworthy_confidence(self):
        """Known export scale + known DPR is strong evidence even with no anchors."""
        figma, website = self._mappings()
        reg = register(figma, website, [])

        assert reg.method is RegistrationMethod.ANALYTIC
        assert reg.cross_confidence == pytest.approx(0.85)
        assert reg.is_trustworthy

    def test_inferred_scale_earns_only_approximate_confidence(self):
        """An extent-ratio fit is a guess, so findings should read as approximate."""
        figma = SideMapping(
            Similarity.isotropic(2.0, 0.0, 0.0, Space.FIGMA_CANVAS, Space.FIGMA_IMAGE),
            0.6, "extent_ratio", (2880, 4000),
        )
        _, website = self._mappings()
        reg = register(figma, website, [])

        assert reg.cross_confidence < 0.75
        assert not reg.is_trustworthy

    def test_side_confidence_caps_cross_confidence(self):
        figma, website = self._mappings(web_conf=0.6)
        truth = Similarity.identity(Space.FIGMA_IMAGE, Space.WEB_IMAGE)
        reg = register(figma, website, make_anchors(truth, SPREAD_BOXES))

        assert reg.cross_confidence <= 0.6
        assert not reg.is_trustworthy

    def test_low_side_confidence_degrades_registration(self):
        figma, website = self._mappings(figma_conf=0.2)
        reg = register(figma, website, [])

        assert reg.is_degraded
        assert reg.cross is None
        assert reg.degraded_reason

    def test_box_helpers_refuse_when_confidence_too_low(self):
        figma, website = self._mappings(figma_conf=0.1)
        reg = register(figma, website, [])
        assert reg.figma_box({"x": 0, "y": 0, "width": 10, "height": 10}) is None

    def test_box_helpers_map_when_confident(self):
        figma, website = self._mappings()
        reg = register(figma, website, [])

        assert reg.figma_box({"x": 5, "y": 5, "width": 10, "height": 10}) == Box(10, 10, 20, 20)
        assert reg.website_box({"x": 5, "y": 5, "width": 10, "height": 10}) == Box(10, 10, 20, 20)
        assert reg.figma_box(None) is None

    def test_dict_round_trip_preserves_transform(self):
        """The background enrichment thread rehydrates this instead of re-deriving."""
        figma, website = self._mappings()
        truth = Similarity.isotropic(1.0, 3.0, 5.0, Space.FIGMA_IMAGE, Space.WEB_IMAGE)
        original = register(figma, website, make_anchors(truth, SPREAD_BOXES))

        from app.services.registration import Registration

        restored = Registration.from_dict(json.loads(json.dumps(original.to_dict())))

        assert restored.method is original.method
        assert restored.cross is not None and original.cross is not None
        assert restored.cross.sx == pytest.approx(original.cross.sx)
        assert restored.cross.tx == pytest.approx(original.cross.tx, abs=0.01)
        assert restored.figma.source == original.figma.source
        assert restored.website.warnings == original.website.warnings


class TestAnchorsFromTextMatches:
    def _mappings(self):
        figma = SideMapping(
            Similarity.isotropic(2.0, 0.0, 0.0, Space.FIGMA_CANVAS, Space.FIGMA_IMAGE),
            1.0, "export_scale", (2880, 4000),
        )
        website = SideMapping(
            Similarity.isotropic(2.0, 0.0, 0.0, Space.WEB_CSS, Space.WEB_IMAGE),
            1.0, "capture_dpr", (2880, 4000),
        )
        return figma, website

    def test_maps_both_sides_into_image_space(self):
        figma, website = self._mappings()
        matches = [
            {
                "confidence": 0.9,
                "figma_text": "Sign in",
                "figma_bounds": {"x": 10, "y": 20, "width": 100, "height": 30},
                "website_bounds": {"x": 12, "y": 22, "width": 100, "height": 30},
            }
        ]
        anchors = anchors_from_text_matches(matches, figma, website)

        assert len(anchors) == 1
        assert anchors[0].figma_image == Box(20, 40, 200, 60)
        assert anchors[0].web_image == Box(24, 44, 200, 60)
        assert anchors[0].label == "Sign in"

    def test_drops_relaxed_ambiguous_and_low_confidence(self):
        figma, website = self._mappings()
        bounds = {"x": 0, "y": 0, "width": 10, "height": 10}
        matches = [
            {"confidence": 0.95, "relaxed": True, "figma_bounds": bounds, "website_bounds": bounds},
            {"confidence": 0.95, "ambiguous": True, "figma_bounds": bounds, "website_bounds": bounds},
            {"confidence": 0.40, "figma_bounds": bounds, "website_bounds": bounds},
            {"confidence": 0.95, "figma_bounds": bounds},  # missing website side
        ]
        assert anchors_from_text_matches(matches, figma, website) == []

    def test_sorted_by_weight_descending(self):
        figma, website = self._mappings()
        bounds = {"x": 0, "y": 0, "width": 10, "height": 10}
        matches = [
            {"confidence": 0.8, "figma_text": "ok", "figma_bounds": bounds, "website_bounds": bounds},
            {"confidence": 0.9, "figma_text": "a much longer heading", "figma_bounds": bounds, "website_bounds": bounds},
        ]
        anchors = anchors_from_text_matches(matches, figma, website)
        assert [a.label for a in anchors] == ["a much longer heading", "ok"]


class TestAgainstCachedFigmaData:
    """The surrogate harness cannot cover Figma's own coordinate math -- this does.

    The disk cache holds raw Figma API responses, so we reconstruct the frame the
    way ``figma_extractor`` does (``absoluteBoundingBox`` of the target node) and
    assert the mapping trusts the declared export scale against a real frame whose
    origin is non-zero -- which is exactly the case the old per-axis derivation
    got wrong.
    """

    @staticmethod
    def _cached_frames():
        root = Path(__file__).resolve().parents[1]
        # The extractor's cache dir is resolved relative to the process CWD, so it
        # lands in one of two places depending on how the app was started.
        candidates = [root / "cache" / "figma", root / "backend" / "cache" / "figma"]
        payloads = [p for d in candidates if d.exists() for p in sorted(d.glob("*.json"))]

        for path in payloads:
            try:
                payload = json.loads(path.read_text())
            except (ValueError, OSError):
                continue
            nodes = payload.get("nodes") if isinstance(payload, dict) else None
            if not isinstance(nodes, dict):
                continue
            for wrapper in nodes.values():
                document = (wrapper or {}).get("document") if isinstance(wrapper, dict) else None
                box = Box.from_bounds((document or {}).get("absoluteBoundingBox"))
                if box:
                    yield path.name, document.get("name"), box

    def test_real_frame_origin_is_subtracted_not_absorbed(self):
        frames = list(self._cached_frames())
        if not frames:
            pytest.skip("no cached Figma node payloads available")

        for name, frame_name, box in frames:
            scale = 2.0  # figma_extractor.export_scale
            mapping = build_figma_mapping(
                {
                    "selected_node_bounds": box.to_dict(),
                    "image_export_settings": {"scale": scale},
                },
                int(box.width * scale),
                int(box.height * scale),
            )

            assert mapping.source == "export_scale", f"{name}/{frame_name}"
            assert mapping.confidence == 1.0
            assert mapping.transform.sx == pytest.approx(scale)
            assert mapping.transform.anisotropy == 0.0

            # The frame's own top-left must land on the image origin. With a
            # non-zero canvas origin (these real frames sit at e.g. x=80, y=428)
            # a scale-only mapping would place every marker hundreds of px off.
            origin = mapping.transform.apply_box(Box(box.x, box.y, 1, 1))
            assert origin.x == pytest.approx(0.0, abs=1e-6)
            assert origin.y == pytest.approx(0.0, abs=1e-6)

            # And the far corner must land on the image's far corner.
            far = mapping.transform.apply_box(box)
            assert far.width == pytest.approx(box.width * scale)
            assert far.height == pytest.approx(box.height * scale)

