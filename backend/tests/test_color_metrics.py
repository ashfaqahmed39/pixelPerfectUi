"""Tests for color metrics (CIEDE2000)."""

import numpy as np
import pytest

from app.utils.color_metrics import (
    delta_e2000_map,
    delta_e2000_pair,
    rgb_from_any,
    severity_for_delta_e,
)


class TestDeltaE:
    def test_identical_colors_are_zero(self):
        assert delta_e2000_pair((120, 80, 200), (120, 80, 200)) == pytest.approx(0.0, abs=1e-6)

    def test_white_vs_black_is_large(self):
        assert delta_e2000_pair((255, 255, 255), (0, 0, 0)) > 90

    def test_map_shape_and_zero_on_equal(self):
        a = np.full((10, 10, 3), (100, 150, 200), dtype=np.uint8)
        out = delta_e2000_map(a, a.copy())
        assert out.shape == (10, 10)
        assert out.dtype == np.float32
        assert float(out.max()) == pytest.approx(0.0, abs=1e-5)

    def test_map_rejects_shape_mismatch(self):
        with pytest.raises(ValueError):
            delta_e2000_map(np.zeros((4, 4, 3), np.uint8), np.zeros((5, 5, 3), np.uint8))

    def test_severity_bands(self):
        assert severity_for_delta_e(0.5) == "imperceptible"
        assert severity_for_delta_e(2.0) == "subtle"
        assert severity_for_delta_e(4.0) == "noticeable"
        assert severity_for_delta_e(8.0) == "clear"
        assert severity_for_delta_e(20.0) == "different_color"


class TestRgbFromAny:
    def test_hex_long_and_short(self):
        assert rgb_from_any("#ff8800") == (255, 136, 0)
        assert rgb_from_any("#f80") == (255, 136, 0)

    def test_rgb_string(self):
        assert rgb_from_any("rgb(10, 20, 30)") == (10, 20, 30)
        assert rgb_from_any("rgba(10,20,30,0.5)") == (10, 20, 30)

    def test_sequence(self):
        assert rgb_from_any([1, 2, 3]) == (1, 2, 3)

    def test_garbage_is_none(self):
        assert rgb_from_any(None) is None
        assert rgb_from_any("not a color") is None
        assert rgb_from_any("#zz") is None
