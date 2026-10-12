"""Geometric registration between Figma exports and website screenshots.

The problem this solves
----------------------
Every difference the comparator finds carries coordinates in one of two *source*
spaces: Figma canvas units (``absoluteBoundingBox``) or CSS pixels
(``getBoundingClientRect``). To draw a marker or cut a crop we need those in
*image* space -- pixels of the exported Figma PNG or of the Playwright screenshot.

Both of those mappings are **analytically known**:

* Figma exports at a fixed ``export_scale`` (currently 2), reported in
  ``figma_data["image_export_settings"]["scale"]``, with the frame origin in
  ``selected_node_bounds``. So ``img = (canvas - origin) * scale``.
* Playwright captures at ``capture_dpr`` (2 for fullpage/component), reported in
  ``screenshot_metadata["capture_dpr"]``. So ``img = css * dpr``.

The previous implementation discarded both and *re-derived* independent per-axis
scales from image dimensions (``img_width/extent_w``, ``img_height/extent_h``).
That silently disagrees with the true scale -- differently on each axis -- when
Figma bleeds stroke/effect padding into an export, or when Chromium's full-page
stitching height differs from ``page_height * dpr``.

So: use the analytic value, and **sanity-check** it rather than deriving it.

Why an estimated cross-registration is still needed
--------------------------------------------------
The DOM bounds and the screenshot come from two different page loads
(``web_analyzer.analyze_website`` opens a page for ``capture_screenshot`` and
another for ``extract_dom_structure``, and the latter does not even set
``device_scale_factor``). Lazy content, animation state and scroll position can
genuinely differ between them. The analytic mapping is therefore the *prior*; a
robust fit over text anchors is the *verification*. When the two disagree the
prior wins, but the residual statistics tell us how much to trust the result --
and at low confidence we say "location unavailable" instead of guessing.

Estimators are hand-rolled (Theil-Sen + RANSAC over <=500 anchors) so this module
depends on nothing beyond the standard library.
"""

from __future__ import annotations

import logging
import math
import random
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.services.geometry import Box, Similarity, Space

logger = logging.getLogger(__name__)


# --- Tunables (mirrored into Settings; these are the fallback defaults) --------

DEFAULT_MIN_ANCHORS = 6
DEFAULT_INLIER_PX = 12.0
DEFAULT_MAX_ANISOTROPY = 0.08
DEFAULT_MIN_CONFIDENCE = 0.45

TRUSTWORTHY_CONFIDENCE = 0.75

# Analytic-vs-estimate disagreement beyond which the analytic prior wins.
PRIOR_SCALE_TOLERANCE = 0.08
PRIOR_TRANSLATION_FLOOR_PX = 24.0
PRIOR_TRANSLATION_FRACTION = 0.02

# Confidence granted to the analytic prior when it stands alone. Two tiers, because
# "the browser told us the DPR and Figma told us the export scale" is materially
# stronger evidence than "we guessed a scale from image dimensions" -- and pinning
# both at the same value would mark every finding approximate on jobs whose geometry
# is in fact exactly known.
PRIOR_CONFIDENCE_EXACT = 0.85
PRIOR_CONFIDENCE_INFERRED = 0.70

# Side-mapping sources whose scale is declared by the tool that produced the image,
# not inferred from it.
EXACT_MAPPING_SOURCES = frozenset(
    {"export_scale", "export_scale_padded", "capture_dpr", "component_box", "upload_identity"}
)

RANSAC_ITERATIONS = 200
MAX_ANCHORS = 500

# Figma export padding tolerances (fraction of implied-vs-declared scale error).
FIGMA_EXPORT_EXACT_TOLERANCE = 0.02
FIGMA_EXPORT_PADDING_TOLERANCE = 0.12

# Website mapping cross-check tolerances.
WEBSITE_WIDTH_TOLERANCE = 0.01
WEBSITE_HEIGHT_TOLERANCE = 0.03
FULLPAGE_TRUNCATION_RATIO = 0.98


class RegistrationMethod(str, Enum):
    """How the cross-registration was arrived at."""

    ANALYTIC = "analytic"
    """Known DPR / export scale; anchors agreed or were unavailable."""

    ANCHOR_REFINED = "anchor_refined"
    """Analytic prior refined by an anchor fit that agreed with it."""

    ANCHOR_ONLY = "anchor_only"
    """No usable analytic prior; the anchor fit stands alone."""

    DEGRADED = "degraded"
    """Nothing trustworthy. No cross transform is produced."""


