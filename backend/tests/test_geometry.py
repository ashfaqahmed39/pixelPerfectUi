"""Tests for coordinate-space geometry primitives."""

import math

import pytest

from app.services.geometry import Box, Similarity, Space, SpaceMismatchError


class TestBox:
    def test_derived_properties(self):
        b = Box(10, 20, 30, 40)
        assert (b.right, b.bottom) == (40, 60)
        assert (b.cx, b.cy) == (25, 40)
        assert b.area == 1200
        assert b.diagonal == pytest.approx(50.0)

    def test_from_bounds_rejects_degenerate(self):
        assert Box.from_bounds(None) is None
        assert Box.from_bounds({}) is None
        assert Box.from_bounds({"x": 1, "y": 2, "width": 0, "height": 10}) is None
        assert Box.from_bounds({"x": 1, "y": 2, "width": 10, "height": -5}) is None
        assert Box.from_bounds({"width": "nope", "height": 10}) is None

    def test_from_bounds_tolerates_missing_origin(self):
        b = Box.from_bounds({"width": 10, "height": 20})
        assert b == Box(0.0, 0.0, 10.0, 20.0)

    def test_iou(self):
        a = Box(0, 0, 10, 10)
        assert a.iou(a) == pytest.approx(1.0)
        assert a.iou(Box(20, 20, 10, 10)) == 0.0
        # Half-overlap: intersection 50, union 150.
        assert a.iou(Box(5, 0, 10, 10)) == pytest.approx(50 / 150)

    def test_clipped_to_fully_outside(self):
        clipped, ratio = Box(200, 0, 10, 10).clipped_to(100, 100)
        assert clipped is None and ratio == 0.0

    def test_clipped_to_reports_retained_ratio(self):
        # Half the box hangs off the right edge.
        clipped, ratio = Box(90, 0, 20, 10).clipped_to(100, 100)
        assert clipped == Box(90, 0, 10, 10)
        assert ratio == pytest.approx(0.5)

    def test_clipped_to_untouched_box_keeps_ratio_one(self):
        clipped, ratio = Box(10, 10, 20, 20).clipped_to(100, 100)
        assert clipped == Box(10, 10, 20, 20)
        assert ratio == pytest.approx(1.0)

    def test_to_int_dict_preserves_extent(self):
        # A sub-pixel box must not collapse to zero width.
        assert Box(10.4, 10.4, 0.2, 0.2).to_int_dict() == {
            "x": 10, "y": 10, "width": 1, "height": 1,
        }

    def test_to_int_dict_rounds_edges_not_extent(self):
        # Rounding right/bottom rather than width avoids drift on repeated conversion.
        assert Box(10.6, 0, 9.9, 5).to_int_dict() == {
            "x": 11, "y": 0, "width": 9, "height": 5,
        }

    def test_union_and_expanded(self):
        assert Box(0, 0, 10, 10).union(Box(20, 5, 10, 10)) == Box(0, 0, 30, 15)
        assert Box(10, 10, 5, 5).expanded(2) == Box(8, 8, 9, 9)


