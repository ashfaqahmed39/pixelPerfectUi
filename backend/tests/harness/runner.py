"""The mutation harness runner.

Captures baseline, applies each mutation, captures mutant, runs comparator against the
surrogate figma_data, collects findings, scores, and reports.
"""

from __future__ import annotations

import json
import logging
import shutil
from pathlib import Path
from typing import Any, Dict, List

from playwright.sync_api import sync_playwright

from app.services.comparator import UIComparator
from app.services.geometry import Box

from . import figma_surrogate, mutations, score

logger = logging.getLogger(__name__)

DPR = 2
VIEWPORT_W = 1440
VIEWPORT_H = 900


def run_harness(pages: List[str], output_dir: Path) -> score.HarnessScore:
    """Run the mutation harness across the given pages and collect outcomes."""
    output_dir.mkdir(parents=True, exist_ok=True)
    outcomes: List[score.MutationOutcome] = []
    registration_conf = 0.0

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(
            viewport={"width": VIEWPORT_W, "height": VIEWPORT_H},
            device_scale_factor=DPR,
        )

        for page_name in pages:
            page_outcomes, reg = _run_page(page_name, context, output_dir)
            outcomes.extend(page_outcomes)
            registration_conf = max(registration_conf, reg)

        browser.close()

    return score.score(outcomes, registration_conf)


def _run_page(page_name: str, context, output_dir: Path) -> tuple[List[score.MutationOutcome], float]:
    page_file = Path(__file__).parent / "pages" / f"{page_name}.html"
    if not page_file.exists():
        logger.warning("Page %s not found", page_name)
        return [], 0.0

    page_dir = output_dir / page_name
    page_dir.mkdir(parents=True, exist_ok=True)

    page = context.new_page()
    page.goto(f"file://{page_file.resolve()}")

    # Baseline: the unmutated page IS the design. Its full DOM tree (production shape)
    # drives both the website side and the Figma surrogate.
    baseline_png = page_dir / "baseline.png"
    page.screenshot(path=str(baseline_png))
    baseline_tree = _extract_dom_tree(page)
    baseline_tagged = _extract_tagged(page)
    page_metrics = _page_metrics(page)

    figma_data = figma_surrogate.synthesize_figma_data(
        baseline_tagged,
        str(baseline_png),
        DPR,
        page_metrics["page_width"],
        page_metrics["page_height"],
    )

    page_outcomes: List[score.MutationOutcome] = []
    page_mutations = mutations.mutations_for(page_name)
    report = None

    for mut in page_mutations:
        mutant_png = page_dir / f"{mut.id}.png"
        _apply_mutation(page, mut)
        page.screenshot(path=str(mutant_png))
        mutant_tree = _extract_dom_tree(page)
        mutant_tagged = _extract_tagged(page)
        mutant_metrics = _page_metrics(page)
        _revert_mutation(page, mut)

        website_data = {
            "dom_structure": mutant_tree,
            "screenshot": str(mutant_png),
            "screenshot_metadata": {
                "capture_dpr": DPR,
                "mode": "fullpage",
                "page_metrics": mutant_metrics,
            },
            "metadata": {"implementation_target": "website"},
        }

        comparator = UIComparator()
        report = comparator.compare(figma_data, website_data, page_dir, f"{page_name}-{mut.id}", include_visual=False)

        outcome = _score_mutation(mut, report, baseline_tagged, mutant_tagged)
        page_outcomes.append(outcome)

    page.close()
    reg_conf = getattr(report, "registration", {}).get("cross_confidence", 0.0) if report else 0.0
    return page_outcomes, reg_conf


DOM_TREE_JS = """
() => {
    function extractElement(element) {
        if (element.nodeType !== Node.ELEMENT_NODE) return null;
        const s = getComputedStyle(element);
        const rect = element.getBoundingClientRect();
        return {
            tagName: element.tagName.toLowerCase(),
            id: element.id || null,
            classes: Array.from(element.classList),
            bounds: {x: rect.x, y: rect.y, width: rect.width, height: rect.height},
            styles: {
                color: s.color, backgroundColor: s.backgroundColor,
                fontSize: s.fontSize, fontFamily: s.fontFamily, fontWeight: s.fontWeight,
                lineHeight: s.lineHeight, letterSpacing: s.letterSpacing,
                border: {color: s.borderColor, radius: s.borderRadius, width: s.borderWidth},
                display: s.display, flexDirection: s.flexDirection,
                justifyContent: s.justifyContent, gap: s.gap
            },
            textContent: element.textContent ? element.textContent.trim().substring(0, 100) : null,
            children: Array.from(element.children).map(extractElement).filter(Boolean)
        };
    }
    return extractElement(document.body);
}
"""

