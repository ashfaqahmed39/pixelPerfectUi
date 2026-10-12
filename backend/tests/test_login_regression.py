"""Regression test for the coordinate/matching bugs that produced a wrong report.

Method: render a login-shaped page, then **derive the Figma design from that same
render** via the harness surrogate. Design and implementation are then identical by
construction, so a correct engine must report **zero** differences. Anything it does
report is a false positive, which is exactly the class of bug being guarded:

* text that lives in an input ``placeholder`` (was reported "missing from website")
* a narrow text run inside a wide block (fabricated a width mismatch)
* an input's horizontal padding (fabricated a text-spacing mismatch)
* Figma-only findings whose ``coordinates`` mirror the Figma side (were mapped
  through the website transform to y ≈ 24000 in a 2052px-tall screenshot)

Hand-authoring the design instead would fold my own coordinate guesses into the
result and make failures ambiguous.
"""

import asyncio
from pathlib import Path

import pytest
from PIL import Image

from app.services.comparator import UIComparator
from app.services.web_analyzer import WebsiteAnalyzer
from tests.harness import figma_surrogate

FIXTURE = Path(__file__).parent / "fixtures" / "login_like.html"
DPR = 2

pytestmark = pytest.mark.playwright


INLINE_TEXT_TAGS = {"span", "strong", "em", "b", "i", "u", "small", "mark", "code"}


def _tagged_from_dom(root):
    """Flatten the DOM into the surrogate's node shape, using glyph boxes.

    Emits one token per *visual text run*, mirroring how a designer authors a Figma
    file. A logo written as ``<span>Kothon <span>AI Suite</span></span>`` is a single
    TEXT layer with mixed fills in Figma, so it is one token here too — emitting the
    inner span separately would make the design disagree with itself.

    ``<a>`` is deliberately NOT treated as a continuation of its parent's run: a link
    inside a sentence carries its own colour and is authored as its own layer. Where a
    parent mixes direct text with a link (``"Still can’t sign in?" + "Email us"``),
    both are emitted, each with its own glyph box.

    Boxes come from ``fullTextBounds`` when the run is self-contained, and from
    ``textBounds`` (direct glyphs only) when the element also has non-run children.
    """
    out = []

    def element_children(node):
        return [c for c in (node.get("children") or []) if isinstance(c, dict)]

    def is_self_contained_run(node):
        """True when every descendant is inline styling of the same text run."""
        for child in element_children(node):
            if str(child.get("tagName") or "").lower() not in INLINE_TEXT_TAGS:
                return False
            if not is_self_contained_run(child):
                return False
        return True

    def has_text(node):
        if (node.get("textContent") or "").strip():
            return True
        return bool(node.get("placeholder") or node.get("inputValue") or node.get("alt"))

    def emit(node, box):
        own_text = (node.get("textContent") or "").strip()
        attr_text = (
            node.get("placeholder") or node.get("inputValue") or node.get("alt") or ""
        ).strip()
        effective = own_text or attr_text
        if not effective or not (box.get("width") and box.get("height")):
            return

        styles = node.get("styles") or {}
        # A design layer's fill is the colour the text is painted in. For
        # placeholder-derived text that is the ::placeholder colour, not the input's
        # `color` (which styles typed text).
        is_placeholder = bool(not own_text and node.get("placeholder"))
        color = (
            (node.get("placeholderColor") or styles.get("color"))
            if is_placeholder
            else styles.get("color")
        )

        out.append({
            "gt": node.get("tagName"),
            "text": effective,
            "bounds": box,
            "font_family": styles.get("fontFamily"),
            "font_size": float(str(styles.get("fontSize", "14")).replace("px", "") or 14),
            "font_weight": styles.get("fontWeight"),
            "line_height": styles.get("lineHeight"),
            "letter_spacing": styles.get("letterSpacing"),
            "color": color,
        })

    def walk(node):
        if not isinstance(node, dict):
            return

        direct = node.get("textBounds") or {}
        full = node.get("fullTextBounds") or {}

        if has_text(node) and is_self_contained_run(node):
            # One visual run — emit it whole, do not descend into its styled parts.
            emit(node, full if full.get("width") else direct)
            return

        # Mixed content: this element's own text (if any) is its own run, and the
        # non-inline children are separate runs.
        if direct.get("width"):
            emit(node, direct)

        for child in element_children(node):
            walk(child)

    walk(root)
    return out


