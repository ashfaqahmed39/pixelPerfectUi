"""Background tasks for comparison processing."""

import logging
from pathlib import Path
from typing import Optional, List, Dict
import json
import shutil

from app.models.schemas import ProgressUpdate, DiffReport
from app.services.figma_extractor import FigmaExtractor
from app.services.web_analyzer import analyze_website_async
from app.services.comparator import UIComparator
from app.services.report_generator import ReportGenerator
from app.services.job_storage import job_storage
from app.services.comparison_service import history_db
from app.services.user_service import user_db
from app.config import get_settings
from app.utils.url_validator import validate_url
from app.utils.retry_handler import retry_async, NetworkError, get_user_friendly_error

logger = logging.getLogger(__name__)
settings = get_settings()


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
    tags: Optional[List[str]] = None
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
        import asyncio
        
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
            logger.info(f"Website URL validation passed: {website_input['value']}")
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
        
        viewport = options.get("viewport", {"width": 1440, "height": 1024})
        history_db.save_comparison(
            job_id=job_id,
            figma_url=figma_input.get("value", ""),
            website_url=website_input.get("value", "") if website_input["type"] == "url" else f"file://{website_input['value']}",
            viewport=viewport,
            viewport_name="desktop",
            project_name=project_name,
            tags=tags,
            user_id=user_id
        )
        
        await asyncio.sleep(1)  # Allow user to read the message
        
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
        
        figma_extractor = FigmaExtractor()

        if figma_input["type"] == "url":
            figma_data = figma_extractor.extract_from_url(
                figma_url=figma_input["value"],
                access_token=figma_input.get("access_token", ""),
                node_id=figma_input.get("node_id"),
                output_dir=output_dir / "figma"
            )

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
        
        await asyncio.sleep(1)  # Allow user to read the message
        
        if website_input["type"] == "file":
            website_step_message = "Step 2 of 4: Fetching Website Uploaded Image"
            website_current_step = "website fetch"
        else:
            website_step_message = "Step 2 of 4: Navigating and Capturing website screenshot..."
            website_current_step = "website capture"

        job_storage.set_progress(job_id, ProgressUpdate(
            job_id=job_id, status="processing", progress=50,
            message=website_step_message, current_step=website_current_step
        ))
        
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
                website_data = await retry_async(
                    analyze_website_async,
                    url=website_input["value"],
                    output_dir=output_dir / "website",
                    viewport=viewport,
                    timeout=settings.PLAYWRIGHT_TIMEOUT,
                    login_script=options.get("login_script"),
                    screenshot_mode=options.get("screenshot_mode", "fullpage"),
                    component_selector=options.get("component_selector"),
                    max_retries=3,
                    initial_delay=2.0,
                    backoff_factor=2.0
                )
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
        
        await asyncio.sleep(1)  # Allow user to read the message
        
        job_storage.set_progress(job_id, ProgressUpdate(
            job_id=job_id, status="processing", progress=75,
            message="Step 3 of 4: Performing visual comparison...", current_step="visual comparison"
        ))
        
        comparator = UIComparator(
            color_tolerance=options.get("tolerance", {}).get("color", settings.COLOR_TOLERANCE),
            spacing_tolerance=options.get("tolerance", {}).get("spacing", settings.SPACING_TOLERANCE),
            dimension_tolerance=options.get("tolerance", {}).get("dimension", settings.SPACING_TOLERANCE)
        )
        
        report = comparator.compare(figma_data, website_data, output_dir, job_id)
        
        await asyncio.sleep(1)  # Allow user to read the message
        
        job_storage.set_progress(job_id, ProgressUpdate(
            job_id=job_id, status="processing", progress=95,
            message="Step 4 of 4: Generating reports...", current_step="report generation"
        ))
        
        report_generator = ReportGenerator()
        
        json_report_path = output_dir / "report.json"
        report_generator.generate_json_report(report, json_report_path)
        
        if options.get("generate_html_report", True):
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
        
        if user_id:
            new_count = user_db.increment_comparison_count(user_id)
            logger.info(f"User {user_id} comparison count: {new_count}")
        
        job_storage.set_progress(job_id, ProgressUpdate(
            job_id=job_id, status="completed", progress=100,
            message="Comparison complete!"
        ))
        
        job_storage.set_result(job_id, report)
        
        logger.info(f"Job {job_id} completed successfully")
        
    except Exception as e:
        logger.error(f"Error processing job {job_id}: {e}", exc_info=True)
        
        # Get user-friendly error message
        error_message = str(e)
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
            error=str(e)
        )
        job_storage.set_result(job_id, error_report)


async def process_responsive_comparison(
    job_id: str,
    figma_input: dict,
    website_input: dict,
    viewports: List[dict],
    options: dict,
    project_name: Optional[str] = None,
    tags: Optional[List[str]] = None
):
    """
    Background task to process responsive comparison across multiple viewports.
    """
    try:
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
        
        history_db.save_comparison(
            job_id=job_id,
            figma_url=figma_input.get("value", ""),
            website_url=website_input["value"],
            viewport={"width": 1440, "height": 1024},
            viewport_name="responsive",
            project_name=project_name,
            tags=tags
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
        
        figma_extractor = FigmaExtractor()
        figma_data = figma_extractor.extract_from_url(
            figma_url=figma_input["value"],
            access_token=figma_input.get("access_token", ""),
            node_id=figma_input.get("node_id"),
            output_dir=output_dir / "figma"
        )
        
        from app.models.schemas import ViewportResult, ResponsiveReport
        viewport_results = []
        total_viewports = len(viewports)
        
        for i, viewport in enumerate(viewports):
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
                website_data = await retry_async(
                    analyze_website_async,
                    url=website_input["value"],
                    output_dir=viewport_dir / "website",
                    viewport={"width": viewport_width, "height": viewport_height},
                    timeout=settings.PLAYWRIGHT_TIMEOUT,
                    login_script=options.get("login_script"),
                    screenshot_mode=options.get("screenshot_mode", "fullpage"),
                    component_selector=options.get("component_selector"),
                    max_retries=3,
                    initial_delay=2.0,
                    backoff_factor=2.0
                )
            except NetworkError as e:
                raise Exception(f"Failed to capture {viewport_name} viewport: {str(e)}") from e
            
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
        
    except Exception as e:
        logger.error(f"Error processing responsive job {job_id}: {e}", exc_info=True)
        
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
