"""Scoring for the mutation harness.

Metrics chosen for a design-QA product, not generic object detection:

* IoU threshold is 0.30, not 0.50. A color change on a text run legitimately marks a
  tighter box than the element rect, and a padding change marks a *larger* one. A
  strict IoU would punish correct-but-differently-shaped boxes.
* Localization error (centre distance, normalized by the ground-truth diagonal) is
  reported separately, because it is the more sensitive signal once IoU passes.
* False positives are counted only from the *null* mutations, where the correct
  answer is silence. That is the number that decides whether the tool is trustworthy.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from app.services.geometry import Box

MATCH_IOU = 0.30


@dataclass
class MutationOutcome:
    mutation_id: str
    category: str
    soft: bool
    expected_types: List[str]
    # Ground-truth boxes in website-image pixels.
    gt_boxes: List[Box] = field(default_factory=list)
    reported_boxes: List[Box] = field(default_factory=list)
    reported_types: List[str] = field(default_factory=list)
    reported_severities: List[str] = field(default_factory=list)
    localization_errors: List[float] = field(default_factory=list)

    @property
    def is_null(self) -> bool:
        return self.category == "null" or not self.expected_types

    @property
    def hit(self) -> bool:
        """A non-null mutation is recalled if any GT box was reported at IoU>=t."""
        if self.is_null:
            return False
        for gt in self.gt_boxes:
            if any(gt.iou(r) >= MATCH_IOU for r in self.reported_boxes):
                return True
        return False

    @property
    def type_correct(self) -> bool:
        if not self.expected_types:
            return True
        return any(t in self.expected_types for t in self.reported_types)


@dataclass
class HarnessScore:
    recall: float = 0.0
    precision: float = 0.0
    fp_per_null: float = 0.0
    type_accuracy: float = 0.0
    localization_p50: float = 0.0
    localization_p95: float = 0.0
    severity_inversions: int = 0
    registration_confidence: float = 0.0
    hard_total: int = 0
    hard_hit: int = 0
    null_total: int = 0
    null_false_positives: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "recall": round(self.recall, 4),
            "precision": round(self.precision, 4),
            "fp_per_null": round(self.fp_per_null, 4),
            "type_accuracy": round(self.type_accuracy, 4),
            "localization_p50": round(self.localization_p50, 4),
            "localization_p95": round(self.localization_p95, 4),
            "severity_inversions": self.severity_inversions,
            "registration_confidence": round(self.registration_confidence, 4),
            "hard_total": self.hard_total,
            "hard_hit": self.hard_hit,
            "null_total": self.null_total,
            "null_false_positives": self.null_false_positives,
        }


def score(outcomes: List[MutationOutcome], registration_confidence: float = 0.0) -> HarnessScore:
    hard = [o for o in outcomes if not o.is_null and not o.soft]
    nulls = [o for o in outcomes if o.is_null]

    hard_hit = sum(1 for o in hard if o.hit)
    recall = hard_hit / len(hard) if hard else 1.0

    # Precision over hard mutations: reported boxes that hit at least one GT box.
    reported_total = 0
    reported_true = 0
    for o in hard:
        for r in o.reported_boxes:
            reported_total += 1
            if any(gt.iou(r) >= MATCH_IOU for gt in o.gt_boxes):
                reported_true += 1
    precision = reported_true / reported_total if reported_total else 1.0

    null_fps = sum(len(o.reported_boxes) for o in nulls)
    fp_per_null = null_fps / len(nulls) if nulls else 0.0

    type_ok = sum(1 for o in hard if o.hit and o.type_correct)
    type_accuracy = type_ok / hard_hit if hard_hit else 1.0

    all_errors: List[float] = []
    for o in hard:
        all_errors.extend(o.localization_errors)
    localization_p50 = _percentile(all_errors, 50)
    localization_p95 = _percentile(all_errors, 95)

    # Severity inversion: a soft/sub-threshold mutation reported CRITICAL.
    inversions = 0
    for o in outcomes:
        if (o.soft or o.is_null) and "critical" in o.reported_severities:
            inversions += 1

    return HarnessScore(
        recall=recall,
        precision=precision,
        fp_per_null=fp_per_null,
        type_accuracy=type_accuracy,
        localization_p50=localization_p50,
        localization_p95=localization_p95,
        severity_inversions=inversions,
        registration_confidence=registration_confidence,
        hard_total=len(hard),
        hard_hit=hard_hit,
        null_total=len(nulls),
        null_false_positives=null_fps,
    )


def localization_error(gt: Box, reported: Box) -> float:
    """Centre distance normalized by the GT box diagonal."""
    diagonal = max(gt.diagonal, 1.0)
    return gt.center_distance(reported) / diagonal


def _percentile(values: List[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    pos = (pct / 100.0) * (len(ordered) - 1)
    low = int(pos)
    high = min(low + 1, len(ordered) - 1)
    frac = pos - low
    return ordered[low] * (1 - frac) + ordered[high] * frac