@pytest.fixture(scope="module")
def captured(tmp_path_factory):
    out = tmp_path_factory.mktemp("website")

    async def run():
        async with WebsiteAnalyzer(timeout=30000) as analyzer:
            return await analyzer.analyze_website(
                f"file://{FIXTURE.resolve()}",
                out,
                viewport={"width": 1440, "height": 1024},
            )

    return asyncio.run(run())


@pytest.fixture(scope="module")
def report(captured, tmp_path_factory):
    out = tmp_path_factory.mktemp("report")
    metrics = captured["screenshot_metadata"]["page_metrics"]

    figma_data = figma_surrogate.synthesize_figma_data(
        _tagged_from_dom(captured["dom_structure"]),
        captured["screenshot"],  # the render IS the design
        DPR,
        metrics["page_width"],
        metrics["page_height"],
    )

    comparator = UIComparator()
    rep = comparator.compare(figma_data, captured, out, "regression", include_visual=False)
    comparator.enrich_report_with_issue_previews(rep, figma_data, captured, out, "regression")
    return rep


class TestDomMatchesScreenshot:
    def test_dom_comes_from_capture_page(self, captured):
        assert captured.get("dom_structure")

    def test_dom_extent_matches_screenshot(self, captured):
        """Two page loads used to disagree; now they must describe one render."""
        dpr = captured["screenshot_metadata"]["capture_dpr"]
        img_h = Image.open(captured["screenshot"]).size[1]

        deepest = [0.0]

        def walk(node):
            if not isinstance(node, dict):
                return
            b = node.get("bounds") or {}
            deepest[0] = max(deepest[0], float(b.get("y") or 0) + float(b.get("height") or 0))
            for c in node.get("children") or []:
                walk(c)

        walk(captured["dom_structure"])
        assert abs(deepest[0] * dpr - img_h) < 8 * dpr


class TestAttributeText:
    def test_placeholders_are_captured(self, captured):
        found = []

        def walk(node):
            if not isinstance(node, dict):
                return
            if node.get("placeholder"):
                found.append(node["placeholder"])
            for c in node.get("children") or []:
                walk(c)

        walk(captured["dom_structure"])
        assert "Enter your email address" in found
        assert "Enter your password" in found


class TestGlyphBounds:
    def test_block_text_bounds_are_tighter_than_layout(self, captured):
        found = {}

        def walk(node):
            if not isinstance(node, dict):
                return
            if node.get("tagName") == "p" and "Still can" in (node.get("textContent") or ""):
                found["layout"] = node.get("bounds")
                found["text"] = node.get("textBounds")
            for c in node.get("children") or []:
                walk(c)

        walk(captured["dom_structure"])
        assert found.get("layout") and found.get("text")
        assert found["layout"]["width"] == pytest.approx(320, abs=2)
        assert found["text"]["width"] < 200

    def test_input_placeholder_bounds_are_tighter_than_field(self, captured):
        """Inputs have no text node, so the glyph box is measured in-font."""
        found = {}

        def walk(node):
            if not isinstance(node, dict):
                return
            if node.get("placeholder") == "Enter your email address":
                found["layout"] = node.get("bounds")
                found["text"] = node.get("textBounds")
            for c in node.get("children") or []:
                walk(c)

        walk(captured["dom_structure"])
        assert found.get("layout") and found.get("text")
        assert found["layout"]["width"] == pytest.approx(320, abs=2)
        assert found["text"]["width"] < 250


