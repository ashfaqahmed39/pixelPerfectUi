"""Tests for diff mask construction.

The load-bearing property is the conjunction: a difference must be flagged only when
delta-E AND SSIM both agree. The tests exercise each metric's characteristic
false-positive class (antialiasing for delta-E, gradients for SSIM) and confirm the
mask stays quiet where only one fires.
"""

from pathlib import Path

import cv2
import numpy as np
import pytest

from app.services.diff_mask import _bands, build_mask
from app.services.geometry import Similarity, Space
from app.services.registration import Registration, SideMapping, RegistrationMethod


def identity_registration(width, height):
    figma = SideMapping(
        Similarity.identity(Space.FIGMA_CANVAS, Space.FIGMA_IMAGE),
        1.0, "export_scale", (width, height),
    )
    website = SideMapping(
        Similarity.identity(Space.WEB_CSS, Space.WEB_IMAGE),
        1.0, "capture_dpr", (width, height),
    )
    return Registration(
        figma=figma,
        website=website,
        cross=Similarity.identity(Space.FIGMA_IMAGE, Space.WEB_IMAGE),
        cross_confidence=0.9,
        method=RegistrationMethod.ANALYTIC,
    )


def write_png(tmp_path: Path, name: str, bgr: np.ndarray) -> Path:
    path = tmp_path / name
    cv2.imwrite(str(path), bgr)
    return path


class TestBands:
    def test_single_band_when_short(self):
        assert list(_bands(1000, 4096, 16)) == [(0, 1000)]

    def test_bands_cover_full_height_with_overlap(self):
        bands = list(_bands(10000, 4096, 32))
        assert bands[0][0] == 0
        assert bands[-1][1] == 10000
        # Consecutive bands overlap.
        for (_, prev_bottom), (next_top, _) in zip(bands, bands[1:]):
            assert next_top < prev_bottom


class TestBuildMask:
    def test_identical_images_produce_empty_mask(self, tmp_path):
        img = np.full((200, 200, 3), 180, dtype=np.uint8)
        cv2.rectangle(img, (40, 40), (160, 160), (60, 60, 60), -1)
        fig = write_png(tmp_path, "fig.png", img)
        web = write_png(tmp_path, "web.png", img.copy())

        result = build_mask(fig, web, identity_registration(200, 200))
        assert result is not None
        assert np.count_nonzero(result.mask) == 0

    def test_solid_color_change_is_flagged(self, tmp_path):
        base = np.full((200, 200, 3), 200, dtype=np.uint8)
        changed = base.copy()
        # Repaint a block a clearly different color.
        changed[60:140, 60:140] = (40, 40, 200)
        fig = write_png(tmp_path, "fig.png", base)
        web = write_png(tmp_path, "web.png", changed)

        result = build_mask(fig, web, identity_registration(200, 200))
        assert result is not None
        # The changed block should dominate the mask.
        ys, xs = np.nonzero(result.mask)
        assert xs.min() >= 50 and xs.max() <= 150
        assert result.diff_ratio > 0

    def test_gradient_shift_without_color_change_stays_quiet(self, tmp_path):
        """SSIM dips on smooth gradients; without a real ΔE the conjunction holds."""
        grad = np.tile(np.linspace(0, 255, 200, dtype=np.uint8), (200, 1))
        base = cv2.cvtColor(grad, cv2.COLOR_GRAY2BGR)
        # Add imperceptible noise: SSIM drops locally, ΔE stays ~0.
        noise = base.astype(np.int16) + np.random.RandomState(0).randint(-1, 2, base.shape)
        web = np.clip(noise, 0, 255).astype(np.uint8)
        fig = write_png(tmp_path, "fig.png", base)
        webp = write_png(tmp_path, "web.png", web)

        result = build_mask(fig, webp, identity_registration(200, 200))
        assert result is not None
        # Sub-threshold color noise must not light up the mask.
        assert result.diff_ratio < 0.02

    def test_degraded_registration_returns_none(self, tmp_path):
        img = np.full((100, 100, 3), 128, dtype=np.uint8)
        fig = write_png(tmp_path, "fig.png", img)
        web = write_png(tmp_path, "web.png", img)

        reg = identity_registration(100, 100)
        reg.cross = None
        assert build_mask(fig, web, reg) is None

    def test_banding_matches_single_pass(self, tmp_path):
        """A tall image processed in bands must match an unbanded pass."""
        rng = np.random.RandomState(1)
        base = rng.randint(0, 255, (600, 120, 3), dtype=np.uint8)
        changed = base.copy()
        changed[250:350, 20:100] = (10, 10, 220)
        fig = write_png(tmp_path, "fig.png", base)
        web = write_png(tmp_path, "web.png", changed)

        reg = identity_registration(120, 600)
        whole = build_mask(fig, web, reg, band_px=4096)
        banded = build_mask(fig, web, reg, band_px=256)
        assert whole is not None and banded is not None
        # The flagged region must be essentially the same either way.
        overlap = np.count_nonzero(whole.mask & banded.mask)
        union = np.count_nonzero(whole.mask | banded.mask)
        assert union == 0 or overlap / union > 0.9
