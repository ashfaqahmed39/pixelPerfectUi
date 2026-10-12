"""Tests for Figma design-token extraction."""

import pytest

from app.services.figma_extractor import FigmaExtractor


def text_node(name, characters, x=0, y=0, w=100, h=20, **extra):
    node = {
        "type": "TEXT",
        "name": name,
        "characters": characters,
        "absoluteBoundingBox": {"x": x, "y": y, "width": w, "height": h},
        "style": {"fontFamily": "Inter", "fontSize": 14},
    }
    node.update(extra)
    return node


class TestHiddenLayerSkipping:
    """Hidden layers are absent from the export, so they must not be compared.

    Figma returns toggled-off layers in the API response. Extracting them made the
    engine report design content as "missing from website" when it is equally missing
    from the design's own render — the exported PNG we compare against.
    """

    def test_visible_false_subtree_is_skipped(self):
        extractor = FigmaExtractor()
        root = {
            "type": "FRAME",
            "name": "Login",
            "absoluteBoundingBox": {"x": 0, "y": 0, "width": 1440, "height": 1024},
            "children": [
                text_node("Shown", "Sign in"),
                {
                    "type": "FRAME",
                    "name": "Hidden variant",
                    "visible": False,
                    "absoluteBoundingBox": {"x": 0, "y": 200, "width": 1120, "height": 40},
                    "children": [text_node("Buried", "Seamless PBX Integration")],
                },
            ],
        }

        tokens = extractor.traverse_and_extract(root)
        texts = {
            (t.get("typography") or {}).get("text_content")
            for t in tokens
            if (t.get("typography") or {}).get("text_content")
        }
        assert "Sign in" in texts
        assert "Seamless PBX Integration" not in texts
        assert "Hidden variant" not in {t.get("name") for t in tokens}

    def test_zero_opacity_subtree_is_skipped(self):
        extractor = FigmaExtractor()
        root = {
            "type": "FRAME",
            "name": "Root",
            "absoluteBoundingBox": {"x": 0, "y": 0, "width": 100, "height": 100},
            "children": [
                {
                    "type": "FRAME",
                    "name": "Transparent",
                    "opacity": 0,
                    "absoluteBoundingBox": {"x": 0, "y": 0, "width": 100, "height": 40},
                    "children": [text_node("Ghost", "Invisible copy")],
                },
            ],
        }

        tokens = extractor.traverse_and_extract(root)
        texts = {
            (t.get("typography") or {}).get("text_content")
            for t in tokens
            if (t.get("typography") or {}).get("text_content")
        }
        assert "Invisible copy" not in texts

    def test_absent_visible_flag_means_shown(self):
        """Figma omits `visible` for shown layers — absence must not read as hidden."""
        extractor = FigmaExtractor()
        root = {
            "type": "FRAME",
            "name": "Root",
            "absoluteBoundingBox": {"x": 0, "y": 0, "width": 100, "height": 100},
            "children": [text_node("Label", "Email")],
        }

        tokens = extractor.traverse_and_extract(root)
        texts = {
            (t.get("typography") or {}).get("text_content")
            for t in tokens
            if (t.get("typography") or {}).get("text_content")
        }
        assert "Email" in texts

    def test_near_zero_opacity_is_hidden_but_faint_is_kept(self):
        extractor = FigmaExtractor()

        def build(opacity):
            return {
                "type": "FRAME",
                "name": "Root",
                "absoluteBoundingBox": {"x": 0, "y": 0, "width": 100, "height": 100},
                "children": [
                    {
                        "type": "FRAME",
                        "name": "Layer",
                        "opacity": opacity,
                        "absoluteBoundingBox": {"x": 0, "y": 0, "width": 100, "height": 40},
                        "children": [text_node("T", "Faint text")],
                    }
                ],
            }

        def texts_for(opacity):
            return {
                (t.get("typography") or {}).get("text_content")
                for t in extractor.traverse_and_extract(build(opacity))
                if (t.get("typography") or {}).get("text_content")
            }

        assert "Faint text" not in texts_for(0.005)
        # A faint-but-visible layer is still rendered, so it stays comparable.
        assert "Faint text" in texts_for(0.4)

    def test_is_hidden_node_predicate(self):
        extractor = FigmaExtractor()
        assert extractor._is_hidden_node({"visible": False}) is True
        assert extractor._is_hidden_node({"opacity": 0}) is True
        assert extractor._is_hidden_node({}) is False
        assert extractor._is_hidden_node({"visible": True, "opacity": 1}) is False
        # Garbage opacity must not crash or wrongly hide.
        assert extractor._is_hidden_node({"opacity": "nope"}) is False


class TestTextBounds:
    def test_render_bounds_used_for_text_glyph_box(self):
        extractor = FigmaExtractor()
        node = text_node("Label", "Forgot password?", x=100, y=200, w=320, h=20)
        node["absoluteRenderBounds"] = {"x": 100, "y": 202, "width": 98, "height": 14}

        tokens = extractor.traverse_and_extract(node)
        token = tokens[0]
        # Frame stays in `bounds`; the inked extent is reported separately.
        assert token["bounds"]["width"] == 320
        assert token["text_bounds"]["width"] == 98

    def test_non_text_nodes_have_no_text_bounds(self):
        extractor = FigmaExtractor()
        node = {
            "type": "FRAME",
            "name": "Card",
            "absoluteBoundingBox": {"x": 0, "y": 0, "width": 320, "height": 200},
            "absoluteRenderBounds": {"x": 0, "y": 0, "width": 320, "height": 200},
        }
        assert extractor.traverse_and_extract(node)[0]["text_bounds"] is None