class TestNoFalsePositives:
    """Design is derived from the render, so every finding is a false positive."""

    def test_reports_nothing(self, report):
        rendered = [
            f"{d.type}/{d.severity}/{d.element_name}: "
            f"{d.figma_value!r} -> {d.website_value!r} ({d.description})"
            for d in report.differences
        ]
        assert rendered == [], "identical design and implementation reported differences:\n" + "\n".join(rendered)

    def test_placeholder_text_not_missing(self, report):
        missing = [str(d.figma_value) for d in report.differences if str(d.website_value) == "missing"]
        assert "Enter your email address" not in missing
        assert "Enter your password" not in missing

    def test_no_width_mismatch_against_layout_box(self, report):
        offenders = [
            (d.element_name, d.figma_value, d.website_value)
            for d in report.differences
            if d.description == "Text/content block width mismatch"
        ]
        assert offenders == [], f"fabricated width mismatch: {offenders}"

    def test_no_spacing_mismatch_from_control_padding(self, report):
        offenders = [
            (d.element_name, d.figma_value, d.website_value)
            for d in report.differences
            if "spacing mismatch" in (d.description or "")
        ]
        assert offenders == [], f"fabricated spacing mismatch: {offenders}"

    def test_no_placeholder_color_mismatch(self, report):
        """Placeholders are painted in ::placeholder colour, not `color`."""
        offenders = [
            (d.element_name, d.figma_value, d.website_value)
            for d in report.differences
            if d.description == "Font color mismatch"
        ]
        assert offenders == [], f"fabricated colour mismatch: {offenders}"

    def test_no_line_height_mismatch_on_inputs(self, report):
        """A single-line input has no meaningful line-height to compare."""
        offenders = [
            (d.element_name, d.figma_value, d.website_value)
            for d in report.differences
            if d.description == "Line-height mismatch"
        ]
        assert offenders == [], f"fabricated line-height mismatch: {offenders}"


class TestWidthComparability:
    """Width is only compared when both sides report inked glyph extent."""

    def test_figma_frame_without_render_bounds_is_not_compared(self):
        """A Figma layer with only a frame must not be width-compared.

        This is the "128px logo vs 66px glyphs" case: the frame is a design-time drag
        handle, so comparing it to rendered glyphs invents a defect.
        """
        comparator = UIComparator()
        figma_frame_only = {"glyph_bounds": False, "bounds": {"x": 0, "y": 0, "width": 128, "height": 16}}
        website_glyphs = {"glyph_bounds": True, "bounds": {"x": 0, "y": 0, "width": 66, "height": 20}}
        assert comparator._text_width_is_comparable(figma_frame_only, website_glyphs) is False

    def test_website_layout_box_only_is_not_compared(self):
        comparator = UIComparator()
        figma_glyphs = {"glyph_bounds": True, "bounds": {"x": 0, "y": 0, "width": 95, "height": 16}}
        website_layout_only = {"glyph_bounds": False, "bounds": {"x": 0, "y": 0, "width": 320, "height": 20}}
        assert comparator._text_width_is_comparable(figma_glyphs, website_layout_only) is False

    def test_both_glyph_bounds_are_compared(self):
        comparator = UIComparator()
        assert comparator._text_width_is_comparable(
            {"glyph_bounds": True}, {"glyph_bounds": True}
        ) is True


class TestSplitStyledText:
    """A logo authored as one Figma TEXT layer but implemented as nested spans."""

    def test_full_text_bounds_cover_all_descendant_glyphs(self, captured):
        found = {}

        def walk(node):
            if not isinstance(node, dict):
                return
            text = (node.get("textContent") or "").strip()
            if node.get("tagName") == "span" and text.startswith("Kothon") and "AI Suite" in text:
                found["direct"] = node.get("textBounds")
                found["full"] = node.get("fullTextBounds")
            for c in node.get("children") or []:
                walk(c)

        walk(captured["dom_structure"])
        assert found.get("direct") and found.get("full")
        # Direct glyphs are only "Kothon "; the full box must also cover "AI Suite".
        assert found["full"]["width"] > found["direct"]["width"] * 1.4

    def test_no_width_mismatch_on_split_logo(self, report):
        offenders = [
            (d.element_name, d.figma_value, d.website_value)
            for d in report.differences
            if "Kothon" in str(d.element_name) and d.description == "Text/content block width mismatch"
        ]
        assert offenders == [], f"split-styled logo reported a width defect: {offenders}"


