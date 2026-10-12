"""UI comparison engine for Figma vs Website."""

from typing import Any, Dict, List, Optional, Tuple
import uuid
import logging
import time
import math
import re
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

from ..models.schemas import (
    Difference, DifferenceType, SeverityLevel,
    ComparisonSummary, DiffReport
)
from ..config import get_settings
from .system_config_service import system_config_service
from . import evidence as evidence_module
from . import diff_pipeline
from .geometry import Box
from .registration import (
    Registration,
    anchors_from_text_matches,
    build_figma_mapping,
    build_website_mapping,
    degraded_registration,
    register,
)
from ..utils.color_utils import ColorAnalyzer, parse_css_color, hex_to_rgb
from ..utils.layout_utils import LayoutAnalyzer, compare_dimensions, calculate_spacing
from ..utils.image_utils import create_visual_diff, calculate_similarity

logger = logging.getLogger(__name__)
settings = get_settings()


class UIComparator:
    """Compare Figma designs with website implementations."""
    
    def __init__(self, color_tolerance: int = 5, 
                 spacing_tolerance: int = 2,
                 dimension_tolerance: int = 2):
        """
        Initialize UI comparator.
        
        Args:
            color_tolerance: Color difference tolerance
            spacing_tolerance: Spacing difference tolerance in pixels
            dimension_tolerance: Dimension difference tolerance in pixels
        """
        self.color_analyzer = ColorAnalyzer(tolerance=color_tolerance)
        self.layout_analyzer = LayoutAnalyzer(
            spacing_tolerance=spacing_tolerance,
            dimension_tolerance=dimension_tolerance
        )
        self.color_tolerance = color_tolerance
        self.spacing_tolerance = spacing_tolerance
        self.dimension_tolerance = dimension_tolerance
        self.stage0_threshold = 45.0
        self.stage0_min_text_overlap = 0.08
        self.stage0_min_matched_ratio = 0.18
        self.stage0_layout_preserve_signal = 0.50
        self.stage0_visual_mismatch_signal = 0.14
        self.stage0_min_structural_overlap = 0.04
        self.stage0_visual_fallback_signal = 0.40
        self.stage0_visual_fallback_layout_signal = 0.45
        try:
            self.max_issue_previews = int(system_config_service.get_max_issue_previews())
        except Exception:
            self.max_issue_previews = 80
        try:
            report_view_defaults = system_config_service.get_report_view_defaults()
            self.difference_height_modes = {
                target: report_view_defaults.get(target, {}).get("difference_height_mode", "expected")
                for target in ("website", "app")
            }
        except Exception:
            self.difference_height_modes = {"website": "expected", "app": "expected"}
        self.min_detail_match_confidence = 0.55
        self.min_dimension_confidence = 0.62
        # A nearby website text must share this much similarity before we call it the
        # counterpart of a Figma text. Below it, "Login" gets paired with a
        # neighbouring "Email" and reported as a content change that never happened.
        self.min_nearby_text_similarity = 0.45
        # Pinned by compare(); consumed by the icon glyph gate, the coordinate
        # post-pass and evidence rendering so all three agree on one transform.
        self._registration: Optional[Registration] = None

    # --- Registration ---------------------------------------------------------

    def _image_size(self, path: Optional[Path]) -> Tuple[int, int]:
        """Read image dimensions without decoding pixel data."""
        if path is None or not path.exists():
            return (0, 0)
        try:
            with Image.open(path) as img:
                return (img.width, img.height)
        except Exception as exc:
            logger.warning("Could not read image size for %s: %s", path, exc)
            return (0, 0)

    def _build_registration(
        self,
        figma_data: Dict,
        website_data: Dict,
        text_matches: Optional[List[Dict[str, Any]]] = None,
    ) -> Registration:
        """Establish the coordinate relationship before any comparison runs.

        Cheap by design: the analytic mappings are arithmetic over metadata the
        extractors already reported, the anchors are text matches stage-0 already
        computed, and image dimensions are read from PNG headers without decoding.
        """
        figma_size = self._image_size(evidence_module.resolve_figma_image_path(figma_data))
        website_size = self._image_size(evidence_module.resolve_website_image_path(website_data))

        figma_mapping = build_figma_mapping(figma_data, *figma_size)
        website_mapping = build_website_mapping(website_data, *website_size)
        anchors = anchors_from_text_matches(text_matches or [], figma_mapping, website_mapping)

        return register(
            figma_mapping,
            website_mapping,
            anchors,
            min_anchors=settings.REGISTRATION_MIN_ANCHORS,
            inlier_px=settings.REGISTRATION_INLIER_PX,
            max_anisotropy=settings.REGISTRATION_MAX_ANISOTROPY,
            min_confidence=settings.REGISTRATION_MIN_CONFIDENCE,
        )

    @property
    def registration(self) -> Registration:
        """The active registration, or a refusing one if none was established."""
        if self._registration is None:
            return degraded_registration(reason="registration not established")
        return self._registration

    def _figma_image_box(self, bounds: Optional[Dict[str, Any]]) -> Optional[Box]:
        return self.registration.figma_box(bounds)

    def _website_image_box(self, bounds: Optional[Dict[str, Any]]) -> Optional[Box]:
        return self.registration.website_box(bounds)

    def _attach_registered_coordinates(self, differences: List[Difference]) -> List[Difference]:
        """Map every difference's source-space box into image pixels, once.

        A single post-pass instead of touching all 57 ``_coords_from_bounds`` call
        sites: raw bounds stay the semantic layer's currency, and image-space
        coordinates become a derived view of them.

        Each side is mapped ONLY through its own source field. ``diff.coordinates``
        is deliberately not used as a cross-side fallback: it mirrors whichever side
        is the anchor, so a Figma-only diff (website "missing") carries Figma *canvas*
        coordinates there. Feeding those through the website ``css->image`` transform
        produced boxes tens of thousands of pixels off — the misplaced crops. A diff
        with no box on a side simply gets no image coordinates for that side.
        """
        reg = self.registration
        for diff in differences:
            fig_box = reg.figma_box(diff.figma_coordinates)
            web_box = reg.website_box(diff.website_coordinates)

            diff.figma_image_coordinates = fig_box.to_int_dict() if fig_box is not None else None
            diff.website_image_coordinates = web_box.to_int_dict() if web_box is not None else None

            if fig_box is None and web_box is None:
                diff.evidence_provenance = "unavailable"
                diff.evidence_confidence = 0.0
                diff.evidence_skip_reason = reg.degraded_reason or "no source coordinates"
                continue

            confidence = min(reg.figma.confidence, reg.website.confidence)
            if reg.cross is not None:
                confidence = max(confidence, reg.cross_confidence)
            diff.evidence_provenance = (
                "registered_dom" if confidence >= 0.75 else "approximate"
            )
            diff.evidence_confidence = round(confidence, 4)
            diff.evidence_skip_reason = None

        return differences

    def _get_difference_height_mode(self, website_data: Dict) -> str:
        target = str(website_data.get("metadata", {}).get("implementation_target", "website")).lower()
        target = "app" if target == "app" else "website"
        return self.difference_height_modes.get(target, "expected")
    
    def _run_visual_comparison(
        self,
        figma_data: Dict,
        website_data: Dict,
        output_dir: Path,
        job_id: str,
    ) -> Tuple[Optional[str], Dict, List[Difference]]:
        """Run heavy visual comparison block and return diff artifacts."""
        visual_diff_url = None
        similarity_scores: Dict = {}
        visual_differences: List[Difference] = []

        figma_screenshot = figma_data.get("image_exports", {})
        website_screenshot = website_data.get("screenshot") or website_data.get("screenshot_path")

        if figma_screenshot and website_screenshot:
            logger.info("Performing visual comparison...")

            figma_img = list(figma_screenshot.values())[0] if isinstance(figma_screenshot, dict) else figma_screenshot

            try:
                visual_diff_path = output_dir / "visual_diff.png"
                visual_diff_start = time.perf_counter()
                create_visual_diff(
                    figma_img,
                    website_screenshot,
                    str(visual_diff_path),
                    mode="side-by-side",
                    max_height=settings.VISUAL_DIFF_MAX_HEIGHT,
                    allow_upscale=False,
                    png_compress_level=2,
                )
                visual_diff_url = f"/static/{job_id}/visual_diff.png"
                logger.info(
                    "VisualTiming stage=comparator_create_visual_diff elapsed_ms=%d job_id=%s",
                    int((time.perf_counter() - visual_diff_start) * 1000),
                    job_id,
                )

                similarity_start = time.perf_counter()
                similarity_scores = calculate_similarity(
                    figma_img,
                    website_screenshot,
                    self._get_difference_height_mode(website_data),
                )
                logger.info(
                    "VisualTiming stage=comparator_calculate_similarity elapsed_ms=%d job_id=%s overall=%.2f",
                    int((time.perf_counter() - similarity_start) * 1000),
                    job_id,
                    similarity_scores.get("overall", 0.0),
                )

                if similarity_scores.get("overall", 100) < 90:
                    visual_differences = self._create_visual_differences(similarity_scores)
            except Exception as e:
                logger.error(f"Error in visual comparison: {e}")

        return visual_diff_url, similarity_scores, visual_differences

    def compare(self, figma_data: Dict, website_data: Dict,
               output_dir: Path, job_id: str, include_visual: bool = True) -> DiffReport:
        """
        Perform complete UI comparison.
        
        Args:
            figma_data: Extracted Figma design data
            website_data: Analyzed website data
            output_dir: Directory for output files
            job_id: Unique job identifier
            
        Returns:
            Complete difference report
        """
        logger.info(f"Starting UI comparison for job {job_id}")
        
        differences: List[Difference] = []
        content_differences: List[Difference] = []
        style_differences: List[Difference] = []
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        skip_stage0 = (
            str(figma_data.get("metadata", {}).get("source", "")).lower() == "upload"
            and str(website_data.get("metadata", {}).get("implementation_target", "website")).lower() != "app"
        )
        stage0 = self._evaluate_basic_match(figma_data, website_data)
        if skip_stage0:
            stage0 = {
                "passed": True,
                "score": 100.0,
                "coverage": stage0.get("coverage", 0.0),
                "matched_elements_count": stage0.get("matched_elements_count", 0),
                "decision_trace": {
                    **stage0.get("decision_trace", {}),
                    "stage0_skipped": True,
                    "stage0_skip_reason": "figma_upload_input",
                },
            }

        if not stage0["passed"] and stage0.get("should_early_exit", True):
            # Even on early exit, pin the geometry: the report is persisted and the
            # enrichment threads read it back rather than deriving their own.
            self._registration = self._build_registration(
                figma_data, website_data, stage0.get("text_matches")
            )
            target_label = "app" if str(website_data.get("metadata", {}).get("implementation_target", "website")).lower() == "app" else "website"
            blocking_issue = Difference(
                id=str(uuid.uuid4()),
                type=DifferenceType.LAYOUT,
                severity=SeverityLevel.CRITICAL,
                element_name="Global UI Match Gate",
                figma_value="Selected Figma frame/component",
                website_value=f"Selected {target_label} target",
                description=stage0.get("reason_message") or "Basic match confidence is very low between design and website",
                delta=f"Stage-0 score {stage0['score']:.1f}% below threshold {self.stage0_threshold:.1f}%",
            )
            differences = [blocking_issue]
            summary = self._calculate_summary(
                differences,
                similarity_scores={},
                stage0_score=stage0["score"],
                stage1_score=0.0,
                early_exit=True,
            )

            report = DiffReport(
                job_id=job_id,
                status="completed",
                summary=summary,
                differences=differences,
                content_differences=[],
                style_differences=[],
                figma_screenshot_url=self._resolve_figma_screenshot_url(figma_data, job_id),
                website_screenshot_url=self._resolve_website_screenshot_url(website_data, job_id),
                visual_diff_url=None,
                report_mode="early_exit",
                stage_0_basic_match=False,
                stage_0_basic_match_score=stage0["score"],
                stage_1_detail_score=0.0,
                early_exit_reason={
                    "code": stage0.get("reason_code") or "BASIC_MATCH_LOW_CONFIDENCE",
                    "message": stage0.get("reason_message") or "Basic match confidence is very low between design and website",
                },
                matched_elements=stage0.get("matched_elements"),
                matched_element_coverage=stage0.get("coverage"),
                severity_summary={
                    "critical": summary.critical,
                    "warning": summary.warnings,
                    "info": summary.info,
                },
                decision_trace=stage0.get("decision_trace", {}),
                overall_match_score=summary.match_score,
                registration=self.registration.to_dict(),
                engine_version="align-v1",
            )
            return report

        if stage0["passed"]:
            logger.info("Stage-0 basic match passed with score %.1f", stage0["score"])
        else:
            logger.info(
                "Stage-0 basic match below threshold (score %.1f) but continuing detailed analysis due to layout preservation",
                stage0["score"],
            )
            differences.append(
                Difference(
                    id=str(uuid.uuid4()),
                    type=DifferenceType.LAYOUT,
                    severity=SeverityLevel.WARNING,
                    element_name="Global UI Match Gate",
                    figma_value="Selected Figma frame/component",
                    website_value="Selected website target",
                    description=stage0.get("reason_message") or "Stage-0 basic match confidence is low",
                    delta=f"Continuing with detailed QA because structural layout signals were detected (score {stage0['score']:.1f}%)",
                )
            )

        component_mode = self._is_component_mode(website_data)

        # Establish geometry BEFORE stage 1. The icon glyph gate crops both images
        # by these coordinates, so without this it compares unrelated patches.
        self._registration = self._build_registration(
            figma_data,
            website_data,
            stage0.get("text_matches"),
        )

        detailed_text_diffs, matched_pairs = self._compare_text_content_and_styles(
            figma_data,
            website_data,
            relaxed=component_mode,
        )
        content_differences.extend(detailed_text_diffs)

        component_style_diffs = self._compare_major_components(
            figma_data,
            website_data,
            relaxed=component_mode,
        )
        style_differences.extend(component_style_diffs)

        icon_differences = self._compare_icons(figma_data, website_data)
        style_differences.extend(icon_differences)

        differences.extend(content_differences)
        differences.extend(style_differences)

        fallback_structural = []
        if not differences:
            if component_mode:
                logger.info("Detailed stage produced no differences in component mode, retrying relaxed matching pass")
                retry_content, _ = self._compare_text_content_and_styles(figma_data, website_data, relaxed=True)
                retry_style = self._compare_major_components(figma_data, website_data, relaxed=True)
                differences.extend(retry_content)
                differences.extend(retry_style)

            if not differences and not component_mode:
                # Keep backward-compatible signal generation for edge cases with no text/component matches.
                logger.info("Detailed stage produced no differences, running legacy fallback checks")
                fallback_structural.extend(self._compare_colors(figma_data, website_data))
                fallback_structural.extend(self._compare_typography(figma_data, website_data))
                fallback_structural.extend(self._compare_layout(figma_data, website_data))
                fallback_structural.extend(self._compare_dimensions(figma_data, website_data))
                differences.extend(fallback_structural)

        differences = self._deduplicate_differences(differences)
        # Map every difference's source-space box into image pixels once, here,
        # rather than at 57 construction sites.
        differences = self._attach_registered_coordinates(differences)
        content_differences = [d for d in differences if d.type in {DifferenceType.TYPOGRAPHY, DifferenceType.SPACING}]
        style_differences = [d for d in differences if d.type in {DifferenceType.COLOR, DifferenceType.DIMENSION, DifferenceType.LAYOUT}]
        
        visual_diff_url = None
        similarity_scores: Dict[str, Any] = {}
        if include_visual:
            visual_diff_url, similarity_scores, visual_diffs = self._run_visual_comparison(
                figma_data,
                website_data,
                output_dir,
                job_id,
            )
            differences.extend(visual_diffs)
            differences = self._deduplicate_differences(differences)

        # Calculate summary
        stage1_score = self._calculate_stage1_detail_score(differences)
        summary = self._calculate_summary(
            differences,
            similarity_scores,
            stage0_score=stage0["score"],
            stage1_score=stage1_score,
            early_exit=False,
        )
        
        # Determine screenshot URLs
        figma_screenshot_url = self._resolve_figma_screenshot_url(figma_data, job_id)
        website_screenshot_url = self._resolve_website_screenshot_url(website_data, job_id)

        # Create report
        report = DiffReport(
            job_id=job_id,
            status="completed",
            summary=summary,
            differences=differences,
            content_differences=content_differences,
            style_differences=style_differences,
            figma_screenshot_url=figma_screenshot_url,
            website_screenshot_url=website_screenshot_url,
            visual_diff_url=visual_diff_url,
            report_mode="detailed",
            stage_0_basic_match=stage0["passed"],
            stage_0_basic_match_score=stage0["score"],
            stage_1_detail_score=stage1_score,
            early_exit_reason=None,
            matched_elements={"count": stage0.get("matched_elements_count", 0)},
            matched_element_coverage=stage0.get("coverage"),
            severity_summary={
                "critical": summary.critical,
                "warning": summary.warnings,
                "info": summary.info,
            },
            decision_trace=stage0.get("decision_trace", {}),
            overall_match_score=summary.match_score,
            registration=self.registration.to_dict(),
            engine_version="align-v1",
        )

        logger.info(f"Comparison complete. Found {summary.total_differences} differences.")

        return report

    def adopt_registration(self, report: DiffReport) -> Registration:
        """Reuse the registration the synchronous pass pinned onto the report.

        The background enrichment threads construct a fresh ``UIComparator``. Without
        this they would each re-derive the geometry from scratch -- which is how the
        original bug produced three mutually-inconsistent transforms for one job.
        """
        if isinstance(report.registration, dict) and report.registration:
            try:
                self._registration = Registration.from_dict(report.registration)
                return self._registration
            except Exception as exc:
                logger.warning("Could not restore pinned registration: %s", exc)
        self._registration = degraded_registration(reason="no pinned registration on report")
        return self._registration

    def enrich_report_with_visual(
        self,
        report: DiffReport,
        figma_data: Dict,
        website_data: Dict,
        output_dir: Path,
        job_id: str,
    ) -> DiffReport:
        """Update an existing structural report with visual comparison artifacts.

        Two things happen here, in this order:

        1. The side-by-side artifact and the similarity score, which feed the report
           header and the match percentage.
        2. The region stage, which is what actually locates visual problems. It
           replaces the old ``_create_visual_differences``, whose output was a single
           "SSIM is 87%" entry with no coordinates -- true, and useless to act on.
        """
        registration = self.adopt_registration(report)
        visual_diff_url, similarity_scores, _legacy_visual_diffs = self._run_visual_comparison(
            figma_data,
            website_data,
            output_dir,
            job_id,
        )

        # Structural findings survive; visual ones are re-derived from pixels below.
        report.differences = [d for d in report.differences if d.type != DifferenceType.VISUAL]

        stage = diff_pipeline.run_visual_stage(
            report=report,
            figma_data=figma_data,
            website_data=website_data,
            registration=registration,
            output_dir=Path(output_dir),
            job_id=job_id,
            text_boxes=self._text_boxes_in_figma_image_space(figma_data),
        )

        if stage.ran:
            diff_pipeline.apply_to_report(report, stage)
            merged_differences = self._deduplicate_differences(report.differences)
        else:
            # No usable mask: fall back to the scalar visual signal rather than
            # silently reporting nothing at all.
            logger.info("VisualStage skipped (%s); using scalar visual signal", stage.skipped_reason)
            merged_differences = self._deduplicate_differences(
                [*report.differences, *_legacy_visual_diffs]
            )

        merged_differences = self._attach_registered_coordinates(merged_differences)

        summary = self._calculate_summary(
            merged_differences,
            similarity_scores,
            stage0_score=report.stage_0_basic_match_score or 0.0,
            stage1_score=report.stage_1_detail_score,
            early_exit=report.report_mode == "early_exit",
        )

        report.summary = summary
        report.differences = merged_differences
        report.visual_diff_url = visual_diff_url
        report.visual_processing = False
        report.visual_status = "completed"
        report.overall_match_score = summary.match_score
        return report

    def _text_boxes_in_figma_image_space(self, figma_data: Dict) -> List[Box]:
        """Figma text bounds in exported-PNG pixels, for the region text signal."""
        transform = self.registration.figma.transform
        boxes: List[Box] = []
        for block in self._extract_figma_text_blocks(figma_data):
            box = Box.from_bounds(block.get("bounds"))
            if box is not None:
                boxes.append(transform.apply_box(box))
        return boxes

    def enrich_report_with_issue_previews(
        self,
        report: DiffReport,
        figma_data: Dict,
        website_data: Dict,
        output_dir: Path,
        job_id: str,
    ) -> DiffReport:
        self.adopt_registration(report)
        report.issue_preview_processing = True
        report.issue_preview_status = "processing"
        report.differences = self._attach_issue_previews(
            differences=report.differences,
            figma_data=figma_data,
            website_data=website_data,
            output_dir=Path(output_dir),
            job_id=job_id,
        )
        report.issue_preview_processing = False
        report.issue_preview_status = "completed"
        return report

    def _resolve_figma_screenshot_url(self, figma_data: Dict, job_id: str) -> Optional[str]:
        figma_screenshot = figma_data.get("image_exports", {})
        if not figma_screenshot:
            return None

        if isinstance(figma_screenshot, dict):
            first_img = list(figma_screenshot.values())[0]
            img_path = Path(first_img)
            return f"/static/{job_id}/figma/{img_path.name}"
        return f"/static/{job_id}/figma/screenshot.png"

    def _resolve_website_screenshot_url(self, website_data: Dict, job_id: str) -> Optional[str]:
        website_screenshot = website_data.get("screenshot") or website_data.get("screenshot_path")
        if website_screenshot:
            screenshot_name = Path(website_screenshot).name
            return f"/static/{job_id}/website/{screenshot_name}"
        return f"/static/{job_id}/website/website_screenshot.png"

    def _evaluate_basic_match(self, figma_data: Dict, website_data: Dict) -> Dict[str, Any]:
        figma_texts = self._extract_figma_text_blocks(figma_data)
        website_texts = self._extract_website_text_blocks(website_data)
        text_matches = self._match_text_blocks(
            figma_texts,
            website_texts,
            figma_frame=self._figma_canvas_frame(figma_data, figma_texts),
            website_frame=self._website_canvas_frame(website_data, website_texts),
        )

        text_overlap = self._calculate_text_overlap_ratio(figma_texts, website_texts)
        matched_ratio = (len(text_matches) / len(figma_texts)) if figma_texts else 0.0
        component_mode = self._is_component_mode(website_data)
        is_app_comparison = str(website_data.get("metadata", {}).get("implementation_target", "website")).lower() == "app"
        layout_signal = self._calculate_layout_signal(figma_data, website_data)
        visual_signal = self._calculate_visual_signal(figma_data, website_data)

        if is_app_comparison:
            app_visual_threshold = 0.40
            app_visual_mismatch_signal = 0.20
            score = visual_signal * 100.0
            passed = visual_signal >= app_visual_threshold
            should_early_exit = not passed and visual_signal < app_visual_mismatch_signal
            reason_code = "APP_IMAGES_MATCH" if passed else "APP_IMAGES_NOT_SAME"
            reason_message = (
                "App screenshots appear visually similar"
                if passed
                else "Figma design and app screenshot do not appear to be the same screen"
            )
            confidence = "high" if passed else "low"

            return {
                "passed": passed,
                "score": round(score, 2),
                "should_early_exit": should_early_exit,
                "reason_code": reason_code,
                "reason_message": reason_message,
                "matched_elements_count": len(text_matches),
                "matched_elements": {
                    "count": len(text_matches),
                    "sample": [],
                },
                "coverage": {
                    "figma_text_blocks": len(figma_texts),
                    "website_text_blocks": len(website_texts),
                    "matched_text_blocks": len(text_matches),
                    "matched_ratio": round(matched_ratio, 4),
                    "text_overlap_ratio": round(text_overlap, 4),
                },
                "text_matches": text_matches,
                "decision_trace": {
                    "signals": {
                        "layout_signal": round(layout_signal, 4),
                        "text_overlap_signal": round(text_overlap, 4),
                        "matched_ratio_signal": round(matched_ratio, 4),
                        "visual_signal": round(visual_signal, 4),
                    },
                    "thresholds": {
                        "app_visual_threshold": app_visual_threshold,
                        "app_visual_mismatch_signal": app_visual_mismatch_signal,
                    },
                    "layout_preserved": False,
                    "text_evidence_passed": False,
                    "visual_fallback_evidence_passed": passed,
                    "minimum_evidence_passed": passed,
                    "very_low_structural": False,
                    "very_low_layout": False,
                    "very_low_visual": visual_signal < app_visual_mismatch_signal,
                    "should_early_exit": should_early_exit,
                    "reason_code": reason_code,
                    "confidence": confidence,
                },
            }

        score = (
            (layout_signal * 0.30)
            + (text_overlap * 0.30)
            + (matched_ratio * 0.20)
            + (visual_signal * 0.20)
        ) * 100.0

        structural_overlap = max(text_overlap, matched_ratio)
        layout_preserved = (
            layout_signal >= self.stage0_layout_preserve_signal
            and structural_overlap >= self.stage0_min_structural_overlap
        )

        if component_mode:
            minimum_evidence = (
                (text_overlap >= max(0.04, self.stage0_min_text_overlap * 0.5))
                or (matched_ratio >= max(0.08, self.stage0_min_matched_ratio * 0.45))
                or (visual_signal >= 0.12)
            )
            passed = score >= max(32.0, self.stage0_threshold * 0.72) and minimum_evidence
            text_evidence_passed = minimum_evidence
            visual_fallback_evidence_passed = visual_signal >= 0.12
        else:
            text_evidence_passed = (
                text_overlap >= self.stage0_min_text_overlap
                and matched_ratio >= self.stage0_min_matched_ratio
                and (layout_signal >= 0.20 or visual_signal >= 0.20)
            )
            visual_fallback_evidence_passed = (
                visual_signal >= self.stage0_visual_fallback_signal
                and layout_signal >= self.stage0_visual_fallback_layout_signal
            )
            minimum_evidence = text_evidence_passed or visual_fallback_evidence_passed
            passed = score >= self.stage0_threshold and minimum_evidence

        very_low_structural = structural_overlap < self.stage0_min_structural_overlap
        very_low_layout = layout_signal < max(0.20, self.stage0_layout_preserve_signal * 0.50)
        very_low_visual = visual_signal < self.stage0_visual_mismatch_signal
        should_early_exit = (not passed) and (not layout_preserved) and very_low_structural and (very_low_layout or very_low_visual)

        reason_code = "BASIC_MATCH_LOW_CONFIDENCE"
        reason_message = "Basic match confidence is low between the selected design and website"
        if should_early_exit:
            reason_code = "FULLY_MISMATCHED"
            reason_message = "Design appears structurally different from the website"
        elif not passed and layout_preserved:
            reason_code = "PARTIAL_LAYOUT_MATCH"
            reason_message = "Layout structure appears similar, but visual/content similarity is low"

        confidence = "high"
        if score < self.stage0_threshold or not minimum_evidence:
            confidence = "medium" if visual_signal >= self.stage0_visual_fallback_signal else "low"
        if should_early_exit:
            confidence = "low"

        return {
            "passed": passed,
            "score": round(score, 2),
            "should_early_exit": should_early_exit,
            "reason_code": reason_code,
            "reason_message": reason_message,
            "matched_elements_count": len(text_matches),
            "matched_elements": {
                "count": len(text_matches),
                "sample": [
                    {
                        "figma": match["figma"].get("text", "")[:80],
                        "website": match["website"].get("text", "")[:80],
                        "confidence": round(match.get("confidence", 0.0), 3),
                    }
                    for match in text_matches[:10]
                ],
            },
            "coverage": {
                "figma_text_blocks": len(figma_texts),
                "website_text_blocks": len(website_texts),
                "matched_text_blocks": len(text_matches),
                "matched_ratio": round(matched_ratio, 4),
                "text_overlap_ratio": round(text_overlap, 4),
            },
            # Returned so registration can reuse these correspondences as anchors
            # instead of running a third matching pass.
            "text_matches": text_matches,
            "decision_trace": {
                "signals": {
                    "layout_signal": round(layout_signal, 4),
                    "text_overlap_signal": round(text_overlap, 4),
                    "matched_ratio_signal": round(matched_ratio, 4),
                    "visual_signal": round(visual_signal, 4),
                },
                "thresholds": {
                    "stage0_threshold": self.stage0_threshold,
                    "min_text_overlap": self.stage0_min_text_overlap,
                    "min_matched_ratio": self.stage0_min_matched_ratio,
                    "layout_preserve_signal": self.stage0_layout_preserve_signal,
                    "visual_mismatch_signal": self.stage0_visual_mismatch_signal,
                    "min_structural_overlap": self.stage0_min_structural_overlap,
                    "visual_fallback_signal": self.stage0_visual_fallback_signal,
                    "visual_fallback_layout_signal": self.stage0_visual_fallback_layout_signal,
                    "component_mode": component_mode,
                },
                "layout_preserved": layout_preserved,
                "text_evidence_passed": text_evidence_passed,
                "visual_fallback_evidence_passed": visual_fallback_evidence_passed,
                "minimum_evidence_passed": minimum_evidence,
                "very_low_structural": very_low_structural,
                "very_low_layout": very_low_layout,
                "very_low_visual": very_low_visual,
                "should_early_exit": should_early_exit,
                "reason_code": reason_code,
                "confidence": confidence,
            },
        }

    def _is_component_mode(self, website_data: Dict) -> bool:
        metadata = website_data.get("metadata") or {}
        mode = str(metadata.get("screenshot_mode") or "").lower()
        return mode == "component"

    def _extract_figma_text_blocks(self, figma_data: Dict) -> List[Dict[str, Any]]:
        blocks: List[Dict[str, Any]] = []
        for token in figma_data.get("design_tokens", []):
            typography = token.get("typography") or {}
            node_type = str(token.get("type") or "").upper()
            if node_type != "TEXT" and not typography.get("font_family"):
                continue
            text = self._normalize_whitespace(typography.get("text_content") or "")
            if not text:
                continue
            bounds = token.get("bounds") or {}
            # Compare glyph box to glyph box. A Figma TEXT layer's frame is as wide as
            # the designer dragged it; `text_bounds` (absoluteRenderBounds) is the
            # inked area. Measuring a frame against a browser glyph box reported
            # defects like "320px vs 98px" on text that renders correctly.
            text_bounds = token.get("text_bounds") or {}
            comparable_bounds = bounds
            has_glyph_bounds = (
                text_bounds.get("width", 0) > 0 and text_bounds.get("height", 0) > 0
            )
            if has_glyph_bounds:
                comparable_bounds = text_bounds
            blocks.append({
                "text": text,
                "bounds": comparable_bounds,
                "frame_bounds": bounds,
                "glyph_bounds": has_glyph_bounds,
                "typography": typography,
                "layout": token.get("layout") or {},
                "fills": token.get("fills") or [],
                "strokes": token.get("strokes") or [],
                "effects": token.get("effects") or [],
                "name": token.get("element_description") or token.get("name"),
            })
        return blocks

    # Inline tags that merely style part of a text run rather than starting a new one.
    # <a> is excluded: a link inside a sentence carries its own colour and is authored
    # as its own layer.
    INLINE_STYLE_TAGS = frozenset(
        {"span", "strong", "em", "b", "i", "u", "small", "mark", "code", "sub", "sup"}
    )

    def _is_self_contained_text_run(self, node: Dict[str, Any]) -> bool:
        """True when every descendant only styles parts of this element's own text run.

        A logo written ``<span>Kothon <span>AI Suite</span></span>`` is ONE text run.
        Figma authors it as a single TEXT layer with mixed fills, so splitting it into
        parent-direct ("Kothon") plus child ("AI Suite") blocks makes the website
        disagree with the design in two ways at once: the parent's glyph width is
        measured short, and the child is reported as text the design never had.
        """
        for child in node.get("children") or []:
            if not isinstance(child, dict):
                continue
            if str(child.get("tagName") or "").lower() not in self.INLINE_STYLE_TAGS:
                return False
            if not self._is_self_contained_text_run(child):
                return False
        return True

    def _extract_website_text_blocks(self, website_data: Dict) -> List[Dict[str, Any]]:
        root = website_data.get("dom_structure") or {}
        out: List[Dict[str, Any]] = []

        def walk(node: Dict[str, Any], depth: int = 0):
            if not isinstance(node, dict):
                return
            full_text = self._normalize_whitespace(node.get("textContent") or "")
            text = self._extract_comparable_text(node)
            bounds = node.get("bounds") or {}
            styles = node.get("styles") or {}
            children = [child for child in (node.get("children") or []) if isinstance(child, dict)]
            direct_bounds = node.get("textBounds") or {}
            full_bounds = node.get("fullTextBounds") or {}

            # A self-contained inline run is one text element, however many styling
            # spans it is built from. Emit it whole and stop descending.
            if (
                full_text
                and children
                and self._is_self_contained_text_run(node)
                and full_bounds.get("width", 0) > 0
            ):
                effective_color, color_samples = self._compute_effective_text_color(node)
                out.append({
                    "text": full_text,
                    "full_text": full_text,
                    "bounds": full_bounds,
                    "layout_bounds": bounds,
                    "glyph_bounds": True,
                    "styles": styles,
                    "effective_color": effective_color,
                    "text_color_samples": color_samples,
                    "placeholder_color": node.get("placeholderColor"),
                    "is_placeholder": False,
                    "tag": node.get("tagName"),
                    "id": node.get("id"),
                    "classes": node.get("classes") or [],
                    "depth": depth,
                })
                return

            # Skip wrapper/container nodes when a child carries the same text.
            # This avoids matching parent <li>/<div> while the actual styled text
            # sits in a deeper <span>/<a>/<p> child.
            if self._has_textual_child_preferred_match(text, children):
                pass
            elif self._is_container_text_aggregate(node, text, children):
                pass
            elif text and bounds.get("width", 0) > 0 and bounds.get("height", 0) > 0:
                effective_color, color_samples = self._compute_effective_text_color(node)
                # Compare glyph box against glyph box. A Figma TEXT layer hugs its
                # glyphs, so measuring it against a block element's full-width layout
                # box fabricates width mismatches (a 95px label inside a 320px <p>).
                # `layout_bounds` is kept for spacing/position work that genuinely
                # needs the element box.
                text_bounds = direct_bounds
                if text == full_text and full_bounds.get("width", 0) > 0:
                    text_bounds = full_bounds
                comparable_bounds = bounds
                has_glyph_bounds = (
                    text_bounds.get("width", 0) > 0 and text_bounds.get("height", 0) > 0
                )
                if has_glyph_bounds:
                    comparable_bounds = text_bounds
                out.append({
                    "text": text,
                    "full_text": full_text,
                    "bounds": comparable_bounds,
                    "layout_bounds": bounds,
                    "glyph_bounds": has_glyph_bounds,
                    "styles": styles,
                    "effective_color": effective_color,
                    "text_color_samples": color_samples,
                    "placeholder_color": node.get("placeholderColor"),
                    "is_placeholder": bool(
                        node.get("placeholder") and not full_text and not node.get("inputValue")
                    ),
                    "tag": node.get("tagName"),
                    "id": node.get("id"),
                    "classes": node.get("classes") or [],
                    "depth": depth,
                })
            for child in children:
                walk(child, depth + 1)

        walk(root)
        return out

    def _is_container_text_aggregate(self, node: Dict[str, Any], text: str, children: List[Dict[str, Any]]) -> bool:
        parent_text = self._normalize_whitespace(text)
        if not parent_text or not children:
            return False

        tag = str(node.get("tagName") or "").lower()
        content_tags = {"a", "button", "label", "span", "p", "h1", "h2", "h3", "h4", "h5", "h6", "td", "th"}
        if tag in content_tags:
            return False

        child_texts = [
            self._normalize_whitespace(child.get("textContent") or "")
            for child in children
            if isinstance(child, dict)
        ]
        child_texts = [value for value in child_texts if value]
        if len(child_texts) < 2:
            return False

        parent_lower = parent_text.lower()
        contained = [value for value in child_texts if value.lower() in parent_lower]
        if len(contained) < 2:
            return False

        coverage_chars = sum(len(value) for value in contained)
        coverage_ratio = coverage_chars / max(1, len(parent_text))
        container_tags = {"div", "section", "article", "main", "aside", "nav", "ul", "ol", "li", "form"}
        if tag in container_tags and (coverage_ratio >= 0.65 or len(contained) >= 3):
            return True

        return False

    def _has_textual_child_preferred_match(self, parent_text: str, children: List[Dict[str, Any]]) -> bool:
        parent = self._normalize_whitespace(parent_text)
        if not parent:
            return False

        parent_lower = parent.lower()
        for child in children:
            child_text = self._normalize_whitespace(child.get("textContent") or "")
            if not child_text:
                continue

            child_lower = child_text.lower()
            if child_lower == parent_lower:
                return True
            if child_lower and child_lower in parent_lower and len(child_lower) >= max(6, int(len(parent_lower) * 0.6)):
                return True
            if self._text_similarity(parent_lower, child_lower) >= 0.9:
                return True

        return False

    def _extract_comparable_text(self, node: Dict[str, Any]) -> str:
        """Return parent text minus immediate child text segments when appropriate.

        Falls back to attribute-borne text for elements that render text without
        putting it in ``textContent`` — inputs (``placeholder``, ``value``) and
        images (``alt``). A Figma text layer like "Enter your email address" lives in
        the implementation as an input placeholder, so without this it can never be
        matched and gets reported as missing.
        """
        full_text = self._normalize_whitespace(node.get("textContent") or "")
        if not full_text:
            return self._attribute_text(node)

        children = [child for child in (node.get("children") or []) if isinstance(child, dict)]
        if not children:
            return full_text

        remaining = full_text
        removed_any = False
        for child in children:
            child_text = self._normalize_whitespace(child.get("textContent") or "")
            if not child_text:
                continue
            # Skip very small tokens to avoid accidental removals.
            if len(child_text) < 3:
                continue

            pattern = re.compile(re.escape(child_text), re.IGNORECASE)
            next_remaining, count = pattern.subn(" ", remaining, count=1)
            if count > 0:
                remaining = next_remaining
                removed_any = True

        direct_text = self._normalize_whitespace(remaining)
        if removed_any and direct_text:
            return direct_text
        if removed_any and not direct_text:
            # When parent text is fully composed from children, avoid duplicate concatenation.
            return ""

        return full_text

    def _attribute_text(self, node: Dict[str, Any]) -> str:
        """Visible text an element renders via attributes rather than textContent."""
        for key in ("placeholder", "inputValue", "alt", "ariaLabel"):
            value = self._normalize_whitespace(node.get(key) or "")
            if value:
                return value
        return ""

    def _normalize_whitespace(self, value: str) -> str:
        return re.sub(r"\s+", " ", str(value or "")).strip()

    def _tokenize(self, value: str) -> List[str]:
        return [t for t in re.split(r"[^a-z0-9]+", value.lower()) if t]

    def _compute_effective_text_color(self, node: Dict[str, Any]) -> Tuple[Optional[str], List[Dict[str, Any]]]:
        samples: List[Dict[str, Any]] = []

        def walk(current: Dict[str, Any]):
            if not isinstance(current, dict):
                return
            children = [child for child in (current.get("children") or []) if isinstance(child, dict)]
            text = self._normalize_whitespace(current.get("textContent") or "")
            suppress_parent = self._has_textual_child_preferred_match(text, children)

            if text and not suppress_parent:
                color_value = ((current.get("styles") or {}).get("color"))
                parsed = self._parse_color(color_value)
                if parsed is not None:
                    samples.append({
                        "rgb": parsed,
                        "weight": max(1, len(text)),
                        "raw": color_value,
                    })

            for child in children:
                walk(child)

        walk(node)
        if not samples:
            return None, []

        total_weight = sum(float(sample.get("weight", 1.0) or 1.0) for sample in samples)
        if total_weight <= 0:
            return None, []

        r = sum(float(sample["rgb"][0]) * float(sample.get("weight", 1.0) or 1.0) for sample in samples) / total_weight
        g = sum(float(sample["rgb"][1]) * float(sample.get("weight", 1.0) or 1.0) for sample in samples) / total_weight
        b = sum(float(sample["rgb"][2]) * float(sample.get("weight", 1.0) or 1.0) for sample in samples) / total_weight

        effective_color = f"rgb({int(round(r * 255))}, {int(round(g * 255))}, {int(round(b * 255))})"

        merged: Dict[str, Dict[str, Any]] = {}
        for sample in samples:
            rgb = sample["rgb"]
            key = f"{int(round(rgb[0] * 255))},{int(round(rgb[1] * 255))},{int(round(rgb[2] * 255))}"
            existing = merged.get(key)
            if existing is None:
                merged[key] = {
                    "color": sample.get("raw") or f"rgb({key})",
                    "rgb": rgb,
                    "weight": float(sample.get("weight", 1.0) or 1.0),
                }
            else:
                existing["weight"] += float(sample.get("weight", 1.0) or 1.0)

        color_samples = sorted(merged.values(), key=lambda item: item.get("weight", 0.0), reverse=True)
        return effective_color, color_samples

    def _text_similarity(self, a: str, b: str) -> float:
        na = self._normalize_whitespace(a).lower()
        nb = self._normalize_whitespace(b).lower()
        if not na or not nb:
            return 0.0
        if na == nb:
            return 1.0
        ta = set(self._tokenize(na))
        tb = set(self._tokenize(nb))
        if not ta or not tb:
            return 0.0
        intersection = len(ta.intersection(tb))
        union = len(ta.union(tb))
        return intersection / union if union else 0.0

    def _calculate_text_overlap_ratio(self, figma_blocks: List[Dict[str, Any]], website_blocks: List[Dict[str, Any]]) -> float:
        if not figma_blocks or not website_blocks:
            return 0.0
        matched = 0
        for fig in figma_blocks:
            min_similarity = self._min_text_similarity_for_match(fig.get("text", ""))
            best = 0.0
            for web in website_blocks:
                sim = self._text_similarity(fig["text"], web["text"])
                if sim > best:
                    best = sim
            if best >= min_similarity:
                matched += 1
        return matched / len(figma_blocks)

    def _min_text_similarity_for_match(self, text: str) -> float:
        normalized = self._normalize_whitespace(text)
        tokens = self._tokenize(normalized)
        char_count = len(normalized)
        if char_count <= 3:
            return 1.0
        if len(tokens) <= 1 or char_count <= 8:
            return 0.92
        if len(tokens) <= 2 or char_count <= 16:
            return 0.84
        return 0.70

    def _min_total_match_score(self, text: str) -> float:
        normalized = self._normalize_whitespace(text)
        tokens = self._tokenize(normalized)
        if len(tokens) <= 1 or len(normalized) <= 8:
            return 0.74
        if len(tokens) <= 2 or len(normalized) <= 16:
            return 0.64
        return 0.56

    def _normalize_bounds(self, bounds: Dict[str, Any], width: float, height: float) -> Dict[str, float]:
        w = max(float(width or 1), 1.0)
        h = max(float(height or 1), 1.0)
        return {
            "x": float(bounds.get("x", 0)) / w,
            "y": float(bounds.get("y", 0)) / h,
            "width": float(bounds.get("width", 0)) / w,
            "height": float(bounds.get("height", 0)) / h,
        }

    def _derive_canvas_frame(self, blocks: List[Dict[str, Any]]) -> Dict[str, float]:
        """Bounding box of the given blocks, as a *fallback* coordinate frame.

        Prefer ``_figma_canvas_frame`` / ``_website_canvas_frame``: deriving a frame
        from content extents makes the two sides incomparable whenever one has content
        the other lacks. See those methods for why that matters.
        """
        min_x: Optional[float] = None
        min_y: Optional[float] = None
        max_x: Optional[float] = None
        max_y: Optional[float] = None

        for block in blocks:
            bounds = block.get("bounds") or {}
            x = float(bounds.get("x", 0) or 0)
            y = float(bounds.get("y", 0) or 0)
            w = float(bounds.get("width", 0) or 0)
            h = float(bounds.get("height", 0) or 0)
            if w <= 0 or h <= 0:
                continue

            right = x + w
            bottom = y + h

            min_x = x if min_x is None else min(min_x, x)
            min_y = y if min_y is None else min(min_y, y)
            max_x = right if max_x is None else max(max_x, right)
            max_y = bottom if max_y is None else max(max_y, bottom)

        if min_x is None or min_y is None or max_x is None or max_y is None:
            return {
                "origin_x": 0.0,
                "origin_y": 0.0,
                "width": 1.0,
                "height": 1.0,
            }

        return {
            "origin_x": float(min_x),
            "origin_y": float(min_y),
            "width": max(float(max_x - min_x), 1.0),
            "height": max(float(max_y - min_y), 1.0),
        }

    def _figma_canvas_frame(
        self, figma_data: Dict[str, Any], figma_blocks: List[Dict[str, Any]]
    ) -> Dict[str, float]:
        """The exported Figma frame, as the coordinate frame for normalization.

        Uses ``selected_node_bounds`` — the frame that was actually exported — rather
        than the bounding box of the text blocks. Content extents are the wrong basis:
        a design containing a footer the implementation lacks yields a *taller* frame,
        so every shared element normalizes to a different relative position on the two
        sides and position-sensitive matching fails. On the Novara login frame this
        pushed "Login" to y=0.64 in the design versus y=0.89 on the site, well past the
        matcher's tolerance, and a button that plainly exists was reported missing.
        """
        frame = Box.from_bounds(figma_data.get("selected_node_bounds"))
        if frame is not None:
            return {
                "origin_x": frame.x,
                "origin_y": frame.y,
                "width": max(frame.width, 1.0),
                "height": max(frame.height, 1.0),
            }
        return self._derive_canvas_frame(figma_blocks)

    def _website_canvas_frame(
        self, website_data: Dict[str, Any], website_blocks: List[Dict[str, Any]]
    ) -> Dict[str, float]:
        """The captured viewport/page, as the coordinate frame for normalization.

        Counterpart to ``_figma_canvas_frame``: the frame is what the screenshot
        covers, not what the text happens to span.
        """
        metadata = website_data.get("screenshot_metadata") or {}

        component_box = Box.from_bounds(metadata.get("component_box_css"))
        if str(metadata.get("mode") or "") == "component" and component_box is not None:
            return {
                "origin_x": component_box.x,
                "origin_y": component_box.y,
                "width": max(component_box.width, 1.0),
                "height": max(component_box.height, 1.0),
            }

        page_metrics = metadata.get("page_metrics") or {}
        viewport = website_data.get("viewport") or {}
        width = float(page_metrics.get("page_width") or viewport.get("width") or 0)
        height = float(page_metrics.get("page_height") or viewport.get("height") or 0)
        if width > 0 and height > 0:
            return {"origin_x": 0.0, "origin_y": 0.0, "width": width, "height": height}

        return self._derive_canvas_frame(website_blocks)

    def _normalize_bounds_in_frame(self, bounds: Dict[str, Any], frame: Dict[str, float]) -> Dict[str, float]:
        origin_x = float(frame.get("origin_x", 0.0) or 0.0)
        origin_y = float(frame.get("origin_y", 0.0) or 0.0)
        width = max(float(frame.get("width", 1.0) or 1.0), 1.0)
        height = max(float(frame.get("height", 1.0) or 1.0), 1.0)
        return {
            "x": (float(bounds.get("x", 0) or 0) - origin_x) / width,
            "y": (float(bounds.get("y", 0) or 0) - origin_y) / height,
            "width": float(bounds.get("width", 0) or 0) / width,
            "height": float(bounds.get("height", 0) or 0) / height,
        }

    def _normalized_text_key(self, value: Any) -> str:
        return self._normalize_whitespace(str(value or "")).lower()

    def _build_duplicate_rank_maps(self, blocks: List[Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
        grouped: Dict[str, List[Tuple[int, Dict[str, Any]]]] = {}
        for idx, block in enumerate(blocks):
            key = self._normalized_text_key(block.get("text"))
            if not key:
                continue
            grouped.setdefault(key, []).append((idx, block))

        rank_map: Dict[int, Dict[str, Any]] = {}
        for key, indexed_blocks in grouped.items():
            ordered = sorted(
                indexed_blocks,
                key=lambda item: (
                    float((item[1].get("bounds") or {}).get("y", 0) or 0),
                    float((item[1].get("bounds") or {}).get("x", 0) or 0),
                ),
            )
            count = len(ordered)
            for rank, (idx, _) in enumerate(ordered):
                rank_map[idx] = {"text_key": key, "rank": rank, "count": count}

        return rank_map

    def _group_indices_by_text_key(self, blocks: List[Dict[str, Any]]) -> Dict[str, List[int]]:
        grouped: Dict[str, List[int]] = {}
        for idx, block in enumerate(blocks):
            key = self._normalized_text_key(block.get("text"))
            if not key:
                continue
            grouped.setdefault(key, []).append(idx)
        return grouped

    def _resolve_duplicate_text_group_matches(
        self,
        figma_blocks: List[Dict[str, Any]],
        website_blocks: List[Dict[str, Any]],
        figma_frame: Dict[str, float],
        website_frame: Dict[str, float],
        fig_context: Dict[int, Dict[str, Any]],
        web_context: Dict[int, Dict[str, Any]],
    ) -> List[Tuple[int, int, float]]:
        matches: List[Tuple[int, int, float]] = []

        fig_groups = self._group_indices_by_text_key(figma_blocks)
        web_groups = self._group_indices_by_text_key(website_blocks)

        for key, fig_indices in fig_groups.items():
            web_indices = web_groups.get(key) or []
            if len(fig_indices) <= 1 or len(web_indices) <= 1:
                continue

            ordered_fig = sorted(
                fig_indices,
                key=lambda i: (
                    float((figma_blocks[i].get("bounds") or {}).get("y", 0) or 0),
                    float((figma_blocks[i].get("bounds") or {}).get("x", 0) or 0),
                ),
            )
            ordered_web = sorted(
                web_indices,
                key=lambda i: (
                    float((website_blocks[i].get("bounds") or {}).get("y", 0) or 0),
                    float((website_blocks[i].get("bounds") or {}).get("x", 0) or 0),
                ),
            )

            used_web_local: set[int] = set()
            for local_rank, fig_idx in enumerate(ordered_fig):
                fig = figma_blocks[fig_idx]
                fig_bounds = self._normalize_bounds_in_frame(fig.get("bounds") or {}, figma_frame)

                target_ratio = (local_rank / max(len(ordered_fig) - 1, 1)) if len(ordered_fig) > 1 else 0.0
                best_idx: Optional[int] = None
                best_score = -1.0

                for web_idx in ordered_web:
                    if web_idx in used_web_local:
                        continue
                    web = website_blocks[web_idx]
                    web_bounds = self._normalize_bounds_in_frame(web.get("bounds") or {}, website_frame)
                    web_rank = ordered_web.index(web_idx)
                    web_ratio = (web_rank / max(len(ordered_web) - 1, 1)) if len(ordered_web) > 1 else 0.0

                    spatial_distance = abs(fig_bounds["x"] - web_bounds["x"]) + abs(fig_bounds["y"] - web_bounds["y"])
                    size_distance = abs(fig_bounds["width"] - web_bounds["width"]) + abs(fig_bounds["height"] - web_bounds["height"])
                    spatial_score = max(0.0, 1.0 - (spatial_distance * 1.7))
                    size_score = max(0.0, 1.0 - (size_distance * 2.1))
                    rank_score = max(0.0, 1.0 - (abs(target_ratio - web_ratio) * 1.4))
                    context_score = self._context_similarity_score(
                        fig_context.get(fig_idx, {}),
                        web_context.get(web_idx, {}),
                    )

                    total = (1.0 * 0.40) + (spatial_score * 0.24) + (size_score * 0.10) + (rank_score * 0.16) + (context_score * 0.10)
                    if total > best_score:
                        best_score = total
                        best_idx = web_idx

                if best_idx is None:
                    continue

                if best_score >= 0.70:
                    used_web_local.add(best_idx)
                    matches.append((fig_idx, best_idx, best_score))

        return matches

    def _build_directional_context_signatures(
        self,
        blocks: List[Dict[str, Any]],
        canvas_width: float,
        canvas_height: float,
    ) -> Dict[int, Dict[str, Any]]:
        signatures: Dict[int, Dict[str, Any]] = {}

        centers: List[Dict[str, float]] = []
        for block in blocks:
            bounds = block.get("bounds") or {}
            bx = float(bounds.get("x", 0) or 0)
            by = float(bounds.get("y", 0) or 0)
            bw = float(bounds.get("width", 0) or 0)
            bh = float(bounds.get("height", 0) or 0)
            centers.append({
                "cx": bx + (bw / 2.0),
                "cy": by + (bh / 2.0),
            })

        safe_w = max(canvas_width, 1.0)
        safe_h = max(canvas_height, 1.0)

        for idx, block in enumerate(blocks):
            directional: Dict[str, Dict[str, Any]] = {
                "left": {},
                "right": {},
                "up": {},
                "down": {},
            }
            nearby: List[Tuple[float, str]] = []

            for other_idx, other in enumerate(blocks):
                if other_idx == idx:
                    continue
                other_text = self._normalize_whitespace(other.get("text") or "")
                if not other_text:
                    continue

                dx = (centers[other_idx]["cx"] - centers[idx]["cx"]) / safe_w
                dy = (centers[other_idx]["cy"] - centers[idx]["cy"]) / safe_h
                dist = abs(dx) + abs(dy)
                if dist <= 0:
                    continue

                nearby.append((dist, other_text))

                if dx < -0.01 and abs(dy) <= 0.20:
                    best = directional["left"].get("dist")
                    if best is None or dist < best:
                        directional["left"] = {"text": other_text, "dist": dist}
                if dx > 0.01 and abs(dy) <= 0.20:
                    best = directional["right"].get("dist")
                    if best is None or dist < best:
                        directional["right"] = {"text": other_text, "dist": dist}
                if dy < -0.01 and abs(dx) <= 0.25:
                    best = directional["up"].get("dist")
                    if best is None or dist < best:
                        directional["up"] = {"text": other_text, "dist": dist}
                if dy > 0.01 and abs(dx) <= 0.25:
                    best = directional["down"].get("dist")
                    if best is None or dist < best:
                        directional["down"] = {"text": other_text, "dist": dist}

            near_texts = [item[1] for item in sorted(nearby, key=lambda item: item[0])[:4]]
            signatures[idx] = {
                "left": directional["left"].get("text"),
                "right": directional["right"].get("text"),
                "up": directional["up"].get("text"),
                "down": directional["down"].get("text"),
                "nearby": near_texts,
                "tag": str(block.get("tag") or "").lower(),
                "depth": int(block.get("depth", 0) or 0),
            }

        return signatures

    def _context_similarity_score(self, fig_sig: Dict[str, Any], web_sig: Dict[str, Any]) -> float:
        direction_scores: List[float] = []
        for key in ["left", "right", "up", "down"]:
            fig_text = self._normalize_whitespace(fig_sig.get(key) or "")
            if not fig_text:
                continue

            web_text = self._normalize_whitespace(web_sig.get(key) or "")
            best = self._text_similarity(fig_text, web_text) if web_text else 0.0

            # Soft fallback: allow neighboring direction text when DOM depth differs.
            if best < 0.75:
                for alt_key in ["left", "right", "up", "down"]:
                    alt_text = self._normalize_whitespace(web_sig.get(alt_key) or "")
                    if not alt_text:
                        continue
                    best = max(best, self._text_similarity(fig_text, alt_text) * 0.9)

            direction_scores.append(best)

        nearby_scores: List[float] = []
        fig_nearby = [self._normalize_whitespace(text) for text in (fig_sig.get("nearby") or []) if self._normalize_whitespace(text)]
        web_nearby = [self._normalize_whitespace(text) for text in (web_sig.get("nearby") or []) if self._normalize_whitespace(text)]
        for text in fig_nearby[:3]:
            if not web_nearby:
                break
            nearby_scores.append(max(self._text_similarity(text, candidate) for candidate in web_nearby))

        direction_avg = sum(direction_scores) / len(direction_scores) if direction_scores else 0.5
        nearby_avg = sum(nearby_scores) / len(nearby_scores) if nearby_scores else 0.5

        fig_depth = int(fig_sig.get("depth", 0) or 0)
        web_depth = int(web_sig.get("depth", 0) or 0)
        depth_delta = abs(fig_depth - web_depth)
        depth_score = max(0.0, 1.0 - (depth_delta * 0.16))

        return (direction_avg * 0.55) + (nearby_avg * 0.30) + (depth_score * 0.15)

    def _is_ambiguous_text_block(self, text: str, duplicate_count: int) -> bool:
        normalized = self._normalize_whitespace(text)
        tokens = self._tokenize(normalized)
        return duplicate_count > 1 or len(tokens) <= 2 or len(normalized) <= 12

    def _match_text_blocks(
        self,
        figma_blocks: List[Dict[str, Any]],
        website_blocks: List[Dict[str, Any]],
        relaxed: bool = False,
        figma_frame: Optional[Dict[str, float]] = None,
        website_frame: Optional[Dict[str, float]] = None,
    ) -> List[Dict[str, Any]]:
        matches: List[Dict[str, Any]] = []
        used_indices = set()

        # Frames should come from the caller (exported Figma frame / captured page).
        # Falling back to content extents makes the two sides incomparable when one
        # holds content the other lacks.
        if figma_frame is None:
            figma_frame = self._derive_canvas_frame(figma_blocks)
        if website_frame is None:
            website_frame = self._derive_canvas_frame(website_blocks)
        figma_width = float(figma_frame.get("width", 1.0) or 1.0)
        figma_height = float(figma_frame.get("height", 1.0) or 1.0)
        website_width = float(website_frame.get("width", 1.0) or 1.0)
        website_height = float(website_frame.get("height", 1.0) or 1.0)

        fig_dup_meta = self._build_duplicate_rank_maps(figma_blocks)
        web_dup_meta = self._build_duplicate_rank_maps(website_blocks)
        fig_context = self._build_directional_context_signatures(figma_blocks, figma_width, figma_height)
        web_context = self._build_directional_context_signatures(website_blocks, website_width, website_height)
        web_groups = self._group_indices_by_text_key(website_blocks)
        pre_matched_fig: set[int] = set()

        for fig_idx, web_idx, score in self._resolve_duplicate_text_group_matches(
            figma_blocks,
            website_blocks,
            figma_frame,
            website_frame,
            fig_context,
            web_context,
        ):
            if fig_idx in pre_matched_fig or web_idx in used_indices:
                continue
            pre_matched_fig.add(fig_idx)
            used_indices.add(web_idx)
            web_match = website_blocks[web_idx]
            web_text = web_match.get("text", "")
            web_full_text = web_match.get("full_text", web_text)
            best_text = web_full_text if self._text_similarity(figma_blocks[fig_idx].get("text", ""), web_full_text) >= self._text_similarity(figma_blocks[fig_idx].get("text", ""), web_text) else web_text
            matches.append({
                "figma": figma_blocks[fig_idx],
                "website": web_match,
                "confidence": score,
                "matched_text": best_text,
                "fig_idx": fig_idx,
                "web_idx": web_idx,
            })

        if pre_matched_fig:
            logger.info(
                "TextMatch duplicate-group pre-matched=%d total_fig=%d total_web=%d",
                len(pre_matched_fig),
                len(figma_blocks),
                len(website_blocks),
            )

        for fig_idx, fig in enumerate(figma_blocks):
            if fig_idx in pre_matched_fig:
                continue
            best_idx = None
            best_score = 0.0
            second_best_score = 0.0
            best_depth = -1
            fig_text = fig.get("text", "")
            fig_tokens = set(self._tokenize(fig_text))
            fig_dup = fig_dup_meta.get(fig_idx, {"rank": 0, "count": 1})
            fig_rank = int(fig_dup.get("rank", 0) or 0)
            fig_count = int(fig_dup.get("count", 1) or 1)
            fig_key = self._normalized_text_key(fig_text)
            web_count_for_key = len(web_groups.get(fig_key) or []) if fig_key else 0
            ambiguous_target = self._is_ambiguous_text_block(fig_text, max(fig_count, web_count_for_key))
            min_similarity = self._min_text_similarity_for_match(fig_text)
            min_total_score = self._min_total_match_score(fig_text)
            if relaxed:
                min_similarity = max(0.45, min_similarity - 0.18)
                min_total_score = max(0.40, min_total_score - 0.16)
            fig_bounds = self._normalize_bounds_in_frame(fig.get("bounds") or {}, figma_frame)
            for idx, web in enumerate(website_blocks):
                if idx in used_indices:
                    continue
                web_text = web.get("text", "")
                web_full_text = web.get("full_text", web_text)
                text_score = max(self._text_similarity(fig_text, web_text), self._text_similarity(fig_text, web_full_text))
                if text_score < min_similarity:
                    continue
                web_key = self._normalized_text_key(web_text)
                full_key = self._normalized_text_key(web_full_text)
                if fig_key and web_count_for_key > 1 and web_key != fig_key and full_key != fig_key:
                    continue
                matched_text = web_full_text if self._text_similarity(fig_text, web_full_text) >= self._text_similarity(fig_text, web_text) else web_text

                # For longer figma text, avoid matching to truncated child-only fragments.
                if len(fig_tokens) >= 3:
                    web_tokens = set(self._tokenize(matched_text))
                    coverage = (len(fig_tokens.intersection(web_tokens)) / len(fig_tokens)) if fig_tokens else 0.0
                    if coverage < 0.80:
                        continue
                else:
                    # For short labels (e.g. "Dashboard"), avoid matching broad container text.
                    web_tokens = set(self._tokenize(matched_text))
                    if len(web_tokens) > max(4, len(fig_tokens) * 3):
                        continue
                    if len(matched_text) > max(36, len(fig_text) * 4):
                        continue
                web_bounds = self._normalize_bounds_in_frame(web.get("bounds") or {}, website_frame)
                spatial_distance = abs(fig_bounds["x"] - web_bounds["x"]) + abs(fig_bounds["y"] - web_bounds["y"])
                size_distance = abs(fig_bounds["width"] - web_bounds["width"]) + abs(fig_bounds["height"] - web_bounds["height"])
                spatial_score = max(0.0, 1.0 - (spatial_distance * 1.6))
                size_score = max(0.0, 1.0 - (size_distance * 2.0))
                context_score = self._context_similarity_score(
                    fig_context.get(fig_idx, {}),
                    web_context.get(idx, {}),
                )

                web_dup = web_dup_meta.get(idx, {"rank": 0, "count": 1})
                web_rank = int(web_dup.get("rank", 0) or 0)
                web_count = int(web_dup.get("count", 1) or 1)
                rank_gap = abs(fig_rank - web_rank)
                count_gap = abs(fig_count - web_count)
                rank_score = (max(0.0, 1.0 - (rank_gap / 3.0)) * 0.75) + (max(0.0, 1.0 - (count_gap / 4.0)) * 0.25)

                if ambiguous_target:
                    total = (
                        (text_score * 0.46)
                        + (spatial_score * 0.20)
                        + (size_score * 0.05)
                        + (context_score * 0.22)
                        + (rank_score * 0.07)
                    )
                else:
                    total = (
                        (text_score * 0.72)
                        + (spatial_score * 0.15)
                        + (size_score * 0.07)
                        + (context_score * 0.06)
                    )

                if total > second_best_score:
                    second_best_score = total
                depth = int(web.get("depth", 0) or 0)
                if total > best_score or (abs(total - best_score) < 0.02 and depth > best_depth):
                    second_best_score = best_score
                    best_score = total
                    best_idx = idx
                    best_depth = depth
            if best_idx is not None and best_score >= min_total_score:
                margin = best_score - second_best_score
                min_margin = 0.08 if ambiguous_target else 0.03
                if relaxed:
                    min_margin = max(0.02, min_margin - 0.03)

                # Duplicate/short labels are easy to mis-anchor; require a safer margin.
                if margin < min_margin:
                    continue

                used_indices.add(best_idx)
                web_match = website_blocks[best_idx]
                web_text = web_match.get("text", "")
                web_full_text = web_match.get("full_text", web_text)
                best_text = web_full_text if self._text_similarity(fig_text, web_full_text) >= self._text_similarity(fig_text, web_text) else web_text
                matches.append({
                    "figma": fig,
                    "website": web_match,
                    "confidence": best_score,
                    "matched_text": best_text,
                    "fig_idx": fig_idx,
                    "web_idx": best_idx,
                })

        matches.sort(key=lambda x: x.get("confidence", 0.0), reverse=True)
        return matches

    def _derive_figma_canvas_size(self, figma_blocks: List[Dict[str, Any]]) -> Tuple[float, float]:
        frame = self._derive_canvas_frame(figma_blocks)
        return float(frame.get("width", 1.0) or 1.0), float(frame.get("height", 1.0) or 1.0)

    def _derive_website_canvas_size(self, website_blocks: List[Dict[str, Any]]) -> Tuple[float, float]:
        frame = self._derive_canvas_frame(website_blocks)
        return float(frame.get("width", 1.0) or 1.0), float(frame.get("height", 1.0) or 1.0)

    def _calculate_layout_signal(self, figma_data: Dict, website_data: Dict) -> float:
        if self._is_component_mode(website_data):
            component_signal = self._calculate_component_layout_signal(figma_data, website_data)
            if component_signal is not None:
                return component_signal

        tokens = figma_data.get("design_tokens", [])
        if not tokens:
            return 0.0

        root_bounds = (tokens[0].get("bounds") or {}) if tokens else {}
        fig_w = float(root_bounds.get("width", 0) or 0)
        fig_h = float(root_bounds.get("height", 0) or 0)
        viewport = website_data.get("viewport") or {}
        web_w = float(viewport.get("width", 0) or 0)
        web_h = float(viewport.get("height", 0) or 0)
        if fig_w <= 0 or fig_h <= 0 or web_w <= 0 or web_h <= 0:
            return 0.0

        fig_ratio = fig_w / max(fig_h, 1.0)
        web_ratio = web_w / max(web_h, 1.0)
        ratio_delta = abs(fig_ratio - web_ratio)
        ratio_signal = max(0.0, 1.0 - min(ratio_delta, 1.0))

        width_delta_pct = abs(fig_w - web_w) / max(fig_w, 1.0)
        width_signal = max(0.0, 1.0 - min(width_delta_pct, 1.0))
        return (ratio_signal * 0.6) + (width_signal * 0.4)

    def _calculate_component_layout_signal(self, figma_data: Dict, website_data: Dict) -> Optional[float]:
        fig_bounds = figma_data.get("selected_node_bounds") or {}
        web_meta = website_data.get("screenshot_metadata") or {}
        web_component = web_meta.get("component_box_css") or {}

        fig_w = float(fig_bounds.get("width", 0) or 0)
        fig_h = float(fig_bounds.get("height", 0) or 0)
        web_w = float(web_component.get("width", 0) or 0)
        web_h = float(web_component.get("height", 0) or 0)
        if fig_w <= 0 or fig_h <= 0 or web_w <= 0 or web_h <= 0:
            return None

        fig_ratio = fig_w / max(fig_h, 1.0)
        web_ratio = web_w / max(web_h, 1.0)
        ratio_delta = abs(fig_ratio - web_ratio)
        ratio_signal = max(0.0, 1.0 - min(ratio_delta, 1.0))

        width_delta_pct = abs(fig_w - web_w) / max(fig_w, 1.0)
        height_delta_pct = abs(fig_h - web_h) / max(fig_h, 1.0)
        size_signal = max(0.0, 1.0 - min((width_delta_pct + height_delta_pct) / 2.0, 1.0))

        return (ratio_signal * 0.65) + (size_signal * 0.35)

    def _calculate_visual_signal(self, figma_data: Dict, website_data: Dict) -> float:
        figma_screenshot = figma_data.get("image_exports", {})
        website_screenshot = website_data.get("screenshot") or website_data.get("screenshot_path")
        if not figma_screenshot or not website_screenshot:
            return 0.0
        figma_img = list(figma_screenshot.values())[0] if isinstance(figma_screenshot, dict) else figma_screenshot
        try:
            similarity = calculate_similarity(
                figma_img,
                website_screenshot,
                self._get_difference_height_mode(website_data),
            )
            return max(0.0, min(float(similarity.get("overall", 0.0)) / 100.0, 1.0))
        except Exception:
            return 0.0

    def _compare_text_content_and_styles(
        self,
        figma_data: Dict,
        website_data: Dict,
        relaxed: bool = False,
    ) -> Tuple[List[Difference], List[Dict[str, Any]]]:
        diffs: List[Difference] = []
        figma_blocks = self._extract_figma_text_blocks(figma_data)
        website_blocks = self._extract_website_text_blocks(website_data)
        figma_frame = self._figma_canvas_frame(figma_data, figma_blocks)
        website_frame = self._website_canvas_frame(website_data, website_blocks)
        matches = self._match_text_blocks(
            figma_blocks,
            website_blocks,
            relaxed=relaxed,
            figma_frame=figma_frame,
            website_frame=website_frame,
        )

        for match in matches:
            confidence = match.get("confidence", 0.0)
            min_confidence = self.min_detail_match_confidence if not relaxed else max(0.42, self.min_detail_match_confidence - 0.15)
            if confidence < min_confidence:
                continue
            fig = match["figma"]
            web = match["website"]
            fig_text = self._normalize_whitespace(fig.get("text", ""))
            web_text = self._normalize_whitespace(match.get("matched_text") or web.get("text", ""))
            element_name = fig.get("name") or "Text element"
            selector = self._build_selector_hint(web)
            fig_bounds = fig.get("bounds") or {}
            web_bounds = web.get("bounds") or {}

            text_similarity = self._text_similarity(fig_text, web_text)
            if self._is_likely_missing_text_target(fig_text, web_text, text_similarity):
                diffs.append(Difference(
                    id=str(uuid.uuid4()),
                    type=DifferenceType.MISSING_ELEMENT,
                    severity=SeverityLevel.CRITICAL,
                    element_name=element_name,
                    element_selector=selector,
                    figma_value=fig_text,
                    website_value="missing",
                    description="Text/content present in Figma but missing on website",
                    coordinates=self._coords_from_bounds(web_bounds),
                    figma_coordinates=self._coords_from_bounds(fig_bounds),
                    website_coordinates=self._coords_from_bounds(web_bounds),
                ))
                continue

            if text_similarity < 0.98:
                severity = SeverityLevel.CRITICAL if text_similarity < 0.65 else SeverityLevel.WARNING
                severity = self._adjust_severity_with_confidence(severity, confidence)
                diffs.append(Difference(
                    id=str(uuid.uuid4()),
                    type=DifferenceType.TYPOGRAPHY,
                    severity=severity,
                    element_name=element_name,
                    element_selector=selector,
                    figma_value=fig_text,
                    website_value=web_text,
                    delta=f"text similarity {text_similarity:.2f}",
                    description="Text content mismatch",
                    coordinates=self._coords_from_bounds(web_bounds),
                    figma_coordinates=self._coords_from_bounds(fig_bounds),
                    website_coordinates=self._coords_from_bounds(web_bounds),
                ))

            line_diff = self._estimate_line_count_diff(fig, web)
            if line_diff >= 1 and self._should_report_line_wrap_mismatch(fig, web):
                severity = self._adjust_severity_with_confidence(SeverityLevel.WARNING, confidence)
                diffs.append(Difference(
                    id=str(uuid.uuid4()),
                    type=DifferenceType.SPACING,
                    severity=severity,
                    element_name=element_name,
                    element_selector=selector,
                    figma_value=f"{self._estimate_line_count(fig, figma=True)} lines",
                    website_value=f"{self._estimate_line_count(web, figma=False)} lines",
                    delta=f"{line_diff} line(s)",
                    description="Text line-break/wrap mismatch",
                    coordinates=self._coords_from_bounds(web_bounds),
                    figma_coordinates=self._coords_from_bounds(fig_bounds),
                    website_coordinates=self._coords_from_bounds(web_bounds),
                ))

            diffs.extend(
                self._compare_text_style_fields(
                    fig,
                    web,
                    confidence,
                    element_name,
                    selector,
                    figma_blocks,
                    website_blocks,
                )
            )

        matched_fig_indices = {
            int(match.get("fig_idx"))
            for match in matches
            if isinstance(match, dict) and isinstance(match.get("fig_idx"), int)
        }
        matched_web_indices = {
            int(match.get("web_idx"))
            for match in matches
            if isinstance(match, dict) and isinstance(match.get("web_idx"), int)
        }
        missing_from_unmatched = 0
        for idx, fig in enumerate(figma_blocks):
            if idx in matched_fig_indices:
                continue
            if missing_from_unmatched >= 24:
                break

            if self._is_heading_like_figma_text(fig) and self._is_unique_text_block(fig, figma_blocks):
                fig_text = self._normalize_whitespace(fig.get("text", ""))
                fig_bounds = fig.get("bounds") or {}
                nearby_web_text = self._best_nearby_web_text(fig, website_blocks, figma_frame, website_frame)
                diffs.append(Difference(
                    id=str(uuid.uuid4()),
                    type=DifferenceType.TYPOGRAPHY,
                    severity=SeverityLevel.CRITICAL,
                    element_name=fig.get("name") or "Heading",
                    element_selector=None,
                    figma_value=fig_text,
                    website_value=nearby_web_text or "missing",
                    description="Heading text/content mismatch",
                    coordinates=self._coords_from_bounds(fig_bounds),
                    figma_coordinates=self._coords_from_bounds(fig_bounds),
                    website_coordinates=None,
                ))
                missing_from_unmatched += 1
                continue

            if not self._should_report_unmatched_figma_text_missing(fig, website_blocks):
                continue

            fig_text = self._normalize_whitespace(fig.get("text", ""))
            fig_bounds = fig.get("bounds") or {}
            diffs.append(Difference(
                id=str(uuid.uuid4()),
                type=DifferenceType.MISSING_ELEMENT,
                severity=SeverityLevel.WARNING,
                element_name=fig.get("name") or "Text element",
                element_selector=None,
                figma_value=fig_text,
                website_value="missing",
                description="Text/content present in Figma but not found on website",
                coordinates=self._coords_from_bounds(fig_bounds),
                figma_coordinates=self._coords_from_bounds(fig_bounds),
                website_coordinates=None,
            ))
            missing_from_unmatched += 1

        extra_text_reported = 0
        for web_idx, web in enumerate(website_blocks):
            if web_idx in matched_web_indices:
                continue
            if extra_text_reported >= 24:
                break
            if not self._is_heading_like_website_text(web):
                continue
            if not self._is_unique_text_block(web, website_blocks):
                continue
            if self._has_strong_figma_text_match_in_same_region(web, figma_blocks, website_frame, figma_frame):
                continue

            web_text = self._normalize_whitespace(web.get("full_text") or web.get("text") or "")
            web_bounds = web.get("bounds") or {}
            diffs.append(Difference(
                id=str(uuid.uuid4()),
                type=DifferenceType.EXTRA_ELEMENT,
                severity=SeverityLevel.WARNING,
                element_name="Text: website-only",
                element_selector=self._build_selector_hint(web, include_text=True),
                figma_value="missing",
                website_value=web_text,
                description="Website contains extra heading-like text not found in Figma",
                coordinates=self._coords_from_bounds(web_bounds),
                figma_coordinates=None,
                website_coordinates=self._coords_from_bounds(web_bounds),
            ))
            extra_text_reported += 1

        if missing_from_unmatched:
            logger.info("TextMatch unmatched_figma_missing_reported=%d", missing_from_unmatched)

        return diffs, matches

    def _is_heading_like_figma_text(self, block: Dict[str, Any]) -> bool:
        text = self._normalize_whitespace(block.get("text", ""))
        if not text or len(text) > 80:
            return False
        typo = block.get("typography") or {}
        size = self._normalize_size_to_px(typo.get("font_size"), base_px=16) or 0.0
        weight = self._to_float(typo.get("font_weight")) or 0.0
        name = str(block.get("name") or "").lower()
        if any(k in name for k in ["heading", "title", "header", "h1", "h2", "h3", "h4"]):
            return True
        return size >= 14.0 or weight >= 600

    def _is_heading_like_website_text(self, block: Dict[str, Any]) -> bool:
        text = self._normalize_whitespace(block.get("full_text") or block.get("text") or "")
        if not text or len(text) > 80:
            return False
        tag = str(block.get("tag") or "").lower()
        styles = block.get("styles") or {}
        size = self._normalize_size_to_px(styles.get("fontSize"), base_px=16) or 0.0
        weight = self._to_float(styles.get("fontWeight")) or 0.0
        if tag in {"h1", "h2", "h3", "h4"}:
            return True
        if tag in {"p", "span"}:
            return size >= 14.0 or weight >= 600
        return False

    def _is_unique_text_block(self, block: Dict[str, Any], blocks: List[Dict[str, Any]]) -> bool:
        text = self._normalize_whitespace(block.get("full_text") or block.get("text") or "")
        if not text:
            return False
        key = self._normalized_text_key(text)
        count = 0
        for candidate in blocks:
            c_text = self._normalize_whitespace(candidate.get("full_text") or candidate.get("text") or "")
            if self._normalized_text_key(c_text) == key:
                count += 1
                if count > 1:
                    return False
        return True

    def _best_nearby_web_text(
        self,
        fig: Dict[str, Any],
        website_blocks: List[Dict[str, Any]],
        figma_frame: Dict[str, float],
        website_frame: Dict[str, float],
    ) -> Optional[str]:
        """Nearest website text that plausibly corresponds to this Figma text.

        Proximity alone is not correspondence. A "Login" button label and an "Email"
        field label can sit in the same region of a form, and pairing them produced
        the report "Login -> Email", which reads as a content defect when in truth the
        matcher simply failed to find "Login" and grabbed its neighbour.

        So a candidate must show *some* textual kinship. Below that, we return None and
        the finding degrades to an honest "missing" rather than a fabricated rename.
        """
        fig_bounds = self._normalize_bounds_in_frame(fig.get("bounds") or {}, figma_frame)
        best_score = 0.0
        best_text: Optional[str] = None
        fig_text = self._normalize_whitespace(fig.get("text", ""))
        for web in website_blocks:
            web_bounds = self._normalize_bounds_in_frame(web.get("bounds") or {}, website_frame)
            pos_delta = abs(fig_bounds["x"] - web_bounds["x"]) + abs(fig_bounds["y"] - web_bounds["y"])
            if pos_delta > 0.24:
                continue
            web_text = self._normalize_whitespace(web.get("full_text") or web.get("text") or "")
            if not web_text:
                continue
            sim = self._text_similarity(fig_text, web_text)
            if sim < self.min_nearby_text_similarity:
                continue
            score = (1.0 - min(pos_delta / 0.24, 1.0)) * 0.45 + sim * 0.55
            if score > best_score:
                best_score = score
                best_text = web_text
        return best_text

    def _has_strong_figma_text_match_in_same_region(
        self,
        web: Dict[str, Any],
        figma_blocks: List[Dict[str, Any]],
        website_frame: Dict[str, float],
        figma_frame: Dict[str, float],
    ) -> bool:
        web_text = self._normalize_whitespace(web.get("full_text") or web.get("text") or "")
        if not web_text:
            return False
        web_bounds = self._normalize_bounds_in_frame(web.get("bounds") or {}, website_frame)
        for fig in figma_blocks:
            fig_text = self._normalize_whitespace(fig.get("text", ""))
            if not fig_text:
                continue
            fig_bounds = self._normalize_bounds_in_frame(fig.get("bounds") or {}, figma_frame)
            pos_delta = abs(fig_bounds["x"] - web_bounds["x"]) + abs(fig_bounds["y"] - web_bounds["y"])
            if pos_delta > 0.20:
                continue
            if self._text_similarity(fig_text, web_text) >= 0.72:
                return True
        return False

    def _should_report_unmatched_figma_text_missing(
        self,
        fig: Dict[str, Any],
        website_blocks: List[Dict[str, Any]],
    ) -> bool:
        text = self._normalize_whitespace(fig.get("text", ""))
        if len(text) < 6:
            return False

        tokens = self._tokenize(text)
        if len(tokens) < 2:
            return False
        if not any(any(ch.isalpha() for ch in token) for token in tokens):
            return False

        bounds = fig.get("bounds") or {}
        width = float(bounds.get("width", 0) or 0)
        height = float(bounds.get("height", 0) or 0)
        if width < 8 or height < 8:
            return False

        fig_tokens = set(tokens)
        best_similarity = 0.0
        best_overlap = 0.0
        for web in website_blocks:
            web_text = self._normalize_whitespace(web.get("full_text") or web.get("text") or "")
            if not web_text:
                continue
            best_similarity = max(best_similarity, self._text_similarity(text, web_text))
            web_tokens = set(self._tokenize(web_text))
            if fig_tokens:
                overlap = len(fig_tokens.intersection(web_tokens)) / max(len(fig_tokens), 1)
                best_overlap = max(best_overlap, overlap)

        if best_similarity >= 0.55:
            return False
        if best_overlap >= 0.45:
            return False
        return True

    def _is_likely_missing_text_target(self, fig_text: str, web_text: str, similarity: float) -> bool:
        normalized_fig = self._normalize_whitespace(fig_text)
        normalized_web = self._normalize_whitespace(web_text)
        if not normalized_fig:
            return False

        fig_tokens = set(self._tokenize(normalized_fig))
        web_tokens = set(self._tokenize(normalized_web))
        if not fig_tokens:
            return False

        if not normalized_web:
            return True
        if not web_tokens and len(normalized_fig) >= 2:
            return True

        overlap = len(fig_tokens.intersection(web_tokens))
        if overlap == 0 and similarity < 0.30:
            return True

        return False

    def _compare_text_style_fields(
        self,
        fig: Dict[str, Any],
        web: Dict[str, Any],
        confidence: float,
        element_name: str,
        selector: str,
        figma_blocks: List[Dict[str, Any]],
        website_blocks: List[Dict[str, Any]],
    ) -> List[Difference]:
        diffs: List[Difference] = []
        fig_typo = fig.get("typography") or {}
        web_styles = web.get("styles") or {}
        fig_bounds = fig.get("bounds") or {}
        web_bounds = web.get("bounds") or {}

        # Content width. Only meaningful when both sides describe the same thing —
        # the inked glyph extent. Figma reports a TEXT layer's *frame*
        # (absoluteBoundingBox), which for fixed-width layers is as wide as the
        # designer dragged it, so "128px vs 66px" on a correct logo is a measurement
        # artefact, not a defect. `_text_width_is_comparable` requires glyph-level
        # evidence on both sides before reporting.
        fig_w = float(fig_bounds.get("width", 0) or 0)
        web_w = float(web_bounds.get("width", 0) or 0)
        if fig_w > 0 and web_w > 0 and self._text_width_is_comparable(fig, web):
            width_delta_pct = abs(fig_w - web_w) / max(fig_w, 1.0) * 100.0
            if width_delta_pct >= 10:
                if confidence < self.min_dimension_confidence:
                    sev = SeverityLevel.INFO
                else:
                    sev = SeverityLevel.CRITICAL if width_delta_pct >= 25 else SeverityLevel.WARNING
                sev = self._adjust_severity_with_confidence(sev, confidence)
                diffs.append(Difference(
                    id=str(uuid.uuid4()),
                    type=DifferenceType.DIMENSION,
                    severity=sev,
                    element_name=element_name,
                    element_selector=selector,
                    figma_value=f"{fig_w:.1f}px",
                    website_value=f"{web_w:.1f}px",
                    delta=f"{width_delta_pct:.1f}%",
                    description="Text/content block width mismatch",
                    coordinates=self._coords_from_bounds(web_bounds),
                    figma_coordinates=self._coords_from_bounds(fig_bounds),
                    website_coordinates=self._coords_from_bounds(web_bounds),
                ))

        # font family
        fig_family = self._normalize_font_family(fig_typo.get("font_family"))
        web_family = self._normalize_font_family(web_styles.get("fontFamily"))
        if fig_family and web_family and not self._is_font_family_match(fig_family, web_family):
            sev = self._adjust_severity_with_confidence(SeverityLevel.WARNING, confidence)
            diffs.append(Difference(
                id=str(uuid.uuid4()),
                type=DifferenceType.TYPOGRAPHY,
                severity=sev,
                element_name=element_name,
                element_selector=selector,
                figma_value=fig_typo.get("font_family"),
                website_value=web_styles.get("fontFamily"),
                description="Font family mismatch",
                coordinates=self._coords_from_bounds(web_bounds),
                figma_coordinates=self._coords_from_bounds(fig_bounds),
                website_coordinates=self._coords_from_bounds(web_bounds),
            ))

        # weight/size/line-height
        fig_weight = self._to_float(fig_typo.get("font_weight"))
        web_weight = self._to_float(web_styles.get("fontWeight"))
        if fig_weight and web_weight:
            diff = abs(fig_weight - web_weight)
            if diff >= 100:
                sev = self._adjust_severity_with_confidence(SeverityLevel.WARNING, confidence)
                diffs.append(Difference(
                    id=str(uuid.uuid4()),
                    type=DifferenceType.TYPOGRAPHY,
                    severity=sev,
                    element_name=element_name,
                    element_selector=selector,
                    figma_value=str(fig_weight),
                    website_value=str(web_weight),
                    delta=str(int(diff)),
                    description="Font weight mismatch",
                    coordinates=self._coords_from_bounds(web_bounds),
                    figma_coordinates=self._coords_from_bounds(fig_bounds),
                    website_coordinates=self._coords_from_bounds(web_bounds),
                ))

        fig_size = self._normalize_size_to_px(fig_typo.get("font_size"), base_px=16)
        web_size = self._normalize_size_to_px(web_styles.get("fontSize"), base_px=16)
        if fig_size and web_size:
            diff = abs(fig_size - web_size)
            if diff >= 1.0:
                if confidence < self.min_dimension_confidence:
                    sev = SeverityLevel.INFO
                else:
                    sev = SeverityLevel.CRITICAL if diff >= 4 else SeverityLevel.WARNING
                sev = self._adjust_severity_with_confidence(sev, confidence)
                diffs.append(Difference(
                    id=str(uuid.uuid4()),
                    type=DifferenceType.TYPOGRAPHY,
                    severity=sev,
                    element_name=element_name,
                    element_selector=selector,
                    figma_value=f"{fig_size:.2f}px",
                    website_value=f"{web_size:.2f}px",
                    delta=f"{diff:.2f}px",
                    description="Font size mismatch",
                    coordinates=self._coords_from_bounds(web_bounds),
                    figma_coordinates=self._coords_from_bounds(fig_bounds),
                    website_coordinates=self._coords_from_bounds(web_bounds),
                ))

        fig_lh = self._normalize_size_to_px(fig_typo.get("line_height"), base_px=fig_size or 16)
        web_lh = self._normalize_size_to_px(web_styles.get("lineHeight"), base_px=web_size or 16)
        # A single-line input has no meaningful line-height to compare: the browser
        # reports its own default (often `normal` resolved against font-size) while a
        # Figma text layer carries the designer's value. Vertical centring makes the
        # difference invisible, so reporting it is noise.
        if fig_lh and web_lh and not self._is_single_line_control(web):
            diff = abs(fig_lh - web_lh)
            if diff >= 1.0:
                sev = self._adjust_severity_with_confidence(SeverityLevel.WARNING, confidence)
                diffs.append(Difference(
                    id=str(uuid.uuid4()),
                    type=DifferenceType.TYPOGRAPHY,
                    severity=sev,
                    element_name=element_name,
                    element_selector=selector,
                    figma_value=f"{fig_lh:.2f}px",
                    website_value=f"{web_lh:.2f}px",
                    delta=f"{diff:.2f}px",
                    description="Line-height mismatch",
                    coordinates=self._coords_from_bounds(web_bounds),
                    figma_coordinates=self._coords_from_bounds(fig_bounds),
                    website_coordinates=self._coords_from_bounds(web_bounds),
                ))

        fig_color = self._extract_primary_color(fig.get("fills") or [])
        # Placeholder text is painted in the ::placeholder colour, not the input's
        # `color` (which styles typed text). Using `color` reported a colour defect on
        # every correctly-styled field.
        if web.get("is_placeholder") and web.get("placeholder_color"):
            web_color = web.get("placeholder_color")
            color_samples = []
        else:
            web_color = web.get("effective_color") or web_styles.get("color")
            color_samples = web.get("text_color_samples") or []
        color_delta = self._color_delta(fig_color, web_color)
        min_sample_delta = self._min_color_delta_against_samples(fig_color, color_samples)
        threshold = 0.06 if len(color_samples) <= 1 else 0.14

        # If any inline segment color is a close match to Figma, treat as intentional mixed-color text.
        if min_sample_delta is not None and min_sample_delta <= 0.08:
            color_delta = 0.0

        if color_delta is not None and color_delta > threshold:
            sev = SeverityLevel.CRITICAL if color_delta >= 0.20 else SeverityLevel.WARNING
            sev = self._adjust_severity_with_confidence(sev, confidence)
            diffs.append(Difference(
                id=str(uuid.uuid4()),
                type=DifferenceType.COLOR,
                severity=sev,
                element_name=element_name,
                element_selector=selector,
                figma_value=fig_color,
                website_value=web_color,
                delta=f"{color_delta * 100:.1f}%",
                description="Font color mismatch",
                coordinates=self._coords_from_bounds(web_bounds),
                figma_coordinates=self._coords_from_bounds(fig_bounds),
                website_coordinates=self._coords_from_bounds(web_bounds),
            ))

        fig_spacing_layout = self._extract_figma_text_spacing(fig.get("layout") or {})
        web_spacing_layout = self._extract_website_text_spacing(web_styles)

        fig_inline_gap = self._estimate_inline_text_gap(fig, figma_blocks)
        web_inline_gap = self._estimate_inline_text_gap(web, website_blocks)

        spacing_context = self._resolve_spacing_context(
            fig,
            web,
            element_name,
            selector,
            fig_inline_gap,
            web_inline_gap,
            fig_spacing_layout,
            web_spacing_layout,
        )
        if spacing_context is None:
            return diffs

        fig_spacing, web_spacing, spacing_source = spacing_context
        spacing_delta = abs(fig_spacing - web_spacing)
        if spacing_delta >= 2:
            sev = SeverityLevel.WARNING if spacing_delta >= 6 else SeverityLevel.INFO
            sev = self._adjust_severity_with_confidence(sev, confidence)
            diffs.append(Difference(
                id=str(uuid.uuid4()),
                type=DifferenceType.SPACING,
                severity=sev,
                element_name=element_name,
                element_selector=selector,
                figma_value=f"{fig_spacing:.1f}px",
                website_value=f"{web_spacing:.1f}px",
                delta=f"{spacing_delta:.1f}px",
                description=f"Text-to-content spacing mismatch ({spacing_source})",
                coordinates=self._coords_from_bounds(web_bounds),
                figma_coordinates=self._coords_from_bounds(fig_bounds),
                website_coordinates=self._coords_from_bounds(web_bounds),
            ))

        return diffs

    def _estimate_inline_text_gap(self, target: Dict[str, Any], blocks: List[Dict[str, Any]]) -> Optional[float]:
        target_bounds = target.get("bounds") or {}
        tx = float(target_bounds.get("x", 0) or 0)
        ty = float(target_bounds.get("y", 0) or 0)
        tw = float(target_bounds.get("width", 0) or 0)
        th = float(target_bounds.get("height", 0) or 0)
        if tw <= 0 or th <= 0:
            return None

        target_center_y = ty + (th / 2.0)
        best_gap: Optional[float] = None
        best_right = -1e9

        for candidate in blocks:
            if candidate is target:
                continue
            cb = candidate.get("bounds") or {}
            cx = float(cb.get("x", 0) or 0)
            cy = float(cb.get("y", 0) or 0)
            cw = float(cb.get("width", 0) or 0)
            ch = float(cb.get("height", 0) or 0)
            if cw <= 0 or ch <= 0:
                continue

            candidate_center_y = cy + (ch / 2.0)
            same_line_threshold = max(8.0, min(th, ch) * 0.75)
            if abs(target_center_y - candidate_center_y) > same_line_threshold:
                continue

            candidate_right = cx + cw
            # Candidate must be to the immediate left (allow tiny overlap tolerance).
            if candidate_right > tx + 1.0:
                continue

            gap = tx - candidate_right
            if gap < 0 or gap > 80:
                continue

            if candidate_right > best_right:
                best_right = candidate_right
                best_gap = gap

        if best_gap is None:
            return None
        return round(best_gap, 2)

    def _resolve_spacing_context(
        self,
        fig: Dict[str, Any],
        web: Dict[str, Any],
        element_name: str,
        selector: str,
        fig_inline_gap: Optional[float],
        web_inline_gap: Optional[float],
        fig_layout_spacing: float,
        web_layout_spacing: float,
    ) -> Optional[Tuple[float, float, str]]:
        # Best case: both sides expose sibling inline gap.
        if fig_inline_gap is not None and web_inline_gap is not None:
            return fig_inline_gap, web_inline_gap, "inline-gap"

        # If only one side has inline-gap evidence, context is asymmetric.
        # Avoid comparing this against container padding/margin to reduce false positives.
        if fig_inline_gap is not None or web_inline_gap is not None:
            return None

        # Guard against button/container text false positives (e.g. Login label inside button).
        if self._is_container_text_context(fig, web, element_name, selector):
            if fig_layout_spacing <= 1.0 and web_layout_spacing >= 8.0:
                return None

        # The same asymmetry applies to any element whose padding is chrome rather
        # than text spacing. An <input>'s horizontal padding insets its placeholder
        # from the field border; a Figma text layer has no such box, so its spacing is
        # legitimately 0. Comparing the two reports every styled field as a spacing
        # defect. Only compare when both sides actually describe text spacing.
        if self._is_chrome_padding_context(web) and fig_layout_spacing <= 1.0:
            return None

        # Layout spacing fallback only when there is meaningful signal on at least one side.
        if max(fig_layout_spacing, web_layout_spacing) < 2.0:
            return None

        return fig_layout_spacing, web_layout_spacing, "layout-spacing"

    def _is_chrome_padding_context(self, web: Dict[str, Any]) -> bool:
        """True when the element's padding is a control's own chrome, not text spacing."""
        return str(web.get("tag") or "").lower() in {
            "input", "textarea", "select", "button", "option",
        }

    def _is_single_line_control(self, web: Dict[str, Any]) -> bool:
        """A control that renders exactly one line of text (input, select, option)."""
        return str(web.get("tag") or "").lower() in {"input", "select", "option"}

    def _text_width_is_comparable(self, fig: Dict[str, Any], web: Dict[str, Any]) -> bool:
        """Whether a text width comparison measures like against like.

        Both sides must be reporting the *inked glyph extent*:

        * Figma: ``absoluteRenderBounds``. Without it we only have the layer's frame,
          whose width is a design-time drag handle and says nothing about the
          rendered string.
        * Website: a Range over the element's text nodes, or an in-font measurement
          for inputs. Without it we only have the element's layout box, which is its
          container's width.

        Without both, the comparison measures a frame against glyphs and invents
        defects on text that renders correctly.
        """
        return bool(fig.get("glyph_bounds") and web.get("glyph_bounds"))

    def _is_container_text_context(self, fig: Dict[str, Any], web: Dict[str, Any], element_name: str, selector: str) -> bool:
        web_tag = str(web.get("tag") or "").lower()
        name = str(element_name or "").lower()
        sel = str(selector or "").lower()

        if web_tag in {"button"}:
            return True
        if web_tag == "a" and any(token in f"{name} {sel}" for token in ["button", "btn", "cta", "action"]):
            return True
        if any(token in f"{name} {sel}" for token in ["button", "btn", "cta", "action"]):
            return True
        return False

    def _min_color_delta_against_samples(self, fig_color: Any, samples: List[Dict[str, Any]]) -> Optional[float]:
        if not samples:
            return None
        fig_rgb = self._parse_color(fig_color)
        if fig_rgb is None:
            return None

        best: Optional[float] = None
        for sample in samples:
            rgb = sample.get("rgb")
            parsed = self._parse_color(rgb)
            if parsed is None:
                continue
            delta = math.sqrt(((fig_rgb[0] - parsed[0]) ** 2) + ((fig_rgb[1] - parsed[1]) ** 2) + ((fig_rgb[2] - parsed[2]) ** 2))
            delta = delta / math.sqrt(3)
            if best is None or delta < best:
                best = delta
        return best

    def _compare_major_components(self, figma_data: Dict, website_data: Dict, relaxed: bool = False) -> List[Difference]:
        diffs: List[Difference] = []
        fig_components = self._extract_figma_component_blocks(figma_data)
        web_components = self._extract_website_component_blocks(website_data)
        matches = self._match_component_blocks(
            fig_components,
            web_components,
            fig_frame=self._figma_canvas_frame(figma_data, fig_components),
            web_frame=self._website_canvas_frame(website_data, web_components),
        )

        for match in matches:
            fig = match["figma"]
            web = match["website"]
            confidence = match.get("confidence", 0.0)
            min_confidence = self.min_detail_match_confidence if not relaxed else max(0.42, self.min_detail_match_confidence - 0.15)
            if confidence < min_confidence:
                continue
            name = fig.get("name") or "Component"
            component_text_hint = self._short_text_hint(web.get("text"), limit=60)
            if component_text_hint and any(k in str(name).lower() for k in ["button", "btn", "nav", "card", "link"]):
                name = f"{name}: {component_text_hint}"
            selector = self._build_selector_hint(web, include_text=True)
            semantic_component = self._is_semantic_component_match(fig, web)

            fig_bounds = fig.get("bounds") or {}
            web_bounds = web.get("bounds") or {}
            fig_w = float(fig_bounds.get("width", 0) or 0)
            fig_h = float(fig_bounds.get("height", 0) or 0)
            web_w = float(web_bounds.get("width", 0) or 0)
            web_h = float(web_bounds.get("height", 0) or 0)

            if fig_w > 0 and web_w > 0:
                delta = abs(fig_w - web_w)
                if delta >= self.dimension_tolerance:
                    if confidence < self.min_dimension_confidence:
                        sev = SeverityLevel.INFO
                    else:
                        sev = SeverityLevel.CRITICAL if delta >= 24 else SeverityLevel.WARNING
                    sev = self._adjust_severity_with_confidence(sev, confidence)
                    diffs.append(Difference(
                        id=str(uuid.uuid4()),
                        type=DifferenceType.DIMENSION,
                        severity=sev,
                        element_name=name,
                        element_selector=selector,
                        figma_value=f"{fig_w:.1f}px",
                        website_value=f"{web_w:.1f}px",
                        delta=f"{delta:.1f}px",
                        description="Component width mismatch",
                        coordinates=self._coords_from_bounds(web_bounds),
                        figma_coordinates=self._coords_from_bounds(fig_bounds),
                        website_coordinates=self._coords_from_bounds(web_bounds),
                    ))

            if fig_h > 0 and web_h > 0:
                delta = abs(fig_h - web_h)
                if delta >= self.dimension_tolerance:
                    if confidence < self.min_dimension_confidence:
                        sev = SeverityLevel.INFO
                    else:
                        sev = SeverityLevel.CRITICAL if delta >= 24 else SeverityLevel.WARNING
                    sev = self._adjust_severity_with_confidence(sev, confidence)
                    diffs.append(Difference(
                        id=str(uuid.uuid4()),
                        type=DifferenceType.DIMENSION,
                        severity=sev,
                        element_name=name,
                        element_selector=selector,
                        figma_value=f"{fig_h:.1f}px",
                        website_value=f"{web_h:.1f}px",
                        delta=f"{delta:.1f}px",
                        description="Component height mismatch",
                        coordinates=self._coords_from_bounds(web_bounds),
                        figma_coordinates=self._coords_from_bounds(fig_bounds),
                        website_coordinates=self._coords_from_bounds(web_bounds),
                    ))

            web_styles = web.get("styles") or {}
            # Prevent noisy style mismatches on generic container frames that are likely ambiguous matches.
            if semantic_component:
                fig_border = self._extract_stroke_color(fig.get("strokes") or [])
                web_border = ((web_styles.get("border") or {}).get("color") if isinstance(web_styles.get("border"), dict) else None)
                border_delta = self._color_delta(fig_border, web_border)
                if border_delta is not None and border_delta > 0.08:
                    sev = self._adjust_severity_with_confidence(SeverityLevel.WARNING, confidence)
                    diffs.append(Difference(
                        id=str(uuid.uuid4()),
                        type=DifferenceType.COLOR,
                        severity=sev,
                        element_name=name,
                        element_selector=selector,
                        figma_value=fig_border,
                        website_value=web_border,
                        delta=f"{border_delta * 100:.1f}%",
                        description="Border color mismatch",
                        coordinates=self._coords_from_bounds(web_bounds),
                        figma_coordinates=self._coords_from_bounds(fig_bounds),
                        website_coordinates=self._coords_from_bounds(web_bounds),
                    ))

                fig_shadow = self._has_figma_shadow(fig.get("effects") or [])
                web_shadow = self._has_website_shadow(web_styles.get("boxShadow"))
                if fig_shadow != web_shadow:
                    sev = self._adjust_severity_with_confidence(SeverityLevel.WARNING, confidence)
                    diffs.append(Difference(
                        id=str(uuid.uuid4()),
                        type=DifferenceType.LAYOUT,
                        severity=sev,
                        element_name=name,
                        element_selector=selector,
                        figma_value="present" if fig_shadow else "absent",
                        website_value="present" if web_shadow else "absent",
                        description="Drop shadow mismatch",
                        coordinates=self._coords_from_bounds(web_bounds),
                        figma_coordinates=self._coords_from_bounds(fig_bounds),
                        website_coordinates=self._coords_from_bounds(web_bounds),
                    ))

                fig_gradient = self._has_figma_linear_gradient(fig.get("fills") or [])
                web_gradient = self._has_website_linear_gradient(web_styles.get("backgroundImage"))
                if fig_gradient != web_gradient:
                    sev = self._adjust_severity_with_confidence(SeverityLevel.WARNING, confidence)
                    diffs.append(Difference(
                        id=str(uuid.uuid4()),
                        type=DifferenceType.COLOR,
                        severity=sev,
                        element_name=name,
                        element_selector=selector,
                        figma_value="linear-gradient" if fig_gradient else "solid",
                        website_value="linear-gradient" if web_gradient else "solid",
                        description="Linear gradient mismatch",
                        coordinates=self._coords_from_bounds(web_bounds),
                        figma_coordinates=self._coords_from_bounds(fig_bounds),
                        website_coordinates=self._coords_from_bounds(web_bounds),
                    ))

        return diffs

    def _is_semantic_component_match(self, fig: Dict[str, Any], web: Dict[str, Any]) -> bool:
        fig_text = f"{str(fig.get('name') or '').lower()} {str(fig.get('full_path') or '').lower()}"
        web_text = f"{str(web.get('tag') or '').lower()} {' '.join([str(c).lower() for c in (web.get('classes') or [])])} {str(web.get('id') or '').lower()} {str(web.get('text') or '').lower()}"
        return self._has_semantic_component_overlap(fig_text, web_text)

    def _has_semantic_component_overlap(self, fig_text: str, web_text: str) -> bool:
        semantic = {
            "button", "btn", "card", "container", "nav", "navbar", "header", "footer",
            "input", "field", "form", "modal", "dialog", "chart", "legend", "widget", "panel",
        }
        # Roles that describe genuinely different controls. Sharing the *category*
        # "interactive control" is not correspondence: a Figma "Input" paired with a
        # website <button> reported a 53px-vs-28px height defect comparing a text field
        # to a submit button.
        conflicting_roles = (
            {"input", "field"},
            {"button", "btn"},
            {"nav", "navbar"},
            {"card"},
            {"modal", "dialog"},
            {"chart", "legend"},
        )

        fig_tokens = set(self._tokenize(fig_text))
        web_tokens = set(self._tokenize(web_text))
        if not fig_tokens or not web_tokens:
            return False

        # Token-level overlap prevents false hits like 'nav' inside 'minavg'.
        overlap = (fig_tokens & semantic) & (web_tokens & semantic)
        if not overlap:
            return False

        # Reject when each side names a different role and they never coincide.
        fig_roles = {
            frozenset(role) for role in conflicting_roles if fig_tokens & role
        }
        web_roles = {
            frozenset(role) for role in conflicting_roles if web_tokens & role
        }
        if fig_roles and web_roles and not (fig_roles & web_roles):
            return False

        return True

    def _compare_icons(self, figma_data: Dict, website_data: Dict) -> List[Difference]:
        diffs: List[Difference] = []
        fig_icons = self._extract_figma_icons(figma_data)
        web_icons = self._extract_website_icons(website_data)
        if not fig_icons and not web_icons:
            return diffs

        figma_img: Optional[Image.Image] = None
        website_img: Optional[Image.Image] = None
        figma_img = evidence_module.open_image(
            evidence_module.resolve_figma_image_path(figma_data)
        )
        website_img = evidence_module.open_image(
            evidence_module.resolve_website_image_path(website_data)
        )
        if figma_img is None or website_img is None:
            # The glyph gate needs both sides; a single image cannot verify a match.
            figma_img = None
            website_img = None

        matches, unmatched_fig, unmatched_web = self._match_icons(
            fig_icons,
            web_icons,
            figma_img=figma_img,
            website_img=website_img,
            fig_frame=self._figma_canvas_frame(figma_data, fig_icons),
            web_frame=self._website_canvas_frame(website_data, web_icons),
        )

        recovered_pairs: List[Tuple[Dict[str, Any], Dict[str, Any], float]] = []
        remaining_unmatched_web: List[Dict[str, Any]] = []
        matched_fig_icons = [fig for fig, _, _ in matches]
        for web in unmatched_web:
            recovered_fig = self._recover_figma_icon_for_unmatched_web(
                web,
                figma_data,
                web_icons,
                matched_fig_icons,
            )
            if recovered_fig is None:
                remaining_unmatched_web.append(web)
                continue
            recovered_pairs.append((recovered_fig, web, 0.66))
            matched_fig_icons.append(recovered_fig)

        if recovered_pairs:
            matches.extend(recovered_pairs)
            unmatched_web = remaining_unmatched_web
            unmatched_fig = [
                fig
                for fig in unmatched_fig
                if not any(self._same_figma_token(fig, rec_fig) for rec_fig, _, _ in recovered_pairs)
            ]

        demoted_fig_icons: List[Dict[str, Any]] = []
        demoted_web_icons: List[Dict[str, Any]] = []

        for fig, web, confidence in matches:
            if confidence < 0.62:
                continue
            fig_bounds = fig.get("bounds") or {}
            web_bounds = web.get("bounds") or {}
            fig_w = float(fig_bounds.get("width", 0) or 0)
            fig_h = float(fig_bounds.get("height", 0) or 0)
            web_w = float(web_bounds.get("width", 0) or 0)
            web_h = float(web_bounds.get("height", 0) or 0)
            selector = self._build_selector_hint(web, include_text=True)
            icon_name = fig.get("name") or "Icon"

            # Generic icon anchors are ambiguous. If size is wildly different,
            # treat as existence mismatch instead of dimension mismatch.
            if self._is_generic_fig_icon(fig) and fig_w > 0 and fig_h > 0 and web_w > 0 and web_h > 0:
                size_ratio = max(
                    max(fig_w, 1.0) / max(web_w, 1.0),
                    max(web_w, 1.0) / max(fig_w, 1.0),
                    max(fig_h, 1.0) / max(web_h, 1.0),
                    max(web_h, 1.0) / max(fig_h, 1.0),
                )
                if size_ratio >= 2.2:
                    demoted_fig_icons.append(fig)
                    demoted_web_icons.append(web)
                    continue

            if fig_w > 0 and web_w > 0:
                width_delta = abs(fig_w - web_w)
                if width_delta >= 2.0:
                    sev = SeverityLevel.WARNING if width_delta < 6 else SeverityLevel.CRITICAL
                    sev = self._adjust_severity_with_confidence(sev, confidence)
                    diffs.append(Difference(
                        id=str(uuid.uuid4()),
                        type=DifferenceType.DIMENSION,
                        severity=sev,
                        element_name=f"Icon: {icon_name}",
                        element_selector=selector,
                        figma_value=f"{fig_w:.1f}px",
                        website_value=f"{web_w:.1f}px",
                        delta=f"{width_delta:.1f}px",
                        description="Icon width mismatch",
                        coordinates=self._coords_from_bounds(web_bounds),
                        figma_coordinates=self._coords_from_bounds(fig_bounds),
                        website_coordinates=self._coords_from_bounds(web_bounds),
                    ))

            if fig_h > 0 and web_h > 0:
                height_delta = abs(fig_h - web_h)
                if height_delta >= 2.0:
                    sev = SeverityLevel.WARNING if height_delta < 6 else SeverityLevel.CRITICAL
                    sev = self._adjust_severity_with_confidence(sev, confidence)
                    diffs.append(Difference(
                        id=str(uuid.uuid4()),
                        type=DifferenceType.DIMENSION,
                        severity=sev,
                        element_name=f"Icon: {icon_name}",
                        element_selector=selector,
                        figma_value=f"{fig_h:.1f}px",
                        website_value=f"{web_h:.1f}px",
                        delta=f"{height_delta:.1f}px",
                        description="Icon height mismatch",
                        coordinates=self._coords_from_bounds(web_bounds),
                        figma_coordinates=self._coords_from_bounds(fig_bounds),
                        website_coordinates=self._coords_from_bounds(web_bounds),
                    ))

            fig_color = self._extract_primary_color(fig.get("fills") or []) or self._extract_stroke_color(fig.get("strokes") or [])
            web_styles = web.get("styles") or {}
            web_color = web_styles.get("stroke") or web_styles.get("color") or web_styles.get("fill")
            color_delta = self._color_delta(fig_color, web_color)
            if color_delta is not None and color_delta >= 0.12:
                sev = self._adjust_severity_with_confidence(SeverityLevel.WARNING, confidence)
                diffs.append(Difference(
                    id=str(uuid.uuid4()),
                    type=DifferenceType.COLOR,
                    severity=sev,
                    element_name=f"Icon: {icon_name}",
                    element_selector=selector,
                    figma_value=fig_color,
                    website_value=web_color,
                    delta=f"{color_delta * 100:.1f}%",
                    description="Icon color mismatch",
                    coordinates=self._coords_from_bounds(web_bounds),
                    figma_coordinates=self._coords_from_bounds(fig_bounds),
                    website_coordinates=self._coords_from_bounds(web_bounds),
                ))

            if figma_img is not None and website_img is not None:
                glyph_similarity = self._icon_glyph_similarity(figma_img, fig_bounds, website_img, web_bounds)
                if glyph_similarity is not None:
                    selected_tag = str(web.get("tag") or "").lower()
                    mismatch_threshold = 0.74 if selected_tag == "img" else 0.68
                    if glyph_similarity < mismatch_threshold:
                        sev = self._adjust_severity_with_confidence(SeverityLevel.WARNING, confidence)
                        diffs.append(Difference(
                            id=str(uuid.uuid4()),
                            type=DifferenceType.VISUAL,
                            severity=sev,
                            element_name=f"Icon: {icon_name}",
                            element_selector=selector,
                            figma_value="glyph shape",
                            website_value="glyph shape",
                            delta=f"{(1.0 - glyph_similarity) * 100:.1f}%",
                            description="Icon glyph mismatch",
                            coordinates=self._coords_from_bounds(web_bounds),
                            figma_coordinates=self._coords_from_bounds(fig_bounds),
                            website_coordinates=self._coords_from_bounds(web_bounds),
                        ))

        if demoted_fig_icons:
            unmatched_fig.extend(demoted_fig_icons)
        if demoted_web_icons:
            unmatched_web.extend(demoted_web_icons)

        matched_fig_icons = [
            fig for fig, _, _ in matches
            if not any(self._same_figma_token(fig, demoted) for demoted in demoted_fig_icons)
        ]
        for fig in unmatched_fig:
            if not self._should_report_missing_icon(fig, matched_fig_icons):
                continue
            if self._is_near_duplicate_icon_candidate(fig, matched_fig_icons):
                # Ignore only true near-overlap duplicates, not semantic siblings.
                continue
            fig_bounds = fig.get("bounds") or {}
            diffs.append(Difference(
                id=str(uuid.uuid4()),
                type=DifferenceType.MISSING_ELEMENT,
                severity=SeverityLevel.WARNING,
                element_name=f"Icon: {fig.get('name') or 'icon'}",
                element_selector="svg/icon",
                figma_value="present",
                website_value="missing",
                description="Icon present in Figma but not found on website",
                coordinates=self._coords_from_bounds(fig_bounds),
                figma_coordinates=self._coords_from_bounds(fig_bounds),
            ))

        for web in unmatched_web:
            web_bounds = web.get("bounds") or {}
            anchored_fig = self._find_figma_anchor_for_unmatched_web_icon(web, figma_data, fig_icons, web_icons)
            if anchored_fig is not None:
                fig_bounds = anchored_fig.get("bounds") or {}
                diffs.append(Difference(
                    id=str(uuid.uuid4()),
                    type=DifferenceType.VISUAL,
                    severity=SeverityLevel.WARNING,
                    element_name=f"Icon: {anchored_fig.get('name') or 'icon'}",
                    element_selector=self._build_selector_hint(web, include_text=True),
                    figma_value="icon present",
                    website_value="icon present",
                    description="Icon matched by position but asset/glyph appears different",
                    coordinates=self._coords_from_bounds(web_bounds),
                    figma_coordinates=self._coords_from_bounds(fig_bounds),
                    website_coordinates=self._coords_from_bounds(web_bounds),
                ))
                continue

            diffs.append(Difference(
                id=str(uuid.uuid4()),
                type=DifferenceType.EXTRA_ELEMENT,
                severity=SeverityLevel.WARNING,
                element_name=f"Icon: {web.get('tag') or 'icon'}",
                element_selector=self._build_selector_hint(web, include_text=True),
                figma_value="missing",
                website_value="present",
                description="Icon present on website but not found in Figma",
                coordinates=self._coords_from_bounds(web_bounds),
                website_coordinates=self._coords_from_bounds(web_bounds),
            ))

        return diffs

    def _find_figma_anchor_for_unmatched_web_icon(
        self,
        web_icon: Dict[str, Any],
        figma_data: Dict[str, Any],
        extracted_fig_icons: List[Dict[str, Any]],
        all_web_icons: List[Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        selected_bounds = figma_data.get("selected_node_bounds") or {}
        candidates: List[Dict[str, Any]] = list(extracted_fig_icons)

        for token in figma_data.get("design_tokens", []):
            node_type = str(token.get("type") or "").upper()
            if node_type not in {
                "VECTOR",
                "BOOLEAN_OPERATION",
                "ELLIPSE",
                "STAR",
                "LINE",
                "INSTANCE",
                "COMPONENT",
                "FRAME",
                "GROUP",
            }:
                continue
            bounds = token.get("bounds") or {}
            w = float(bounds.get("width", 0) or 0)
            h = float(bounds.get("height", 0) or 0)
            if w < 6 or h < 6 or w > 80 or h > 80:
                continue
            if selected_bounds and not self._is_inside_container(bounds, selected_bounds, padding=24.0):
                continue
            if any(self._same_figma_token(token, existing) for existing in candidates):
                continue
            candidates.append(token)

        if not candidates:
            return None

        fig_frame = selected_bounds if selected_bounds else self._derive_canvas_frame(candidates)
        web_frame = self._derive_canvas_frame(all_web_icons)
        web_bounds = web_icon.get("bounds") or {}
        web_w = float(web_bounds.get("width", 0) or 0)
        web_h = float(web_bounds.get("height", 0) or 0)
        if web_w <= 0 or web_h <= 0:
            return None
        web_norm = self._normalize_bounds_in_frame(web_bounds, web_frame)

        best: Optional[Dict[str, Any]] = None
        best_score = 0.0
        for fig in candidates:
            fig_bounds = fig.get("bounds") or {}
            fig_w = float(fig_bounds.get("width", 0) or 0)
            fig_h = float(fig_bounds.get("height", 0) or 0)
            if fig_w <= 0 or fig_h <= 0:
                continue
            fig_norm = self._normalize_bounds_in_frame(fig_bounds, fig_frame)
            pos_delta = abs(fig_norm["x"] - web_norm["x"]) + abs(fig_norm["y"] - web_norm["y"])
            size_ratio = max(
                max(fig_w, 1.0) / max(web_w, 1.0),
                max(web_w, 1.0) / max(fig_w, 1.0),
                max(fig_h, 1.0) / max(web_h, 1.0),
                max(web_h, 1.0) / max(fig_h, 1.0),
            )
            if pos_delta > 0.20 or size_ratio > 3.2:
                continue
            score = (1.0 - min(pos_delta / 0.20, 1.0)) * 0.7 + (1.0 - min((size_ratio - 1.0) / 2.2, 1.0)) * 0.3
            if score > best_score:
                best_score = score
                best = fig

        return best if best_score >= 0.52 else None

    def _same_figma_token(self, a: Dict[str, Any], b: Dict[str, Any]) -> bool:
        ab = a.get("bounds") or {}
        bb = b.get("bounds") or {}
        ax = float(ab.get("x", 0) or 0)
        ay = float(ab.get("y", 0) or 0)
        aw = float(ab.get("width", 0) or 0)
        ah = float(ab.get("height", 0) or 0)
        bx = float(bb.get("x", 0) or 0)
        by = float(bb.get("y", 0) or 0)
        bw = float(bb.get("width", 0) or 0)
        bh = float(bb.get("height", 0) or 0)
        if abs(ax - bx) > 1.0 or abs(ay - by) > 1.0 or abs(aw - bw) > 1.0 or abs(ah - bh) > 1.0:
            return False
        return str(a.get("name") or "").strip().lower() == str(b.get("name") or "").strip().lower()

    def _recover_figma_icon_for_unmatched_web(
        self,
        web_icon: Dict[str, Any],
        figma_data: Dict[str, Any],
        web_icons: List[Dict[str, Any]],
        matched_fig_icons: List[Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        selected_bounds = figma_data.get("selected_node_bounds") or {}
        fig_candidates: List[Dict[str, Any]] = []
        for token in figma_data.get("design_tokens", []):
            node_type = str(token.get("type") or "").upper()
            if node_type not in {
                "VECTOR",
                "BOOLEAN_OPERATION",
                "ELLIPSE",
                "STAR",
                "LINE",
                "INSTANCE",
                "COMPONENT",
                "FRAME",
                "GROUP",
            }:
                continue
            bounds = token.get("bounds") or {}
            w = float(bounds.get("width", 0) or 0)
            h = float(bounds.get("height", 0) or 0)
            if w < 8 or h < 8 or w > 64 or h > 64:
                continue
            if selected_bounds and not self._is_inside_container(bounds, selected_bounds, padding=24.0):
                continue
            if any(self._same_figma_token(token, m) for m in matched_fig_icons):
                continue
            text = self._fig_icon_text(token)
            if not any(k in text for k in ["icon", "icons", "logo", "mark", "nav", "menu", "brand"]):
                continue
            fig_candidates.append(token)

        if not fig_candidates:
            return None

        fig_frame = selected_bounds if selected_bounds else self._derive_canvas_frame(fig_candidates)
        web_frame = self._derive_canvas_frame(web_icons)
        web_bounds = web_icon.get("bounds") or {}
        web_norm = self._normalize_bounds_in_frame(web_bounds, web_frame)
        web_w = float(web_bounds.get("width", 0) or 0)
        web_h = float(web_bounds.get("height", 0) or 0)
        if web_w <= 0 or web_h <= 0:
            return None

        best: Optional[Dict[str, Any]] = None
        best_score = 0.0
        for fig in fig_candidates:
            fig_bounds = fig.get("bounds") or {}
            fig_w = float(fig_bounds.get("width", 0) or 0)
            fig_h = float(fig_bounds.get("height", 0) or 0)
            if fig_w <= 0 or fig_h <= 0:
                continue
            fig_norm = self._normalize_bounds_in_frame(fig_bounds, fig_frame)
            pos_delta = abs(fig_norm["x"] - web_norm["x"]) + abs(fig_norm["y"] - web_norm["y"])
            size_ratio = max(
                max(fig_w, 1.0) / max(web_w, 1.0),
                max(web_w, 1.0) / max(fig_w, 1.0),
                max(fig_h, 1.0) / max(web_h, 1.0),
                max(web_h, 1.0) / max(fig_h, 1.0),
            )
            if pos_delta > 0.14 or size_ratio > 2.8:
                continue
            score = (1.0 - min(pos_delta / 0.14, 1.0)) * 0.65 + (1.0 - min((size_ratio - 1.0) / 1.8, 1.0)) * 0.35
            if score > best_score:
                best_score = score
                best = fig

        return best if best_score >= 0.60 else None

    def _extract_figma_icons(self, figma_data: Dict) -> List[Dict[str, Any]]:
        icons: List[Dict[str, Any]] = []
        selected_bounds = figma_data.get("selected_node_bounds") or {}
        tokens = figma_data.get("design_tokens", [])
        descendants = self._build_descendant_index(tokens)
        for token in tokens:
            icon_text = self._fig_icon_text(token)
            strong_keyword_hit = any(k in icon_text for k in ["eye", "visibility", "show", "hide", "password", "lock"])
            node_type = str(token.get("type") or "").upper()
            bounds = token.get("bounds") or {}
            width = float(bounds.get("width", 0) or 0)
            height = float(bounds.get("height", 0) or 0)
            if width <= 0 or height <= 0 or width > 48 or height > 48:
                continue
            if selected_bounds and not self._is_inside_container(bounds, selected_bounds, padding=24.0):
                continue
            keywords = ["icon", "icons", "logo", "mark", "eye", "visibility", "show", "hide", "password", "lock"]
            keyword_hit = any(k in icon_text for k in keywords)
            type_hit = node_type in {
                "VECTOR",
                "BOOLEAN_OPERATION",
                "ELLIPSE",
                "STAR",
                "LINE",
                "INSTANCE",
                "COMPONENT",
                "FRAME",
                "GROUP",
            }
            if not type_hit:
                continue

            # Primitive icon parts are allowed when they are clearly in an icon path/label.
            if node_type in {"VECTOR", "BOOLEAN_OPERATION", "ELLIPSE", "STAR", "LINE"}:
                icon_path_hit = any(k in icon_text for k in ["icon", "icons", "logo", "mark"])
                if not (strong_keyword_hit or icon_path_hit):
                    continue

            # Naming is a convention, not a guarantee. A logo drawn as
            # "Frame 26 > Group > Vector*" is an icon by construction even though
            # nothing in its name says so; requiring the keyword made the design's
            # logo invisible and the implementation's <img> looked like an extra icon.
            if keyword_hit:
                token = dict(token)
                token["_icon_evidence"] = "name"
                icons.append(token)
            elif self._is_icon_like_by_structure(token, descendants):
                token = dict(token)
                token["_icon_evidence"] = "structure"
                icons.append(token)

        icons = self._dedupe_figma_icon_candidates(icons)
        return icons[:200]

    # Node types that can appear inside pure vector artwork.
    _VECTOR_SUBTREE_TYPES = frozenset({
        "VECTOR", "BOOLEAN_OPERATION", "ELLIPSE", "STAR", "LINE", "RECTANGLE",
        "POLYGON", "GROUP", "FRAME", "INSTANCE", "COMPONENT",
    })
    _VECTOR_PRIMITIVE_TYPES = frozenset({
        "VECTOR", "BOOLEAN_OPERATION", "ELLIPSE", "STAR", "LINE", "POLYGON",
    })

    def _build_descendant_index(
        self, tokens: List[Dict[str, Any]]
    ) -> Dict[str, List[Dict[str, Any]]]:
        """Map each token's ``full_path`` to the tokens nested beneath it.

        ``design_tokens`` is a flattened tree, so structure has to be recovered from
        the " > "-joined paths.
        """
        index: Dict[str, List[Dict[str, Any]]] = {}
        paths: List[Tuple[str, Dict[str, Any]]] = []
        for token in tokens:
            path = str(token.get("full_path") or "")
            if path:
                paths.append((path, token))

        for path, _token in paths:
            prefix = f"{path} > "
            index[path] = [child for child_path, child in paths if child_path.startswith(prefix)]
        return index

    def _is_icon_like_by_structure(
        self, token: Dict[str, Any], descendants: Dict[str, List[Dict[str, Any]]]
    ) -> bool:
        """True when a small container holds nothing but vector artwork.

        Structural evidence rather than naming: small, roughly square, contains at
        least one vector primitive, and contains no text. That is what an icon *is*,
        whatever the layer happens to be called.
        """
        if str(token.get("type") or "").upper() not in {"FRAME", "GROUP", "INSTANCE", "COMPONENT"}:
            return False

        box = Box.from_bounds(token.get("bounds"))
        if box is None or max(box.width, box.height) > 48:
            return False
        # Icons are roughly square; a 32x4 divider is not one.
        if max(box.width, box.height) / max(min(box.width, box.height), 1.0) > 2.5:
            return False

        children = descendants.get(str(token.get("full_path") or ""), [])
        if not children:
            return False

        saw_primitive = False
        for child in children:
            child_type = str(child.get("type") or "").upper()
            if child_type == "TEXT":
                return False
            if child_type not in self._VECTOR_SUBTREE_TYPES:
                return False
            if child_type in self._VECTOR_PRIMITIVE_TYPES:
                saw_primitive = True

        return saw_primitive


    def _is_strong_icon_keyword(self, token: Dict[str, Any]) -> bool:
        return bool(self._icon_keywords_from_fig(token))

    def _should_report_missing_icon(self, token: Dict[str, Any], matched_fig_icons: List[Dict[str, Any]]) -> bool:
        if self._is_strong_icon_keyword(token):
            return True

        bounds = token.get("bounds") or {}
        w = float(bounds.get("width", 0) or 0)
        h = float(bounds.get("height", 0) or 0)
        if w < 10 or h < 10 or w > 40 or h > 40:
            return False

        # Generic icons are only reported as missing when they are near a matched icon
        # (reduces noise from random decorative/vector atoms across the screen).
        cx = float(bounds.get("x", 0) or 0) + (w / 2.0)
        cy = float(bounds.get("y", 0) or 0) + (h / 2.0)
        for matched in matched_fig_icons:
            mb = matched.get("bounds") or {}
            mw = float(mb.get("width", 0) or 0)
            mh = float(mb.get("height", 0) or 0)
            if mw <= 0 or mh <= 0:
                continue
            mcx = float(mb.get("x", 0) or 0) + (mw / 2.0)
            mcy = float(mb.get("y", 0) or 0) + (mh / 2.0)
            dx = abs(cx - mcx)
            dy = abs(cy - mcy)
            if dx <= 140 and dy <= 48:
                return True

        return False

    def _is_near_duplicate_icon_candidate(self, token: Dict[str, Any], matched_fig_icons: List[Dict[str, Any]]) -> bool:
        bounds = token.get("bounds") or {}
        w = float(bounds.get("width", 0) or 0)
        h = float(bounds.get("height", 0) or 0)
        if w <= 0 or h <= 0:
            return False

        cx = float(bounds.get("x", 0) or 0) + (w / 2.0)
        cy = float(bounds.get("y", 0) or 0) + (h / 2.0)
        for matched in matched_fig_icons:
            mb = matched.get("bounds") or {}
            mw = float(mb.get("width", 0) or 0)
            mh = float(mb.get("height", 0) or 0)
            if mw <= 0 or mh <= 0:
                continue
            mcx = float(mb.get("x", 0) or 0) + (mw / 2.0)
            mcy = float(mb.get("y", 0) or 0) + (mh / 2.0)
            dx = abs(cx - mcx)
            dy = abs(cy - mcy)
            size_ratio = max(max(w, 1.0) / max(mw, 1.0), max(mw, 1.0) / max(w, 1.0), max(h, 1.0) / max(mh, 1.0), max(mh, 1.0) / max(h, 1.0))
            if dx <= 18 and dy <= 18 and size_ratio <= 1.25:
                return True

        return False

    def _icon_keywords_from_fig(self, token: Dict[str, Any]) -> set:
        text = self._fig_icon_text(token)
        strong = {"eye", "visibility", "password", "show", "hide", "lock"}
        return {k for k in strong if k in text}

    def _is_generic_fig_icon(self, token: Dict[str, Any]) -> bool:
        name = str(token.get("name") or "").strip().lower()
        if not name:
            return True
        generic = {"icon", "icons", "vector", "group", "frame", "instance", "component"}
        if name in generic:
            return True
        return bool(re.fullmatch(r"(vector|group|frame|instance|component)\s*\d*", name))

    def _icon_glyph_similarity(
        self,
        figma_img: Image.Image,
        fig_bounds: Dict[str, Any],
        website_img: Image.Image,
        web_bounds: Dict[str, Any],
    ) -> Optional[float]:
        """Compare two icon glyphs by perceptual signature.

        ``fig_bounds`` are Figma canvas units and ``web_bounds`` are CSS pixels, so
        both must be registered into their image spaces first. Cropping the raw
        values -- as this did previously -- reads pixels from the wrong place
        entirely once a frame origin or a devicePixelRatio is non-trivial, which
        made this gate's verdicts arbitrary.
        """
        fig_box = self._figma_image_box(fig_bounds)
        web_box = self._website_image_box(web_bounds)
        if fig_box is None or web_box is None:
            return None

        fig_hash = self._icon_hash_signature(figma_img, fig_box)
        web_hash = self._icon_hash_signature(website_img, web_box)
        if fig_hash is None or web_hash is None:
            return None

        def _bit_similarity(a: List[int], b: List[int]) -> float:
            if not a or not b or len(a) != len(b):
                return 0.0
            same = sum(1 for i in range(len(a)) if a[i] == b[i])
            return same / float(len(a))

        tone_sim = _bit_similarity(fig_hash.get("tone", []), web_hash.get("tone", []))
        edge_sim = _bit_similarity(fig_hash.get("edge", []), web_hash.get("edge", []))
        return (tone_sim * 0.35) + (edge_sim * 0.65)

    def _icon_hash_signature(self, img: Image.Image, box: Box) -> Optional[Dict[str, List[int]]]:
        """Tone and edge bit signatures for a box already in IMAGE space."""
        if box.width < 4 or box.height < 4:
            return None

        img_w, img_h = img.size
        if img_w <= 0 or img_h <= 0:
            return None

        clipped, _retained = box.clipped_to(img_w, img_h)
        if clipped is None or clipped.width < 1 or clipped.height < 1:
            return None

        left = int(round(clipped.x))
        top = int(round(clipped.y))
        right = max(left + 1, int(round(clipped.right)))
        bottom = max(top + 1, int(round(clipped.bottom)))

        crop = img.crop((left, top, right, bottom)).convert("L")
        tone = crop.resize((8, 8), Image.Resampling.BILINEAR)
        tone_pixels = list(tone.getdata())
        if not tone_pixels:
            return None
        tone_mean = sum(tone_pixels) / float(len(tone_pixels))
        tone_bits = [1 if px >= tone_mean else 0 for px in tone_pixels]

        edge = crop.filter(ImageFilter.FIND_EDGES).resize((8, 8), Image.Resampling.BILINEAR)
        edge_pixels = list(edge.getdata())
        if not edge_pixels:
            return None
        edge_mean = sum(edge_pixels) / float(len(edge_pixels))
        edge_bits = [1 if px >= edge_mean else 0 for px in edge_pixels]

        return {
            "tone": tone_bits,
            "edge": edge_bits,
        }

    def _fig_icon_text(self, token: Dict[str, Any]) -> str:
        props = token.get("component_properties") or {}
        prop_text = " ".join([f"{k} {v}" for k, v in props.items()]) if isinstance(props, dict) else ""
        return f"{str(token.get('name') or '').lower()} {str(token.get('full_path') or '').lower()} {prop_text.lower()}"

    def _is_same_icon_subtree(self, a: Dict[str, Any], b: Dict[str, Any]) -> bool:
        """True when one layer is nested inside the other's path.

        Figma icons are usually a small container wrapping groups of vectors. Every
        level is a candidate, but they are all the *same* icon, so only the outermost
        should survive — otherwise inner layers look like icons the implementation
        lacks.
        """
        pa = str(a.get("full_path") or "")
        pb = str(b.get("full_path") or "")
        if not pa or not pb:
            return False
        return pa.startswith(f"{pb} > ") or pb.startswith(f"{pa} > ")

    def _icon_candidate_priority(self, token: Dict[str, Any]) -> float:
        node_type = str(token.get("type") or "").upper()
        text = self._fig_icon_text(token)
        name = str(token.get("name") or "").strip().lower()

        score = 0.0
        if any(k in text for k in ["eye", "visibility", "password", "show", "hide", "lock"]):
            score += 2.0
        if node_type in {"INSTANCE", "COMPONENT"}:
            score += 1.2
        elif node_type in {"FRAME", "GROUP"}:
            score += 0.5
        elif node_type in {"VECTOR", "BOOLEAN_OPERATION", "ELLIPSE", "STAR", "LINE"}:
            score -= 0.8

        if name in {"vector", "line", "ellipse", "blank", "path"}:
            score -= 0.6

        bounds = token.get("bounds") or {}
        area = float(bounds.get("width", 0) or 0) * float(bounds.get("height", 0) or 0)
        score += min(area / 1000.0, 0.6)
        return score

    def _dedupe_figma_icon_candidates(self, icons: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if not icons:
            return []

        # Name evidence first, then outermost. A layer the designer named "ICONS" IS
        # the icon; a structurally-detected ancestor of it is often a padded hit-area
        # whose 20x20 box is not the icon's 16x16 size — keeping the wrapper instead
        # produced a phantom "icon size mismatch" against a correct implementation.
        # Within equal evidence, the outermost layer wins so nested groups and vectors
        # collapse into the single icon they belong to.
        ordered = sorted(
            icons,
            key=lambda t: (
                0 if t.get("_icon_evidence") == "name" else 1,
                str(t.get("full_path") or "").count(" > "),
                -self._icon_candidate_priority(t),
            ),
        )
        kept: List[Dict[str, Any]] = []

        for candidate in ordered:
            cb = candidate.get("bounds") or {}
            cx = float(cb.get("x", 0) or 0) + (float(cb.get("width", 0) or 0) / 2.0)
            cy = float(cb.get("y", 0) or 0) + (float(cb.get("height", 0) or 0) / 2.0)
            cw = float(cb.get("width", 0) or 0)
            ch = float(cb.get("height", 0) or 0)
            if cw <= 0 or ch <= 0:
                continue

            duplicate = False
            for existing in kept:
                # Nested layers of one icon are the same icon. A logo authored as
                # "Frame 26 > Group > Vector*" yields a 32x32 frame and a 14x19 group
                # whose IoU is only ~0.26 — under the threshold — so the inner Group
                # survived dedupe, found no counterpart of its own, and was reported
                # as a missing icon while the outer frame matched correctly.
                if self._is_same_icon_subtree(candidate, existing):
                    duplicate = True
                    break

                eb = existing.get("bounds") or {}
                ex = float(eb.get("x", 0) or 0)
                ey = float(eb.get("y", 0) or 0)
                ew = float(eb.get("width", 0) or 0)
                eh = float(eb.get("height", 0) or 0)
                if ew <= 0 or eh <= 0:
                    continue

                ecx = ex + (ew / 2.0)
                ecy = ey + (eh / 2.0)
                center_dist = abs(cx - ecx) + abs(cy - ecy)
                if center_dist > 5.0:
                    continue

                overlap_w = max(0.0, min(float(cb.get("x", 0) or 0) + cw, ex + ew) - max(float(cb.get("x", 0) or 0), ex))
                overlap_h = max(0.0, min(float(cb.get("y", 0) or 0) + ch, ey + eh) - max(float(cb.get("y", 0) or 0), ey))
                inter = overlap_w * overlap_h
                union = (cw * ch) + (ew * eh) - inter
                iou = (inter / union) if union > 0 else 0.0

                if iou >= 0.55:
                    duplicate = True
                    break

            if not duplicate:
                kept.append(candidate)

        return kept

    def _is_inside_container(self, bounds: Dict[str, Any], container: Dict[str, Any], padding: float = 0.0) -> bool:
        bx = float(bounds.get("x", 0) or 0)
        by = float(bounds.get("y", 0) or 0)
        bw = float(bounds.get("width", 0) or 0)
        bh = float(bounds.get("height", 0) or 0)
        cx = float(container.get("x", 0) or 0)
        cy = float(container.get("y", 0) or 0)
        cw = float(container.get("width", 0) or 0)
        ch = float(container.get("height", 0) or 0)
        if bw <= 0 or bh <= 0 or cw <= 0 or ch <= 0:
            return True

        center_x = bx + (bw / 2.0)
        center_y = by + (bh / 2.0)
        return (
            center_x >= (cx - padding)
            and center_x <= (cx + cw + padding)
            and center_y >= (cy - padding)
            and center_y <= (cy + ch + padding)
        )

    def _extract_website_icons(self, website_data: Dict) -> List[Dict[str, Any]]:
        root = website_data.get("dom_structure") or {}
        icons: List[Dict[str, Any]] = []

        def walk(node: Dict[str, Any]):
            if not isinstance(node, dict):
                return
            tag = str(node.get("tagName") or "").lower()
            classes = [str(c).lower() for c in (node.get("classes") or [])]
            class_text = " ".join(classes)
            bounds = node.get("bounds") or {}
            width = float(bounds.get("width", 0) or 0)
            height = float(bounds.get("height", 0) or 0)
            if width > 0 and height > 0 and width <= 56 and height <= 56:
                if tag in {"svg", "img", "i"} or any(k in class_text for k in ["icon", "lucide", "eye"]):
                    icons.append({
                        "tag": tag,
                        "classes": node.get("classes") or [],
                        "id": node.get("id"),
                        "aria_label": node.get("ariaLabel"),
                        "title": node.get("title"),
                        "text": node.get("textContent") or "",
                        "bounds": bounds,
                        "styles": node.get("styles") or {},
                    })
            for child in node.get("children") or []:
                walk(child)

        walk(root)
        return icons[:260]

    def _match_icons(
        self,
        fig_icons: List[Dict[str, Any]],
        web_icons: List[Dict[str, Any]],
        figma_img: Optional[Image.Image] = None,
        website_img: Optional[Image.Image] = None,
        fig_frame: Optional[Dict[str, float]] = None,
        web_frame: Optional[Dict[str, float]] = None,
    ) -> Tuple[List[Tuple[Dict[str, Any], Dict[str, Any], float]], List[Dict[str, Any]], List[Dict[str, Any]]]:
        matches: List[Tuple[Dict[str, Any], Dict[str, Any], float]] = []
        unmatched_fig: List[Dict[str, Any]] = []
        used_web = set()

        # Frames must describe each side's coordinate space, not the extent of the
        # icons found. Deriving them from icon bounding boxes made positions
        # incomparable: 19 Figma icons spread over the whole design produce a very
        # different frame from 2 website icons, so a shared icon normalized to
        # different relative positions and never matched.
        if fig_frame is None:
            fig_frame = self._derive_canvas_frame(fig_icons)
        if web_frame is None:
            web_frame = self._derive_canvas_frame(web_icons)

        ordered_fig_icons = sorted(
            fig_icons,
            key=lambda token: (
                -1 if any(k in self._fig_icon_text(token) for k in ["eye", "visibility", "password", "show", "hide", "lock"]) else 0,
                -float(((token.get("bounds") or {}).get("width", 0) or 0) * ((token.get("bounds") or {}).get("height", 0) or 0)),
                float((token.get("bounds") or {}).get("y", 0) or 0),
                float((token.get("bounds") or {}).get("x", 0) or 0),
            ),
        )

        for fig in ordered_fig_icons:
            fig_text = self._fig_icon_text(fig)
            strong_keyword = any(k in fig_text for k in ["eye", "visibility", "password", "show", "hide", "lock"])
            generic_icon = self._is_generic_fig_icon(fig)
            fig_norm = self._normalize_bounds_in_frame(fig.get("bounds") or {}, fig_frame)
            fig_bounds = fig.get("bounds") or {}
            fig_w_raw = float(fig_bounds.get("width", 0) or 0)
            fig_h_raw = float(fig_bounds.get("height", 0) or 0)
            best_idx = None
            best_score = 0.0

            for idx, web in enumerate(web_icons):
                if idx in used_web:
                    continue
                web_desc = f"{web.get('tag', '')} {' '.join(web.get('classes') or [])} {web.get('id') or ''} {web.get('aria_label') or ''} {web.get('title') or ''} {web.get('text') or ''}".lower()
                key_bonus = 1.0 if any(k in fig_text and k in web_desc for k in ["eye", "icon", "lock", "password", "show", "hide", "visibility"]) else 0.45
                web_norm = self._normalize_bounds_in_frame(web.get("bounds") or {}, web_frame)
                size_delta = abs(fig_norm["width"] - web_norm["width"]) + abs(fig_norm["height"] - web_norm["height"])
                pos_delta = abs(fig_norm["x"] - web_norm["x"]) + abs(fig_norm["y"] - web_norm["y"])

                # Hard positional gate: prevents cross-region icon hijacking.
                if pos_delta > 0.45:
                    continue
                if generic_icon and pos_delta > 0.30:
                    continue

                size_score = max(0.0, 1.0 - (size_delta * 2.0))
                pos_score = max(0.0, 1.0 - (pos_delta * 1.8))
                type_bonus = 0.06 if str(fig.get("type") or "").upper() in {"INSTANCE", "COMPONENT"} else -0.04
                score = (key_bonus * 0.4) + (size_score * 0.35) + (pos_score * 0.25) + type_bonus

                if score > best_score:
                    best_score = score
                    best_idx = idx

            threshold = 0.50 if strong_keyword else 0.60
            if best_idx is not None and best_score >= threshold:
                selected = web_icons[best_idx]
                selected_bounds = selected.get("bounds") or {}
                web_w_raw = float(selected_bounds.get("width", 0) or 0)
                web_h_raw = float(selected_bounds.get("height", 0) or 0)
                size_ratio = max(
                    max(fig_w_raw, 1.0) / max(web_w_raw, 1.0),
                    max(web_w_raw, 1.0) / max(fig_w_raw, 1.0),
                    max(fig_h_raw, 1.0) / max(web_h_raw, 1.0),
                    max(web_h_raw, 1.0) / max(fig_h_raw, 1.0),
                )
                selected_norm = self._normalize_bounds_in_frame(selected_bounds, web_frame)
                final_pos_delta = abs(fig_norm["x"] - selected_norm["x"]) + abs(fig_norm["y"] - selected_norm["y"])

                # Generic icon names are very ambiguous; keep strict to avoid wrong anchors.
                if generic_icon and (best_score < 0.68 or size_ratio > 2.2 or final_pos_delta > 0.28):
                    unmatched_fig.append(fig)
                    continue

                if generic_icon and figma_img is not None and website_img is not None:
                    glyph_similarity = self._icon_glyph_similarity(figma_img, fig_bounds, website_img, selected_bounds)
                    selected_tag = str(selected.get("tag") or "").lower()
                    min_similarity = 0.62 if selected_tag == "img" else 0.52
                    close_spatial_anchor = final_pos_delta <= 0.10 and size_ratio <= 2.2
                    if glyph_similarity is None:
                        if not close_spatial_anchor:
                            unmatched_fig.append(fig)
                            continue
                    elif glyph_similarity < min_similarity:
                        # If icon is spatially anchored to same slot, keep match and let
                        # downstream icon-glyph mismatch reporting handle the visual delta.
                        if not close_spatial_anchor:
                            unmatched_fig.append(fig)
                            continue

                used_web.add(best_idx)
                matches.append((fig, selected, best_score))
            else:
                unmatched_fig.append(fig)

        unmatched_web = [web_icons[idx] for idx in range(len(web_icons)) if idx not in used_web]
        return matches, unmatched_fig, unmatched_web

    def _extract_figma_component_blocks(self, figma_data: Dict) -> List[Dict[str, Any]]:
        components: List[Dict[str, Any]] = []
        selected_bounds = figma_data.get("selected_node_bounds") or {}
        semantic_tokens = {"button", "btn", "card", "container", "navbar", "nav", "header", "footer", "input", "form", "chart", "legend", "widget", "panel"}
        for token in figma_data.get("design_tokens", []):
            name = (token.get("name") or "").lower()
            full_path = (token.get("full_path") or "").lower()
            node_type = (token.get("type") or "").lower()
            if any(k in name for k in ["button", "btn", "card", "container", "navbar", "nav", "header", "footer"]) or node_type in {"frame", "component", "instance", "group"}:
                bounds = token.get("bounds") or {}
                if bounds.get("width", 0) and bounds.get("height", 0):
                    if selected_bounds and not self._is_inside_container(bounds, selected_bounds, padding=24.0):
                        continue
                    # The exported frame is the canvas, not a component inside it.
                    # Left in, it gets paired with whatever page-level element is
                    # nearest (a <main>, say) and their heights differ by the site's
                    # chrome — reported as a component defect that describes nothing.
                    if self._is_exported_frame(bounds, selected_bounds):
                        continue
                    if self._is_icon_like_figma_component_candidate(token):
                        continue

                    width = float(bounds.get("width", 0) or 0)
                    height = float(bounds.get("height", 0) or 0)
                    generic_name = bool(re.fullmatch(r"(frame|group|instance|component)\s*\d*", name.strip()))
                    semantic_hit = any(token_word in f"{name} {full_path}" for token_word in semantic_tokens)

                    # Tiny generic frames should never be treated as major components.
                    if generic_name and max(width, height) <= 40:
                        continue

                    # Prevent tiny/generic Figma frames (icons/atoms) from entering component matcher.
                    if max(width, height) <= 64 and generic_name and not semantic_hit:
                        continue
                    if generic_name and not semantic_hit and width < 120 and height < 56:
                        continue

                    components.append(token)
        return components[:500]

    def _is_exported_frame(self, bounds: Dict[str, Any], selected_bounds: Dict[str, Any]) -> bool:
        """True when these bounds are (essentially) the exported frame itself."""
        frame = Box.from_bounds(selected_bounds)
        box = Box.from_bounds(bounds)
        if frame is None or box is None or frame.area <= 0:
            return False
        return box.iou(frame) >= 0.97

    def _extract_website_component_blocks(self, website_data: Dict) -> List[Dict[str, Any]]:
        root = website_data.get("dom_structure") or {}
        out: List[Dict[str, Any]] = []
        svg_like_tags = {"svg", "path", "circle", "rect", "line", "polyline", "polygon", "g", "text", "tspan"}

        def walk(node: Dict[str, Any]):
            if not isinstance(node, dict):
                return
            tag = (node.get("tagName") or "").lower()
            classes = " ".join(node.get("classes") or []).lower()
            node_id = (node.get("id") or "").lower()
            text = (node.get("textContent") or "").lower()
            bounds = node.get("bounds") or {}
            if bounds.get("width", 0) and bounds.get("height", 0):
                if tag in {"button", "nav", "header", "footer", "section", "article", "main"} or any(k in f"{classes} {node_id} {text}" for k in ["button", "btn", "card", "container", "navbar", "nav"]):
                    width = float(bounds.get("width", 0) or 0)
                    height = float(bounds.get("height", 0) or 0)
                    should_skip = (
                        tag in svg_like_tags
                        or "highcharts-legend-nav" in classes
                        or ("highcharts" in classes and width <= 64 and height <= 64)
                        or self._is_icon_like_web_component_candidate(tag, classes, node_id, text, bounds)
                    )
                    if not should_skip:
                        out.append({
                            "tag": tag,
                            "classes": node.get("classes") or [],
                            "id": node.get("id"),
                            "text": node.get("textContent") or "",
                            "bounds": bounds,
                            "styles": node.get("styles") or {},
                        })
            for child in node.get("children", []):
                walk(child)

        walk(root)
        return out[:800]

    def _is_icon_like_figma_component_candidate(self, token: Dict[str, Any]) -> bool:
        bounds = token.get("bounds") or {}
        width = float(bounds.get("width", 0) or 0)
        height = float(bounds.get("height", 0) or 0)
        if width <= 0 or height <= 0:
            return False
        if width > 64 or height > 64:
            return False

        name = str(token.get("name") or "").lower()
        full_path = str(token.get("full_path") or "").lower()
        node_type = str(token.get("type") or "").upper()
        icon_keywords = ["icon", "icons", "lucide", "eye", "visibility", "show", "hide", "lock", "search", "menu", "close"]
        if any(keyword in f"{name} {full_path}" for keyword in icon_keywords):
            return True

        return node_type in {"VECTOR", "BOOLEAN_OPERATION", "STAR", "POLYGON", "LINE"}

    def _is_icon_like_web_component_candidate(
        self,
        tag: str,
        classes: str,
        node_id: str,
        text: str,
        bounds: Dict[str, Any],
    ) -> bool:
        width = float(bounds.get("width", 0) or 0)
        height = float(bounds.get("height", 0) or 0)
        if width <= 0 or height <= 0:
            return False
        if width > 64 or height > 64:
            return False

        haystack = f"{classes} {node_id} {text}".lower()
        if tag in {"svg", "img", "i"}:
            return True
        if any(keyword in haystack for keyword in ["icon", "lucide", "feather", "eye", "visibility"]):
            return True
        if not self._normalize_whitespace(text) and tag in {"button", "a", "span", "div"}:
            return True
        return False

    # Specific control roles. Two elements with *different* known roles are different
    # controls, however similar their boxes: a Figma "Input" and a website <button>
    # both 320px wide are not the same element, and pairing them reported a
    # 53px-vs-28px height defect that describes nothing.
    _FIGMA_ROLE_TOKENS = {
        "input": {"input", "textfield", "textbox", "field"},
        "button": {"button", "btn", "cta"},
        "nav": {"nav", "navbar", "navigation"},
        "header": {"header", "topbar", "appbar"},
        "footer": {"footer"},
        "card": {"card", "tile"},
        "modal": {"modal", "dialog", "popup"},
        "chart": {"chart", "graph", "legend"},
    }

    _WEB_TAG_ROLES = {
        "input": "input",
        "textarea": "input",
        "select": "input",
        "button": "button",
        "nav": "nav",
        "header": "header",
        "footer": "footer",
    }

    def _figma_component_role(self, fig: Dict[str, Any]) -> Optional[str]:
        """Role named by the layer itself, ignoring its ancestor path.

        The leaf name is the designer's label for this element; the path describes
        where it sits, so matching on the path would let a frame called "Login" lend
        its role to every descendant.
        """
        tokens = set(self._tokenize(str(fig.get("name") or "")))
        if not tokens:
            return None
        for role, keywords in self._FIGMA_ROLE_TOKENS.items():
            if tokens & keywords:
                return role
        return None

    def _website_component_role(self, web: Dict[str, Any]) -> Optional[str]:
        """Role implied by the element's tag, then by its classes/id."""
        tag = str(web.get("tag") or "").lower()
        if tag in self._WEB_TAG_ROLES:
            return self._WEB_TAG_ROLES[tag]

        tokens = set(self._tokenize(f"{' '.join(web.get('classes') or [])} {web.get('id') or ''}"))
        if not tokens:
            return None
        for role, keywords in self._FIGMA_ROLE_TOKENS.items():
            if tokens & keywords:
                return role
        return None

    def _component_roles_conflict(self, fig: Dict[str, Any], web: Dict[str, Any]) -> bool:
        """True when both sides name a specific role and the roles differ."""
        fig_role = self._figma_component_role(fig)
        web_role = self._website_component_role(web)
        if fig_role is None or web_role is None:
            return False
        return fig_role != web_role

    def _match_component_blocks(
        self,
        fig_components: List[Dict[str, Any]],
        web_components: List[Dict[str, Any]],
        fig_frame: Optional[Dict[str, float]] = None,
        web_frame: Optional[Dict[str, float]] = None,
    ) -> List[Dict[str, Any]]:
        matches: List[Dict[str, Any]] = []
        used = set()
        # As with text and icons: frames describe the coordinate space, not the extent
        # of what was found. Content-derived frames make the sides incomparable when
        # one holds elements the other lacks.
        if fig_frame is None:
            fig_frame = self._derive_canvas_frame(fig_components)
        if web_frame is None:
            web_frame = self._derive_canvas_frame(web_components)
        svg_like_tags = {"svg", "path", "circle", "rect", "line", "polyline", "polygon", "g", "text", "tspan"}

        # Score every candidate pair first, then assign best-first. Iterating the
        # design in tree order let an earlier, weaker layer claim a website element
        # that a later layer matched far better: a frame called "Content" took the
        # Login <button> (0.616) before the layer actually named "Button" could
        # (0.85+), and the resulting 32px-vs-28px "defect" compared a text-field
        # wrapper to a submit button.
        candidates: List[Tuple[float, int, int]] = []
        for fig_idx, fig in enumerate(fig_components):
            fig_name = (fig.get("name") or "").lower()
            fig_path = (fig.get("full_path") or "").lower()
            fig_desc = f"{fig_name} {fig_path}"
            fig_generic = bool(re.fullmatch(r"frame\s*\d+", fig_name.strip()))
            fig_bounds_raw = fig.get("bounds") or {}
            fig_bounds = self._normalize_bounds_in_frame(fig_bounds_raw, fig_frame)
            fig_w_raw = float(fig_bounds_raw.get("width", 0) or 0)
            fig_h_raw = float(fig_bounds_raw.get("height", 0) or 0)
            best_idx = None
            best_score = 0.0
            for idx, web in enumerate(web_components):
                web_tag = str(web.get("tag") or "").lower()
                if web_tag in svg_like_tags:
                    continue
                # Different named roles are different controls, whatever their geometry.
                if self._component_roles_conflict(fig, web):
                    continue
                web_desc = f"{web.get('tag', '')} {' '.join(web.get('classes') or [])} {web.get('id') or ''} {web.get('text') or ''}".lower()
                semantic_hit = self._has_semantic_component_overlap(fig_desc, web_desc)
                if semantic_hit:
                    name_score = 1.0
                elif fig_generic:
                    name_score = 0.05
                else:
                    name_score = 0.20
                web_bounds_raw = web.get("bounds") or {}
                web_bounds = self._normalize_bounds_in_frame(web_bounds_raw, web_frame)
                web_w_raw = float(web_bounds_raw.get("width", 0) or 0)
                web_h_raw = float(web_bounds_raw.get("height", 0) or 0)

                # Guard against tiny chart nav/icons being treated as full components.
                if max(fig_w_raw, fig_h_raw) >= 72 and max(web_w_raw, web_h_raw) <= 36:
                    continue
                if max(fig_w_raw, fig_h_raw) <= 36 and max(web_w_raw, web_h_raw) >= 72:
                    continue

                fig_area = max(fig_w_raw * fig_h_raw, 1.0)
                web_area = max(web_w_raw * web_h_raw, 1.0)
                area_ratio = max(fig_area / web_area, web_area / fig_area)
                if area_ratio > 10.0 and not semantic_hit:
                    continue

                width_ratio = max(max(fig_w_raw, 1.0) / max(web_w_raw, 1.0), max(web_w_raw, 1.0) / max(fig_w_raw, 1.0))
                height_ratio = max(max(fig_h_raw, 1.0) / max(web_h_raw, 1.0), max(web_h_raw, 1.0) / max(fig_h_raw, 1.0))
                size_delta = abs(fig_bounds["width"] - web_bounds["width"]) + abs(fig_bounds["height"] - web_bounds["height"])
                spatial_delta = abs(fig_bounds["x"] - web_bounds["x"]) + abs(fig_bounds["y"] - web_bounds["y"])

                # Hard geometry gates to avoid forcing wrong component anchors.
                if width_ratio > 2.6 or height_ratio > 2.6 or area_ratio > 4.5:
                    continue

                # Spatially far elements are not reliable component matches, even with semantic hints.
                if spatial_delta > 0.55:
                    continue

                if fig_generic and (width_ratio > 2.2 or height_ratio > 2.2 or area_ratio > 3.2):
                    continue
                if not semantic_hit and (width_ratio > 3.0 or height_ratio > 3.0):
                    continue

                strong_signals = 0
                if semantic_hit:
                    strong_signals += 1
                if spatial_delta <= 0.32:
                    strong_signals += 1
                if width_ratio <= 1.9 and height_ratio <= 1.9:
                    strong_signals += 1
                if area_ratio <= 2.2:
                    strong_signals += 1

                # Require at least 2 independent signals before accepting candidate.
                if strong_signals < 2:
                    continue

                size_score = max(0.0, 1.0 - (size_delta * 2.0))
                spatial_score = max(0.0, 1.0 - (spatial_delta * 1.6))
                total = (name_score * 0.45) + (size_score * 0.35) + (spatial_score * 0.20)
                if total > best_score:
                    best_score = total
                    best_idx = idx
                min_score = 0.45 if not fig_generic else 0.78
                if total >= min_score:
                    candidates.append((total, fig_idx, idx))

        # Best-first assignment: each design layer and each website element is used at
        # most once, and the strongest pair always wins.
        used_fig: set = set()
        for score, fig_idx, web_idx in sorted(candidates, key=lambda c: -c[0]):
            if fig_idx in used_fig or web_idx in used:
                continue
            used_fig.add(fig_idx)
            used.add(web_idx)
            matches.append({
                "figma": fig_components[fig_idx],
                "website": web_components[web_idx],
                "confidence": score,
            })

        return sorted(matches, key=lambda x: x.get("confidence", 0.0), reverse=True)

    def _build_selector_hint(self, web: Dict[str, Any], include_text: bool = False) -> Optional[str]:
        text_hint = self._short_text_hint(web.get("text")) if include_text else None
        coords_hint = None
        bounds = web.get("bounds") or {}
        if bounds:
            coords_hint = f"@({int(bounds.get('x', 0))},{int(bounds.get('y', 0))})"

        if web.get("id"):
            base = f"#{web.get('id')}"
            if text_hint:
                return f"{base} [text='{text_hint}']"
            if coords_hint:
                return f"{base} {coords_hint}"
            return base

        classes = web.get("classes") or []
        tag = web.get("tag") or "div"
        if classes:
            base = f"{tag}.{' '.join(classes[:2]).replace(' ', '.')}"
            if text_hint:
                return f"{base} [text='{text_hint}']"
            if coords_hint:
                return f"{base} {coords_hint}"
            return base

        if text_hint:
            return f"{tag} [text='{text_hint}']"
        if coords_hint:
            return f"{tag} {coords_hint}"
        return tag

    def _short_text_hint(self, value: Any, limit: int = 40) -> Optional[str]:
        normalized = self._normalize_whitespace(str(value or ""))
        if not normalized:
            return None
        if len(normalized) <= limit:
            return normalized
        return normalized[:limit].rstrip() + "…"

    def _coords_from_bounds(self, bounds: Dict[str, Any]) -> Optional[Dict[str, int]]:
        if not bounds:
            return None
        return {
            "x": int(bounds.get("x", 0)),
            "y": int(bounds.get("y", 0)),
            "width": int(bounds.get("width", 0)),
            "height": int(bounds.get("height", 0)),
        }

    def _to_float(self, value: Any) -> Optional[float]:
        if value is None:
            return None
        try:
            return float(str(value).strip().replace("px", ""))
        except Exception:
            return None

    def _normalize_size_to_px(self, value: Any, base_px: float = 16.0) -> Optional[float]:
        if value is None:
            return None
        text = str(value).strip().lower()
        if not text or text == "normal":
            return None
        try:
            if text.endswith("px"):
                return float(text[:-2].strip())
            if text.endswith("rem"):
                return float(text[:-3].strip()) * base_px
            if text.endswith("em"):
                return float(text[:-2].strip()) * base_px
            if text.endswith("%"):
                return (float(text[:-1].strip()) / 100.0) * base_px
            return float(text)
        except Exception:
            return None

    def _normalize_font_family(self, value: Any) -> List[str]:
        if value is None:
            return []
        raw = str(value).strip().replace("\"", "").replace("'", "")
        return [part.strip().lower() for part in raw.split(",") if part.strip()]

    def _is_font_family_match(self, figma_families: List[str], website_families: List[str]) -> bool:
        if not figma_families or not website_families:
            return True
        alias_map = {
            "system-ui": {"-apple-system", "blinkmacsystemfont", "segoe ui", "roboto", "helvetica", "arial", "sans-serif"},
            "sans-serif": {"arial", "helvetica", "roboto", "segoe ui", "system-ui", "inter"},
            "serif": {"times new roman", "georgia", "times", "serif"},
        }
        for ff in figma_families:
            if ff in website_families:
                return True
            if any(wf in ff or ff in wf for wf in website_families):
                return True
            aliases = alias_map.get(ff, set())
            if aliases and any(wf in aliases for wf in website_families):
                return True
        return False

    def _extract_primary_color(self, fills: List[Dict[str, Any]]) -> Optional[str]:
        for fill in fills:
            color = fill.get("color")
            if color:
                return color
        return None

    def _extract_stroke_color(self, strokes: List[Dict[str, Any]]) -> Optional[str]:
        for stroke in strokes:
            color = stroke.get("color")
            if color:
                return color
        return None

    def _parse_color(self, value: Any) -> Optional[Tuple[float, float, float]]:
        if value is None:
            return None
        if isinstance(value, (tuple, list)) and len(value) >= 3:
            try:
                r = float(value[0])
                g = float(value[1])
                b = float(value[2])
                # Support either [0,1] or [0,255] inputs.
                if r > 1.0 or g > 1.0 or b > 1.0:
                    r /= 255.0
                    g /= 255.0
                    b /= 255.0
                return (max(0.0, min(r, 1.0)), max(0.0, min(g, 1.0)), max(0.0, min(b, 1.0)))
            except Exception:
                return None
        text = str(value).strip().lower()
        if not text:
            return None

        parsed = parse_css_color(text)
        if parsed:
            return tuple(float(c) / 255.0 for c in parsed)

        # rgba() with alpha or decimals
        rgba_match = re.match(r"rgba?\(([^)]+)\)", text)
        if rgba_match:
            parts = [p.strip() for p in rgba_match.group(1).split(",")]
            if len(parts) >= 3:
                try:
                    r = float(parts[0]) / 255.0
                    g = float(parts[1]) / 255.0
                    b = float(parts[2]) / 255.0
                    return (max(0.0, min(r, 1.0)), max(0.0, min(g, 1.0)), max(0.0, min(b, 1.0)))
                except Exception:
                    pass

        oklch_match = re.match(r"oklch\(([^)]+)\)", text)
        if oklch_match:
            try:
                parts = [p for p in re.split(r"\s+", oklch_match.group(1).replace("/", " ").strip()) if p]
                if len(parts) >= 3:
                    l = float(parts[0].replace("%", ""))
                    if "%" in parts[0]:
                        l /= 100.0
                    c = float(parts[1])
                    h = float(parts[2])
                    return self._oklch_to_srgb(l, c, h)
            except Exception:
                return None

        return None

    def _oklch_to_srgb(self, l: float, c: float, h_degrees: float) -> Optional[Tuple[float, float, float]]:
        # Reference conversion from OKLCH -> OKLab -> linear sRGB -> sRGB.
        try:
            h_rad = math.radians(h_degrees)
            a = c * math.cos(h_rad)
            b = c * math.sin(h_rad)

            l_ = l + 0.3963377774 * a + 0.2158037573 * b
            m_ = l - 0.1055613458 * a - 0.0638541728 * b
            s_ = l - 0.0894841775 * a - 1.2914855480 * b

            l3 = l_ ** 3
            m3 = m_ ** 3
            s3 = s_ ** 3

            r_lin = +4.0767416621 * l3 - 3.3077115913 * m3 + 0.2309699292 * s3
            g_lin = -1.2684380046 * l3 + 2.6097574011 * m3 - 0.3413193965 * s3
            b_lin = -0.0041960863 * l3 - 0.7034186147 * m3 + 1.7076147010 * s3

            def to_srgb_channel(v: float) -> float:
                if v <= 0.0031308:
                    return 12.92 * v
                return 1.055 * (v ** (1 / 2.4)) - 0.055

            r = max(0.0, min(1.0, to_srgb_channel(r_lin)))
            g = max(0.0, min(1.0, to_srgb_channel(g_lin)))
            b = max(0.0, min(1.0, to_srgb_channel(b_lin)))
            return (r, g, b)
        except Exception:
            return None

    def _color_delta(self, a: Any, b: Any) -> Optional[float]:
        ca = self._parse_color(a)
        cb = self._parse_color(b)
        if not ca or not cb:
            return None
        # Euclidean distance normalized in RGB cube [0,1].
        delta = math.sqrt(((ca[0] - cb[0]) ** 2) + ((ca[1] - cb[1]) ** 2) + ((ca[2] - cb[2]) ** 2))
        return delta / math.sqrt(3)

    def _extract_figma_text_spacing(self, layout: Dict[str, Any]) -> float:
        return float(layout.get("padding_left", 0) or 0) + float(layout.get("padding_right", 0) or 0) + float(layout.get("item_spacing", 0) or 0)

    def _extract_website_text_spacing(self, styles: Dict[str, Any]) -> float:
        margin = styles.get("margin") or {}
        padding = styles.get("padding") or {}
        gap = self._normalize_size_to_px(styles.get("gap"), 16) or 0.0
        values = [
            self._normalize_size_to_px(margin.get("left"), 16) or 0.0,
            self._normalize_size_to_px(margin.get("right"), 16) or 0.0,
            self._normalize_size_to_px(padding.get("left"), 16) or 0.0,
            self._normalize_size_to_px(padding.get("right"), 16) or 0.0,
            gap,
        ]
        return sum(values)

    def _estimate_line_count(self, block: Dict[str, Any], figma: bool) -> int:
        bounds = block.get("bounds") or {}
        height = float(bounds.get("height", 0) or 0)
        vertical_inset = 0.0
        if figma:
            lh = self._normalize_size_to_px((block.get("typography") or {}).get("line_height"), 16)
            layout = block.get("layout") or {}
            vertical_inset = float(layout.get("padding_top", 0) or 0) + float(layout.get("padding_bottom", 0) or 0)
        else:
            lh = self._normalize_size_to_px((block.get("styles") or {}).get("lineHeight"), 16)
            styles = block.get("styles") or {}
            padding = styles.get("padding") or {}
            vertical_inset = (
                (self._normalize_size_to_px(padding.get("top"), 16) or 0.0)
                + (self._normalize_size_to_px(padding.get("bottom"), 16) or 0.0)
            )
        content_height = max(0.0, height - vertical_inset)
        if not lh or lh <= 0 or height <= 0:
            return 1
        if content_height <= (lh * 1.25):
            return 1
        return max(1, int(round(content_height / max(lh, 1.0))))

    def _estimate_line_count_diff(self, fig: Dict[str, Any], web: Dict[str, Any]) -> int:
        return abs(self._estimate_line_count(fig, figma=True) - self._estimate_line_count(web, figma=False))

    def _should_report_line_wrap_mismatch(self, fig: Dict[str, Any], web: Dict[str, Any]) -> bool:
        fig_text = self._normalize_whitespace(fig.get("text", ""))
        web_text = self._normalize_whitespace(web.get("text", ""))
        similarity = self._text_similarity(fig_text, web_text)
        fig_tokens = self._tokenize(fig_text)
        web_tokens = self._tokenize(web_text)
        web_tag = str(web.get("tag") or "").lower()

        # Avoid false wraps on tiny labels/buttons where element box height includes vertical padding.
        if similarity >= 0.95 and max(len(fig_tokens), len(web_tokens)) <= 2 and max(len(fig_text), len(web_text)) <= 18:
            return False
        if web_tag == "button" and max(len(fig_text), len(web_text)) <= 24:
            return False
        return True

    def _has_figma_shadow(self, effects: List[Dict[str, Any]]) -> bool:
        return any((effect.get("type") or "").upper() in {"DROP_SHADOW", "INNER_SHADOW"} for effect in effects)

    def _has_website_shadow(self, box_shadow: Any) -> bool:
        if box_shadow is None:
            return False
        text = str(box_shadow).strip().lower()
        return bool(text and text != "none")

    def _has_figma_linear_gradient(self, fills: List[Dict[str, Any]]) -> bool:
        return any((fill.get("type") or "").upper() == "GRADIENT_LINEAR" for fill in fills)

    def _has_website_linear_gradient(self, background_image: Any) -> bool:
        if background_image is None:
            return False
        return "linear-gradient" in str(background_image).lower()

    def _adjust_severity_with_confidence(self, severity: SeverityLevel, confidence: float) -> SeverityLevel:
        if confidence >= 0.55:
            return severity
        if severity == SeverityLevel.CRITICAL:
            return SeverityLevel.WARNING
        if severity == SeverityLevel.WARNING:
            return SeverityLevel.INFO
        return SeverityLevel.INFO

    def _deduplicate_differences(self, differences: List[Difference]) -> List[Difference]:
        deduped: Dict[str, Difference] = {}
        for diff in differences:
            key = "|".join([
                diff.type.value if hasattr(diff.type, "value") else str(diff.type),
                diff.severity.value if hasattr(diff.severity, "value") else str(diff.severity),
                (diff.element_selector or "").strip().lower(),
                (diff.element_name or "").strip().lower(),
                (str(diff.description or "")).strip().lower(),
                (str(diff.figma_value or "")).strip().lower(),
                (str(diff.website_value or "")).strip().lower(),
            ])
            if key not in deduped:
                deduped[key] = diff

        def sort_key(item: Difference):
            sev_order = {
                SeverityLevel.CRITICAL: 0,
                SeverityLevel.WARNING: 1,
                SeverityLevel.INFO: 2,
            }
            severity = item.severity
            if isinstance(severity, str):
                if severity == "critical":
                    sev_rank = 0
                elif severity == "warning":
                    sev_rank = 1
                else:
                    sev_rank = 2
            else:
                sev_rank = sev_order.get(severity, 2)
            type_value = item.type.value if hasattr(item.type, "value") else str(item.type)
            return (sev_rank, type_value, item.element_name or "", item.element_selector or "", item.description or "")

        return sorted(deduped.values(), key=sort_key)

    def _calculate_stage1_detail_score(self, differences: List[Difference]) -> float:
        critical = sum(1 for d in differences if d.severity == SeverityLevel.CRITICAL)
        warning = sum(1 for d in differences if d.severity == SeverityLevel.WARNING)
        info = sum(1 for d in differences if d.severity == SeverityLevel.INFO)
        penalty = (critical * 7.0) + (warning * 3.0) + (info * 1.0)
        return round(max(0.0, 100.0 - penalty), 1)

    def _attach_issue_previews(
        self,
        differences: List[Difference],
        figma_data: Dict[str, Any],
        website_data: Dict[str, Any],
        output_dir: Path,
        job_id: str,
    ) -> List[Difference]:
        """Render marker/crop evidence for each difference.

        A thin driver over ``evidence.py``. Two behaviours differ from the previous
        implementation, both deliberate:

        * There is no untransformed-coordinate fallback. When registration cannot
          place a box, the difference reports ``evidence_provenance="unavailable"``
          with a reason instead of showing a confident rectangle over unrelated
          pixels. Expect fewer crops, all of them correct.
        * Boxes come from the pinned ``Registration``, the same one the icon gate
          and the coordinate post-pass used, rather than a second locally-derived
          transform that could disagree with it.
        """
        preview_start = time.perf_counter()
        reg = self.registration

        figma_img = evidence_module.open_image(
            evidence_module.resolve_figma_image_path(figma_data)
        )
        website_img = evidence_module.open_image(
            evidence_module.resolve_website_image_path(website_data)
        )
        if figma_img is None and website_img is None:
            for diff in differences:
                if diff.evidence_provenance == "unavailable" and not diff.evidence_skip_reason:
                    diff.evidence_skip_reason = "screenshots unavailable"
            return differences

        issues_dir = output_dir / "issues"
        issues_dir.mkdir(parents=True, exist_ok=True)

        generated = 0
        skipped = 0
        approximate = 0

        for idx, diff in enumerate(differences, start=1):
            if idx > self.max_issue_previews:
                logger.info(
                    "IssuePreview reached cap=%d, skipping remaining %d issues",
                    self.max_issue_previews,
                    max(0, len(differences) - self.max_issue_previews),
                )
                break

            # Prefer a linked pixel diff region: it is measured from the images
            # themselves, so it is immune to registration error.
            fig_box = Box.from_bounds(diff.figma_image_coordinates) or reg.figma_box(
                diff.figma_coordinates or diff.coordinates
            )
            web_box = Box.from_bounds(diff.website_image_coordinates) or reg.website_box(
                diff.website_coordinates or diff.coordinates
            )

            try:
                outcome = evidence_module.render_evidence(
                    difference_id=diff.id,
                    figma_box=fig_box,
                    website_box=web_box,
                    figma_img=figma_img,
                    website_img=website_img,
                    registration=reg,
                    issues_dir=issues_dir,
                    job_id=job_id,
                    label=f"#{idx}",
                    provenance=(
                        "diff_region" if diff.region_id else diff.evidence_provenance
                    ),
                )
            except Exception as exc:
                logger.warning("Failed generating preview for diff %s: %s", diff.id, exc)
                diff.evidence_skip_reason = "preview rendering failed"
                skipped += 1
                continue

            diff.evidence_provenance = outcome.provenance
            diff.evidence_confidence = round(outcome.confidence, 4)
            diff.evidence_skip_reason = outcome.skip_reason

            if not outcome.urls.any_set():
                skipped += 1
                continue

            diff.figma_marker_image_url = outcome.urls.figma_marker
            diff.figma_crop_image_url = outcome.urls.figma_crop
            diff.website_marker_image_url = outcome.urls.website_marker
            diff.website_crop_image_url = outcome.urls.website_crop
            if not diff.screenshot_url:
                diff.screenshot_url = outcome.urls.website_marker or outcome.urls.figma_marker

            generated += 1
            if outcome.provenance == "approximate":
                approximate += 1

        logger.info(
            "IssuePreview generated=%d approximate=%d skipped=%d method=%s "
            "cross_confidence=%.2f elapsed_ms=%d",
            generated,
            approximate,
            skipped,
            reg.method.value,
            reg.cross_confidence,
            int((time.perf_counter() - preview_start) * 1000),
        )

        return differences
    
    def _compare_colors(self, figma_data: Dict, website_data: Dict) -> List[Difference]:
        """Compare color usage between Figma and website."""
        differences = []
        
        # Extract Figma colors from design tokens with element info
        figma_color_elements = {}  # color -> list of element info
        for token in figma_data.get("design_tokens", []):
            element_name = token.get("name", "Unknown element")
            element_description = token.get("element_description", element_name)
            full_path = token.get("full_path", element_name)
            node_type = token.get("type", "")
            bounds = token.get("bounds", {})
            
            for fill in token.get("fills", []):
                if fill.get("type") == "SOLID" and fill.get("color"):
                    color = fill["color"].lower()
                    if color not in figma_color_elements:
                        figma_color_elements[color] = []
                    figma_color_elements[color].append({
                        "name": element_name,
                        "description": element_description,
                        "full_path": full_path,
                        "node_type": node_type,
                        "type": "fill",
                        "coordinates": {"x": int(bounds.get("x", 0)), "y": int(bounds.get("y", 0))},
                        "size": {"width": int(bounds.get("width", 0)), "height": int(bounds.get("height", 0))}
                    })
        
        # Extract website colors with element info
        website_color_elements = {}  # color -> list of element info
        for color_info in website_data.get("colors_with_elements", []):
            color = color_info.get("color", "").lower()
            color_type = color_info.get("type", "unknown")
            elements = color_info.get("elements", [])
            
            if color:
                if color not in website_color_elements:
                    website_color_elements[color] = []
                for elem in elements[:3]:  # Limit to first 3 elements per color
                    website_color_elements[color].append({
                        "name": elem.get("name", "Unknown"),
                        "selector": elem.get("selector", ""),
                        "type": color_type,
                        "coordinates": elem.get("coordinates", {})
                    })
        
        # Also get simple color list for matching
        website_colors = set(c.lower() for c in website_data.get("colors", []))
        
        # Find color mismatches
        for figma_color, figma_elements in figma_color_elements.items():
            try:
                figma_rgb = hex_to_rgb(figma_color)
                
                # Try to find matching color in website
                matched = False
                closest_color = None
                min_distance = float('inf')
                
                for web_color in website_colors:
                    try:
                        web_rgb = hex_to_rgb(web_color)
                        comparison = self.color_analyzer.compare_colors(figma_rgb, web_rgb)
                        
                        if comparison["is_match"]:
                            matched = True
                            break
                        
                        if comparison["distance"] < min_distance:
                            min_distance = comparison["distance"]
                            closest_color = web_color
                            
                    except:
                        continue
                
                if not matched and closest_color:
                    # Color mismatch found - include element info
                    web_rgb = hex_to_rgb(closest_color)
                    comparison = self.color_analyzer.compare_colors(figma_rgb, web_rgb)
                    
                    # Get element info from both sides
                    figma_elem = figma_elements[0] if figma_elements else {}
                    web_elems = website_color_elements.get(closest_color, [])
                    web_elem = web_elems[0] if web_elems else {}
                    
                    # Build element description - use enhanced info
                    element_description = figma_elem.get("description", figma_elem.get("name", "Unknown element"))
                    full_path = figma_elem.get("full_path", "")
                    element_selector = web_elem.get("selector", "")
                    web_element_name = web_elem.get("name", "")
                    color_type = web_elem.get("type", figma_elem.get("type", "fill"))
                    coordinates = web_elem.get("coordinates") or figma_elem.get("coordinates")
                    size = figma_elem.get("size", {})
                    
                    # Create detailed, actionable description
                    description = f"{color_type.capitalize()} color mismatch: Figma {figma_color} vs Website {closest_color}"
                    
                    # Build a comprehensive element name for identification
                    if full_path and len(full_path) > len(element_description):
                        display_name = f"{element_description} ({full_path})"
                    else:
                        display_name = element_description
                    
                    # Add size info if available
                    if size.get("width") and size.get("height"):
                        display_name += f" [{size['width']}x{size['height']}px]"
                    
                    differences.append(Difference(
                        id=str(uuid.uuid4()),
                        type=DifferenceType.COLOR,
                        severity=SeverityLevel.WARNING if comparison["delta_percentage"] < 10 else SeverityLevel.CRITICAL,
                        element_name=display_name,
                        element_selector=element_selector if element_selector else web_element_name,
                        figma_value=figma_color,
                        website_value=closest_color,
                        delta=f"{comparison['delta_percentage']:.1f}% difference",
                        description=description,
                        coordinates=coordinates
                    ))
                    
            except Exception as e:
                logger.debug(f"Error comparing color {figma_color}: {e}")
                continue
        
        return differences
    
    def _compare_typography(self, figma_data: Dict, website_data: Dict) -> List[Difference]:
        """Compare typography between Figma and website."""
        differences = []
        
        # Extract Figma typography
        figma_fonts = {}
        for token in figma_data.get("design_tokens", []):
            typography = token.get("typography")
            if typography and typography.get("font_family"):
                key = typography["font_family"]
                if key not in figma_fonts:
                    figma_fonts[key] = typography
        
        # Extract website fonts
        website_fonts = {
            f["family"]: f
            for f in website_data.get("fonts", [])
        }
        
        # Compare font families
        figma_families = set(figma_fonts.keys())
        website_families = set(website_fonts.keys())
        
        missing_fonts = figma_families - website_families
        for font in missing_fonts:
            differences.append(Difference(
                id=str(uuid.uuid4()),
                type=DifferenceType.TYPOGRAPHY,
                severity=SeverityLevel.CRITICAL,
                figma_value=font,
                website_value=None,
                description=f"Font family '{font}' from Figma not found on website"
            ))
        
        # Compare font sizes and weights for common fonts
        for font_family in figma_families.intersection(website_families):
            figma_font = figma_fonts[font_family]
            # Note: Website fonts might have multiple sizes, just flag if family exists
            # More detailed comparison would require element-by-element matching
        
        return differences
    
    def _compare_layout(self, figma_data: Dict, website_data: Dict) -> List[Difference]:
        """Compare layout and spacing."""
        differences = []
        
        # Extract layout elements from Figma
        figma_elements = []
        for token in figma_data.get("design_tokens", []):
            bounds = token.get("bounds")
            layout = token.get("layout")
            if bounds and layout:
                figma_elements.append({
                    "name": token.get("name"),
                    "bounds": bounds,
                    "layout": layout
                })
        
        # Compare spacing consistency
        if len(figma_elements) >= 3:
            figma_spacing = self.layout_analyzer.calculate_spacing_consistency(
                [e["bounds"] for e in figma_elements]
            )
            
            # This is simplified - in a full implementation, you'd match elements
            # between Figma and website and compare their spacing
            if not figma_spacing.get("consistent"):
                differences.append(Difference(
                    id=str(uuid.uuid4()),
                    type=DifferenceType.SPACING,
                    severity=SeverityLevel.INFO,
                    description="Spacing inconsistency detected in design"
                ))
        
        return differences
    
    def _compare_dimensions(self, figma_data: Dict, website_data: Dict) -> List[Difference]:
        """Compare the design frame against the rendered viewport.

        Legacy fallback, only reached when the detailed passes found nothing at all.
        The frame is taken from ``selected_node_bounds`` — the actual exported frame —
        not from ``design_tokens[0]``, which is merely the first *layer* in the tree
        and may be a 119px label. Comparing that to a 1440px viewport reported a
        nonsense "width mismatch" on designs that in fact matched.
        """
        differences = []

        frame = Box.from_bounds(figma_data.get("selected_node_bounds"))
        website_viewport = website_data.get("viewport") or {}
        viewport_width = float(website_viewport.get("width") or 0)

        if frame is None or viewport_width <= 0:
            return differences

        width_diff = abs(frame.width - viewport_width)
        if width_diff > self.dimension_tolerance:
            differences.append(Difference(
                id=str(uuid.uuid4()),
                type=DifferenceType.DIMENSION,
                severity=SeverityLevel.WARNING,
                element_name="Design frame",
                figma_value=f"{frame.width:.0f}px",
                website_value=f"{viewport_width:.0f}px",
                delta=f"{width_diff:.0f}px difference",
                description="Width mismatch: Figma frame vs website viewport",
            ))

        return differences

    def _create_visual_differences(self, similarity_scores: Dict) -> List[Difference]:
        """Create visual difference entries based on similarity scores."""
        differences = []
        
        overall_score = similarity_scores.get("overall", 100)
        
        if overall_score < 90:
            severity = SeverityLevel.CRITICAL if overall_score < 70 else SeverityLevel.WARNING
            
            differences.append(Difference(
                id=str(uuid.uuid4()),
                type=DifferenceType.VISUAL,
                severity=severity,
                figma_value=f"{overall_score:.1f}% match",
                website_value="Visual rendering",
                delta=f"{100 - overall_score:.1f}% difference",
                description=f"Visual similarity: {overall_score:.1f}% (SSIM: {similarity_scores.get('ssim', 0):.1f}%)"
            ))
        
        return differences
    
    def _calculate_summary(
        self,
        differences: List[Difference],
        similarity_scores: Dict,
        stage0_score: float,
        stage1_score: Optional[float],
        early_exit: bool = False,
    ) -> ComparisonSummary:
        """Calculate summary statistics."""
        summary = ComparisonSummary(
            total_differences=len(differences),
            critical=sum(1 for d in differences if d.severity == SeverityLevel.CRITICAL),
            warnings=sum(1 for d in differences if d.severity == SeverityLevel.WARNING),
            info=sum(1 for d in differences if d.severity == SeverityLevel.INFO)
        )

        if early_exit:
            summary.match_score = round(max(0.0, min(stage0_score * 0.1, 5.0)), 1)
            return summary

        visual_score = float(similarity_scores.get("overall", 0.0)) if similarity_scores else 0.0
        detail_score = stage1_score if stage1_score is not None else self._calculate_stage1_detail_score(differences)

        # Final score is based on actionable QA findings (Stage-1) and visual fidelity.
        # Stage-0 remains a gating/diagnostic signal, not a contributor to final score.
        final_score = (detail_score * 0.70) + (visual_score * 0.30)
        summary.match_score = round(max(0.0, min(100.0, final_score)), 1)

        logger.info(
            "Match score calculation: stage0=%.1f (gate only) stage1=%.1f visual=%.1f final=%.1f",
            stage0_score,
            detail_score,
            visual_score,
            summary.match_score,
        )
        
        return summary