TAGGED_JS = """
() => {
    const out = [];
    for (const el of document.querySelectorAll('[data-gt]')) {
        const rect = el.getBoundingClientRect();
        const s = getComputedStyle(el);
        out.push({
            gt: el.getAttribute('data-gt'),
            text: el.textContent.trim(),
            bounds: {x: rect.x, y: rect.y, width: rect.width, height: rect.height},
            font_family: s.fontFamily, font_size: parseFloat(s.fontSize),
            font_weight: s.fontWeight, line_height: s.lineHeight,
            letter_spacing: s.letterSpacing, color: s.color,
            background: s.backgroundColor, border_color: s.borderColor
        });
    }
    return out;
}
"""


def _extract_dom_tree(page) -> Dict[str, Any]:
    return page.evaluate(DOM_TREE_JS)


def _extract_tagged(page) -> List[Dict[str, Any]]:
    return page.evaluate(TAGGED_JS)


def _page_metrics(page) -> Dict[str, Any]:
    return page.evaluate("""
        () => ({
            page_width: Math.max(document.documentElement.scrollWidth, window.innerWidth),
            page_height: Math.max(document.documentElement.scrollHeight, window.innerHeight),
            scroll_x: window.scrollX || 0,
            scroll_y: window.scrollY || 0
        })
    """)


def _apply_mutation(page, mut: mutations.Mutation):
    """Apply a mutation via a single evaluate call with structured args.

    Interpolating values into a JS string is fragile (a stray quote or paren breaks
    the parse); passing a payload keeps the script static.
    """
    payload = {
        "target": f'[data-gt="{mut.target}"]',
        "remove": mut.remove,
        "setText": mut.set_text,
        "flipDirection": mut.id == "layout-direction",
        "style": {_camel(k): v for k, v in mut.style.items()},
    }
    page.evaluate(
        """
        (m) => {
            const el = document.querySelector(m.target);
            if (!el) return;
            if (m.remove) { el.style.display = 'none'; return; }
            if (m.setText) { el.textContent = m.setText; return; }
            if (m.flipDirection && el.parentElement) {
                el.parentElement.style.flexDirection = 'column';
                return;
            }
            for (const [prop, val] of Object.entries(m.style)) {
                el.style[prop] = val;
            }
        }
        """,
        payload,
    )


def _revert_mutation(page, mut: mutations.Mutation):
    # Reload the page cleanly for the next mutation.
    page.reload()


def _camel(kebab: str) -> str:
    parts = kebab.split("-")
    return parts[0] + "".join(p.capitalize() for p in parts[1:])


def _score_mutation(
    mut: mutations.Mutation,
    report,
    baseline_dom: List[Dict[str, Any]],
    mutant_dom: List[Dict[str, Any]],
) -> score.MutationOutcome:
    """Match reported differences to the mutation's ground-truth box."""
    # GT box: the element's box in image pixels. For a removed element it is gone
    # from the mutant DOM, so fall back to where it was in the baseline.
    target_node = next((n for n in mutant_dom if n["gt"] == mut.target), None)
    if target_node is None or not (target_node.get("bounds") or {}).get("width"):
        target_node = next((n for n in baseline_dom if n["gt"] == mut.target), None)
    gt_boxes = []
    if target_node and target_node.get("bounds"):
        b = target_node["bounds"]
        if b.get("width") and b.get("height"):
            gt_boxes.append(Box(b["x"] * DPR, b["y"] * DPR, b["width"] * DPR, b["height"] * DPR))

    reported_boxes: List[Box] = []
    reported_types: List[str] = []
    reported_sevs: List[str] = []
    loc_errors: List[float] = []

    for diff in report.differences:
        coords = diff.website_image_coordinates or diff.figma_image_coordinates
        if not coords:
            continue
        reported_box = Box.from_bounds(coords)
        if reported_box is None:
            continue

        reported_boxes.append(reported_box)
        reported_types.append(diff.type)
        reported_sevs.append(diff.severity)

        if gt_boxes:
            for gt in gt_boxes:
                if gt.iou(reported_box) >= score.MATCH_IOU:
                    loc_errors.append(score.localization_error(gt, reported_box))

    return score.MutationOutcome(
        mutation_id=mut.id,
        category=mut.category,
        soft=mut.soft,
        expected_types=mut.expected_types,
        gt_boxes=gt_boxes,
        reported_boxes=reported_boxes,
        reported_types=reported_types,
        reported_severities=reported_sevs,
        localization_errors=loc_errors,
    )
