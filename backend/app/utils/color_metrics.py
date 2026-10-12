"""Perceptual color difference metrics.

Uses CIEDE2000 (via scikit-image) rather than the weighted-RGB approximation the
codebase carried previously. The distinction matters for design QA: RGB distance
badly under-reports differences in dark and saturated regions, so a genuinely wrong
brand color can score as a smaller error than harmless font antialiasing.

A ΔE2000 of ~1.0 is the just-noticeable difference for a trained observer; 2.3 is
the threshold ``looks-same`` uses by default and what we adopt for diff masks.
"""

from __future__ import annotations

from typing import Optional, Sequence, Tuple

import numpy as np
from skimage.color import deltaE_ciede2000, rgb2lab

# Just-noticeable difference bands, used to turn a ΔE into a severity.
JND = 1.0
NOTICEABLE = 2.3
CLEARLY_DIFFERENT = 5.0
DIFFERENT_COLOR = 11.0


def delta_e2000_map(rgb_a: np.ndarray, rgb_b: np.ndarray) -> np.ndarray:
    """Per-pixel CIEDE2000 between two uint8 RGB images of identical shape.

    Returns float32 to halve the memory of a full-page map; a ΔE never needs more
    precision than that.
    """
    if rgb_a.shape != rgb_b.shape:
        raise ValueError(f"shape mismatch: {rgb_a.shape} vs {rgb_b.shape}")

    lab_a = rgb2lab(_as_float(rgb_a))
    lab_b = rgb2lab(_as_float(rgb_b))
    return deltaE_ciede2000(lab_a, lab_b).astype(np.float32)


def delta_e2000_pair(rgb_a: Sequence[float], rgb_b: Sequence[float]) -> float:
    """CIEDE2000 between two individual RGB triples (0-255)."""
    a = np.asarray(rgb_a, dtype=np.float64).reshape(1, 1, 3) / 255.0
    b = np.asarray(rgb_b, dtype=np.float64).reshape(1, 1, 3) / 255.0
    return float(deltaE_ciede2000(rgb2lab(a), rgb2lab(b))[0, 0])


def severity_for_delta_e(delta_e: float) -> str:
    """Map a ΔE onto a human-meaningful band."""
    if delta_e < JND:
        return "imperceptible"
    if delta_e < NOTICEABLE:
        return "subtle"
    if delta_e < CLEARLY_DIFFERENT:
        return "noticeable"
    if delta_e < DIFFERENT_COLOR:
        return "clear"
    return "different_color"


def _as_float(rgb: np.ndarray) -> np.ndarray:
    """Normalize to the float 0-1 RGB that ``rgb2lab`` expects."""
    if rgb.dtype == np.uint8:
        return rgb.astype(np.float64) / 255.0
    return np.clip(rgb.astype(np.float64), 0.0, 1.0)


def rgb_from_any(value: Optional[object]) -> Optional[Tuple[int, int, int]]:
    """Best-effort RGB triple from a hex string, rgb() string, or sequence."""
    if value is None:
        return None
    if isinstance(value, (tuple, list)) and len(value) >= 3:
        try:
            return (int(value[0]), int(value[1]), int(value[2]))
        except (TypeError, ValueError):
            return None

    text = str(value).strip()
    if not text:
        return None

    if text.startswith("#"):
        digits = text[1:]
        if len(digits) == 3:
            digits = "".join(ch * 2 for ch in digits)
        if len(digits) >= 6:
            try:
                return (
                    int(digits[0:2], 16),
                    int(digits[2:4], 16),
                    int(digits[4:6], 16),
                )
            except ValueError:
                return None
        return None

    if text.lower().startswith("rgb"):
        inner = text[text.find("(") + 1 : text.rfind(")")]
        parts = [p.strip() for p in inner.replace("/", ",").split(",")]
        try:
            return (int(float(parts[0])), int(float(parts[1])), int(float(parts[2])))
        except (IndexError, ValueError):
            return None

    return None
