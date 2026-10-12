"""Declarative catalog of CSS mutations for the ground-truth harness.

Each mutation names a target element (by ``data-gt``), a CSS patch to apply, and the
``DifferenceType`` the comparison engine ought to report for it. Sub-threshold and
null mutations are the important ones: they measure whether the engine stays *quiet*
where it should. Recall is cheap to buy with a lower threshold; the false-positive
rate is what a design-QA product actually lives on.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass(frozen=True)
class Mutation:
    id: str
    page: str
    target: str  # data-gt value
    category: str
    style: Dict[str, str]
    expected_types: List[str]  # empty => the engine should report nothing here
    # Soft mutations count toward neither recall nor precision, but reporting them at
    # CRITICAL is flagged as a severity inversion.
    soft: bool = False
    # For content mutations that change text or DOM rather than style.
    set_text: Optional[str] = None
    remove: bool = False


# fmt: off
MUTATIONS: List[Mutation] = [
    # --- color -------------------------------------------------------------
    Mutation("color-strong", "auth", "card-title", "color", {"color": "#c026d3"}, ["color"]),
    Mutation("color-bg", "landing", "hero-cta", "color", {"background-color": "#dc2626"}, ["color"]),
    Mutation("color-border", "auth", "email-input", "color", {"border-color": "#dc2626"}, ["color"]),
    Mutation("color-subtle", "pricing", "p2-name", "color", {"color": "#5b4fe0"}, [], soft=True),  # ~ΔE 3

    # --- typography --------------------------------------------------------
    Mutation("type-size-big", "landing", "hero-title", "typography", {"font-size": "60px"}, ["typography", "dimension"]),
    Mutation("type-weight", "auth", "submit", "typography", {"font-weight": "400"}, ["typography"]),
    Mutation("type-letter", "pricing", "title", "typography", {"letter-spacing": "2px"}, ["typography", "dimension"]),
    Mutation("type-size-tiny", "auth", "footer", "typography", {"font-size": "14px"}, [], soft=True),  # +1px

    # --- spacing -----------------------------------------------------------
    Mutation("space-padding", "nested", "action-primary", "spacing", {"padding-left": "48px", "padding-right": "48px"}, ["spacing", "dimension"]),
    Mutation("space-gap", "landing", "card2-title", "spacing", {"margin-top": "24px"}, ["spacing"]),

    # --- dimension ---------------------------------------------------------
    Mutation("dim-width", "auth", "submit", "dimension", {"width": "60%"}, ["dimension"]),
    Mutation("dim-height", "landing", "hero-cta", "dimension", {"height": "80px"}, ["dimension"]),
    Mutation("dim-radius", "nested", "badge", "dimension", {"border-radius": "24px"}, ["dimension"]),

    # --- content -----------------------------------------------------------
    Mutation("content-text", "auth", "card-title", "content", {}, ["typography"], set_text="Log in"),
    Mutation("content-missing", "landing", "nav-about", "content", {"display": "none"}, ["missing_element"], remove=True),
    Mutation("content-price", "pricing", "p2-price", "content", {}, ["typography"], set_text="$39/mo"),

    # --- layout ------------------------------------------------------------
    Mutation("layout-direction", "nested", "action-primary", "layout", {}, ["layout"]),  # handled specially: flips parent

    # --- null (must produce NOTHING) --------------------------------------
    Mutation("null-noop", "auth", "email-label", "null", {}, []),
    Mutation("null-opacity", "landing", "hero-sub", "null", {"opacity": "0.999"}, []),
    Mutation("null-whitespace", "pricing", "subtitle", "null", {"word-spacing": "0.4px"}, [], soft=True),
]
# fmt: on


def mutations_for(page: str) -> List[Mutation]:
    return [m for m in MUTATIONS if m.page == page]


def all_pages() -> List[str]:
    return sorted({m.page for m in MUTATIONS})