@dataclass
class SideMapping:
    """Source-space to image-space mapping for ONE side of the comparison."""

    transform: Similarity
    confidence: float
    source: str
    image_size: Tuple[int, int]
    warnings: List[str] = field(default_factory=list)

    @property
    def is_trustworthy(self) -> bool:
        return self.confidence >= TRUSTWORTHY_CONFIDENCE

    def to_dict(self) -> Dict[str, Any]:
        return {
            "transform": self.transform.to_dict(),
            "confidence": round(self.confidence, 4),
            "source": self.source,
            "image_size": list(self.image_size),
            "warnings": list(self.warnings),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SideMapping":
        size = data.get("image_size") or [0, 0]
        return cls(
            transform=Similarity.from_dict(data["transform"]),
            confidence=float(data.get("confidence", 0.0)),
            source=str(data.get("source", "unknown")),
            image_size=(int(size[0]), int(size[1])),
            warnings=list(data.get("warnings") or []),
        )


@dataclass
class Anchor:
    """A corresponding pair of boxes, already in image space on both sides."""

    figma_image: Box
    web_image: Box
    weight: float
    label: str


@dataclass
class Registration:
    """The complete geometric relationship between a design and an implementation."""

    figma: SideMapping
    website: SideMapping
    cross: Optional[Similarity]
    cross_confidence: float
    method: RegistrationMethod
    anchor_count: int = 0
    inlier_count: int = 0
    residual_px_p50: float = 0.0
    residual_px_p95: float = 0.0
    anisotropy: float = 0.0
    degraded_reason: Optional[str] = None

    @property
    def is_degraded(self) -> bool:
        return self.method is RegistrationMethod.DEGRADED or self.cross is None

    @property
    def is_trustworthy(self) -> bool:
        return self.cross_confidence >= TRUSTWORTHY_CONFIDENCE and not self.is_degraded

    def figma_box(self, canvas_bounds: Optional[Dict[str, Any]]) -> Optional[Box]:
        """Map raw Figma canvas bounds into exported-PNG pixels."""
        box = Box.from_bounds(canvas_bounds)
        if box is None or self.figma.confidence < DEFAULT_MIN_CONFIDENCE:
            return None
        return self.figma.transform.apply_box(box)

    def website_box(self, css_bounds: Optional[Dict[str, Any]]) -> Optional[Box]:
        """Map raw CSS-pixel bounds into screenshot pixels."""
        box = Box.from_bounds(css_bounds)
        if box is None or self.website.confidence < DEFAULT_MIN_CONFIDENCE:
            return None
        return self.website.transform.apply_box(box)

    def figma_to_website(self, figma_image_box: Box) -> Optional[Box]:
        """Project a box from Figma image space into website image space."""
        if self.cross is None:
            return None
        return self.cross.apply_box(figma_image_box)

    def website_to_figma(self, web_image_box: Box) -> Optional[Box]:
        if self.cross is None:
            return None
        return self.cross.inverse().apply_box(web_image_box)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "figma": self.figma.to_dict(),
            "website": self.website.to_dict(),
            "cross": self.cross.to_dict() if self.cross else None,
            "cross_confidence": round(self.cross_confidence, 4),
            "method": self.method.value,
            "anchor_count": self.anchor_count,
            "inlier_count": self.inlier_count,
            "residual_px_p50": round(self.residual_px_p50, 2),
            "residual_px_p95": round(self.residual_px_p95, 2),
            "anisotropy": round(self.anisotropy, 4),
            "degraded_reason": self.degraded_reason,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Registration":
        """Rehydrate a Registration pinned onto a DiffReport.

        This is how the background enrichment thread reuses the *same* numbers the
        synchronous pass computed, instead of re-deriving them and disagreeing.
        """
        cross = data.get("cross")
        return cls(
            figma=SideMapping.from_dict(data["figma"]),
            website=SideMapping.from_dict(data["website"]),
            cross=Similarity.from_dict(cross) if cross else None,
            cross_confidence=float(data.get("cross_confidence", 0.0)),
            method=RegistrationMethod(data.get("method", "degraded")),
            anchor_count=int(data.get("anchor_count", 0)),
            inlier_count=int(data.get("inlier_count", 0)),
            residual_px_p50=float(data.get("residual_px_p50", 0.0)),
            residual_px_p95=float(data.get("residual_px_p95", 0.0)),
            anisotropy=float(data.get("anisotropy", 0.0)),
            degraded_reason=data.get("degraded_reason"),
        )


# --- Analytic side mappings ---------------------------------------------------


def build_figma_mapping(figma_data: Dict[str, Any], img_width: int, img_height: int) -> SideMapping:
    """Map Figma canvas units to exported-PNG pixels.

    Prefers the declared ``image_export_settings.scale`` and only *checks* it
    against the image dimensions. When the check fails by a small amount the
    export has bled stroke/effect padding around the frame, so the scale is kept
    and the origin is corrected by half the surplus; when it fails badly the
    declared scale is not describing this image and we fall back to an isotropic
    fit over the design-token extent.
    """
    warnings: List[str] = []
    size = (int(img_width), int(img_height))

    if img_width <= 0 or img_height <= 0:
        return SideMapping(
            transform=Similarity.identity(Space.FIGMA_CANVAS, Space.FIGMA_IMAGE),
            confidence=0.0,
            source="no_image",
            image_size=size,
            warnings=["figma_image_missing"],
        )

    # An uploaded design image *is* the canvas -- there are no Figma coordinates
    # to translate, so identity is exactly right rather than a fallback.
    metadata = figma_data.get("metadata") or {}
    if str(metadata.get("source") or "").lower() == "upload" or figma_data.get("is_upload"):
        return SideMapping(
            transform=Similarity.identity(Space.FIGMA_CANVAS, Space.FIGMA_IMAGE),
            confidence=1.0,
            source="upload_identity",
            image_size=size,
        )

    declared_scale = _declared_export_scale(figma_data)
    bounds = Box.from_bounds(figma_data.get("selected_node_bounds"))

    if bounds is not None and declared_scale:
        implied_x = img_width / (bounds.width * declared_scale)
        implied_y = img_height / (bounds.height * declared_scale)
        error = max(abs(implied_x - 1.0), abs(implied_y - 1.0))

        if error <= FIGMA_EXPORT_EXACT_TOLERANCE:
            transform = _canvas_to_image(declared_scale, bounds)
            return SideMapping(transform, 1.0, "export_scale", size, warnings)

        if error <= FIGMA_EXPORT_PADDING_TOLERANCE:
            # Figma padded the export. The frame sits centred inside the surplus.
            pad_x = (img_width - bounds.width * declared_scale) / 2.0
            pad_y = (img_height - bounds.height * declared_scale) / 2.0
            transform = Similarity.isotropic(
                declared_scale,
                -bounds.x * declared_scale + pad_x,
                -bounds.y * declared_scale + pad_y,
                Space.FIGMA_CANVAS,
                Space.FIGMA_IMAGE,
            )
            warnings.append("figma_export_padding")
            return SideMapping(transform, 0.85, "export_scale_padded", size, warnings)

        warnings.append("figma_export_scale_mismatch")

    # No usable frame origin (or the declared scale did not describe this image):
    # fit the design-token extent, but keep it ISOTROPIC. A per-axis fit here is
    # what produced misplaced markers -- a design is never stretched non-uniformly.
    extent = _design_token_extent(figma_data, img_width, img_height)
    if extent is None:
        fallback_scale = declared_scale or 1.0
        warnings.append("figma_extent_unknown")
        return SideMapping(
            transform=Similarity.isotropic(
                fallback_scale, 0.0, 0.0, Space.FIGMA_CANVAS, Space.FIGMA_IMAGE
            ),
            confidence=0.4,
            source="assumed_scale",
            image_size=size,
            warnings=warnings,
        )

    scale = min(img_width / extent.width, img_height / extent.height)
    warnings.append("figma_extent_fit")
    return SideMapping(
        transform=_canvas_to_image(scale, extent),
        confidence=0.6,
        source="extent_ratio",
        image_size=size,
        warnings=warnings,
    )


def build_website_mapping(website_data: Dict[str, Any], img_width: int, img_height: int) -> SideMapping:
    """Map CSS pixels to screenshot pixels.

    The scale is ``capture_dpr`` -- known, isotropic, and reported by the capture
    itself. Everything else here is cross-checking it and locating the origin.
    """
    warnings: List[str] = []
    size = (int(img_width), int(img_height))

    if img_width <= 0 or img_height <= 0:
        return SideMapping(
            transform=Similarity.identity(Space.WEB_CSS, Space.WEB_IMAGE),
            confidence=0.0,
            source="no_image",
            image_size=size,
            warnings=["website_image_missing"],
        )

    metadata = website_data.get("screenshot_metadata") or {}
    page_metrics = metadata.get("page_metrics") or {}
    mode = str(metadata.get("mode") or "fullpage")

    dpr = _positive_float(metadata.get("capture_dpr"))
    if dpr is None:
        # Uploaded screenshots and app captures have no DPR to report.
        warnings.append("assumed_dpr_1")
        return SideMapping(
            transform=Similarity.identity(Space.WEB_CSS, Space.WEB_IMAGE),
            confidence=0.7,
            source="assumed_dpr",
            image_size=size,
            warnings=warnings,
        )

    # Scroll offset at capture time shifts the origin of every rect. Previously
    # ignored, which offset every marker on a page captured mid-scroll.
    scroll_x = float(page_metrics.get("scroll_x") or 0.0)
    scroll_y = float(page_metrics.get("scroll_y") or 0.0)

    if mode == "component":
        component_box = Box.from_bounds(metadata.get("component_box_css"))
        if component_box is not None:
            transform = Similarity.isotropic(
                dpr,
                -(component_box.x + scroll_x) * dpr,
                -(component_box.y + scroll_y) * dpr,
                Space.WEB_CSS,
                Space.WEB_IMAGE,
            )
            return SideMapping(transform, 1.0, "component_box", size, warnings)
        warnings.append("component_box_missing")

    confidence = 1.0
    css_width = _positive_float(page_metrics.get("page_width")) or _positive_float(
        (website_data.get("viewport") or {}).get("width")
    )
    css_height = _positive_float(page_metrics.get("page_height")) or _positive_float(
        derive_canvas_height_from_dom(website_data.get("dom_structure") or {})
    )

    if css_width:
        if abs(css_width * dpr / img_width - 1.0) > WEBSITE_WIDTH_TOLERANCE:
            warnings.append("website_width_mismatch")
            confidence = min(confidence, 0.8)
    else:
        warnings.append("page_width_unknown")
        confidence = min(confidence, 0.8)

    if css_height:
        height_ratio = img_height / (css_height * dpr)
        if height_ratio < FULLPAGE_TRUNCATION_RATIO:
            # Chromium clamps very tall full-page captures. An isotropic scale plus
            # translation cannot absorb that, so flag it and let evidence
            # generation clip to the covered region rather than project into
            # pixels that do not exist.
            warnings.append("fullpage_truncated")
            confidence = min(confidence, 0.8)
        elif abs(height_ratio - 1.0) > WEBSITE_HEIGHT_TOLERANCE:
            warnings.append("fullpage_height_mismatch")
            confidence = min(confidence, 0.8)
    else:
        warnings.append("page_height_unknown")
        confidence = min(confidence, 0.8)

    if scroll_x or scroll_y:
        warnings.append("nonzero_scroll_at_capture")

    transform = Similarity.isotropic(
        dpr, -scroll_x * dpr, -scroll_y * dpr, Space.WEB_CSS, Space.WEB_IMAGE
    )
    return SideMapping(transform, confidence, "capture_dpr", size, warnings)


def derive_canvas_height_from_dom(root: Dict[str, Any]) -> float:
    """Deepest bottom edge in a DOM tree, as a page-height fallback."""
    max_bottom = 0.0

    def walk(node: Any) -> None:
        nonlocal max_bottom
        if not isinstance(node, dict):
            return
        bounds = node.get("bounds") or {}
        try:
            max_bottom = max(max_bottom, float(bounds.get("y") or 0) + float(bounds.get("height") or 0))
        except (TypeError, ValueError):
            pass
        for child in node.get("children") or []:
            walk(child)

    walk(root)
    return max_bottom


def _canvas_to_image(scale: float, frame: Box) -> Similarity:
    return Similarity.isotropic(
        scale, -frame.x * scale, -frame.y * scale, Space.FIGMA_CANVAS, Space.FIGMA_IMAGE
    )


def _declared_export_scale(figma_data: Dict[str, Any]) -> Optional[float]:
    settings = figma_data.get("image_export_settings") or {}
    return _positive_float(settings.get("scale"))


def _design_token_extent(figma_data: Dict[str, Any], img_width: int, img_height: int) -> Optional[Box]:
    tokens = figma_data.get("design_tokens") or []
    boxes = [b for b in (Box.from_bounds(t.get("bounds")) for t in tokens if isinstance(t, dict)) if b]
    if not boxes:
        return None
    extent = boxes[0]
    for box in boxes[1:]:
        extent = extent.union(box)
    if extent.width <= 0 or extent.height <= 0:
        return None
    return extent


def _positive_float(value: Any) -> Optional[float]:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out > 0 else None


# --- Robust 1-D estimators ----------------------------------------------------
#
# Under an axis-aligned similarity map the x and y axes are independent, so the
# whole problem reduces to two robust line fits (w = s*f + t). No matrix algebra.


@dataclass
class AxisFit:
    scale: float
    translation: float
    inliers: List[int]
    residuals: List[float]

    @property
    def inlier_count(self) -> int:
        return len(self.inliers)

    @property
    def residual_p50(self) -> float:
        return _percentile(self.residuals, 50)

    @property
    def residual_p95(self) -> float:
        return _percentile(self.residuals, 95)


def theil_sen_fit(pairs: Sequence[Tuple[float, float]], min_span: float = 4.0) -> Optional[Tuple[float, float]]:
    """Median of pairwise slopes: 29% breakdown point, no iteration, no seed.

    Pairs closer together than ``min_span`` on the source axis are skipped -- their
    slope estimate is dominated by measurement noise.
    """
    n = len(pairs)
    if n < 2:
        return None

    slopes: List[float] = []
    for i in range(n):
        fi, wi = pairs[i]
        for j in range(i + 1, n):
            fj, wj = pairs[j]
            span = fj - fi
            if abs(span) < min_span:
                continue
            slopes.append((wj - wi) / span)

    if not slopes:
        return None

    scale = _median(slopes)
    if scale == 0 or not math.isfinite(scale):
        return None
    translation = _median([w - scale * f for f, w in pairs])
    return scale, translation


def ransac_fit(
    pairs: Sequence[Tuple[float, float]],
    inlier_px: float,
    iterations: int = RANSAC_ITERATIONS,
    seed: int = 0x5EED,
) -> Optional[Tuple[float, float]]:
    """Two-point minimal-sample RANSAC, then least-squares on the consensus set.

    Seeded deterministically: the same inputs must always give the same report.
    """
    n = len(pairs)
    if n < 2:
        return None

    rng = random.Random(seed)
    best_inliers: List[int] = []
    best_error = float("inf")

    for _ in range(iterations):
        i, j = rng.randrange(n), rng.randrange(n)
        if i == j:
            continue
        fi, wi = pairs[i]
        fj, wj = pairs[j]
        if abs(fj - fi) < 4.0:
            continue

        scale = (wj - wi) / (fj - fi)
        if scale == 0 or not math.isfinite(scale):
            continue
        translation = wi - scale * fi

        inliers = []
        error = 0.0
        for k, (f, w) in enumerate(pairs):
            residual = abs(scale * f + translation - w)
            if residual <= inlier_px:
                inliers.append(k)
                error += residual

        if len(inliers) > len(best_inliers) or (
            len(inliers) == len(best_inliers) and error < best_error
        ):
            best_inliers, best_error = inliers, error

    if len(best_inliers) < 2:
        return None

    return _least_squares([pairs[k] for k in best_inliers])


def fit_axis(pairs: Sequence[Tuple[float, float]], inlier_px: float) -> Optional[AxisFit]:
    """Fit one axis with both estimators and keep the better one.

    "Better" is more inliers, tie-broken on p95 residual -- a fit that explains
    more anchors wins even if it explains them slightly less tightly.
    """
    candidates = [c for c in (theil_sen_fit(pairs), ransac_fit(pairs, inlier_px)) if c]
    if not candidates:
        return None

    best: Optional[AxisFit] = None
    for scale, translation in candidates:
        residuals = [abs(scale * f + translation - w) for f, w in pairs]
        inliers = [k for k, r in enumerate(residuals) if r <= inlier_px]
        fit = AxisFit(scale, translation, inliers, residuals)
        if best is None or (fit.inlier_count, -fit.residual_p95) > (
            best.inlier_count, -best.residual_p95
        ):
            best = fit
    return best


def _least_squares(pairs: Sequence[Tuple[float, float]]) -> Optional[Tuple[float, float]]:
    n = len(pairs)
    if n < 2:
        return None
    mean_f = sum(f for f, _ in pairs) / n
    mean_w = sum(w for _, w in pairs) / n
    num = sum((f - mean_f) * (w - mean_w) for f, w in pairs)
    den = sum((f - mean_f) ** 2 for f, _ in pairs)
    if den == 0:
        return None
    scale = num / den
    if scale == 0 or not math.isfinite(scale):
        return None
    return scale, mean_w - scale * mean_f


def _median(values: Sequence[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2.0


def _weighted_median(values: Sequence[float], weights: Sequence[float]) -> float:
    pairs = sorted(zip(values, weights))
    total = sum(w for _, w in pairs)
    if total <= 0:
        return _median(values)
    cumulative = 0.0
    for value, weight in pairs:
        cumulative += weight
        if cumulative >= total / 2.0:
            return value
    return pairs[-1][0]


def _percentile(values: Sequence[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (pct / 100.0) * (len(ordered) - 1)
    low = int(math.floor(position))
    high = min(low + 1, len(ordered) - 1)
    weight = position - low
    return ordered[low] * (1 - weight) + ordered[high] * weight


# --- Cross registration -------------------------------------------------------


@dataclass
class CrossEstimate:
    transform: Optional[Similarity]
    method: RegistrationMethod
    confidence: float
    anchor_count: int
    inlier_count: int
    residual_p50: float
    residual_p95: float
    anisotropy: float
    degraded_reason: Optional[str]
    warnings: List[str] = field(default_factory=list)


def estimate_cross(
    anchors: Sequence[Anchor],
    prior: Optional[Similarity] = None,
    *,
    min_anchors: int = DEFAULT_MIN_ANCHORS,
    inlier_px: float = DEFAULT_INLIER_PX,
    max_anisotropy: float = DEFAULT_MAX_ANISOTROPY,
    min_confidence: float = DEFAULT_MIN_CONFIDENCE,
    prior_confidence: float = PRIOR_CONFIDENCE_INFERRED,
) -> CrossEstimate:
    """Estimate FIGMA_IMAGE -> WEB_IMAGE from corresponding boxes.

    ``prior`` is the analytically-composed transform (known export scale and DPR).
    When present it is authoritative: a handful of noisy text anchors must never
    override a DPR the browser told us about. ``prior_confidence`` is how much that
    prior is worth on its own -- see ``PRIOR_CONFIDENCE_EXACT``.
    """
    warnings: List[str] = []
    anchors = list(anchors)[:MAX_ANCHORS]

    if len(anchors) < min_anchors:
        if prior is not None:
            # Anchors are verification, not the sole basis. An icon-only frame with
            # a known DPR is still perfectly registerable.
            return CrossEstimate(
                transform=prior,
                method=RegistrationMethod.ANALYTIC,
                confidence=prior_confidence,
                anchor_count=len(anchors),
                inlier_count=0,
                residual_p50=0.0,
                residual_p95=0.0,
                anisotropy=prior.anisotropy,
                degraded_reason=None,
                warnings=["anchor_starved_using_prior"],
            )
        return CrossEstimate(
            transform=None,
            method=RegistrationMethod.DEGRADED,
            confidence=0.0,
            anchor_count=len(anchors),
            inlier_count=0,
            residual_p50=0.0,
            residual_p95=0.0,
            anisotropy=0.0,
            degraded_reason=f"only {len(anchors)} anchors and no analytic prior",
        )

    # Centres alone are degenerate for scale on a single-row layout, so feed the
    # corners too: 5 constraints per anchor instead of 1.
    x_pairs: List[Tuple[float, float]] = []
    y_pairs: List[Tuple[float, float]] = []
    for anchor in anchors:
        x_pairs.append((anchor.figma_image.cx, anchor.web_image.cx))
        y_pairs.append((anchor.figma_image.cy, anchor.web_image.cy))
        for (fx, fy), (wx, wy) in zip(anchor.figma_image.corners(), anchor.web_image.corners()):
            x_pairs.append((fx, wx))
            y_pairs.append((fy, wy))

    fit_x = fit_axis(x_pairs, inlier_px)
    fit_y = fit_axis(y_pairs, inlier_px)

    if fit_x is None or fit_y is None:
        if prior is not None:
            return CrossEstimate(
                transform=prior,
                method=RegistrationMethod.ANALYTIC,
                confidence=prior_confidence,
                anchor_count=len(anchors),
                inlier_count=0,
                residual_p50=0.0,
                residual_p95=0.0,
                anisotropy=prior.anisotropy,
                degraded_reason=None,
                warnings=["axis_fit_failed_using_prior"],
            )
        return CrossEstimate(
            transform=None,
            method=RegistrationMethod.DEGRADED,
            confidence=0.0,
            anchor_count=len(anchors),
            inlier_count=0,
            residual_p50=0.0,
            residual_p95=0.0,
            anisotropy=0.0,
            degraded_reason="could not fit either axis",
        )

    estimate = Similarity(
        sx=fit_x.scale,
        sy=fit_y.scale,
        tx=fit_x.translation,
        ty=fit_y.translation,
        src=Space.FIGMA_IMAGE,
        dst=Space.WEB_IMAGE,
    )
    measured_anisotropy = estimate.anisotropy

    if measured_anisotropy > max_anisotropy:
        # A genuine per-axis stretch is either a responsive-layout difference (a
        # finding to REPORT, not to absorb into the transform) or a capture
        # artifact (to correct uniformly). Either way, collapse it -- weighting
        # each axis by how many anchors actually supported its scale.
        collapsed = _weighted_median(
            [fit_x.scale, fit_y.scale],
            [max(fit_x.inlier_count, 1), max(fit_y.inlier_count, 1)],
        )
        if not collapsed or not math.isfinite(collapsed):
            collapsed = estimate.mean_scale
        estimate = Similarity.isotropic(
            collapsed,
            _refit_translation(x_pairs, collapsed),
            _refit_translation(y_pairs, collapsed),
            Space.FIGMA_IMAGE,
            Space.WEB_IMAGE,
        )
        warnings.append("anisotropy_collapsed")

    inlier_count = min(fit_x.inlier_count, fit_y.inlier_count)
    residual_p50 = max(fit_x.residual_p50, fit_y.residual_p50)
    residual_p95 = max(fit_x.residual_p95, fit_y.residual_p95)
    constraint_count = len(x_pairs)

    confidence = _cross_confidence(
        inlier_count=inlier_count,
        constraint_count=constraint_count,
        residual_p95=residual_p95,
        anisotropy=measured_anisotropy,
        max_anisotropy=max_anisotropy,
    )

    method = RegistrationMethod.ANCHOR_ONLY
    if prior is not None:
        disagreement = _prior_disagreement(prior, estimate)
        if disagreement:
            warnings.append(f"prior_override:{disagreement}")
            return CrossEstimate(
                transform=prior,
                method=RegistrationMethod.ANALYTIC,
                confidence=prior_confidence,
                anchor_count=len(anchors),
                inlier_count=inlier_count,
                residual_p50=residual_p50,
                residual_p95=residual_p95,
                anisotropy=measured_anisotropy,
                degraded_reason=None,
                warnings=warnings,
            )
        method = RegistrationMethod.ANCHOR_REFINED
        confidence = max(confidence, 0.75)

    if confidence < min_confidence:
        return CrossEstimate(
            transform=None,
            method=RegistrationMethod.DEGRADED,
            confidence=confidence,
            anchor_count=len(anchors),
            inlier_count=inlier_count,
            residual_p50=residual_p50,
            residual_p95=residual_p95,
            anisotropy=measured_anisotropy,
            degraded_reason=(
                f"confidence {confidence:.2f} below {min_confidence:.2f} "
                f"({inlier_count}/{constraint_count} inliers, p95 residual {residual_p95:.1f}px)"
            ),
            warnings=warnings,
        )

    return CrossEstimate(
        transform=estimate,
        method=method,
        confidence=confidence,
        anchor_count=len(anchors),
        inlier_count=inlier_count,
        residual_p50=residual_p50,
        residual_p95=residual_p95,
        anisotropy=measured_anisotropy,
        degraded_reason=None,
        warnings=warnings,
    )


def _refit_translation(pairs: Sequence[Tuple[float, float]], scale: float) -> float:
    return _median([w - scale * f for f, w in pairs])


def _prior_disagreement(prior: Similarity, estimate: Similarity) -> Optional[str]:
    """Describe why the prior should override the estimate, or None if it agrees."""
    prior_scale = prior.mean_scale
    if prior_scale > 0:
        scale_error = abs(estimate.mean_scale - prior_scale) / prior_scale
        if scale_error > PRIOR_SCALE_TOLERANCE:
            return f"scale_off_{scale_error:.0%}"

    span = max(abs(prior.tx), abs(prior.ty), 1.0)
    tolerance = max(PRIOR_TRANSLATION_FLOOR_PX, span * PRIOR_TRANSLATION_FRACTION)
    if abs(estimate.tx - prior.tx) > tolerance or abs(estimate.ty - prior.ty) > tolerance:
        return "translation_off"
    return None


def _cross_confidence(
    *,
    inlier_count: int,
    constraint_count: int,
    residual_p95: float,
    anisotropy: float,
    max_anisotropy: float,
) -> float:
    """Weighted blend of absolute support, relative support, tightness and isotropy.

    Deliberately a documented formula rather than scattered magic numbers, so the
    tiers in the module docstring mean something reviewable.
    """
    absolute = min(1.0, inlier_count / 12.0)
    relative = inlier_count / max(1, constraint_count)
    tightness = math.exp(-residual_p95 / 24.0)
    isotropy = 1.0 - min(1.0, anisotropy / max(max_anisotropy, 1e-6))

    score = 0.35 * absolute + 0.30 * relative + 0.20 * tightness + 0.15 * isotropy
    return max(0.0, min(1.0, score))


# --- Anchor supply ------------------------------------------------------------


def anchors_from_text_matches(
    matches: Sequence[Dict[str, Any]],
    figma: SideMapping,
    website: SideMapping,
    *,
    min_confidence: float = 0.72,
) -> List[Anchor]:
    """Build anchors from the comparator's existing text-match output.

    Reuses ``UIComparator._match_text_blocks`` results rather than matching again,
    so registration costs arithmetic only -- no second DOM pass, no image decode.
    Relaxed and ambiguous matches are dropped: a wrong correspondence is far more
    damaging to a global fit than a missing one.
    """
    anchors: List[Anchor] = []

    for match in matches:
        if not isinstance(match, dict):
            continue
        if match.get("relaxed") or match.get("ambiguous"):
            continue

        confidence = _positive_float(match.get("confidence")) or 0.0
        if confidence < min_confidence:
            continue

        figma_box = Box.from_bounds(_match_bounds(match, "figma"))
        web_box = Box.from_bounds(_match_bounds(match, "website"))
        if figma_box is None or web_box is None:
            continue

        text = str(
            match.get("figma_text")
            or match.get("matched_text")
            or match.get("text")
            or ""
        )
        anchors.append(
            Anchor(
                figma_image=figma.transform.apply_box(figma_box),
                web_image=website.transform.apply_box(web_box),
                weight=max(1.0, len(text)) * confidence,
                label=text[:40],
            )
        )

    # Longest, most confident matches first -- they carry the most scale information
    # and MAX_ANCHORS truncates the tail.
    anchors.sort(key=lambda a: a.weight, reverse=True)
    return anchors


def _match_bounds(match: Dict[str, Any], side: str) -> Optional[Dict[str, Any]]:
    for key in (f"{side}_bounds", f"{side}_coordinates", side):
        value = match.get(key)
        if isinstance(value, dict):
            if {"x", "y", "width", "height"} & set(value.keys()):
                return value
            nested = value.get("bounds")
            if isinstance(nested, dict):
                return nested
    return None


# --- Top-level entry point ----------------------------------------------------


def register(
    figma_mapping: SideMapping,
    website_mapping: SideMapping,
    anchors: Sequence[Anchor] = (),
    *,
    min_anchors: int = DEFAULT_MIN_ANCHORS,
    inlier_px: float = DEFAULT_INLIER_PX,
    max_anisotropy: float = DEFAULT_MAX_ANISOTROPY,
    min_confidence: float = DEFAULT_MIN_CONFIDENCE,
) -> Registration:
    """Compose the two side mappings and estimate the cross transform between them."""
    prior = _analytic_prior(figma_mapping, website_mapping)

    # A prior built from two tool-declared scales is strong evidence in its own
    # right; one built from an inferred extent fit is not.
    both_exact = (
        figma_mapping.source in EXACT_MAPPING_SOURCES
        and website_mapping.source in EXACT_MAPPING_SOURCES
    )
    prior_confidence = PRIOR_CONFIDENCE_EXACT if both_exact else PRIOR_CONFIDENCE_INFERRED

    estimate = estimate_cross(
        anchors,
        prior,
        min_anchors=min_anchors,
        inlier_px=inlier_px,
        max_anisotropy=max_anisotropy,
        min_confidence=min_confidence,
        prior_confidence=prior_confidence,
    )

    # A cross transform is only as good as the side mappings feeding it.
    side_confidence = min(figma_mapping.confidence, website_mapping.confidence)
    cross_confidence = min(estimate.confidence, side_confidence) if estimate.transform else 0.0

    registration = Registration(
        figma=figma_mapping,
        website=website_mapping,
        cross=estimate.transform if cross_confidence >= min_confidence else None,
        cross_confidence=cross_confidence,
        method=estimate.method if cross_confidence >= min_confidence else RegistrationMethod.DEGRADED,
        anchor_count=estimate.anchor_count,
        inlier_count=estimate.inlier_count,
        residual_px_p50=estimate.residual_p50,
        residual_px_p95=estimate.residual_p95,
        anisotropy=estimate.anisotropy,
        degraded_reason=estimate.degraded_reason
        or (
            None
            if cross_confidence >= min_confidence
            else f"side mapping confidence {side_confidence:.2f} too low"
        ),
    )

    logger.info(
        "Registration method=%s cross_confidence=%.2f anchors=%d inliers=%d "
        "residual_p50=%.1f residual_p95=%.1f anisotropy=%.3f figma=%s(%.2f) website=%s(%.2f)%s",
        registration.method.value,
        registration.cross_confidence,
        registration.anchor_count,
        registration.inlier_count,
        registration.residual_px_p50,
        registration.residual_px_p95,
        registration.anisotropy,
        figma_mapping.source,
        figma_mapping.confidence,
        website_mapping.source,
        website_mapping.confidence,
        f" reason={registration.degraded_reason}" if registration.degraded_reason else "",
    )
    return registration


def register_from_data(
    figma_data: Dict[str, Any],
    website_data: Dict[str, Any],
    figma_image_size: Tuple[int, int],
    website_image_size: Tuple[int, int],
    matches: Sequence[Dict[str, Any]] = (),
    **kwargs: Any,
) -> Registration:
    """Convenience wrapper: build both side mappings and register in one call."""
    figma_mapping = build_figma_mapping(figma_data, *figma_image_size)
    website_mapping = build_website_mapping(website_data, *website_image_size)
    anchors = anchors_from_text_matches(matches, figma_mapping, website_mapping)
    return register(figma_mapping, website_mapping, anchors, **kwargs)


def degraded_registration(
    figma_mapping: Optional[SideMapping] = None,
    website_mapping: Optional[SideMapping] = None,
    reason: str = "registration unavailable",
) -> Registration:
    """A Registration that refuses to place anything. Used when images are missing."""
    return Registration(
        figma=figma_mapping
        or SideMapping(
            Similarity.identity(Space.FIGMA_CANVAS, Space.FIGMA_IMAGE), 0.0, "unavailable", (0, 0)
        ),
        website=website_mapping
        or SideMapping(
            Similarity.identity(Space.WEB_CSS, Space.WEB_IMAGE), 0.0, "unavailable", (0, 0)
        ),
        cross=None,
        cross_confidence=0.0,
        method=RegistrationMethod.DEGRADED,
        degraded_reason=reason,
    )


def _analytic_prior(figma: SideMapping, website: SideMapping) -> Optional[Similarity]:
    """FIGMA_IMAGE -> WEB_IMAGE from the two known scales alone.

    Both side mappings already normalize their own origin away: Figma image (0,0) is
    the selected frame's top-left, and website image (0,0) is the capture's top-left
    (the page origin for fullpage, the component box for component mode). Those two
    points are the same point -- that is the premise of the whole product, that the
    selected frame *is* the captured view.

    So the prior is a pure scale ratio with no translation. Composing through
    canvas/CSS space instead would drag the frame's arbitrary canvas origin in as if
    it were a CSS coordinate: a frame parked at canvas (80, 428) produced a bogus
    856px vertical offset, which is exactly the class of error this module exists to
    eliminate.
    """
    if figma.confidence < DEFAULT_MIN_CONFIDENCE or website.confidence < DEFAULT_MIN_CONFIDENCE:
        return None

    figma_scale = figma.transform.mean_scale
    website_scale = website.transform.mean_scale
    if figma_scale <= 0 or website_scale <= 0:
        return None

    return Similarity.isotropic(
        website_scale / figma_scale, 0.0, 0.0, Space.FIGMA_IMAGE, Space.WEB_IMAGE
    )
