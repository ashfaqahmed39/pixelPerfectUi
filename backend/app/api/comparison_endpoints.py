"""Comparison endpoints for Figma-Website comparison."""

from fastapi import APIRouter, HTTPException, BackgroundTasks, Depends, UploadFile, File, Body
from typing import Optional, List
import uuid
import logging
from pathlib import Path
import json
from pydantic import BaseModel, Field

from app.models.schemas import (
    ComparisonRequest,
    ComparisonResponse,
    DiffReport,
    ProgressUpdate,
    ResponsiveComparisonRequest,
    ResponsiveReport,
    HealthCheckResponse,
    JobListResponse,
    JobListItem,
    DeleteResponse
)
from app.models.user import ComparisonFormDefaultsResponse, ReportViewDefaultsResponse, UserResponse
from app.services.auth import get_current_user
from app.services.user_service import user_db
from app.services.figma_extractor import (
    FigmaExtractor,
    build_request_key,
    get_effective_request_node_id,
    get_token_request_cooldown_remaining,
    register_token_request,
    will_figma_extraction_use_cache,
)
from app.services.job_storage import job_storage
from app.services.comparison_service import history_db
from app.services.system_config_service import system_config_service
from app.utils.image_utils import create_visual_diff
from app.config import get_settings
from app.db.base import get_db
from app.services.google_profile_service import GoogleProfileAccessError, get_owned_profile
from app.services.google_profile_storage import GoogleProfileStorage
from app.services.google_url_security import validate_public_target_url
from sqlalchemy.orm import Session
from app.tasks.comparison_tasks import (
    enqueue_comparison_job,
    enqueue_responsive_comparison_job,
    submit_selector_choice,
)
import shutil

logger = logging.getLogger(__name__)
settings = get_settings()

router = APIRouter()


class IgnoreDifferencesRequest(BaseModel):
    ignored_difference_ids: List[str] = Field(default_factory=list)


class SelectorChoiceRequest(BaseModel):
    selector: str = Field(..., min_length=1)


def _resolve_static_url_to_output_path(static_url: str) -> Path:
    """Resolve /static/... URL to a safe local output path."""
    if not static_url or not static_url.startswith("/static/"):
        raise ValueError("Unsupported static URL")

    relative_path = static_url[len("/static/") :]
    if not relative_path:
        raise ValueError("Empty static URL path")

    output_root = Path(settings.OUTPUT_DIR).resolve()
    resolved = (output_root / relative_path).resolve()

    if output_root != resolved and output_root not in resolved.parents:
        raise ValueError("Resolved path is outside output directory")

    return resolved


def _build_cooldown_detail(remaining: int, force_refresh: bool) -> dict:
    from datetime import datetime, timedelta

    cooldown_ends_at = (datetime.utcnow() + timedelta(seconds=remaining)).isoformat() + "Z"
    reason = "force_refresh_blocked" if force_refresh else "fresh_request_blocked"
    message = (
        "Please wait before starting another comparison. "
        f"This token is on cooldown for {remaining} seconds."
    )

    return {
        "success": False,
        "error_code": "COOLDOWN_ACTIVE",
        "message": message,
        "cooldown_remaining_seconds": remaining,
        "cooldown_ends_at": cooldown_ends_at,
        "reason": reason,
        "error": {
            "code": "COOLDOWN_ACTIVE",
            "message": message,
            "cooldown_remaining_seconds": remaining,
            "cooldown_ends_at": cooldown_ends_at,
            "reason": reason,
        },
    }


def _severity_key(value: object) -> str:
    return str(getattr(value, "value", value)).lower().strip()


def _calculate_detail_score(critical: int, warning: int, info: int) -> float:
    penalty = (critical * 7.0) + (warning * 3.0) + (info * 1.0)
    return round(max(0.0, 100.0 - penalty), 1)


def _is_app_report(report: DiffReport) -> bool:
    return getattr(report, "implementation_target", "website") == "app"