class TestIconSubtreeDedupe:
    """An icon's nested layers are one icon, not several."""

    def _logo_design(self):
        # The real shape: a 32x32 frame wrapping a 14x19 group of vectors. Their IoU is
        # only ~0.26, so overlap-based dedupe kept both and the inner Group was
        # reported as an icon the implementation lacks.
        return {
            "selected_node_bounds": {"x": 824, "y": 11604, "width": 1440, "height": 1024},
            "design_tokens": [
                {"type": "FRAME", "name": "Frame 26", "full_path": "Login > Frame 28 > Frame 26",
                 "bounds": {"x": 864, "y": 11620, "width": 32, "height": 32}},
                {"type": "GROUP", "name": "Group", "full_path": "Login > Frame 28 > Frame 26 > Group",
                 "bounds": {"x": 873, "y": 11626, "width": 14, "height": 19}},
                {"type": "VECTOR", "name": "Vector",
                 "full_path": "Login > Frame 28 > Frame 26 > Group > Vector",
                 "bounds": {"x": 877, "y": 11631, "width": 2, "height": 12}},
            ],
        }

    def test_nested_layers_collapse_to_one_icon(self):
        comparator = UIComparator()
        icons = comparator._extract_figma_icons(self._logo_design())
        assert len(icons) == 1, f"expected one icon, got {[i.get('name') for i in icons]}"
        assert icons[0]["name"] == "Frame 26"

    def test_same_subtree_detection(self):
        comparator = UIComparator()
        outer = {"full_path": "Root > Frame 26"}
        inner = {"full_path": "Root > Frame 26 > Group"}
        sibling = {"full_path": "Root > Other"}
        assert comparator._is_same_icon_subtree(outer, inner) is True
        assert comparator._is_same_icon_subtree(inner, outer) is True
        assert comparator._is_same_icon_subtree(outer, sibling) is False

    def test_named_icon_beats_structural_wrapper(self):
        """A padded hit-area wrapper must not stand in for the icon it contains.

        Keeping the 20x20 wrapper instead of the 16x16 layer the designer named
        "ICONS" produced a phantom icon-size mismatch against a correct 16x16 svg.
        """
        comparator = UIComparator()
        data = {
            "selected_node_bounds": {"x": 0, "y": 0, "width": 1440, "height": 1024},
            "design_tokens": [
                {"type": "FRAME", "name": "Frame 19", "full_path": "Root > Field > Frame 19",
                 "bounds": {"x": 856, "y": 566, "width": 20, "height": 20}},
                {"type": "INSTANCE", "name": "ICONS",
                 "full_path": "Root > Field > Frame 19 > ICONS",
                 "bounds": {"x": 858, "y": 568, "width": 16, "height": 16}},
                {"type": "VECTOR", "name": "Vector",
                 "full_path": "Root > Field > Frame 19 > ICONS > Vector",
                 "bounds": {"x": 859, "y": 571, "width": 13, "height": 9}},
            ],
        }
        icons = comparator._extract_figma_icons(data)
        assert len(icons) == 1
        assert icons[0]["name"] == "ICONS"
        assert icons[0]["bounds"]["width"] == 16


class TestStructuralIconDetection:
    """A logo drawn as vector artwork is an icon even when nothing is named "icon"."""

    def _figma_data(self):
        # Mirrors the real design: "Frame 26" holds a Group of Vectors and nothing else.
        return {
            "selected_node_bounds": {"x": 824, "y": 11604, "width": 1440, "height": 1024},
            "design_tokens": [
                {"type": "FRAME", "name": "Frame 28", "full_path": "Login > Frame 28",
                 "bounds": {"x": 824, "y": 11604, "width": 1440, "height": 64}},
                {"type": "FRAME", "name": "Frame 26", "full_path": "Login > Frame 28 > Frame 26",
                 "bounds": {"x": 864, "y": 11620, "width": 32, "height": 32}},
                {"type": "GROUP", "name": "Group", "full_path": "Login > Frame 28 > Frame 26 > Group",
                 "bounds": {"x": 873, "y": 11626, "width": 14, "height": 19}},
                {"type": "VECTOR", "name": "Vector", "full_path": "Login > Frame 28 > Frame 26 > Group > Vector",
                 "bounds": {"x": 877, "y": 11631, "width": 2, "height": 12}},
                {"type": "TEXT", "name": "Kothon AI Suite", "full_path": "Login > Frame 28 > Kothon AI Suite",
                 "bounds": {"x": 904, "y": 11628, "width": 128, "height": 16},
                 "typography": {"text_content": "Kothon AI Suite", "font_family": "Inter"}},
            ],
        }

    def test_vector_only_frame_is_detected_as_icon(self):
        comparator = UIComparator()
        icons = comparator._extract_figma_icons(self._figma_data())
        names = {str(i.get("name")) for i in icons}
        assert "Frame 26" in names, f"logo frame not detected as an icon: {names}"

    def test_text_bearing_frame_is_not_an_icon(self):
        """A small frame containing text is a label, not an icon."""
        comparator = UIComparator()
        data = {
            "selected_node_bounds": {"x": 0, "y": 0, "width": 1440, "height": 1024},
            "design_tokens": [
                {"type": "FRAME", "name": "Badge", "full_path": "Root > Badge",
                 "bounds": {"x": 10, "y": 10, "width": 40, "height": 20}},
                {"type": "TEXT", "name": "Label", "full_path": "Root > Badge > Label",
                 "bounds": {"x": 12, "y": 12, "width": 36, "height": 16},
                 "typography": {"text_content": "New", "font_family": "Inter"}},
            ],
        }
        icons = comparator._extract_figma_icons(data)
        assert "Badge" not in {str(i.get("name")) for i in icons}

    def test_wide_divider_is_not_an_icon(self):
        """Aspect ratio guards against strips of vector artwork."""
        comparator = UIComparator()
        data = {
            "selected_node_bounds": {"x": 0, "y": 0, "width": 1440, "height": 1024},
            "design_tokens": [
                {"type": "FRAME", "name": "Divider", "full_path": "Root > Divider",
                 "bounds": {"x": 0, "y": 100, "width": 40, "height": 4}},
                {"type": "VECTOR", "name": "Vector", "full_path": "Root > Divider > Vector",
                 "bounds": {"x": 0, "y": 100, "width": 40, "height": 2}},
            ],
        }
        icons = comparator._extract_figma_icons(data)
        assert "Divider" not in {str(i.get("name")) for i in icons}


