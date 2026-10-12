"""Diff mask construction: where do these two images actually differ?

Two design decisions carry most of the weight here.

**Registered warping, not resizing.** The website screenshot is warped into Figma
image space through the registration transform, which is isotropic by construction.
The previous implementation resized both images to the *minimum* of their widths and
heights independently, which stretches whichever image is taller and guarantees a
vertical smear of false differences down the entire page.

**A conjunction, not a union.** ``mask = (ΔE > threshold) AND (SSIM < floor)``. Each
metric alone has a characteristic failure mode on this workload:

* ΔE alone fires on font hinting and subpixel antialiasing -- every glyph edge
  differs between a Figma raster and a browser raster, at high ΔE, while remaining
  structurally identical (high SSIM).
* SSIM alone fires on smooth gradients and flat fills, where local variance is tiny
  so the statistic is unstable, while the actual color error is negligible.

Requiring both suppresses each other's noise. Text and gradients are exactly what UI
screenshots are mostly made of, so this is the difference between a usable mask and
one lit up everywhere.

Tall pages are processed in horizontal bands. A 2880x12000 canvas holds ~1.4 GB in
float32 across the maps this needs; banding is not an optimization, it is what keeps
the worker from being OOM-killed on a long landing page.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

import cv2
import numpy as np
from skimage.metrics import structural_similarity

from app.config import get_settings
from app.services.geometry import Box
from app.services.registration import Registration
from app.utils.color_metrics import delta_e2000_map

logger = logging.getLogger(__name__)
settings = get_settings()

# Sentinel border value for pixels the warp could not fill. Pure magenta is chosen
# because it is vanishingly rare in real UI and is checked exactly, not by threshold.
SENTINEL_BGR = (255, 0, 255)

SSIM_WINDOW = 7
MIN_BAND_PX = 256


@dataclass
class MaskResult:
    """A diff mask in FIGMA_IMAGE space, plus the evidence behind it."""

    mask: np.ndarray  # uint8, 0 or 255
    delta_e: np.ndarray  # float32
    ssim_map: np.ndarray  # float32, 0..1
    warped_website: np.ndarray  # BGR, website resampled into figma image space
    coverage: float  # fraction of the canvas the warp could fill
    diff_ratio: float  # fraction of covered pixels flagged as different
    mean_delta_e: float
    ssim_score: float
    canvas_size: Tuple[int, int]  # (width, height)
    warnings: List[str] = field(default_factory=list)

    @property
    def is_usable(self) -> bool:
        """Below ~40% coverage the two images barely overlap; a mask means little."""
        return self.coverage >= 0.4 and self.mask.size > 0


def build_mask(
    figma_png: Path,
    website_png: Path,
    registration: Registration,
    *,
    delta_e_threshold: Optional[float] = None,
    ssim_floor: Optional[float] = None,
    antialias_dilate_px: Optional[int] = None,
    band_px: Optional[int] = None,
    ignore_regions: Sequence[Box] = (),
) -> Optional[MaskResult]:
    """Build a diff mask, or None if the inputs cannot be registered."""
    delta_e_threshold = (
        settings.VISUAL_DELTA_E_THRESHOLD if delta_e_threshold is None else delta_e_threshold
    )
    ssim_floor = settings.VISUAL_SSIM_FLOOR if ssim_floor is None else ssim_floor
    antialias_dilate_px = (
        settings.VISUAL_ANTIALIAS_DILATE_PX if antialias_dilate_px is None else antialias_dilate_px
    )
    band_px = max(MIN_BAND_PX, settings.VISUAL_MASK_BAND_PX if band_px is None else band_px)

    if registration.cross is None:
        logger.info("DiffMask skipped: registration degraded (%s)", registration.degraded_reason)
        return None

    figma = cv2.imread(str(figma_png), cv2.IMREAD_COLOR)
    website = cv2.imread(str(website_png), cv2.IMREAD_COLOR)
    if figma is None or website is None:
        logger.warning("DiffMask skipped: could not read %s or %s", figma_png, website_png)
        return None

    started = time.perf_counter()
    height, width = figma.shape[:2]
    warnings: List[str] = []

    warped = _warp_website_to_figma(website, registration, width, height)
    covered = ~np.all(warped == np.array(SENTINEL_BGR, dtype=np.uint8), axis=2)
    coverage = float(np.count_nonzero(covered)) / max(1, covered.size)
    if coverage < 0.9:
        warnings.append("partial_coverage")

    mask = np.zeros((height, width), dtype=np.uint8)
    delta_e = np.zeros((height, width), dtype=np.float32)
    ssim_map = np.zeros((height, width), dtype=np.float32)

    figma_rgb_full = cv2.cvtColor(figma, cv2.COLOR_BGR2RGB)
    warped_rgb_full = cv2.cvtColor(warped, cv2.COLOR_BGR2RGB)
    figma_gray_full = cv2.cvtColor(figma, cv2.COLOR_BGR2GRAY)
    warped_gray_full = cv2.cvtColor(warped, cv2.COLOR_BGR2GRAY)

    # Bands overlap by the SSIM window so no row is scored with a truncated
    # neighbourhood, then only the interior of each band is written back.
    overlap = max(SSIM_WINDOW, antialias_dilate_px * 2 + 2)
    for top, bottom in _bands(height, band_px, overlap):
        band_delta = delta_e2000_map(figma_rgb_full[top:bottom], warped_rgb_full[top:bottom])
        band_ssim = _ssim_map(figma_gray_full[top:bottom], warped_gray_full[top:bottom])

        band_mask = (band_delta > delta_e_threshold) & (band_ssim < ssim_floor)
        band_mask = _suppress_antialiasing(
            band_mask, figma_gray_full[top:bottom], band_delta,
            delta_e_threshold, antialias_dilate_px,
        )

        write_top = top if top == 0 else top + overlap // 2
        write_bottom = bottom if bottom == height else bottom - overlap // 2
        src_from = write_top - top
        src_to = src_from + (write_bottom - write_top)

        delta_e[write_top:write_bottom] = band_delta[src_from:src_to]
        ssim_map[write_top:write_bottom] = band_ssim[src_from:src_to]
        mask[write_top:write_bottom] = band_mask[src_from:src_to].astype(np.uint8) * 255

    # Uncovered pixels are unknown, not different.
    mask[~covered] = 0
    for box in ignore_regions:
        _zero_box(mask, box)

    covered_count = max(1, int(np.count_nonzero(covered)))
    diff_ratio = float(np.count_nonzero(mask)) / covered_count
    mean_delta_e = float(delta_e[covered].mean()) if covered.any() else 0.0
    ssim_score = float(ssim_map[covered].mean()) if covered.any() else 0.0

    logger.info(
        "DiffMask %dx%d coverage=%.3f diff_ratio=%.4f mean_deltaE=%.2f ssim=%.4f "
        "bands=%d elapsed_ms=%d%s",
        width, height, coverage, diff_ratio, mean_delta_e, ssim_score,
        len(list(_bands(height, band_px, overlap))),
        int((time.perf_counter() - started) * 1000),
        f" warnings={warnings}" if warnings else "",
    )

    return MaskResult(
        mask=mask,
        delta_e=delta_e,
        ssim_map=ssim_map,
        warped_website=warped,
        coverage=coverage,
        diff_ratio=diff_ratio,
        mean_delta_e=mean_delta_e,
        ssim_score=ssim_score,
        canvas_size=(width, height),
        warnings=warnings,
    )


def _warp_website_to_figma(
    website: np.ndarray, registration: Registration, width: int, height: int
) -> np.ndarray:
    """Resample the website screenshot into Figma image space.

    ``INTER_AREA`` is correct when downscaling (the common case at 2x DPR against a
    2x export) and avoids the aliasing that ``INTER_LINEAR`` would introduce -- which
    would then be indistinguishable from a real difference.
    """
    cross = registration.cross
    matrix = np.array(cross.to_cv_affine(), dtype=np.float64)
    interpolation = cv2.INTER_AREA if cross.mean_scale > 1.0 else cv2.INTER_LINEAR

    return cv2.warpAffine(
        website,
        matrix,
        (width, height),
        flags=interpolation | cv2.WARP_INVERSE_MAP,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=SENTINEL_BGR,
    )


def _bands(height: int, band_px: int, overlap: int):
    """Yield (top, bottom) row ranges covering ``height`` with overlap."""
    if height <= band_px:
        yield (0, height)
        return

    step = max(MIN_BAND_PX, band_px - overlap)
    top = 0
    while top < height:
        bottom = min(height, top + band_px)
        yield (top, bottom)
        if bottom >= height:
            break
        top += step


def _ssim_map(gray_a: np.ndarray, gray_b: np.ndarray) -> np.ndarray:
    """Per-pixel SSIM. Returns all-ones if the band is too small to window."""
    if min(gray_a.shape) < SSIM_WINDOW:
        return np.ones(gray_a.shape, dtype=np.float32)
    _score, full = structural_similarity(
        gray_a, gray_b, win_size=SSIM_WINDOW, full=True, data_range=255
    )
    return full.astype(np.float32)


def _suppress_antialiasing(
    mask: np.ndarray,
    figma_gray: np.ndarray,
    delta_e: np.ndarray,
    threshold: float,
    dilate_px: int,
) -> np.ndarray:
    """Raise the bar inside edge bands, where rasterizer disagreement is expected.

    Figma and Chromium hint and antialias text differently, so every glyph boundary
    carries a real color delta that is not a design defect. Within a few pixels of an
    edge we demand 3x the threshold before believing it.
    """
    if dilate_px <= 0:
        return mask

    edges = cv2.Canny(figma_gray, 60, 160)
    kernel = np.ones((dilate_px * 2 + 1, dilate_px * 2 + 1), dtype=np.uint8)
    edge_band = cv2.dilate(edges, kernel, iterations=1) > 0

    strict = delta_e > (threshold * 3.0)
    return np.where(edge_band, mask & strict, mask)


def _zero_box(mask: np.ndarray, box: Box) -> None:
    height, width = mask.shape[:2]
    clipped, _ = box.clipped_to(width, height)
    if clipped is None:
        return
    mask[
        int(clipped.y) : int(clipped.bottom),
        int(clipped.x) : int(clipped.right),
    ] = 0