def _recalculate_report_for_ignored(report: DiffReport, ignored_ids: List[str]) -> DiffReport:
    ignored_set = {str(item) for item in ignored_ids if item}
    existing_ids = {diff.id for diff in report.differences}
    ignored_set = ignored_set.intersection(existing_ids)

    active = [diff for diff in report.differences if diff.id not in ignored_set]
    critical = sum(1 for diff in active if _severity_key(diff.severity) == "critical")
    warning = sum(1 for diff in active if _severity_key(diff.severity) == "warning")
    info = sum(1 for diff in active if _severity_key(diff.severity) == "info")
    detail_score = _calculate_detail_score(critical, warning, info)

    old_stage1 = report.stage_1_detail_score if report.stage_1_detail_score is not None else detail_score
    old_match = float(report.summary.match_score or 0.0)
    visual_score = 0.0
    if report.report_mode != "early_exit":
        try:
            # Prefer explicit visual signal from decision trace when present.
            decision_visual = (((report.decision_trace or {}).get("signals") or {}).get("visual_signal"))
            if decision_visual is not None:
                visual_score = max(0.0, min(100.0, float(decision_visual) * 100.0))
            else:
                visual_score = (old_match - (float(old_stage1) * 0.70)) / 0.30
                visual_score = max(0.0, min(100.0, visual_score))
        except Exception:
            visual_score = 0.0

    match_score = old_match
    if report.report_mode != "early_exit":
        if _is_app_report(report):
            match_score = round(max(0.0, min(100.0, visual_score)), 1)
        else:
            match_score = round(max(0.0, min(100.0, (detail_score * 0.70) + (visual_score * 0.30))), 1)

    report.summary.total_differences = len(active)
    report.summary.critical = critical
    report.summary.warnings = warning
    report.summary.info = info
    report.summary.match_score = match_score
    report.stage_1_detail_score = detail_score
    report.overall_match_score = match_score
    report.severity_summary = {
        "critical": critical,
        "warning": warning,
        "info": info,
    }
    report.ignored_difference_ids = sorted(list(ignored_set))
    report.ignored_count = len(ignored_set)
    return report