class TestComponentAssignmentIsBestFirst:
    def test_best_named_layer_wins_the_element(self):
        """Tree order must not let a weaker layer claim an element first.

        A frame called "Content" preceded the layer named "Button" and took the Login
        <button>, producing a 32px-vs-28px "defect" between a field wrapper and a
        submit button.
        """
        comparator = UIComparator()
        frame = {"origin_x": 0.0, "origin_y": 0.0, "width": 1440, "height": 1024}
        fig_components = [
            {"name": "Content", "type": "FRAME", "full_path": "Root > Input > Content",
             "bounds": {"x": 560, "y": 560, "width": 320, "height": 32}},
            {"name": "Button", "type": "INSTANCE", "full_path": "Root > Button",
             "bounds": {"x": 560, "y": 639, "width": 320, "height": 28}},
        ]
        web_components = [
            {"tag": "button", "classes": ["btn"], "text": "Login",
             "bounds": {"x": 560, "y": 639, "width": 320, "height": 28}},
        ]

        matches = comparator._match_component_blocks(
            fig_components, web_components, fig_frame=frame, web_frame=frame
        )
        assert len(matches) == 1
        assert matches[0]["figma"]["name"] == "Button", (
            f"element claimed by {matches[0]['figma']['name']!r} instead of 'Button'"
        )


class TestComponentRoles:
    """Different named control roles must never be paired, however similar the boxes."""

    def test_figma_input_does_not_pair_with_website_button(self):
        comparator = UIComparator()
        fig = {"name": "Input", "full_path": "Login > Frame > Input"}
        web = {"tag": "button", "classes": ["cursor-pointer"], "text": "Login"}
        assert comparator._component_roles_conflict(fig, web) is True

    def test_same_role_still_pairs(self):
        comparator = UIComparator()
        fig = {"name": "Button title", "full_path": "Login > Frame > Button"}
        web = {"tag": "button", "classes": [], "text": "Login"}
        assert comparator._component_roles_conflict(fig, web) is False

    def test_unknown_roles_do_not_block(self):
        """Absent role evidence must not suppress otherwise good matches."""
        comparator = UIComparator()
        fig = {"name": "Frame 12345", "full_path": "Login > Frame 12345"}
        web = {"tag": "div", "classes": ["wrapper"], "text": ""}
        assert comparator._component_roles_conflict(fig, web) is False

    def test_role_comes_from_leaf_name_not_ancestor_path(self):
        """A frame called "Login" must not lend its role to every descendant."""
        comparator = UIComparator()
        fig = {"name": "Content", "full_path": "Login > Button > Content"}
        assert comparator._figma_component_role(fig) is None


