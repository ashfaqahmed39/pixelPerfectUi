"""App screenshot normalization helpers for native app comparisons."""

from pathlib import Path
from typing import Any, Dict, Optional, Tuple
import logging

from PIL import Image

logger = logging.getLogger(__name__)


def _clamp(value: int, minimum: int, maximum: int) -> int:
    return max(minimum, min(maximum, value))


def _first_figma_image_path(figma_data: Dict[str, Any]) -> Optional[Path]:
    exports = figma_data.get("image_exports") or {}
    if isinstance(exports, dict):
        for value in exports.values():
            if value:
                return Path(str(value))
    if exports:
        return Path(str(exports))
    return None


def _detect_bottom_gesture_crop(img: Image.Image) -> int:
    rgb = img.convert("RGB")
    width, height = rgb.size
    search_top = int(height * 0.86)
    min_run = max(24, int(width * 0.18))
    max_run = max(min_run, int(width * 0.65))

    best_row: Optional[int] = None
    for y in range(height - 1, search_top, -1):
        pixels = [rgb.getpixel((x, y)) for x in range(width)]
        run_start: Optional[int] = None
        best_run: Tuple[int, int] = (0, 0)

        for x, (r, g, b) in enumerate(pixels):
            is_bright_neutral = r > 185 and g > 185 and b > 185 and max(r, g, b) - min(r, g, b) < 45
            if is_bright_neutral and run_start is None:
                run_start = x
            if (not is_bright_neutral or x == width - 1) and run_start is not None:
                run_end = x if not is_bright_neutral else x + 1
                if run_end - run_start > best_run[1] - best_run[0]:
                    best_run = (run_start, run_end)
                run_start = None

        run_width = best_run[1] - best_run[0]
        run_center = (best_run[0] + best_run[1]) / 2 if run_width else 0
        is_centered = abs(run_center - (width / 2)) <= width * 0.18
        if min_run <= run_width <= max_run and is_centered:
            best_row = y
            break

    if best_row is None:
        return 0

    crop_from = max(search_top, best_row - max(4, int(height * 0.006)))
    crop = height - crop_from
    return _clamp(crop, 0, int(height * 0.08))


def normalize_app_screenshot(
    figma_data: Dict[str, Any],
    app_screenshot_path: str,
    output_path: str,
    *,
    exclude_top_system_bar: bool = True,
    exclude_bottom_system_bar: bool = True,
    platform: str = "android",
    device_density: Optional[float] = None,
    uploaded_figma_status_bar_height: Optional[int] = None,
) -> Dict[str, Any]:
    """Normalize an app screenshot for comparison against a Figma/design image."""
    figma_path = _first_figma_image_path(figma_data)
    if not figma_path or not figma_path.exists():
        return {"normalized": False, "reason": "figma_image_missing", "output_path": app_screenshot_path}

    source_path = Path(app_screenshot_path)
    if not source_path.exists():
        return {"normalized": False, "reason": "app_screenshot_missing", "output_path": app_screenshot_path}

    with Image.open(figma_path) as figma_img_raw, Image.open(source_path) as app_img_raw:
        figma_img = figma_img_raw.convert("RGB")
        app_img = app_img_raw.convert("RGB")
        figma_width, figma_height = figma_img.size
        source_width, source_height = app_img.size

        width_case = "equal"
        if figma_width > source_width:
            width_case = "figma_wider"
        elif figma_width < source_width:
            width_case = "app_wider"
        bottom_crop = 0
        working_app = app_img
        if exclude_bottom_system_bar:
            bottom_crop = _detect_bottom_gesture_crop(app_img)
            if bottom_crop > 0:
                crop_bottom_y = max(1, source_height - bottom_crop)
                working_app = app_img.crop((0, 0, source_width, crop_bottom_y))

        target_width = max(1, figma_width)
        resized_height = max(1, round(working_app.height * (target_width / max(working_app.width, 1))))
        resized_app = working_app.resize((target_width, resized_height), Image.Resampling.LANCZOS)

        top_crop = 0
        if exclude_top_system_bar:
            top_crop = _clamp(int(uploaded_figma_status_bar_height or 0), 0, max(0, resized_app.height - 1))

        normalized = resized_app.crop((0, top_crop, resized_app.width, resized_app.height))

        target_path = Path(output_path)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        normalized.save(target_path, "PNG")

    metadata = {
        "normalized": True,
        "platform": platform,
        "source_path": str(source_path),
        "output_path": str(target_path),
        "figma_size": {"width": figma_width, "height": figma_height},
        "source_size": {"width": source_width, "height": source_height},
        "normalized_size": {"width": normalized.width, "height": normalized.height},
        "width_case": width_case,
        "top_crop_px": top_crop,
        "bottom_crop_px": bottom_crop,
        "uploaded_figma_status_bar_height_px": int(uploaded_figma_status_bar_height or 0),
        "resized_to_figma_width": source_width != target_width,
        "exclude_top_system_bar": bool(exclude_top_system_bar),
        "exclude_bottom_system_bar": bool(exclude_bottom_system_bar),
    }
    logger.info("App screenshot normalized: %s", metadata)
    return metadata