@router.post("/compare", response_model=ComparisonResponse)
async def create_comparison(
    request: ComparisonRequest,
    background_tasks: BackgroundTasks,
    current_user: Optional[UserResponse] = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ComparisonResponse:
    """Create a new UI comparison job."""
    figma_token_cooldown_seconds: Optional[int] = None

    google_profile_id = request.options.google_profile_id if request.options else None
    if google_profile_id:
        if current_user is None:
            raise HTTPException(status_code=401, detail="Authentication is required for Google profiles")
        if request.implementation_target != "website" or request.website_input.type != "url":
            raise HTTPException(
                status_code=422,
                detail="Google profiles can only be used with website URL comparisons",
            )
        try:
            await validate_public_target_url(request.website_input.value)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        try:
            profile = get_owned_profile(
                db, google_profile_id, current_user.id, request.website_input.value
            )
            profile_ready = profile.status == "ready" and bool(profile.encrypted_profile_path)
            archive_ready = GoogleProfileStorage().archive_path(profile.id).is_file()
            db.rollback()
        except GoogleProfileAccessError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        if not profile_ready or not archive_ready:
            raise HTTPException(
                status_code=409,
                detail="The saved Google session is not ready. Reconnect it before comparison.",
            )

    if request.figma_input.type == "url":
        token = (request.figma_input.access_token or "").strip()
        if token:
            extractor = FigmaExtractor()
            file_key = extractor.extract_file_key(request.figma_input.value)
            node_id = get_effective_request_node_id(request.figma_input.value, request.figma_input.node_id)
            force_refresh = bool(request.options and request.options.force_refresh)
            cooldown_seconds = system_config_service.get_figma_request_cooldown_seconds()

            if file_key:
                request_key = build_request_key(file_key, node_id)
                can_use_cache = will_figma_extraction_use_cache(
                    file_key=file_key,
                    node_id=node_id,
                    force_refresh=force_refresh,
                )

                remaining = get_token_request_cooldown_remaining(
                    token,
                    request_key=request_key,
                    force_refresh=force_refresh,
                    can_use_cache=can_use_cache,
                )
                if remaining > 0:
                    raise HTTPException(
                        status_code=429,
                        detail=_build_cooldown_detail(remaining, force_refresh=force_refresh),
                    )

                if not can_use_cache or force_refresh:
                    register_token_request(token, request_key=request_key, cooldown_seconds=cooldown_seconds)
                    if cooldown_seconds > 0:
                        figma_token_cooldown_seconds = cooldown_seconds

    if current_user:
        quota_result = user_db.consume_comparison_credit(current_user.id)
        if not quota_result.get("ok"):
            reason = quota_result.get("reason")
            if reason == "inactive":
                raise HTTPException(status_code=403, detail="Your account is inactive")
            if reason == "limit_reached":
                if current_user.role != "admin":
                    raise HTTPException(
                        status_code=403,
                        detail=(
                            "Your free comparison limit has been reached "
                            f"({quota_result.get('comparison_used', 0)}/{quota_result.get('comparison_limit', 0)} used). "
                            "Please buy more comparisons to continue."
                        ),
                    )
            raise HTTPException(status_code=400, detail="Unable to validate comparison quota")

    job_id = str(uuid.uuid4())
    user_id = current_user.id if current_user else None
    
    logger.info(f"Creating comparison job {job_id} for user {user_id}")
    
    job_storage.set_progress(job_id, ProgressUpdate(
        job_id=job_id,
        status="queued",
        progress=0,
        message="Job queued for processing"
    ))
    
    enqueue_comparison_job(
        job_id=job_id,
        figma_input=request.figma_input.model_dump(),
        website_input=request.website_input.model_dump(),
        options=request.options.model_dump() if request.options else {},
        user_id=user_id,
        project_name=None,
        tags=None,
        implementation_target=request.implementation_target,
        implementation_source=request.implementation_source,
    )
    
    return ComparisonResponse(
        job_id=job_id,
        status="queued",
        message="Comparison job created successfully",
        progress_url=f"/api/v1/progress/{job_id}",
        report_url=f"/api/v1/report/{job_id}",
        figma_token_cooldown_seconds=figma_token_cooldown_seconds,
    )


@router.get("/comparison-form-defaults", response_model=ComparisonFormDefaultsResponse)
async def get_comparison_form_defaults() -> ComparisonFormDefaultsResponse:
    """Return public-safe defaults for the comparison form."""
    return ComparisonFormDefaultsResponse(**system_config_service.get_comparison_form_defaults())


@router.get("/report-view-defaults", response_model=ReportViewDefaultsResponse)
async def get_report_view_defaults() -> ReportViewDefaultsResponse:
    """Return public-safe visual comparison tab order and defaults."""
    return ReportViewDefaultsResponse(**system_config_service.get_report_view_defaults())


@router.post("/compare/cooldown-status")
async def get_comparison_cooldown_status(payload: dict = Body(...)) -> dict:
    """Get real-time cooldown status for a specific Figma request."""
    figma_url = (payload.get("figma_url") or "").strip()
    access_token = (payload.get("access_token") or "").strip()
    node_id = payload.get("node_id")
    force_refresh = bool(payload.get("force_refresh", False))
    cooldown_seconds = system_config_service.get_figma_request_cooldown_seconds()

    if not figma_url or not access_token:
        return {
            "success": True,
            "blocked": False,
            "can_use_cache": False,
            "cooldown_remaining_seconds": 0,
            "cooldown_ends_at": None,
            "reason": "missing_input",
            "cooldown_window_seconds": cooldown_seconds,
        }

    extractor = FigmaExtractor()
    file_key = extractor.extract_file_key(figma_url)
    if not file_key:
        return {
            "success": True,
            "blocked": False,
            "can_use_cache": False,
            "cooldown_remaining_seconds": 0,
            "cooldown_ends_at": None,
            "reason": "invalid_figma_url",
            "cooldown_window_seconds": cooldown_seconds,
        }

    effective_node_id = get_effective_request_node_id(figma_url, node_id)
    request_key = build_request_key(file_key, effective_node_id)
    can_use_cache = will_figma_extraction_use_cache(
        file_key=file_key,
        node_id=effective_node_id,
        force_refresh=force_refresh,
    )
    remaining = get_token_request_cooldown_remaining(
        access_token,
        request_key=request_key,
        force_refresh=force_refresh,
        can_use_cache=can_use_cache,
    )

    blocked = remaining > 0
    cooldown_ends_at = None
    if blocked:
        from datetime import datetime, timedelta

        cooldown_ends_at = (datetime.utcnow() + timedelta(seconds=remaining)).isoformat() + "Z"

    if blocked:
        reason = "force_refresh_blocked" if force_refresh else "fresh_request_blocked"
    elif not force_refresh and can_use_cache:
        reason = "cache_reuse_allowed"
    else:
        reason = "fresh_request_allowed"

    return {
        "success": True,
        "blocked": blocked,
        "can_use_cache": can_use_cache,
        "cooldown_remaining_seconds": remaining,
        "cooldown_ends_at": cooldown_ends_at,
        "reason": reason,
        "cooldown_window_seconds": cooldown_seconds,
    }


ALLOWED_IMAGE_TYPES = {"image/png", "image/jpeg", "image/svg+xml"}
ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".svg"}


