"""Background tasks for comparison processing."""

import logging
import asyncio
import time
from pathlib import Path
from typing import Optional, List, Dict, Any
import json
import shutil
import threading

from PIL import Image

from app.models.schemas import ProgressUpdate, DiffReport
from app.services.figma_extractor import FigmaExtractor
from app.services.web_analyzer import analyze_website_async
from app.services.comparator import UIComparator
from app.services.report_generator import ReportGenerator
from app.services.job_storage import job_storage
from app.services.comparison_service import history_db
from app.services.user_service import user_db
from app.db.base import SessionLocal
from app.services.google_profile_service import (
    GoogleComparisonActionRequired,
    GoogleProfileAccessError,
    analyze_with_google_profile,
    get_owned_profile,
)
from app.services.google_browser_runtime import safe_url
from app.services.google_profile_storage import GoogleProfileStorage
from app.services.google_url_security import validate_public_target_url
from app.config import get_settings
from app.utils.url_validator import validate_url
from app.utils.retry_handler import retry_async, NetworkError, get_user_friendly_error
from app.utils.app_screenshot_normalizer import normalize_app_screenshot

logger = logging.getLogger(__name__)
settings = get_settings()


_pending_selector_requests: Dict[str, Dict[str, Any]] = {}
_pending_selector_lock = threading.Lock()