class TestExportedFrameExclusion:
    def test_exported_frame_is_not_a_component(self):
        comparator = UIComparator()
        frame = {"x": 80, "y": 428, "width": 1440, "height": 1024}
        assert comparator._is_exported_frame(dict(frame), frame) is True

    def test_inner_component_is_still_a_component(self):
        comparator = UIComparator()
        frame = {"x": 80, "y": 428, "width": 1440, "height": 1024}
        inner = {"x": 500, "y": 600, "width": 320, "height": 53}
        assert comparator._is_exported_frame(inner, frame) is False


class TestCanvasFrame:
    """Normalization must use the exported frame / captured page, not content extents.

    Content-derived frames make the two sides incomparable whenever one holds content
    the other lacks: shared elements then land at different relative positions and
    position-sensitive matching fails, reporting present elements as missing.
    """

    def test_figma_frame_uses_selected_node_bounds(self):
        comparator = UIComparator()
        figma_data = {"selected_node_bounds": {"x": 80, "y": 428, "width": 1440, "height": 1024}}
        # Blocks span only a fraction of the frame — a content-derived frame would be
        # much smaller and shift every normalized coordinate.
        blocks = [{"bounds": {"x": 500, "y": 600, "width": 100, "height": 20}}]

        frame = comparator._figma_canvas_frame(figma_data, blocks)
        assert frame == {"origin_x": 80, "origin_y": 428, "width": 1440, "height": 1024}

    def test_website_frame_uses_page_metrics(self):
        comparator = UIComparator()
        website_data = {
            "screenshot_metadata": {
                "mode": "fullpage",
                "page_metrics": {"page_width": 1440, "page_height": 1026},
            }
        }
        blocks = [{"bounds": {"x": 40, "y": 15, "width": 100, "height": 20}}]

        frame = comparator._website_canvas_frame(website_data, blocks)
        assert frame == {"origin_x": 0.0, "origin_y": 0.0, "width": 1440, "height": 1026}

    def test_website_frame_uses_component_box_in_component_mode(self):
        comparator = UIComparator()
        website_data = {
            "screenshot_metadata": {
                "mode": "component",
                "component_box_css": {"x": 120, "y": 340, "width": 400, "height": 200},
                "page_metrics": {"page_width": 1440, "page_height": 4000},
            }
        }
        frame = comparator._website_canvas_frame(website_data, [])
        assert frame == {"origin_x": 120, "origin_y": 340, "width": 400, "height": 200}

    def test_shared_element_normalizes_alike_despite_extra_design_content(self):
        """The Novara failure: a design footer the site lacks moved "Login" out of range."""
        comparator = UIComparator()
        figma_data = {"selected_node_bounds": {"x": 0, "y": 0, "width": 1440, "height": 1024}}
        website_data = {
            "screenshot_metadata": {
                "mode": "fullpage",
                "page_metrics": {"page_width": 1440, "page_height": 1024},
            }
        }
        # Design has extra content far down the frame; the site does not.
        figma_blocks = [
            {"bounds": {"x": 700, "y": 640, "width": 36, "height": 16}},   # Login
            {"bounds": {"x": 600, "y": 990, "width": 90, "height": 12}},   # footer only in design
        ]
        website_blocks = [{"bounds": {"x": 700, "y": 640, "width": 36, "height": 16}}]

        fig_frame = comparator._figma_canvas_frame(figma_data, figma_blocks)
        web_frame = comparator._website_canvas_frame(website_data, website_blocks)
        fig_norm = comparator._normalize_bounds_in_frame(figma_blocks[0]["bounds"], fig_frame)
        web_norm = comparator._normalize_bounds_in_frame(website_blocks[0]["bounds"], web_frame)

        assert fig_norm["y"] == pytest.approx(web_norm["y"], abs=0.01)
        assert fig_norm["x"] == pytest.approx(web_norm["x"], abs=0.01)

    def test_icon_matching_uses_supplied_frames(self):
        """19 design icons vs 2 site icons must not distort the coordinate frame.

        Content-derived frames made a shared icon normalize to different relative
        positions on the two sides, so it never matched and was reported both missing
        and extra.
        """
        comparator = UIComparator()
        fig_frame = {"origin_x": 0.0, "origin_y": 0.0, "width": 1440, "height": 1024}
        web_frame = {"origin_x": 0.0, "origin_y": 0.0, "width": 1440, "height": 1024}

        eye_fig = {
            "name": "eye icon",
            "type": "INSTANCE",
            "bounds": {"x": 856, "y": 568, "width": 16, "height": 16},
        }
        # Design also holds many icons the site does not render.
        fig_icons = [eye_fig] + [
            {"name": "ICONS", "type": "INSTANCE", "bounds": {"x": 100 + i * 40, "y": 990, "width": 16, "height": 16}}
            for i in range(12)
        ]
        web_icons = [
            {
                "tag": "svg",
                "classes": ["lucide", "lucide-eye"],
                "bounds": {"x": 856, "y": 568, "width": 16, "height": 16},
            }
        ]

        matches, _unmatched_fig, unmatched_web = comparator._match_icons(
            fig_icons, web_icons, fig_frame=fig_frame, web_frame=web_frame
        )
        assert unmatched_web == [], "co-located eye icon should have matched"
        assert len(matches) == 1


