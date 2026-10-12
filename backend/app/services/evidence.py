"""Issue evidence rendering: marked full frames and focused crops.

Everything that writes a marker or crop image lives here, so there is exactly one
place that turns "a box in image space" into a file on disk.

The important behavioural rule: **we never draw a confident box we do not trust.**
The previous implementation, when its coordinate transform produced a box that
failed a sanity check, retried with the *untransformed* source coordinates -- so a
Figma canvas offset or a devicePixelRatio would silently place a crisp red
rectangle over unrelated pixels. Here, low-confidence locations are drawn dashed
with a widened margin ("approximately here"), and no-confidence locations are not
drawn at all and report why.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw

from app.services.geometry import Box
from app.services.registration import Registration

logger = logging.getLogger(__name__)

MARKER_COLOR = (255, 49, 49)
APPROXIMATE_COLOR = (245, 158, 11)  # amber, matching the frontend "approximate" chip
LABEL_TEXT_COLOR = (255, 255, 255)

MAX_MARKED_DIMENSION = 2200
MIN_CROP_MARGIN_PX = 36
CROP_MARGIN_SIZE_FACTOR = 1.2
CROP_MARGIN_RESIDUAL_FACTOR = 3.0

# Below this the box is drawn dashed and labelled approximate rather than exact.
APPROXIMATE_CONFIDENCE = 0.75

# A box covering essentially the whole canvas localizes nothing.
MAX_CANVAS_AREA_RATIO = 0.92
MIN_BOX_EXTENT_PX = 4


@dataclass
class EvidenceUrls:
    figma_marker: Optional[str] = None
    figma_crop: Optional[str] = None
    website_marker: Optional[str] = None
    website_crop: Optional[str] = None

    def any_set(self) -> bool:
        return any((self.figma_marker, self.figma_crop, self.website_marker, self.website_crop))


@dataclass
class EvidenceOutcome:
    urls: EvidenceUrls = field(default_factory=EvidenceUrls)
    provenance: str = "unavailable"
    confidence: float = 0.0
    skip_reason: Optional[str] = None
    figma_box: Optional[Box] = None
    website_box: Optional[Box] = None


def prepare_box(
    box: Optional[Box],
    canvas_width: int,
    canvas_height: int,
) -> Tuple[Optional[Box], Optional[str]]:
    """Clip a box to the canvas and reject only what cannot localize anything.

    Returns ``(box, reject_reason)``. Deliberately *not* rejecting heavily-clipped
    boxes: a heading that runs off the right edge of a narrower implementation is a
    real finding, and the old ``retained_area < 0.35`` gate discarded exactly those.
    Clipping is reported through the box itself, not by dropping it.
    """
    if box is None:
        return None, "no_coordinates"
    if canvas_width <= 0 or canvas_height <= 0:
        return None, "canvas_unknown"

    clipped, _retained = box.clipped_to(canvas_width, canvas_height)
    if clipped is None:
        return None, "outside_canvas"
    if clipped.width < MIN_BOX_EXTENT_PX or clipped.height < MIN_BOX_EXTENT_PX:
        return None, "box_too_small"

    canvas_area = float(canvas_width) * float(canvas_height)
    if canvas_area > 0 and clipped.area / canvas_area > MAX_CANVAS_AREA_RATIO:
        return None, "box_covers_whole_canvas"

    return clipped, None


def crop_margin_for(box: Box, residual_px: float) -> int:
    """Context margin around a crop, widened by registration uncertainty.

    If the transform's p95 residual is 20px, a 36px margin would frequently cut off
    the very element the crop is meant to show.
    """
    return int(
        round(
            max(
                MIN_CROP_MARGIN_PX,
                CROP_MARGIN_SIZE_FACTOR * max(box.width, box.height),
                CROP_MARGIN_RESIDUAL_FACTOR * max(0.0, residual_px),
            )
        )
    )


def save_marked_and_crop(
    source_img: Image.Image,
    box: Box,
    marked_path: Path,
    crop_path: Path,
    label: str,
    *,
    approximate: bool = False,
    margin: Optional[int] = None,
) -> None:
    """Write a full-frame image with the box marked, plus a focused crop."""
    x, y, w, h = box.x, box.y, box.width, box.height
    border = max(1, int(round(min(source_img.width, source_img.height) * 0.0014)))
    color = APPROXIMATE_COLOR if approximate else MARKER_COLOR

    # --- Full frame, downscaled so a tall page does not produce a huge artifact.
    marked = source_img.copy()
    scale = 1.0
    if max(marked.width, marked.height) > MAX_MARKED_DIMENSION:
        scale = MAX_MARKED_DIMENSION / float(max(marked.width, marked.height))
        marked = marked.resize(
            (max(1, int(round(marked.width * scale))), max(1, int(round(marked.height * scale)))),
            Image.Resampling.LANCZOS,
        )

    scaled = Box(x * scale, y * scale, max(1.0, w * scale), max(1.0, h * scale))
    _draw_marker(
        ImageDraw.Draw(marked),
        scaled,
        label,
        color,
        max(1, int(round(border * max(scale, 0.5)))),
        approximate,
    )
    marked.save(marked_path, "PNG", compress_level=4)

    # --- Focused crop with surrounding context.
    effective_margin = crop_margin_for(box, 0.0) if margin is None else margin
    left = max(0, int(round(x)) - effective_margin)
    top = max(0, int(round(y)) - effective_margin)
    right = min(source_img.width, int(round(x + w)) + effective_margin)
    bottom = min(source_img.height, int(round(y + h)) + effective_margin)
    if right <= left or bottom <= top:
        return

    crop = source_img.crop((left, top, right, bottom)).copy()
    _draw_marker(
        ImageDraw.Draw(crop),
        Box(x - left, y - top, w, h),
        label,
        color,
        border,
        approximate,
    )
    crop.save(crop_path, "PNG", compress_level=3)


def _draw_marker(
    draw: ImageDraw.ImageDraw,
    box: Box,
    label: str,
    color: Tuple[int, int, int],
    border: int,
    approximate: bool,
) -> None:
    rect = [box.x, box.y, box.x + box.width, box.y + box.height]
    if approximate:
        _draw_dashed_rectangle(draw, rect, color, border)
    else:
        draw.rectangle(rect, outline=color, width=border)

    label_top = max(0.0, box.y - 18)
    draw.rectangle([box.x, label_top, box.x + 34, max(0.0, box.y - 2)], fill=color)
    draw.text((box.x + 3, max(0.0, box.y - 17)), label, fill=LABEL_TEXT_COLOR)


def _draw_dashed_rectangle(
    draw: ImageDraw.ImageDraw,
    rect: List[float],
    color: Tuple[int, int, int],
    width: int,
    dash: int = 10,
) -> None:
    """A dashed outline reads as 'approximately here' without any legend."""
    left, top, right, bottom = rect
    for x in range(int(left), int(right), dash * 2):
        end = min(x + dash, right)
        draw.line([x, top, end, top], fill=color, width=width)
        draw.line([x, bottom, end, bottom], fill=color, width=width)
    for y in range(int(top), int(bottom), dash * 2):
        end = min(y + dash, bottom)
        draw.line([left, y, left, end], fill=color, width=width)
        draw.line([right, y, right, end], fill=color, width=width)


def render_evidence(
    *,
    difference_id: str,
    figma_box: Optional[Box],
    website_box: Optional[Box],
    figma_img: Optional[Image.Image],
    website_img: Optional[Image.Image],
    registration: Registration,
    issues_dir: Path,
    job_id: str,
    label: str,
    provenance: str,
) -> EvidenceOutcome:
    """Render whatever evidence the available boxes support.

    ``provenance`` describes where the boxes came from; it is downgraded to
    ``approximate`` when registration confidence is in the degraded band, and to
    ``unavailable`` when nothing could be placed.
    """
    confidence = registration.cross_confidence if registration.cross else min(
        registration.figma.confidence, registration.website.confidence
    )
    approximate = confidence < APPROXIMATE_CONFIDENCE
    margin_residual = registration.residual_px_p95

    fig_box, fig_reject = (
        prepare_box(figma_box, figma_img.width, figma_img.height)
        if figma_img is not None
        else (None, "figma_image_missing")
    )
    web_box, web_reject = (
        prepare_box(website_box, website_img.width, website_img.height)
        if website_img is not None
        else (None, "website_image_missing")
    )

    if fig_box is None and web_box is None:
        return EvidenceOutcome(
            provenance="unavailable",
            confidence=confidence,
            skip_reason=fig_reject or web_reject or "no_placeable_box",
        )

    urls = EvidenceUrls()

    if fig_box is not None and figma_img is not None:
        marked_name = f"{difference_id}_figma_marked.png"
        crop_name = f"{difference_id}_figma_crop.png"
        save_marked_and_crop(
            figma_img,
            fig_box,
            issues_dir / marked_name,
            issues_dir / crop_name,
            label,
            approximate=approximate,
            margin=crop_margin_for(fig_box, margin_residual),
        )
        urls.figma_marker = f"/static/{job_id}/issues/{marked_name}"
        urls.figma_crop = f"/static/{job_id}/issues/{crop_name}"

    if web_box is not None and website_img is not None:
        marked_name = f"{difference_id}_website_marked.png"
        crop_name = f"{difference_id}_website_crop.png"
        save_marked_and_crop(
            website_img,
            web_box,
            issues_dir / marked_name,
            issues_dir / crop_name,
            label,
            approximate=approximate,
            margin=crop_margin_for(web_box, margin_residual),
        )
        urls.website_marker = f"/static/{job_id}/issues/{marked_name}"
        urls.website_crop = f"/static/{job_id}/issues/{crop_name}"

    return EvidenceOutcome(
        urls=urls,
        provenance="approximate" if approximate else provenance,
        confidence=confidence,
        skip_reason=None,
        figma_box=fig_box,
        website_box=web_box,
    )


def resolve_figma_image_path(figma_data: Dict[str, Any]) -> Optional[Path]:
    exports = figma_data.get("image_exports")
    if isinstance(exports, dict) and exports:
        return Path(list(exports.values())[0])
    if isinstance(exports, str) and exports.strip():
        return Path(exports.strip())
    return None


def resolve_website_image_path(website_data: Dict[str, Any]) -> Optional[Path]:
    screenshot = website_data.get("screenshot") or website_data.get("screenshot_path")
    if screenshot and str(screenshot).strip():
        return Path(str(screenshot).strip())
    return None


def open_image(path: Optional[Path]) -> Optional[Image.Image]:
    if path is None or not path.exists():
        return None
    try:
        return Image.open(path).convert("RGB")
    except Exception as exc:
        logger.warning("Could not open evidence image %s: %s", path, exc)
        return None