def _attach_run_context(
    report_dict: Optional[Dict[str, Any]],
    options: Dict[str, Any],
    implementation_target: Optional[str] = None,
    implementation_source: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    if not isinstance(report_dict, dict):
        return report_dict
    target = implementation_target or str(options.get("implementation_target") or "website")
    target = target if target in {"website", "app"} else "website"
    source = implementation_source or str(options.get("implementation_source") or "website_url")
    source = source if source in {"website_url", "website_upload", "app_capture", "app_upload"} else "website_url"
    run_context = {
        "screenshot_mode": str(options.get("screenshot_mode") or "fullpage").strip().lower() or "fullpage",
        "login_script_used": bool(str(options.get("login_script") or "").strip()),
        "implementation_target": target,
        "implementation_source": source,
    }
    report_dict["run_context"] = run_context
    report_dict["implementation_target"] = run_context["implementation_target"]
    report_dict["implementation_source"] = run_context["implementation_source"]
    return report_dict


def _crop_figma_status_bar_images(
    figma_data: Dict[str, Any],
    options: Dict[str, Any],
    implementation_target: Optional[str],
) -> Dict[str, Any]:
    """Crop the configured top status bar from prepared Figma screenshots for app comparisons."""
    if implementation_target != "app":
        return {"cropped": False, "reason": "not_app"}

    figma_normalization = options.get("figma_normalization") or {}
    if not isinstance(figma_normalization, dict) or not figma_normalization.get("crop_status_bar"):
        return {"cropped": False, "reason": "disabled"}

    try:
        requested_height = int(figma_normalization.get("status_bar_height") or 0)
    except (TypeError, ValueError):
        requested_height = 0
    crop_height = max(0, min(200, requested_height))
    if crop_height <= 0:
        return {"cropped": False, "reason": "empty_height", "status_bar_height_px": crop_height}

    image_exports = figma_data.get("image_exports") or {}
    if not isinstance(image_exports, dict) or not image_exports:
        return {"cropped": False, "reason": "missing_image_exports", "status_bar_height_px": crop_height}

    cropped_exports: Dict[str, str] = {}
    cropped_count = 0
    for key, image_path in image_exports.items():
        source_path = Path(str(image_path))
        if not source_path.exists():
            cropped_exports[key] = str(image_path)
            continue

        with Image.open(source_path) as raw_img:
            img = raw_img.convert("RGB")
            top_crop = min(crop_height, max(0, img.height - 1))
            if top_crop <= 0:
                cropped_exports[key] = str(source_path)
                continue

            target_path = source_path.with_name(f"{source_path.stem}_figma_status_bar_cropped.png")
            cropped = img.crop((0, top_crop, img.width, img.height))
            cropped.save(target_path, "PNG")
            cropped_exports[key] = str(target_path)
            cropped_count += 1

    figma_data["image_exports"] = cropped_exports
    metadata = {
        "cropped": cropped_count > 0,
        "status_bar_height_px": crop_height,
        "cropped_count": cropped_count,
    }
    figma_data["metadata"] = {
        **(figma_data.get("metadata") or {}),
        "figma_status_bar_crop": metadata,
    }
    logger.info("Figma status bar crop applied: %s", metadata)
    return metadata


def _crop_figma_bottom_bar_images(
    figma_data: Dict[str, Any],
    options: Dict[str, Any],
    implementation_target: Optional[str],
) -> Dict[str, Any]:
    """Crop the configured bottom bar from prepared Figma screenshots for app comparisons."""
    if implementation_target != "app":
        return {"cropped": False, "reason": "not_app"}

    figma_normalization = options.get("figma_normalization") or {}
    if not isinstance(figma_normalization, dict) or not figma_normalization.get("crop_bottom_bar"):
        return {"cropped": False, "reason": "disabled"}

    try:
        requested_height = int(figma_normalization.get("bottom_bar_height") or 0)
    except (TypeError, ValueError):
        requested_height = 0
    crop_height = max(0, min(200, requested_height))
    if crop_height <= 0:
        return {"cropped": False, "reason": "empty_height", "bottom_bar_height_px": crop_height}

    image_exports = figma_data.get("image_exports") or {}
    if not isinstance(image_exports, dict) or not image_exports:
        return {"cropped": False, "reason": "missing_image_exports", "bottom_bar_height_px": crop_height}

    cropped_exports: Dict[str, str] = {}
    cropped_count = 0
    for key, image_path in image_exports.items():
        source_path = Path(str(image_path))
        if not source_path.exists():
            cropped_exports[key] = str(image_path)
            continue

        with Image.open(source_path) as raw_img:
            img = raw_img.convert("RGB")
            bottom_crop = min(crop_height, max(0, img.height - 1))
            if bottom_crop <= 0:
                cropped_exports[key] = str(source_path)
                continue

            target_path = source_path.with_name(f"{source_path.stem}_figma_bottom_bar_cropped.png")
            cropped = img.crop((0, 0, img.width, img.height - bottom_crop))
            cropped.save(target_path, "PNG")
            cropped_exports[key] = str(target_path)
            cropped_count += 1

    figma_data["image_exports"] = cropped_exports
    metadata = {
        "cropped": cropped_count > 0,
        "bottom_bar_height_px": crop_height,
        "cropped_count": cropped_count,
    }
    figma_data["metadata"] = {
        **(figma_data.get("metadata") or {}),
        "figma_bottom_bar_crop": metadata,
    }
    logger.info("Figma bottom bar crop applied: %s", metadata)
    return metadata


def _get_visual_similarity_score(report: DiffReport) -> Optional[float]:
    try:
        visual_signal = (((report.decision_trace or {}).get("signals") or {}).get("visual_signal"))
        if visual_signal is None:
            return None
        score = float(visual_signal) * 100.0
        if not (0.0 <= score <= 100.0):
            return None
        return round(score, 1)
    except Exception:
        return None


def _use_visual_score_for_app_report(report: DiffReport) -> DiffReport:
    if getattr(report, "implementation_target", "website") != "app":
        return report
    visual_score = _get_visual_similarity_score(report)
    if visual_score is None:
        return report
    report.summary.match_score = visual_score
    report.overall_match_score = visual_score
    return report


async def wait_for_selector_choice(
    job_id: str,
    selector_options: List[str],
    wait_seconds: int = 60,
) -> Optional[str]:
    """Wait for selector choice from frontend while keeping current browser session alive."""
    options = [opt.strip() for opt in selector_options if isinstance(opt, str) and opt.strip()]
    options = list(dict.fromkeys(options))
    if not options:
        return None

    loop = asyncio.get_running_loop()
    future: asyncio.Future[str] = loop.create_future()
    expires_at = time.time() + wait_seconds

    with _pending_selector_lock:
        _pending_selector_requests[job_id] = {
            "loop": loop,
            "future": future,
            "options": options,
            "expires_at": expires_at,
        }

    options_json = json.dumps(options[:8])
    job_storage.set_progress(
        job_id,
        ProgressUpdate(
            job_id=job_id,
            status="processing",
            progress=50,
            message=(
                "Step 2 of 4: Multiple components found. "
                "Select one within 1 minute to continue without restarting. "
                f"SELECTOR_OPTIONS_JSON={options_json}"
            ),
            current_step="selector selection",
        ),
    )

    try:
        selected = await asyncio.wait_for(future, timeout=wait_seconds)
        return selected.strip() if selected else None
    except asyncio.TimeoutError:
        return None
    finally:
        with _pending_selector_lock:
            existing = _pending_selector_requests.get(job_id)
            if existing and existing.get("future") is future:
                _pending_selector_requests.pop(job_id, None)


def submit_selector_choice(job_id: str, selector: str) -> Dict[str, Any]:
    """Submit user-selected selector for an in-flight job waiting on selector input."""
    normalized = (selector or "").strip()
    if not normalized:
        return {"ok": False, "code": "INVALID_SELECTOR", "message": "Selector is required."}

    with _pending_selector_lock:
        request = _pending_selector_requests.get(job_id)

    if not request:
        return {
            "ok": False,
            "code": "NO_PENDING_SELECTION",
            "message": "No pending selector request for this job.",
        }

    if time.time() > float(request.get("expires_at", 0)):
        with _pending_selector_lock:
            _pending_selector_requests.pop(job_id, None)
        return {
            "ok": False,
            "code": "SELECTION_WINDOW_EXPIRED",
            "message": "Selector selection window has expired.",
        }

    options = request.get("options") or []
    if normalized not in options:
        return {
            "ok": False,
            "code": "SELECTOR_NOT_ALLOWED",
            "message": "Selected selector is not in the offered options.",
            "options": options,
        }

    loop = request.get("loop")
    future = request.get("future")
    if not loop or not future or future.done():
        return {
            "ok": False,
            "code": "SELECTION_NOT_ACTIVE",
            "message": "Selector request is no longer active.",
        }

    loop.call_soon_threadsafe(future.set_result, normalized)
    return {"ok": True, "code": "SELECTION_ACCEPTED", "message": "Selector accepted."}


def enqueue_comparison_job(
    job_id: str,
    figma_input: dict,
    website_input: dict,
    options: dict,
    user_id: Optional[str] = None,
    project_name: Optional[str] = None,
    tags: Optional[List[str]] = None,
    implementation_target: str = "website",
    implementation_source: str = "website_url",
):
    """Run single comparison job in a dedicated daemon thread."""
    def _runner():
        asyncio.run(process_comparison_job(
            job_id=job_id,
            figma_input=figma_input,
            website_input=website_input,
            options=options,
            user_id=user_id,
            project_name=project_name,
            tags=tags,
            implementation_target=implementation_target,
            implementation_source=implementation_source,
        ))

    threading.Thread(target=_runner, daemon=True, name=f"comparison-job-{job_id[:8]}").start()


def enqueue_responsive_comparison_job(
    job_id: str,
    figma_input: dict,
    website_input: dict,
    viewports: List[dict],
    options: dict,
    project_name: Optional[str] = None,
    tags: Optional[List[str]] = None,
    user_id: Optional[str] = None,
):
    """Run responsive comparison job in a dedicated daemon thread."""
    def _runner():
        asyncio.run(process_responsive_comparison(
            job_id=job_id,
            figma_input=figma_input,
            website_input=website_input,
            viewports=viewports,
            options=options,
            project_name=project_name,
            tags=tags,
            user_id=user_id,
        ))

    threading.Thread(target=_runner, daemon=True, name=f"responsive-job-{job_id[:8]}").start()


class JobCancelledError(Exception):
    """Raised when a job is cancelled by the user."""


def _ensure_job_not_cancelled(job_id: str):
    if job_storage.is_cancelled(job_id):
        raise JobCancelledError("Comparison stopped by user")


def _format_wait_time(seconds: int) -> str:
    """Format seconds for compact progress messages."""
    total = max(int(seconds), 1)
    minutes, rem_seconds = divmod(total, 60)
    if minutes <= 0:
        return f"{rem_seconds}s"
    if rem_seconds == 0:
        return f"{minutes}m"
    return f"{minutes}m {rem_seconds}s"


def _build_figma_rate_limit_retry_handler(job_id: str, progress: int):
    """Create callback that reports Figma 429 retries to frontend progress."""

    def _handler(event: Dict[str, object]):
        attempt = int(event.get("attempt", 1))
        max_retries = int(event.get("max_retries", 2))
        delay_seconds = int(event.get("delay_seconds", 0))
        wait_text = _format_wait_time(delay_seconds)

        message = (
            f"Step 1 of 4: Figma API rate-limited. Retrying ({attempt}/{max_retries}) in {wait_text}..."
        )
        job_storage.set_progress(
            job_id,
            ProgressUpdate(
                job_id=job_id,
                status="processing",
                progress=progress,
                message=message,
                current_step="figma retry",
            ),
        )

    return _handler


def _handle_cancelled_job(job_id: str, user_id: Optional[str], message: str = "Comparison stopped by user"):
    """Persist cancellation result and refund consumed quota."""
    if user_id and job_storage.claim_cancel_refund(job_id):
        refund_result = user_db.refund_comparison_credit(user_id)
        if refund_result.get("ok") and refund_result.get("refunded"):
            logger.info("Refunded comparison credit for cancelled job %s and user %s", job_id, user_id)
        elif not refund_result.get("ok"):
            logger.warning("Failed to refund comparison credit for cancelled job %s and user %s", job_id, user_id)

    job_storage.set_progress(job_id, ProgressUpdate(
        job_id=job_id,
        status="cancelled",
        progress=0,
        message=message,
        current_step="cancelled",
    ))

    try:
        history_db.update_comparison_result(
            job_id=job_id,
            match_score=0,
            total_differences=0,
            critical_count=0,
            warning_count=0,
            info_count=0,
            status="cancelled",
            error_message=message,
        )
    except Exception:
        logger.warning("Failed to persist cancelled status in comparison history for job %s", job_id)

    cancelled_report = DiffReport(
        job_id=job_id,
        status="failed",
        error=message,
    )
    cancelled_report.visual_processing = False
    cancelled_report.visual_status = "failed"
    job_storage.set_result(job_id, cancelled_report)

    with _pending_selector_lock:
        _pending_selector_requests.pop(job_id, None)


def _run_visual_enrichment_background(
    job_id: str,
    report: DiffReport,
    figma_data: Dict,
    website_data: Dict,
    output_dir: Path,
    options: Dict,
):
    """Run heavy visual analysis asynchronously and update report when done."""
    try:
        enrichment_start = time.perf_counter()
        _ensure_job_not_cancelled(job_id)
        if job_storage.is_cancelled(job_id):
            logger.info("Skipping visual enrichment for cancelled job %s", job_id)
            return

        comparator = UIComparator(
            color_tolerance=options.get("tolerance", {}).get("color", settings.COLOR_TOLERANCE),
            spacing_tolerance=options.get("tolerance", {}).get("spacing", settings.SPACING_TOLERANCE),
            dimension_tolerance=options.get("tolerance", {}).get("dimension", settings.SPACING_TOLERANCE)
        )

        visual_compare_start = time.perf_counter()
        enriched_report = comparator.enrich_report_with_visual(
            report=report,
            figma_data=figma_data,
            website_data=website_data,
            output_dir=output_dir,
            job_id=job_id,
        )
        enriched_report = _use_visual_score_for_app_report(enriched_report)
        logger.info(
            "VisualEnrichmentTiming stage=enrich_report_with_visual elapsed_ms=%d job_id=%s",
            int((time.perf_counter() - visual_compare_start) * 1000),
            job_id,
        )

        if job_storage.is_cancelled(job_id):
            logger.info("Discarding visual enrichment result for cancelled job %s", job_id)
            return

        if getattr(enriched_report, "issue_preview_processing", False):
            logger.info("Starting issue preview enrichment after visual stage for job %s", job_id)
            try:
                # Persist processing state so frontend can keep polling.
                job_storage.set_result(job_id, enriched_report)
            except Exception:
                logger.warning("Failed to persist issue preview processing state for job %s", job_id)

            preview_start = time.perf_counter()
            enriched_report = comparator.enrich_report_with_issue_previews(
                report=enriched_report,
                figma_data=figma_data,
                website_data=website_data,
                output_dir=output_dir,
                job_id=job_id,
            )
            enriched_report = _use_visual_score_for_app_report(enriched_report)
            logger.info(
                "VisualEnrichmentTiming stage=issue_preview_enrichment elapsed_ms=%d job_id=%s",
                int((time.perf_counter() - preview_start) * 1000),
                job_id,
            )

        report_generator = ReportGenerator()
        json_report_path = output_dir / "report.json"
        _ensure_job_not_cancelled(job_id)
        json_report_start = time.perf_counter()
        report_generator.generate_json_report(enriched_report, json_report_path)
        logger.info(
            "VisualEnrichmentTiming stage=generate_json_report elapsed_ms=%d job_id=%s",
            int((time.perf_counter() - json_report_start) * 1000),
            job_id,
        )

        if options.get("generate_html_report", True):
            _ensure_job_not_cancelled(job_id)
            html_report_path = output_dir / "report.html"
            comparison_data = history_db.get_comparison(job_id)
            comparison_number = comparison_data.get('comparison_number') if comparison_data else None
            html_report_start = time.perf_counter()
            report_generator.generate_html_report(enriched_report, html_report_path, comparison_number=comparison_number)
            enriched_report.report_html_url = f"/static/{job_id}/report.html"
            logger.info(
                "VisualEnrichmentTiming stage=generate_html_report elapsed_ms=%d job_id=%s",
                int((time.perf_counter() - html_report_start) * 1000),
                job_id,
            )

        report_dict = None
        if hasattr(enriched_report, 'dict'):
            try:
                report_serialize_start = time.perf_counter()
                report_dict = json.loads(enriched_report.json())
                report_dict = _attach_run_context(report_dict, options)
                logger.info(
                    "VisualEnrichmentTiming stage=serialize_report_json elapsed_ms=%d job_id=%s",
                    int((time.perf_counter() - report_serialize_start) * 1000),
                    job_id,
                )
            except Exception as e:
                logger.warning(f"Failed to serialize enriched report to JSON: {e}")

        history_update_start = time.perf_counter()
        history_db.update_comparison_result(
            job_id=job_id,
            match_score=enriched_report.summary.match_score,
            total_differences=enriched_report.summary.total_differences,
            critical_count=enriched_report.summary.critical,
            warning_count=enriched_report.summary.warnings,
            info_count=enriched_report.summary.info,
            status="completed",
            figma_screenshot_url=enriched_report.figma_screenshot_url,
            website_screenshot_url=enriched_report.website_screenshot_url,
            visual_diff_url=enriched_report.visual_diff_url,
            report_json=report_dict,
        )
        logger.info(
            "VisualEnrichmentTiming stage=update_history_db elapsed_ms=%d job_id=%s",
            int((time.perf_counter() - history_update_start) * 1000),
            job_id,
        )

        set_result_start = time.perf_counter()
        job_storage.set_result(job_id, enriched_report)
        logger.info(
            "VisualEnrichmentTiming stage=job_storage_set_result elapsed_ms=%d job_id=%s",
            int((time.perf_counter() - set_result_start) * 1000),
            job_id,
        )
        logger.info(
            "VisualEnrichmentTiming stage=total elapsed_ms=%d job_id=%s",
            int((time.perf_counter() - enrichment_start) * 1000),
            job_id,
        )
        logger.info("Visual enrichment completed for job %s", job_id)

    except Exception as e:
        logger.error("Visual enrichment failed for job %s: %s", job_id, e, exc_info=True)
        try:
            report.visual_processing = False
            report.visual_status = "failed"
            job_storage.set_result(job_id, report)
        except Exception:
            logger.warning("Failed to persist visual enrichment failure state for job %s", job_id)


def _run_issue_preview_enrichment_background(
    job_id: str,
    report: DiffReport,
    figma_data: Dict,
    website_data: Dict,
    output_dir: Path,
    options: Dict,
):
    """Run issue preview generation asynchronously and update report when done."""
    try:
        _ensure_job_not_cancelled(job_id)
        if job_storage.is_cancelled(job_id):
            logger.info("Skipping issue preview enrichment for cancelled job %s", job_id)
            return

        comparator = UIComparator(
            color_tolerance=options.get("tolerance", {}).get("color", settings.COLOR_TOLERANCE),
            spacing_tolerance=options.get("tolerance", {}).get("spacing", settings.SPACING_TOLERANCE),
            dimension_tolerance=options.get("tolerance", {}).get("dimension", settings.SPACING_TOLERANCE)
        )

        preview_start = time.perf_counter()
        enriched_report = comparator.enrich_report_with_issue_previews(
            report=report,
            figma_data=figma_data,
            website_data=website_data,
            output_dir=output_dir,
            job_id=job_id,
        )
        enriched_report = _use_visual_score_for_app_report(enriched_report)
        logger.info(
            "IssuePreviewTiming stage=issue_preview_enrichment elapsed_ms=%d job_id=%s",
            int((time.perf_counter() - preview_start) * 1000),
            job_id,
        )

        report_generator = ReportGenerator()
        json_report_path = output_dir / "report.json"
        report_generator.generate_json_report(enriched_report, json_report_path)

        if options.get("generate_html_report", True):
            html_report_path = output_dir / "report.html"
            comparison_data = history_db.get_comparison(job_id)
            comparison_number = comparison_data.get('comparison_number') if comparison_data else None
            report_generator.generate_html_report(enriched_report, html_report_path, comparison_number=comparison_number)
            enriched_report.report_html_url = f"/static/{job_id}/report.html"

        report_dict = None
        if hasattr(enriched_report, 'dict'):
            try:
                report_dict = json.loads(enriched_report.json())
                report_dict = _attach_run_context(report_dict, options)
            except Exception as e:
                logger.warning(f"Failed to serialize issue-preview-enriched report to JSON: {e}")

        history_db.update_comparison_result(
            job_id=job_id,
            match_score=enriched_report.summary.match_score,
            total_differences=enriched_report.summary.total_differences,
            critical_count=enriched_report.summary.critical,
            warning_count=enriched_report.summary.warnings,
            info_count=enriched_report.summary.info,
            status="completed",
            figma_screenshot_url=enriched_report.figma_screenshot_url,
            website_screenshot_url=enriched_report.website_screenshot_url,
            visual_diff_url=enriched_report.visual_diff_url,
            report_json=report_dict,
        )

        job_storage.set_result(job_id, enriched_report)
        logger.info("Issue preview enrichment completed for job %s", job_id)
    except Exception as e:
        logger.error("Issue preview enrichment failed for job %s: %s", job_id, e, exc_info=True)
        try:
            report.issue_preview_processing = False
            report.issue_preview_status = "failed"
            job_storage.set_result(job_id, report)
        except Exception:
            logger.warning("Failed to persist issue preview failure state for job %s", job_id)


def _extract_figma_viewport(figma_data: Dict) -> Optional[Dict]:
    """
    Extract viewport dimensions from Figma frame data.
    
    Args:
        figma_data: Figma extraction result containing design tokens
        
    Returns:
        Viewport dict with width and height, or None if not found
    """
    try:
        design_tokens = figma_data.get("design_tokens", [])
        if not design_tokens:
            return None
        
        # Get the first/root frame's bounds (usually the artboard/frame)
        for token in design_tokens:
            bounds = token.get("bounds")
            if bounds and bounds.get("width") and bounds.get("height"):
                width = int(bounds["width"])
                height = int(bounds["height"])
                
                # Sanity check - reasonable viewport sizes
                if 200 <= width <= 4000 and 200 <= height <= 8000:
                    logger.info(f"Extracted Figma viewport from frame: {width}x{height}")
                    return {"width": width, "height": height}
        
        return None
    except Exception as e:
        logger.warning(f"Failed to extract Figma viewport: {e}")
        return None


async def process_comparison_job(
    job_id: str,
    figma_input: dict,
    website_input: dict,
    options: dict,
    user_id: Optional[str] = None,
    project_name: Optional[str] = None,
    tags: Optional[List[str]] = None,
    implementation_target: str = "website",
    implementation_source: str = "website_url",
):
    """
    Background task to process comparison job.
    
    Args:
        job_id: Unique job identifier
        figma_input: Figma input configuration
        website_input: Website input configuration
        options: Comparison options
        user_id: User ID for privacy
    """
    try:
        _ensure_job_not_cancelled(job_id)
        implementation_target = implementation_target if implementation_target in {"website", "app"} else "website"
        implementation_source = implementation_source if implementation_source in {"website_url", "website_upload", "app_capture", "app_upload"} else "website_url"
        options["implementation_target"] = implementation_target
        options["implementation_source"] = implementation_source
        google_profile_id = str(options.get("google_profile_id") or "").strip()
        if google_profile_id:
            if options.get("login_script"):
                raise ValueError("google_profile_id and login_script are mutually exclusive")
            if not user_id:
                raise GoogleComparisonActionRequired(
                    "Authentication is required for Google profile capture."
                )
            if implementation_target != "website" or website_input.get("type") != "url":
                raise ValueError("Google profiles require a website URL target")
            validation_db = SessionLocal()
            try:
                await validate_public_target_url(website_input.get("value", ""))
                profile = get_owned_profile(
                    validation_db, google_profile_id, user_id, website_input.get("value", "")
                )
                ready = profile.status == "ready" and bool(profile.encrypted_profile_path)
                archive_exists = GoogleProfileStorage().archive_path(profile.id).is_file()
                validation_db.rollback()
                if not ready or not archive_exists:
                    raise GoogleComparisonActionRequired(
                        "The saved Google session is not ready. Reconnect it before capture."
                    )
            except (GoogleProfileAccessError, ValueError) as exc:
                raise GoogleComparisonActionRequired(str(exc)) from exc
            finally:
                validation_db.close()
        
        job_storage.set_progress(job_id, ProgressUpdate(
            job_id=job_id,
            status="processing",
            progress=5,
            message="Step 1 of 4: Validating inputs...",
            current_step="validation"
        ))
        
        # Validate inputs based on type
        if website_input["type"] == "url":
            is_valid, validation_error = validate_url(website_input["value"], check_dns=True)
            if not is_valid:
                raise ValueError(f"Invalid website URL: {validation_error}")
            logger.info("Website URL validation passed: %s", safe_url(website_input["value"]))
        elif website_input["type"] == "file":
            source_path = Path(website_input["value"])
            if not source_path.is_absolute():
                source_path = Path.cwd() / source_path
            if not source_path.exists():
                raise FileNotFoundError(f"Uploaded website image not found: {source_path}")
            logger.info(f"Website image validation passed: {source_path}")
        else:
            raise ValueError(f"Unsupported website_input type: {website_input['type']}. Supported: 'url' and 'file'.")
        
        output_dir = Path(settings.OUTPUT_DIR) / job_id
        output_dir.mkdir(parents=True, exist_ok=True)

        _ensure_job_not_cancelled(job_id)
        
        viewport = options.get("viewport", {"width": 1440, "height": 1024})
        history_db.save_comparison(
            job_id=job_id,
            figma_url=figma_input.get("value", ""),
            website_url=website_input.get("value", "") if website_input["type"] == "url" else f"file://{website_input['value']}",
            viewport=viewport,
            viewport_name="desktop",
            project_name=project_name,
            tags=tags,
            user_id=user_id,
            implementation_target=implementation_target,
            implementation_source=implementation_source,
        )
        
        await asyncio.sleep(1)  # Allow user to read the message

        _ensure_job_not_cancelled(job_id)
        
        if figma_input["type"] == "file":
            figma_step_message = "Step 1 of 4: Fetching Figma Uploaded Image"
            figma_current_step = "figma fetching"
        else:
            figma_step_message = "Step 1 of 4: Extracting Figma design data..."
            figma_current_step = "figma extraction"

        job_storage.set_progress(job_id, ProgressUpdate(
            job_id=job_id, status="processing", progress=25,
            message=figma_step_message, current_step=figma_current_step
        ))
        
        figma_extractor = FigmaExtractor(
            cancel_check=lambda: job_storage.is_cancelled(job_id),
            rate_limit_retry_callback=_build_figma_rate_limit_retry_handler(
                job_id, progress=25
            ),
        )
        figma_export_ids: List[str] = []

        if figma_input["type"] == "url":
            figma_data = figma_extractor.extract_from_url(
                figma_url=figma_input["value"],
                access_token=figma_input.get("access_token", ""),
                node_id=figma_input.get("node_id"),
                output_dir=None,
                force_refresh=bool(options.get("force_refresh", False)),
                include_images=False,
            )
            figma_export_ids = figma_data.get("_export_ids", [])
        elif figma_input["type"] == "file":
            source_path = Path(figma_input["value"])
            if not source_path.is_absolute():
                source_path = Path.cwd() / source_path

            if not source_path.exists():
                raise FileNotFoundError(f"Uploaded Figma image not found: {source_path}")

            figma_dir = output_dir / "figma"
            figma_dir.mkdir(parents=True, exist_ok=True)

            target_path = figma_dir / source_path.name
            shutil.copy2(source_path, target_path)

            figma_data = {
                "file_key": "uploaded",
                "file_name": source_path.name,
                "design_tokens": [],
                "image_exports": {"uploaded": str(target_path)},
                "metadata": {"source": "upload"}
            }

        else:
            from fastapi import HTTPException
            raise HTTPException(
                status_code=400,
                detail="Unsupported figma_input type. Supported: 'url' and 'file'."
            )

        _ensure_job_not_cancelled(job_id)
        
        await asyncio.sleep(1)  # Allow user to read the message

        _ensure_job_not_cancelled(job_id)
        
        if website_input["type"] == "file":
            website_step_message = "Step 2 of 4: Preparing screenshots for comparison..."
            website_current_step = "website fetch"
        else:
            website_step_message = "Step 2 of 4: Capturing website screenshot and Figma extraction in parallel..."
            website_current_step = "website capture"

        job_storage.set_progress(job_id, ProgressUpdate(
            job_id=job_id, status="processing", progress=50,
            message=website_step_message, current_step=website_current_step
        ))

        parallel_stage_start = time.perf_counter()
        website_capture_elapsed_ms = 0
        figma_image_elapsed_ms = 0
        figma_image_task: Optional[asyncio.Task] = None

        if figma_input["type"] == "url" and figma_export_ids:
            async def _export_figma_images() -> Dict[str, str]:
                nonlocal figma_image_elapsed_ms
                figma_image_start = time.perf_counter()
                exports = await asyncio.to_thread(
                    figma_extractor.export_image,
                    figma_data["file_key"],
                    figma_export_ids,
                    2,
                    "png",
                    output_dir / "figma",
                )
                figma_image_elapsed_ms = int((time.perf_counter() - figma_image_start) * 1000)
                return exports

            figma_image_task = asyncio.create_task(_export_figma_images())
        
        if website_input["type"] == "url":
            viewport = options.get("viewport", {})
            if not viewport or not viewport.get("width"):
                figma_viewport = _extract_figma_viewport(figma_data)
                if figma_viewport:
                    viewport = figma_viewport
                    logger.info(f"Using Figma frame dimensions as viewport: {viewport['width']}x{viewport['height']}")
            
            if not viewport or not viewport.get("width"):
                viewport = {"width": settings.DEFAULT_VIEWPORT_WIDTH, "height": settings.DEFAULT_VIEWPORT_HEIGHT}
            
            # Capture website with retry mechanism for network errors
            try:
                async def _selector_resolution_callback(selector_options: List[str]) -> Optional[str]:
                    selected = await wait_for_selector_choice(job_id, selector_options, wait_seconds=60)
                    if selected:
                        job_storage.set_progress(  # Resume normal step messaging immediately.
                            job_id,
                            ProgressUpdate(
                                job_id=job_id,
                                status="processing",
                                progress=50,
                                message="Step 2 of 4: Selector received, continuing website capture...",
                                current_step="website capture",
                            ),
                        )
                    return selected

                async def _capture_website() -> Dict:
                    nonlocal website_capture_elapsed_ms
                    website_capture_start = time.perf_counter()
                    if google_profile_id:
                        profile_db = SessionLocal()
                        try:
                            profile = get_owned_profile(
                                profile_db,
                                google_profile_id,
                                user_id,
                                website_input["value"],
                            )
                            result = await analyze_with_google_profile(
                                db=profile_db,
                                profile=profile,
                                target_url=website_input["value"],
                                output_dir=output_dir / "website",
                                viewport=viewport,
                                timeout=settings.PLAYWRIGHT_TIMEOUT,
                                screenshot_mode=options.get("screenshot_mode", "fullpage"),
                                component_selector=options.get("component_selector"),
                                selector_resolution_callback=_selector_resolution_callback,
                            )
                        finally:
                            profile_db.close()
                    else:
                        result = await retry_async(
                            analyze_website_async,
                            url=website_input["value"],
                            output_dir=output_dir / "website",
                            viewport=viewport,
                            timeout=settings.PLAYWRIGHT_TIMEOUT,
                            login_script=options.get("login_script"),
                            screenshot_mode=options.get("screenshot_mode", "fullpage"),
                            component_selector=options.get("component_selector"),
                            selector_resolution_callback=_selector_resolution_callback,
                            max_retries=3,
                            initial_delay=2.0,
                            backoff_factor=2.0
                        )
                    website_capture_elapsed_ms = int((time.perf_counter() - website_capture_start) * 1000)
                    return result

                website_task = asyncio.create_task(_capture_website())

                if figma_image_task:
                    website_data, figma_image_exports = await asyncio.gather(
                        website_task,
                        figma_image_task,
                    )
                    figma_data["image_exports"] = figma_image_exports
                else:
                    website_data = await website_task
            except NetworkError as e:
                # Re-raise with more context
                raise Exception(f"Failed to capture website after multiple attempts: {str(e)}") from e
        elif website_input["type"] == "file":
            # Use uploaded image as website screenshot
            source_path = Path(website_input["value"])
            if not source_path.is_absolute():
                source_path = Path.cwd() / source_path

            website_dir = output_dir / "website"
            website_dir.mkdir(parents=True, exist_ok=True)

            target_path = website_dir / source_path.name
            shutil.copy2(source_path, target_path)

            website_data = {
                "url": f"file://{source_path.name}",
                "screenshot": str(target_path),
                "screenshot_path": str(target_path),
                "viewport": {"width": 1440, "height": 1024},  # Default viewport for uploaded images
                "elements": [],  # No elements extracted from uploaded image
                "metadata": {"source": "upload"}
            }

            if figma_image_task:
                figma_data["image_exports"] = await figma_image_task

            if implementation_target == "app":
                app_normalization = options.get("app_normalization") or {}
                uploaded_figma_status_bar_height = app_normalization.get("uploaded_figma_status_bar_height")
                normalized_path = website_dir / "app_screenshot_normalized.png"
                normalization_metadata = normalize_app_screenshot(
                    figma_data=figma_data,
                    app_screenshot_path=str(target_path),
                    output_path=str(normalized_path),
                    exclude_top_system_bar=bool(app_normalization.get("exclude_top_system_bar", True)),
                    exclude_bottom_system_bar=bool(app_normalization.get("exclude_bottom_system_bar", True)),
                    platform=str(app_normalization.get("platform") or "android"),
                    device_density=float(app_normalization.get("device_density") or 0) or None,
                    uploaded_figma_status_bar_height=(
                        int(uploaded_figma_status_bar_height)
                        if uploaded_figma_status_bar_height is not None
                        else None
                    ),
                )
                if normalization_metadata.get("normalized"):
                    website_data["screenshot"] = str(normalized_path)
                    website_data["screenshot_path"] = str(normalized_path)
                website_data["metadata"] = {
                    **website_data.get("metadata", {}),
                    "raw_screenshot_path": str(target_path),
                    "normalization": normalization_metadata,
                    "implementation_target": implementation_target,
                    "implementation_source": implementation_source,
                }

        figma_crop_metadata = _crop_figma_status_bar_images(figma_data, options, implementation_target)
        figma_bottom_crop_metadata = _crop_figma_bottom_bar_images(figma_data, options, implementation_target)

        logger.info(
            "ParallelTiming stage=figma_website_parallel elapsed_ms=%d job_id=%s website_capture_ms=%d figma_image_export_ms=%d",
            int((time.perf_counter() - parallel_stage_start) * 1000),
            job_id,
            website_capture_elapsed_ms,
            figma_image_elapsed_ms,
        )

        _ensure_job_not_cancelled(job_id)
        
        await asyncio.sleep(1)  # Allow user to read the message

        _ensure_job_not_cancelled(job_id)
        
        job_storage.set_progress(job_id, ProgressUpdate(
            job_id=job_id, status="processing", progress=75,
            message="Step 3 of 4: Performing visual comparison...", current_step="visual comparison"
        ))
        
        comparator = UIComparator(
            color_tolerance=options.get("tolerance", {}).get("color", settings.COLOR_TOLERANCE),
            spacing_tolerance=options.get("tolerance", {}).get("spacing", settings.SPACING_TOLERANCE),
            dimension_tolerance=options.get("tolerance", {}).get("dimension", settings.SPACING_TOLERANCE)
        )

        report = comparator.compare(figma_data, website_data, output_dir, job_id, include_visual=False)
        report.implementation_target = implementation_target
        report.implementation_source = implementation_source
        normalization_metadata = (website_data.get("metadata") or {}).get("normalization")
        if normalization_metadata:
            report.decision_trace = {
                **(report.decision_trace or {}),
                "app_normalization": normalization_metadata,
            }
        if figma_crop_metadata.get("cropped"):
            report.decision_trace = {
                **(report.decision_trace or {}),
                "figma_status_bar_crop": figma_crop_metadata,
            }
        if figma_bottom_crop_metadata.get("cropped"):
            report.decision_trace = {
                **(report.decision_trace or {}),
                "figma_bottom_bar_crop": figma_bottom_crop_metadata,
            }
        has_figma_image = bool(figma_data.get("image_exports"))
        has_website_image = bool(website_data.get("screenshot") or website_data.get("screenshot_path"))
        should_run_visual_enrichment = (
            has_figma_image
            and has_website_image
            and getattr(report, "report_mode", "detailed") != "early_exit"
        )
        should_run_issue_preview_enrichment = (
            has_figma_image
            and has_website_image
            and getattr(report, "report_mode", "detailed") != "early_exit"
            and len(getattr(report, "differences", []) or []) > 0
        )
        report.visual_processing = should_run_visual_enrichment
        report.visual_status = "processing" if should_run_visual_enrichment else "not_started"
        report.issue_preview_processing = should_run_issue_preview_enrichment
        report.issue_preview_status = "processing" if should_run_issue_preview_enrichment else "not_started"
        
        await asyncio.sleep(1)  # Allow user to read the message

        _ensure_job_not_cancelled(job_id)
        
        job_storage.set_progress(job_id, ProgressUpdate(
            job_id=job_id, status="processing", progress=95,
            message="Step 4 of 4: Generating reports...", current_step="report generation"
        ))
        
        report_generator = ReportGenerator()
        
        json_report_path = output_dir / "report.json"
        _ensure_job_not_cancelled(job_id)
        report_generator.generate_json_report(report, json_report_path)
        
        if options.get("generate_html_report", True):
            _ensure_job_not_cancelled(job_id)
            html_report_path = output_dir / "report.html"
            comparison_data = history_db.get_comparison(job_id)
            comparison_number = comparison_data.get('comparison_number') if comparison_data else None
            report_generator.generate_html_report(report, html_report_path, comparison_number=comparison_number)
            report.report_html_url = f"/static/{job_id}/report.html"
        
        # Convert report to JSON-serializable dict
        report_dict = None
        if hasattr(report, 'dict'):
            try:
                import json
                report_dict = json.loads(report.json())
                report_dict = _attach_run_context(report_dict, options)
            except Exception as e:
                logger.warning(f"Failed to serialize report to JSON: {e}")
                report_dict = None
        
        history_db.update_comparison_result(
            job_id=job_id,
            match_score=report.summary.match_score,
            total_differences=report.summary.total_differences,
            critical_count=report.summary.critical,
            warning_count=report.summary.warnings,
            info_count=report.summary.info,
            status="completed",
            figma_screenshot_url=report.figma_screenshot_url if hasattr(report, 'figma_screenshot_url') else None,
            website_screenshot_url=report.website_screenshot_url if hasattr(report, 'website_screenshot_url') else None,
            visual_diff_url=report.visual_diff_url if hasattr(report, 'visual_diff_url') else None,
            report_json=report_dict
        )

        job_storage.set_progress(job_id, ProgressUpdate(
            job_id=job_id, status="completed", progress=100,
            message=(
                "Comparison complete! Final visual analysis is running in background..."
                if should_run_visual_enrichment
                else (
                    "Comparison complete! Generating issue previews in background..."
                    if should_run_issue_preview_enrichment
                    else "Comparison complete!"
                )
            )
        ))

        job_storage.set_result(job_id, report)

        if job_storage.is_cancelled(job_id):
            logger.info("Job %s cancelled before visual enrichment start", job_id)
            return

        if should_run_visual_enrichment:
            threading.Thread(
                target=_run_visual_enrichment_background,
                args=(job_id, report, figma_data, website_data, output_dir, options),
                daemon=True,
            ).start()
        elif should_run_issue_preview_enrichment:
            threading.Thread(
                target=_run_issue_preview_enrichment_background,
                args=(job_id, report, figma_data, website_data, output_dir, options),
                daemon=True,
            ).start()
        
        logger.info(f"Job {job_id} completed successfully")
        
    except JobCancelledError as e:
        logger.info("Job %s cancelled by user", job_id)
        _handle_cancelled_job(job_id, user_id, str(e))
    except Exception as e:
        if job_storage.is_cancelled(job_id):
            logger.info("Job %s cancelled during in-flight operation", job_id)
            _handle_cancelled_job(job_id, user_id, "Comparison stopped by user")
            return

        logger.error(f"Error processing job {job_id}: {e}", exc_info=True)

        if user_id:
            refund_result = user_db.refund_comparison_credit(user_id)
            if refund_result.get("ok") and refund_result.get("refunded"):
                logger.info("Refunded comparison credit for failed job %s and user %s", job_id, user_id)
            elif not refund_result.get("ok"):
                logger.warning("Failed to refund comparison credit for job %s and user %s", job_id, user_id)
        
        # Get user-friendly error message
        error_message = (
            f"{e.code}: {e}" if isinstance(e, GoogleComparisonActionRequired) else str(e)
        )
        if "err_name_not_resolved" in error_message.lower() or "name or service not known" in error_message.lower():
            error_message = "Cannot resolve the website domain. Please verify the URL is correct and the website exists."
        elif "connection refused" in error_message.lower():
            error_message = "Connection refused by the website. The website may be down or blocking automated access."
        elif "timeout" in error_message.lower() or "timed out" in error_message.lower():
            error_message = "Connection timeout. The website is taking too long to respond. Please try again later."
        elif "invalid website url" in error_message.lower():
            # Keep validation errors as-is
            pass
        
        job_storage.set_progress(job_id, ProgressUpdate(
            job_id=job_id,
            status="failed",
            progress=0,
            message=f"Comparison Failed: {error_message}"
        ))
        
        history_db.update_comparison_result(
            job_id=job_id,
            match_score=0,
            total_differences=0,
            critical_count=0,
            warning_count=0,
            info_count=0,
            status="failed"
        )
        
        error_report = DiffReport(
            job_id=job_id,
            status="failed",
            implementation_target=implementation_target,
            implementation_source=implementation_source,
            error=error_message
        )
        job_storage.set_result(job_id, error_report)


async def process_responsive_comparison(
    job_id: str,
    figma_input: dict,
    website_input: dict,
    viewports: List[dict],
    options: dict,
    project_name: Optional[str] = None,
    tags: Optional[List[str]] = None,
    user_id: Optional[str] = None,
):
    """
    Background task to process responsive comparison across multiple viewports.
    """
    try:
        _ensure_job_not_cancelled(job_id)
        job_storage.set_progress(job_id, ProgressUpdate(
            job_id=job_id,
            status="processing",
            progress=5,
            message="Validating inputs...",
            current_step="validation"
        ))
        
        # Validate inputs - responsive comparison only supports URL input for now
        if website_input["type"] != "url":
            raise ValueError("Responsive comparison only supports website URL input, not uploaded files.")
        
        is_valid, validation_error = validate_url(website_input["value"], check_dns=True)
        if not is_valid:
            raise ValueError(f"Invalid website URL: {validation_error}")
        
        logger.info(f"Website URL validation passed: {website_input['value']}")
        
        output_dir = Path(settings.OUTPUT_DIR) / job_id
        output_dir.mkdir(parents=True, exist_ok=True)

        _ensure_job_not_cancelled(job_id)
        
        history_db.save_comparison(
            job_id=job_id,
            figma_url=figma_input.get("value", ""),
            website_url=website_input["value"],
            viewport={"width": 1440, "height": 1024},
            viewport_name="responsive",
            project_name=project_name,
            tags=tags,
            user_id=user_id,
        )
        
        job_storage.set_progress(job_id, ProgressUpdate(
            job_id=job_id,
            status="processing",
            progress=8,
            message="Starting responsive comparison...",
            current_step="initialization"
        ))
        
        job_storage.set_progress(job_id, ProgressUpdate(
            job_id=job_id, status="processing", progress=10,
            message="Extracting Figma design data..."
        ))
        
        figma_extractor = FigmaExtractor(
            cancel_check=lambda: job_storage.is_cancelled(job_id),
            rate_limit_retry_callback=_build_figma_rate_limit_retry_handler(
                job_id, progress=10
            ),
        )
        figma_data = figma_extractor.extract_from_url(
            figma_url=figma_input["value"],
            access_token=figma_input.get("access_token", ""),
            node_id=figma_input.get("node_id"),
            output_dir=output_dir / "figma",
            force_refresh=bool(options.get("force_refresh", False)),
        )

        _ensure_job_not_cancelled(job_id)
        
        from app.models.schemas import ViewportResult, ResponsiveReport
        viewport_results = []
        total_viewports = len(viewports)
        
        for i, viewport in enumerate(viewports):
            _ensure_job_not_cancelled(job_id)
            viewport_name = viewport["name"]
            viewport_width = viewport["width"]
            viewport_height = viewport["height"]
            
            progress_base = 20 + (i * 70 // total_viewports)
            job_storage.set_progress(job_id, ProgressUpdate(
                job_id=job_id, status="processing", progress=progress_base,
                message=f"Analyzing {viewport_name} ({viewport_width}x{viewport_height})...",
                current_step=f"viewport_{viewport_name}"
            ))
            
            viewport_dir = output_dir / viewport_name
            viewport_dir.mkdir(parents=True, exist_ok=True)
            
            # Capture website with retry mechanism
            try:
                async def _selector_resolution_callback(selector_options: List[str]) -> Optional[str]:
                    selected = await wait_for_selector_choice(job_id, selector_options, wait_seconds=60)
                    if selected:
                        job_storage.set_progress(
                            job_id,
                            ProgressUpdate(
                                job_id=job_id,
                                status="processing",
                                progress=progress_base,
                                message=f"Selector received, continuing {viewport_name} analysis...",
                                current_step=f"viewport_{viewport_name}",
                            ),
                        )
                    return selected

                website_data = await retry_async(
                    analyze_website_async,
                    url=website_input["value"],
                    output_dir=viewport_dir / "website",
                    viewport={"width": viewport_width, "height": viewport_height},
                    timeout=settings.PLAYWRIGHT_TIMEOUT,
                    login_script=options.get("login_script"),
                    screenshot_mode=options.get("screenshot_mode", "fullpage"),
                    component_selector=options.get("component_selector"),
                    selector_resolution_callback=_selector_resolution_callback,
                    max_retries=3,
                    initial_delay=2.0,
                    backoff_factor=2.0
                )
            except NetworkError as e:
                raise Exception(f"Failed to capture {viewport_name} viewport: {str(e)}") from e

            _ensure_job_not_cancelled(job_id)
            
            comparator = UIComparator(
                color_tolerance=options.get("tolerance", {}).get("color", settings.COLOR_TOLERANCE),
                spacing_tolerance=options.get("tolerance", {}).get("spacing", settings.SPACING_TOLERANCE),
                dimension_tolerance=options.get("tolerance", {}).get("dimension", settings.SPACING_TOLERANCE)
            )
            
            report = comparator.compare(figma_data, website_data, viewport_dir, f"{job_id}_{viewport_name}")
            
            viewport_result = ViewportResult(
                viewport_name=viewport_name,
                viewport_width=viewport_width,
                viewport_height=viewport_height,
                match_score=report.summary.match_score,
                total_differences=report.summary.total_differences,
                critical=report.summary.critical,
                warnings=report.summary.warnings,
                info=report.summary.info,
                figma_screenshot_url=f"/static/{job_id}/{viewport_name}/figma/screenshot.png",
                website_screenshot_url=f"/static/{job_id}/{viewport_name}/website/website_screenshot.png",
                visual_diff_url=f"/static/{job_id}/{viewport_name}/visual_diff.png" if report.visual_diff_url else None,
                differences=report.differences
            )
            viewport_results.append(viewport_result)
            
            history_db.save_viewport_result(
                comparison_id=job_id,
                viewport_name=viewport_name,
                viewport_width=viewport_width,
                viewport_height=viewport_height,
                match_score=report.summary.match_score,
                total_differences=report.summary.total_differences
            )
        
        overall_score = sum(v.match_score for v in viewport_results) / len(viewport_results) if viewport_results else 0
        total_diffs = sum(v.total_differences for v in viewport_results)
        
        job_storage.set_progress(job_id, ProgressUpdate(
            job_id=job_id, status="processing", progress=95,
            message="Generating PDF report..."
        ))
        
        responsive_report = ResponsiveReport(
            job_id=job_id,
            status="completed",
            figma_url=figma_input.get("value"),
            website_url=website_input["value"],
            project_name=project_name,
            viewport_results=viewport_results,
            overall_match_score=overall_score,
            total_differences=total_diffs,
            report_pdf_url=f"/api/v1/report/{job_id}/responsive-pdf"
        )
        
        history_db.update_comparison_result(
            job_id=job_id,
            match_score=overall_score,
            total_differences=total_diffs,
            critical_count=sum(v.critical for v in viewport_results),
            warning_count=sum(v.warnings for v in viewport_results),
            info_count=sum(v.info for v in viewport_results),
            status="completed"
        )
        
        job_storage.set_progress(job_id, ProgressUpdate(
            job_id=job_id, status="completed", progress=100,
            message=f"Responsive comparison complete! Tested {len(viewports)} viewports."
        ))
        
        responsive_report_path = output_dir / "responsive_report.json"
        with open(responsive_report_path, 'w') as f:
            json.dump(responsive_report.model_dump(mode='json'), f, indent=2, default=str)
        
        logger.info(f"Responsive job {job_id} completed successfully")

    except JobCancelledError as e:
        logger.info("Responsive job %s cancelled by user", job_id)
        _handle_cancelled_job(job_id, user_id, str(e))
    except Exception as e:
        if job_storage.is_cancelled(job_id):
            logger.info("Responsive job %s cancelled during in-flight operation", job_id)
            _handle_cancelled_job(job_id, user_id, "Comparison stopped by user")
            return

        logger.error(f"Error processing responsive job {job_id}: {e}", exc_info=True)

        if user_id:
            refund_result = user_db.refund_comparison_credit(user_id)
            if refund_result.get("ok") and refund_result.get("refunded"):
                logger.info("Refunded comparison credit for failed responsive job %s and user %s", job_id, user_id)
            elif not refund_result.get("ok"):
                logger.warning("Failed to refund comparison credit for responsive job %s and user %s", job_id, user_id)
        
        job_storage.set_progress(job_id, ProgressUpdate(
            job_id=job_id,
            status="failed",
            progress=0,
            message=str(e)
        ))
        
        history_db.update_comparison_result(
            job_id=job_id,
            match_score=0,
            total_differences=0,
            critical_count=0,
            warning_count=0,
            info_count=0,
            status="failed"
        )