@router.post("/upload/image")
async def upload_image(file: UploadFile = File(...)) -> dict:
    """Upload design image file for Figma upload mode."""
    if file.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(status_code=400, detail="Invalid file type. Allowed: PNG, JPEG, JPG, SVG")

    extension = Path(file.filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Invalid file extension. Allowed: .png, .jpg, .jpeg, .svg")

    content = await file.read()
    max_size = settings.MAX_UPLOAD_SIZE
    if len(content) > max_size:
        raise HTTPException(status_code=400, detail=f"File too large. Max {max_size/(1024*1024):.1f} MB")

    upload_folder = Path(settings.UPLOAD_DIR) / "images"
    upload_folder.mkdir(parents=True, exist_ok=True)

    image_id = str(uuid.uuid4())
    filename = f"{image_id}{extension}"
    target_path = upload_folder / filename

    with open(target_path, "wb") as f:
        f.write(content)

    return {
        "success": True,
        "file_id": image_id,
        "filename": file.filename,
        "file_type": file.content_type,
        "file_size": len(content),
        "upload_path": str(target_path),
        "relative_path": f"uploads/images/{filename}",
        "message": "Image uploaded successfully"
    }


@router.get("/report/{job_id}", response_model=DiffReport)
async def get_report(job_id: str) -> DiffReport:
    """Get comparison report for a job."""
    result = job_storage.get_result(job_id)
    if result:
        return result
    
    progress = job_storage.get_progress(job_id)
    if progress:
        if progress.status == "processing" or progress.status == "queued":
            raise HTTPException(
                status_code=202,
                detail=f"Job is still processing: {progress.message}"
            )
    
    report_path = Path(settings.OUTPUT_DIR) / job_id / "report.json"
    if report_path.exists():
        try:
            with open(report_path, 'r') as f:
                report_data = json.load(f)
            report = DiffReport(**report_data)
            job_storage.set_result(job_id, report)
            return report
        except Exception as e:
            logger.error(f"Failed to load report from file: {e}")
    
    raise HTTPException(status_code=404, detail="Job not found")


@router.post("/report/{job_id}/ignore", response_model=DiffReport)
async def update_ignored_differences(
    job_id: str,
    payload: IgnoreDifferencesRequest,
    current_user: Optional[UserResponse] = Depends(get_current_user),
) -> DiffReport:
    """Persist ignored differences, recalculate score/summary, and update history snapshot."""
    comparison = history_db.get_comparison(job_id)
    if comparison and current_user and current_user.role != "admin":
        owner_id = comparison.get("user_id")
        if owner_id and owner_id != current_user.id:
            raise HTTPException(status_code=403, detail="You can only update your own reports")

    report = await get_report(job_id)
    if report.status != "completed":
        raise HTTPException(status_code=400, detail="Report not yet completed")

    updated_report = _recalculate_report_for_ignored(report, payload.ignored_difference_ids)
    updated_report_json = json.loads(updated_report.model_dump_json())

    history_db.update_comparison_result(
        job_id=job_id,
        match_score=updated_report.summary.match_score,
        total_differences=updated_report.summary.total_differences,
        critical_count=updated_report.summary.critical,
        warning_count=updated_report.summary.warnings,
        info_count=updated_report.summary.info,
        status="completed",
        report_json=updated_report_json,
        figma_screenshot_url=updated_report.figma_screenshot_url,
        website_screenshot_url=updated_report.website_screenshot_url,
        visual_diff_url=updated_report.visual_diff_url,
    )

    try:
        output_dir = Path(settings.OUTPUT_DIR) / job_id
        output_dir.mkdir(parents=True, exist_ok=True)
        report_path = output_dir / "report.json"
        with open(report_path, "w", encoding="utf-8") as report_file:
            json.dump(updated_report_json, report_file, indent=2)
    except Exception as exc:
        logger.warning("Failed to persist ignored-difference report file for %s: %s", job_id, exc)

    job_storage.set_result(job_id, updated_report)
    return updated_report


@router.post("/report/{job_id}/visual-diff/high-res")
async def generate_high_res_visual_diff(job_id: str) -> dict:
    """Generate full-resolution visual diff artifact on demand."""
    report = await get_report(job_id)

    if not report.figma_screenshot_url or not report.website_screenshot_url:
        raise HTTPException(status_code=400, detail="Screenshots are required to generate high-res visual diff")

    try:
        figma_img_path = _resolve_static_url_to_output_path(report.figma_screenshot_url)
        website_img_path = _resolve_static_url_to_output_path(report.website_screenshot_url)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    if not figma_img_path.exists() or not website_img_path.exists():
        raise HTTPException(status_code=404, detail="Screenshot files not found for high-res visual diff generation")

    output_dir = Path(settings.OUTPUT_DIR) / job_id
    output_dir.mkdir(parents=True, exist_ok=True)
    high_res_output_path = output_dir / "visual_diff_full.png"

    if not high_res_output_path.exists():
        logger.info("Generating high-res visual diff for job %s", job_id)
        create_visual_diff(
            str(figma_img_path),
            str(website_img_path),
            str(high_res_output_path),
            mode="side-by-side",
            max_height=None,
            allow_upscale=False,
            png_compress_level=3,
        )

    return {
        "job_id": job_id,
        "status": "ready",
        "visual_diff_url": f"/static/{job_id}/visual_diff_full.png",
        "preview_visual_diff_url": report.visual_diff_url,
    }


@router.get("/progress/{job_id}", response_model=ProgressUpdate)
async def get_progress(job_id: str) -> ProgressUpdate:
    """Get progress for a comparison job."""
    progress = job_storage.get_progress(job_id)
    if not progress:
        raise HTTPException(status_code=404, detail="Job not found")
    
    return progress


@router.get("/jobs", response_model=JobListResponse)
async def list_jobs() -> JobListResponse:
    """List all jobs."""
    jobs = {}
    for jid in job_storage.list_jobs():
        progress = job_storage.get_progress(jid)
        if progress:
            jobs[jid] = JobListItem(
                status=progress.status,
                progress=progress.progress,
                message=progress.message
            )
    return JobListResponse(jobs=jobs, storage_stats=job_storage.get_stats())


@router.delete("/job/{job_id}", response_model=DeleteResponse)
async def delete_job(job_id: str) -> DeleteResponse:
    """Delete a job and its results."""
    job_storage.delete_job(job_id)
    
    output_dir = Path(settings.OUTPUT_DIR) / job_id
    if output_dir.exists():
        shutil.rmtree(output_dir)
    
    return DeleteResponse(message=f"Job {job_id} deleted successfully")


@router.post("/job/{job_id}/cancel", response_model=DeleteResponse)
async def cancel_job(
    job_id: str,
    current_user: Optional[UserResponse] = Depends(get_current_user),
) -> DeleteResponse:
    """Cancel an in-progress comparison job."""
    comparison = history_db.get_comparison(job_id)
    if comparison and current_user and current_user.role != "admin":
        owner_id = comparison.get("user_id")
        if owner_id and owner_id != current_user.id:
            raise HTTPException(status_code=403, detail="You can only cancel your own jobs")

    existing_progress = job_storage.get_progress(job_id)
    if existing_progress and existing_progress.status in {"completed", "failed", "cancelled"}:
        return DeleteResponse(message=f"Job {job_id} is already {existing_progress.status}")

    job_storage.cancel_job(job_id, message="Comparison stopped by user")

    owner_id = comparison.get("user_id") if comparison else None
    if owner_id and job_storage.claim_cancel_refund(job_id):
        refund_result = user_db.refund_comparison_credit(owner_id)
        if refund_result.get("ok") and refund_result.get("refunded"):
            logger.info("Refunded comparison credit immediately on cancel for job %s", job_id)
        elif not refund_result.get("ok"):
            logger.warning("Failed immediate refund on cancel for job %s", job_id)

    return DeleteResponse(message=f"Job {job_id} cancellation requested")


@router.post("/job/{job_id}/selector")
async def select_component_selector(job_id: str, payload: SelectorChoiceRequest) -> dict:
    """Submit selector choice for an in-progress component-capture job."""
    result = submit_selector_choice(job_id, payload.selector)
    if result.get("ok"):
        return result

    code = str(result.get("code") or "").upper()
    if code in {"SELECTION_WINDOW_EXPIRED", "NO_PENDING_SELECTION", "SELECTION_NOT_ACTIVE"}:
        raise HTTPException(status_code=409, detail=result)
    if code in {"INVALID_SELECTOR", "SELECTOR_NOT_ALLOWED"}:
        raise HTTPException(status_code=400, detail=result)
    raise HTTPException(status_code=500, detail=result)


@router.get("/health", response_model=HealthCheckResponse)
async def health_check() -> HealthCheckResponse:
    """Health check endpoint."""
    return HealthCheckResponse(
        status="healthy",
        service="figma-website-diff",
        version="1.0.2"
    )


@router.post("/compare/responsive", response_model=ComparisonResponse)
async def create_responsive_comparison(
    request: ResponsiveComparisonRequest,
    background_tasks: BackgroundTasks,
    current_user: Optional[UserResponse] = Depends(get_current_user),
) -> ComparisonResponse:
    """Create a responsive UI comparison job that tests multiple viewports."""
    figma_token_cooldown_seconds: Optional[int] = None

    if request.options and request.options.google_profile_id:
        raise HTTPException(
            status_code=422,
            detail="Google profiles are not supported for responsive comparison jobs",
        )

    if request.figma_input.type == "url":
        token = (request.figma_input.access_token or "").strip()
        if token:
            extractor = FigmaExtractor()
            file_key = extractor.extract_file_key(request.figma_input.value)
            node_id = get_effective_request_node_id(request.figma_input.value, request.figma_input.node_id)
            force_refresh = bool(request.options and request.options.force_refresh)
            cooldown_seconds = system_config_service.get_figma_request_cooldown_seconds()

            if file_key:
                request_key = build_request_key(file_key, node_id)
                can_use_cache = will_figma_extraction_use_cache(
                    file_key=file_key,
                    node_id=node_id,
                    force_refresh=force_refresh,
                )

                remaining = get_token_request_cooldown_remaining(
                    token,
                    request_key=request_key,
                    force_refresh=force_refresh,
                    can_use_cache=can_use_cache,
                )
                if remaining > 0:
                    raise HTTPException(
                        status_code=429,
                        detail=_build_cooldown_detail(remaining, force_refresh=force_refresh),
                    )

                if not can_use_cache or force_refresh:
                    register_token_request(token, request_key=request_key, cooldown_seconds=cooldown_seconds)
                    if cooldown_seconds > 0:
                        figma_token_cooldown_seconds = cooldown_seconds

    if current_user:
        quota_result = user_db.consume_comparison_credit(current_user.id)
        if not quota_result.get("ok"):
            reason = quota_result.get("reason")
            if reason == "inactive":
                raise HTTPException(status_code=403, detail="Your account is inactive")
            if reason == "limit_reached":
                if current_user.role != "admin":
                    raise HTTPException(
                        status_code=403,
                        detail=(
                            "Your free comparison limit has been reached "
                            f"({quota_result.get('comparison_used', 0)}/{quota_result.get('comparison_limit', 0)} used). "
                            "Please buy more comparisons to continue."
                        ),
                    )
            raise HTTPException(status_code=400, detail="Unable to validate comparison quota")

    job_id = str(uuid.uuid4())
    user_id = current_user.id if current_user else None
    
    logger.info(f"Creating responsive comparison job {job_id} with {len(request.viewports)} viewports")
    
    job_storage.set_progress(job_id, ProgressUpdate(
        job_id=job_id,
        status="queued",
        progress=0,
        message=f"Queued for processing ({len(request.viewports)} viewports)"
    ))
    
    enqueue_responsive_comparison_job(
        job_id=job_id,
        figma_input=request.figma_input.model_dump(),
        website_input=request.website_input.model_dump(),
        viewports=[v.model_dump() for v in request.viewports],
        options=request.options.model_dump() if request.options else {},
        project_name=request.project_name,
        tags=request.tags,
        user_id=user_id,
    )
    
    return ComparisonResponse(
        job_id=job_id,
        status="queued",
        message=f"Responsive comparison job created with {len(request.viewports)} viewports",
        progress_url=f"/api/v1/progress/{job_id}",
        report_url=f"/api/v1/report/{job_id}/responsive",
        figma_token_cooldown_seconds=figma_token_cooldown_seconds,
    )


@router.get("/report/{job_id}/responsive", response_model=ResponsiveReport)
async def get_responsive_report(job_id: str) -> ResponsiveReport:
    """Get responsive comparison report."""
    progress = job_storage.get_progress(job_id)
    if progress and progress.status in ["processing", "queued"]:
        raise HTTPException(
            status_code=202,
            detail=f"Job is still processing: {progress.message}"
        )
    
    report_path = Path(settings.OUTPUT_DIR) / job_id / "responsive_report.json"
    if report_path.exists():
        try:
            with open(report_path, 'r') as f:
                report_data = json.load(f)
            return ResponsiveReport(**report_data)
        except Exception as e:
            logger.error(f"Failed to load responsive report: {e}")
    
    raise HTTPException(status_code=404, detail="Responsive job not found")
