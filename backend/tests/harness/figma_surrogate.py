"""Synthesize a `figma_data` payload from a rendered baseline page.

We have no Figma file for the fixtures, and pulling one would tie the harness to a
live Figma token and API. Instead the *unmutated* page is treated as the design: its
DOM, captured by Playwright, is emitted in the exact shape
``FigmaExtractor.extract_from_url`` returns, so the comparison engine cannot tell the
difference.

The honest limitation, stated plainly: because the surrogate reuses CSS-pixel bounds
as canvas bounds, ``FIGMA_CANVAS`` equals ``WEB_CSS`` for the baseline and the correct
registration is exactly ``Similarity.isotropic(dpr, 0, 0)``. That means the harness
exercises the *whole pipeline* end to end but does NOT test Figma's own coordinate
math (frame origin offsets, export padding). Those are covered separately by
``test_registration.py`` against the real cached Figma payloads.
"""

from __future__ import annotations

from typing import Any, Dict, List


def synthesize_figma_data(
    dom_nodes: List[Dict[str, Any]],
    export_png: str,
    dpr: int,
    page_width: float,
    page_height: float,
) -> Dict[str, Any]:
    """Build a figma_data dict from a flat list of DOM nodes with bounds/text/styles.

    ``page_width``/``page_height`` are the full rendered page in CSS pixels -- the
    frame must match what the screenshot actually captured, not merely the extent of
    the tagged elements, or the two axes disagree and registration falls back to an
    inferred fit.

    ``dom_nodes`` entries look like::

        {"gt": "card-title", "text": "Sign in", "bounds": {x,y,width,height},
         "font_family": "...", "font_size": 28, "font_weight": 700, "color": "rgb(...)"}
    """
    tokens: List[Dict[str, Any]] = []

    for node in dom_nodes:
        bounds = node.get("bounds") or {}
        if not bounds.get("width") or not bounds.get("height"):
            continue

        text = node.get("text") or ""
        typography = {}
        if text:
            typography = {
                "text_content": text,
                "font_family": node.get("font_family") or "Arial",
                "font_size": node.get("font_size"),
                "font_weight": node.get("font_weight"),
                "line_height": node.get("line_height"),
                "letter_spacing": node.get("letter_spacing"),
                "color": node.get("color"),
            }

        tokens.append({
            "name": node.get("gt") or "node",
            "element_description": node.get("gt"),
            "type": "TEXT" if text else "FRAME",
            "bounds": bounds,
            # The surrogate's bounds are already glyph boxes, which is what Figma's
            # absoluteRenderBounds provides for a real TEXT layer. Declaring them as
            # such lets width comparisons run (they are otherwise skipped as
            # frame-vs-glyph, which would hide real regressions from this harness).
            "text_bounds": bounds if text else None,
            "typography": typography,
            "layout": node.get("layout") or {},
            "fills": _fills_from_color(node.get("background") or node.get("color")),
            "strokes": _fills_from_color(node.get("border_color")),
            "effects": [],
            "full_path": node.get("gt"),
        })

    selected_bounds = {"x": 0, "y": 0, "width": page_width, "height": page_height}

    return {
        "file_key": "harness",
        "file_name": "harness-surrogate",
        "design_tokens": tokens,
        "image_exports": {"page": export_png},
        "selected_node_id": "0:1",
        "selected_node_bounds": selected_bounds,
        "image_export_settings": {"scale": dpr, "format": "png"},
        "metadata": {"version": "harness", "last_modified": None},
    }


def _fills_from_color(color: Any) -> List[Dict[str, Any]]:
    if not color:
        return []
    return [{"type": "SOLID", "color": color}]
