"""Coordinate-space geometry primitives for the comparison engine.

This module exists to make coordinate-space confusion a *type error* rather than a
silent wrong answer. The comparison engine juggles four distinct pixel spaces:

    FIGMA_CANVAS  Figma ``absoluteBoundingBox`` units (design canvas coordinates)
    FIGMA_IMAGE   pixels in the exported Figma PNG (canvas x ``export_scale``)
    WEB_CSS       CSS pixels from ``getBoundingClientRect``
    WEB_IMAGE     pixels in the Playwright screenshot (CSS px x ``capture_dpr``)

Historically these were mixed freely, and a box in one space was drawn onto an
image in another. ``Similarity.then()`` raises on space mismatch so that can no
longer happen without an exception.

Pure module: no I/O, no imports from ``app.services``.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, Optional, Tuple


class Space(str, Enum):
    """A pixel coordinate space."""

    FIGMA_CANVAS = "figma_canvas"
    FIGMA_IMAGE = "figma_image"
    WEB_CSS = "web_css"
    WEB_IMAGE = "web_image"


@dataclass(frozen=True)
class Box:
    """An axis-aligned rectangle. Space is tracked by the caller, not stored here."""

    x: float
    y: float
    width: float
    height: float

    @property
    def right(self) -> float:
        return self.x + self.width

    @property
    def bottom(self) -> float:
        return self.y + self.height

    @property
    def cx(self) -> float:
        return self.x + self.width / 2.0

    @property
    def cy(self) -> float:
        return self.y + self.height / 2.0

    @property
    def area(self) -> float:
        return max(0.0, self.width) * max(0.0, self.height)

    @property
    def diagonal(self) -> float:
        return (self.width ** 2 + self.height ** 2) ** 0.5

    def corners(self) -> Tuple[Tuple[float, float], ...]:
        return (
            (self.x, self.y),
            (self.right, self.y),
            (self.x, self.bottom),
            (self.right, self.bottom),
        )

    def iou(self, other: "Box") -> float:
        """Intersection over union with another box in the same space."""
        ix = max(0.0, min(self.right, other.right) - max(self.x, other.x))
        iy = max(0.0, min(self.bottom, other.bottom) - max(self.y, other.y))
        inter = ix * iy
        union = self.area + other.area - inter
        if union <= 0:
            return 0.0
        return inter / union

    def center_distance(self, other: "Box") -> float:
        return ((self.cx - other.cx) ** 2 + (self.cy - other.cy) ** 2) ** 0.5

    def expanded(self, margin: float) -> "Box":
        return Box(self.x - margin, self.y - margin,
                   self.width + 2 * margin, self.height + 2 * margin)

    def union(self, other: "Box") -> "Box":
        x = min(self.x, other.x)
        y = min(self.y, other.y)
        return Box(x, y, max(self.right, other.right) - x, max(self.bottom, other.bottom) - y)

    def clipped_to(self, canvas_width: float, canvas_height: float) -> Tuple[Optional["Box"], float]:
        """Clip to a canvas.

        Returns ``(clipped_box, retained_area_ratio)``. The box is ``None`` when it
        falls entirely outside the canvas. The ratio lets callers decide whether a
        heavily-clipped box is still worth reporting -- it is *information*, not a
        rejection, which is the difference from the heuristic gates this replaces.
        """
        if canvas_width <= 0 or canvas_height <= 0:
            return None, 0.0
        if self.x >= canvas_width or self.y >= canvas_height or self.right <= 0 or self.bottom <= 0:
            return None, 0.0

        x = max(0.0, self.x)
        y = max(0.0, self.y)
        right = min(canvas_width, self.right)
        bottom = min(canvas_height, self.bottom)
        clipped = Box(x, y, max(0.0, right - x), max(0.0, bottom - y))

        original = self.area
        ratio = 1.0 if original <= 0 else clipped.area / original
        return clipped, ratio

    @classmethod
    def from_bounds(cls, bounds: Optional[Dict[str, Any]]) -> Optional["Box"]:
        """Build from a ``{x, y, width, height}`` dict, tolerating None/garbage."""
        if not isinstance(bounds, dict):
            return None
        try:
            width = float(bounds.get("width") or 0)
            height = float(bounds.get("height") or 0)
            if width <= 0 or height <= 0:
                return None
            return cls(float(bounds.get("x") or 0), float(bounds.get("y") or 0), width, height)
        except (TypeError, ValueError):
            return None

    def to_int_dict(self) -> Dict[str, int]:
        """Round to integer pixels, preserving at least 1px of extent."""
        x = int(round(self.x))
        y = int(round(self.y))
        return {
            "x": x,
            "y": y,
            "width": max(1, int(round(self.right)) - x),
            "height": max(1, int(round(self.bottom)) - y),
        }

    def to_dict(self) -> Dict[str, float]:
        return {"x": self.x, "y": self.y, "width": self.width, "height": self.height}


class SpaceMismatchError(ValueError):
    """Raised when transforms or boxes from incompatible spaces are combined."""


@dataclass(frozen=True)
class Similarity:
    """An axis-aligned 2D map ``p' = (sx*x + tx, sy*y + ty)`` between two spaces.

    Rotation is deliberately not modelled: neither a Figma export nor a browser
    screenshot is ever rotated relative to the other, so allowing rotation would
    only add degrees of freedom for noise to exploit.

    ``sx`` and ``sy`` are stored separately so anisotropy can be *measured*, but
    the registration layer collapses them to a single scale before use. See
    ``anisotropy``.
    """

    sx: float
    sy: float
    tx: float
    ty: float
    src: Space
    dst: Space

    def __post_init__(self) -> None:
        if self.sx == 0 or self.sy == 0:
            raise ValueError("Similarity scale components must be non-zero")

    @property
    def anisotropy(self) -> float:
        """How far from isotropic this map is. ``0.0`` means ``sx == sy``."""
        lo = min(abs(self.sx), abs(self.sy))
        hi = max(abs(self.sx), abs(self.sy))
        if lo == 0:
            return float("inf")
        return hi / lo - 1.0

    @property
    def mean_scale(self) -> float:
        return (abs(self.sx) + abs(self.sy)) / 2.0

    @property
    def is_identity(self) -> bool:
        return self.sx == 1.0 and self.sy == 1.0 and self.tx == 0.0 and self.ty == 0.0

    def apply_point(self, x: float, y: float) -> Tuple[float, float]:
        return self.sx * x + self.tx, self.sy * y + self.ty

    def apply_box(self, box: Box) -> Box:
        x, y = self.apply_point(box.x, box.y)
        right, bottom = self.apply_point(box.right, box.bottom)
        if right < x:
            x, right = right, x
        if bottom < y:
            y, bottom = bottom, y
        return Box(x, y, right - x, bottom - y)

    def inverse(self) -> "Similarity":
        return Similarity(
            sx=1.0 / self.sx,
            sy=1.0 / self.sy,
            tx=-self.tx / self.sx,
            ty=-self.ty / self.sy,
            src=self.dst,
            dst=self.src,
        )

    def then(self, other: "Similarity") -> "Similarity":
        """Compose: apply ``self`` then ``other``.

        Raises ``SpaceMismatchError`` if ``other`` does not start where ``self``
        ends. This is the assertion that makes the whole module worthwhile.
        """
        if self.dst is not other.src:
            raise SpaceMismatchError(
                f"cannot compose {self.src.value}->{self.dst.value} with "
                f"{other.src.value}->{other.dst.value}: "
                f"{self.dst.value} != {other.src.value}"
            )
        return Similarity(
            sx=other.sx * self.sx,
            sy=other.sy * self.sy,
            tx=other.sx * self.tx + other.tx,
            ty=other.sy * self.ty + other.ty,
            src=self.src,
            dst=other.dst,
        )

    def to_isotropic(self, scale: Optional[float] = None) -> "Similarity":
        """Collapse to a single scale, keeping translations. Defaults to the mean."""
        s = self.mean_scale if scale is None else float(scale)
        return Similarity(s, s, self.tx, self.ty, self.src, self.dst)

    def to_cv_affine(self) -> Tuple[Tuple[float, float, float], Tuple[float, float, float]]:
        """As the 2x3 matrix rows OpenCV's ``warpAffine`` expects."""
        return ((self.sx, 0.0, self.tx), (0.0, self.sy, self.ty))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "sx": self.sx,
            "sy": self.sy,
            "tx": self.tx,
            "ty": self.ty,
            "src": self.src.value,
            "dst": self.dst.value,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Similarity":
        return cls(
            sx=float(data["sx"]),
            sy=float(data["sy"]),
            tx=float(data["tx"]),
            ty=float(data["ty"]),
            src=Space(data["src"]),
            dst=Space(data["dst"]),
        )

    @classmethod
    def isotropic(cls, scale: float, tx: float, ty: float, src: Space, dst: Space) -> "Similarity":
        return cls(scale, scale, tx, ty, src, dst)

    @classmethod
    def identity(cls, src: Space, dst: Optional[Space] = None) -> "Similarity":
        return cls(1.0, 1.0, 0.0, 0.0, src, dst or src)