class TestNearbyTextPairing:
    def test_dissimilar_neighbour_is_not_reported_as_a_rename(self):
        """"Login" must not be paired with a neighbouring "Email"."""
        comparator = UIComparator()
        fig = {"text": "Login", "bounds": {"x": 700, "y": 640, "width": 36, "height": 16}}
        frame = {"x": 0, "y": 0, "width": 1440, "height": 1024}
        website_blocks = [
            {"text": "Email", "full_text": "Email", "bounds": {"x": 700, "y": 645, "width": 38, "height": 17}},
        ]
        assert comparator._best_nearby_web_text(fig, website_blocks, frame, frame) is None

    def test_similar_neighbour_is_still_paired(self):
        """A genuine rename must still be surfaced.

        ``_text_similarity`` is token-set Jaccard, so "Log in" vs "Login" scores 0 —
        it is not a character-level metric. Uses texts that share a token, which is
        what the gate is actually able to see.
        """
        comparator = UIComparator()
        fig = {"text": "Sign in to continue", "bounds": {"x": 700, "y": 640, "width": 120, "height": 16}}
        frame = {"x": 0, "y": 0, "width": 1440, "height": 1024}
        website_blocks = [
            {
                "text": "Sign in to proceed",
                "full_text": "Sign in to proceed",
                "bounds": {"x": 700, "y": 641, "width": 118, "height": 16},
            },
        ]
        assert comparator._best_nearby_web_text(fig, website_blocks, frame, frame) == "Sign in to proceed"


class TestPlaceholderStyling:
    def test_placeholder_color_is_captured(self, captured):
        """::placeholder colour differs from the input's `color`."""
        found = {}

        def walk(node):
            if not isinstance(node, dict):
                return
            if node.get("placeholder") == "Enter your email address":
                found["placeholder_color"] = node.get("placeholderColor")
                found["color"] = (node.get("styles") or {}).get("color")
            for c in node.get("children") or []:
                walk(c)

        walk(captured["dom_structure"])
        assert found.get("placeholder_color"), "::placeholder colour not captured"
        # Chromium's default placeholder grey is not the input's text colour.
        assert found["placeholder_color"] != found["color"]


class TestCoordinateProvenance:
    def test_no_box_lands_outside_its_image(self, report, captured):
        """The original symptom: y ≈ 24000 in a ~2000px-tall screenshot."""
        web_w, web_h = Image.open(captured["screenshot"]).size

        for diff in report.differences:
            web = diff.website_image_coordinates
            if web:
                assert 0 <= web["y"] <= web_h, f"{diff.element_name}: y={web['y']} vs {web_h}"
                assert 0 <= web["x"] <= web_w, f"{diff.element_name}: x={web['x']} vs {web_w}"

    def test_figma_only_findings_have_no_website_box(self, report):
        for diff in report.differences:
            if str(diff.website_value) == "missing":
                assert diff.website_image_coordinates is None, (
                    f"{diff.element_name} is missing on the website yet claims a website box"
                )

    def test_registration_is_exact(self, report):
        reg = report.registration
        assert reg is not None
        assert reg["figma"]["source"] == "export_scale"
        assert reg["website"]["source"] == "capture_dpr"
        assert reg["cross_confidence"] >= 0.75