class TestSimilarity:
    def test_rejects_zero_scale(self):
        with pytest.raises(ValueError):
            Similarity(0.0, 1.0, 0, 0, Space.WEB_CSS, Space.WEB_IMAGE)

    def test_apply_box_isotropic(self):
        t = Similarity.isotropic(2.0, 0, 0, Space.WEB_CSS, Space.WEB_IMAGE)
        assert t.apply_box(Box(10, 20, 30, 40)) == Box(20, 40, 60, 80)

    def test_apply_box_with_translation(self):
        t = Similarity.isotropic(2.0, -100, 50, Space.FIGMA_CANVAS, Space.FIGMA_IMAGE)
        assert t.apply_box(Box(100, 0, 10, 10)) == Box(100, 50, 20, 20)

    def test_inverse_round_trips(self):
        t = Similarity(2.0, 3.0, -17.5, 42.0, Space.FIGMA_CANVAS, Space.FIGMA_IMAGE)
        box = Box(13.25, 7.5, 100.5, 22.25)
        back = t.inverse().apply_box(t.apply_box(box))
        assert back.x == pytest.approx(box.x, abs=1e-9)
        assert back.y == pytest.approx(box.y, abs=1e-9)
        assert back.width == pytest.approx(box.width, abs=1e-9)
        assert back.height == pytest.approx(box.height, abs=1e-9)

    def test_inverse_swaps_spaces(self):
        t = Similarity.isotropic(2.0, 0, 0, Space.WEB_CSS, Space.WEB_IMAGE)
        inv = t.inverse()
        assert inv.src is Space.WEB_IMAGE and inv.dst is Space.WEB_CSS

    def test_then_composes_correctly(self):
        canvas_to_img = Similarity.isotropic(2.0, 10, 20, Space.FIGMA_CANVAS, Space.FIGMA_IMAGE)
        img_to_web = Similarity.isotropic(0.5, -5, -5, Space.FIGMA_IMAGE, Space.WEB_IMAGE)
        composed = canvas_to_img.then(img_to_web)

        assert composed.src is Space.FIGMA_CANVAS and composed.dst is Space.WEB_IMAGE
        # Composition must equal applying the two maps in sequence.
        direct = img_to_web.apply_box(canvas_to_img.apply_box(Box(3, 4, 5, 6)))
        chained = composed.apply_box(Box(3, 4, 5, 6))
        assert chained.x == pytest.approx(direct.x)
        assert chained.y == pytest.approx(direct.y)
        assert chained.width == pytest.approx(direct.width)
        assert chained.height == pytest.approx(direct.height)

    def test_then_raises_on_space_mismatch(self):
        """The assertion this whole module exists for."""
        figma = Similarity.isotropic(2.0, 0, 0, Space.FIGMA_CANVAS, Space.FIGMA_IMAGE)
        web = Similarity.isotropic(2.0, 0, 0, Space.WEB_CSS, Space.WEB_IMAGE)
        with pytest.raises(SpaceMismatchError):
            figma.then(web)

    def test_then_inverse_is_identity(self):
        t = Similarity(2.0, 2.0, 13.0, -7.0, Space.WEB_CSS, Space.WEB_IMAGE)
        ident = t.then(t.inverse())
        assert ident.sx == pytest.approx(1.0)
        assert ident.sy == pytest.approx(1.0)
        assert ident.tx == pytest.approx(0.0)
        assert ident.ty == pytest.approx(0.0)
        assert ident.src is Space.WEB_CSS and ident.dst is Space.WEB_CSS

    def test_anisotropy(self):
        assert Similarity.isotropic(2.0, 0, 0, Space.WEB_CSS, Space.WEB_IMAGE).anisotropy == 0.0
        # sy is 10% larger than sx.
        assert Similarity(2.0, 2.2, 0, 0, Space.WEB_CSS, Space.WEB_IMAGE).anisotropy == pytest.approx(0.1)

    def test_to_isotropic_keeps_translation(self):
        t = Similarity(2.0, 3.0, 11.0, 13.0, Space.WEB_CSS, Space.WEB_IMAGE).to_isotropic()
        assert t.sx == t.sy == pytest.approx(2.5)
        assert (t.tx, t.ty) == (11.0, 13.0)

    def test_to_isotropic_explicit_scale(self):
        t = Similarity(2.0, 3.0, 0, 0, Space.WEB_CSS, Space.WEB_IMAGE).to_isotropic(2.0)
        assert t.sx == t.sy == 2.0

    def test_identity(self):
        t = Similarity.identity(Space.FIGMA_IMAGE)
        assert t.is_identity
        assert t.src is t.dst is Space.FIGMA_IMAGE
        assert t.apply_box(Box(1, 2, 3, 4)) == Box(1, 2, 3, 4)

    def test_to_cv_affine(self):
        rows = Similarity(2.0, 3.0, 10.0, 20.0, Space.WEB_CSS, Space.WEB_IMAGE).to_cv_affine()
        assert rows == ((2.0, 0.0, 10.0), (0.0, 3.0, 20.0))

    def test_dict_round_trip(self):
        t = Similarity(2.0, 2.5, -3.5, 4.25, Space.FIGMA_CANVAS, Space.WEB_IMAGE)
        assert Similarity.from_dict(t.to_dict()) == t

    def test_negative_scale_keeps_box_normalized(self):
        """A mirrored map should still produce a positive-extent box."""
        t = Similarity(-1.0, 1.0, 100, 0, Space.WEB_CSS, Space.WEB_IMAGE)
        out = t.apply_box(Box(10, 0, 20, 5))
        assert out.width == pytest.approx(20)
        assert out.x == pytest.approx(70)
        assert not math.isnan(out.x)
