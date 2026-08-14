"""Authenticated Google browser profile setup and lifecycle endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.models.schemas import (
    DeleteResponse,
    GoogleBrowserProfileSummary,
    GoogleProfilePrepareRequest,
    GoogleProfilePrepareResponse,
    GoogleProfileSetupClickRequest,
    GoogleProfileSetupCompleteResponse,
    GoogleProfileSetupInteractionResponse,
    GoogleProfileSetupKeyRequest,
    GoogleProfileSetupScrollRequest,
    GoogleProfileSetupStartRequest,
    GoogleProfileSetupStartResponse,
    GoogleProfileSetupStatusResponse,
    GoogleProfileSetupTypeRequest,
)
from app.models.user import UserResponse
from app.services.auth import get_current_user_required
from app.services.google_profile_service import (
    GoogleProfileAccessError,
    get_owned_profile,
    get_profile_for_target,
    prepare_google_profile,
)
from app.services.google_profile_storage import GoogleProfileStorage
from app.services.google_browser_runtime import (
    GoogleRuntimeConfigurationError,
    google_runtime_capability,
    safe_url,
)
from app.services.google_url_security import validate_public_target_url
from app.services.google_setup_service import GoogleSetupNotFound, google_setup_service


router = APIRouter(prefix="/google-profiles", tags=["Google Profiles"])


def _setup_status(setup) -> GoogleProfileSetupStatusResponse:
    return GoogleProfileSetupStatusResponse(
        setup_id=setup.setup_id,
        profile_id=setup.profile_id,
        status=setup.status,
        stage=setup.stage,
        ready=setup.ready,
        auth_flow_started=setup.auth_flow_started,
        current_url=setup.current_url or None,
        expires_at=setup.expires_at,
        error=setup.error,
    )


def _interaction(setup) -> GoogleProfileSetupInteractionResponse:
    return GoogleProfileSetupInteractionResponse(
        setup_id=setup.setup_id,
        status=setup.status,
        stage=setup.stage,
        ready=setup.ready,
        auth_flow_started=setup.auth_flow_started,
        current_url=setup.current_url or None,
    )


def _profile_summary(profile) -> GoogleBrowserProfileSummary:
    return GoogleBrowserProfileSummary(
        id=profile.id,
        target_origin=profile.target_origin,
        login_url=safe_url(profile.login_url) if profile.login_url else None,
        masked_email=profile.masked_email,
        status=profile.status,
        last_saved_at=profile.last_saved_at,
        last_verified_at=profile.last_verified_at,
        last_used_at=profile.last_used_at,
        last_error=profile.last_error,
        created_at=profile.created_at,
        updated_at=profile.updated_at,
    )


async def _owned_setup(setup_id: str, owner_id: str):
    try:
        return await google_setup_service.get(setup_id, owner_id)
    except GoogleSetupNotFound as exc:
        raise HTTPException(status_code=404, detail="Google setup was not found") from exc


@router.post("/setup", response_model=GoogleProfileSetupStartResponse, status_code=201)
async def start_setup(
    payload: GoogleProfileSetupStartRequest,
    current_user: UserResponse = Depends(get_current_user_required),
    db: Session = Depends(get_db),
) -> GoogleProfileSetupStartResponse:
    try:
        setup = await google_setup_service.start(
            db, current_user.id, str(payload.target_url), payload.email, payload.password
        )
    except GoogleRuntimeConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return GoogleProfileSetupStartResponse(
        setup_id=setup.setup_id,
        profile_id=setup.profile_id,
        status=setup.status,
        expires_at=setup.expires_at,
    )


@router.get("/capability")
async def google_profile_capability() -> dict:
    return await google_runtime_capability()


@router.get("/setup/{setup_id}", response_model=GoogleProfileSetupStatusResponse)
async def setup_status(
    setup_id: str,
    current_user: UserResponse = Depends(get_current_user_required),
) -> GoogleProfileSetupStatusResponse:
    return _setup_status(await _owned_setup(setup_id, current_user.id))


@router.get("/setup/{setup_id}/frame")
async def setup_frame(
    setup_id: str,
    current_user: UserResponse = Depends(get_current_user_required),
) -> Response:
    try:
        frame = await google_setup_service.frame(setup_id, current_user.id)
    except GoogleSetupNotFound as exc:
        raise HTTPException(status_code=404, detail="Google setup was not found") from exc
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return Response(
        content=frame,
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store, max-age=0", "Pragma": "no-cache"},
    )


@router.post("/setup/{setup_id}/click", response_model=GoogleProfileSetupInteractionResponse)
async def setup_click(
    setup_id: str,
    payload: GoogleProfileSetupClickRequest,
    current_user: UserResponse = Depends(get_current_user_required),
) -> GoogleProfileSetupInteractionResponse:
    try:
        setup = await google_setup_service.click(
            setup_id, current_user.id, payload.x, payload.y,
            payload.display_width, payload.display_height,
        )
        return _interaction(setup)
    except GoogleSetupNotFound as exc:
        raise HTTPException(status_code=404, detail="Google setup was not found") from exc


@router.post("/setup/{setup_id}/type", response_model=GoogleProfileSetupInteractionResponse)
async def setup_type(
    setup_id: str,
    payload: GoogleProfileSetupTypeRequest,
    current_user: UserResponse = Depends(get_current_user_required),
) -> GoogleProfileSetupInteractionResponse:
    try:
        return _interaction(await google_setup_service.type(setup_id, current_user.id, payload.text))
    except GoogleSetupNotFound as exc:
        raise HTTPException(status_code=404, detail="Google setup was not found") from exc


@router.post("/setup/{setup_id}/key", response_model=GoogleProfileSetupInteractionResponse)
async def setup_key(
    setup_id: str,
    payload: GoogleProfileSetupKeyRequest,
    current_user: UserResponse = Depends(get_current_user_required),
) -> GoogleProfileSetupInteractionResponse:
    try:
        return _interaction(await google_setup_service.key(setup_id, current_user.id, payload.key))
    except GoogleSetupNotFound as exc:
        raise HTTPException(status_code=404, detail="Google setup was not found") from exc


@router.post("/setup/{setup_id}/scroll", response_model=GoogleProfileSetupInteractionResponse)
async def setup_scroll(
    setup_id: str,
    payload: GoogleProfileSetupScrollRequest,
    current_user: UserResponse = Depends(get_current_user_required),
) -> GoogleProfileSetupInteractionResponse:
    try:
        return _interaction(
            await google_setup_service.scroll(
                setup_id, current_user.id, payload.delta_x, payload.delta_y
            )
        )
    except GoogleSetupNotFound as exc:
        raise HTTPException(status_code=404, detail="Google setup was not found") from exc


@router.post("/setup/{setup_id}/complete", response_model=GoogleProfileSetupCompleteResponse)
async def complete_setup(
    setup_id: str,
    current_user: UserResponse = Depends(get_current_user_required),
    db: Session = Depends(get_db),
) -> GoogleProfileSetupCompleteResponse:
    try:
        profile = await google_setup_service.complete(db, setup_id, current_user.id)
    except GoogleSetupNotFound as exc:
        raise HTTPException(status_code=404, detail="Google setup was not found") from exc
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return GoogleProfileSetupCompleteResponse(
        profile_id=profile.id,
        status=profile.status,
        masked_email=profile.masked_email,
        target_origin=profile.target_origin,
    )


@router.delete("/setup/{setup_id}", response_model=DeleteResponse)
async def cancel_setup(
    setup_id: str,
    current_user: UserResponse = Depends(get_current_user_required),
) -> DeleteResponse:
    try:
        await google_setup_service.cancel(setup_id, current_user.id)
    except GoogleSetupNotFound as exc:
        raise HTTPException(status_code=404, detail="Google setup was not found") from exc
    return DeleteResponse(message="Google setup cancelled")


@router.get("", response_model=GoogleBrowserProfileSummary)
async def profile_by_target(
    target_url: str = Query(...),
    current_user: UserResponse = Depends(get_current_user_required),
    db: Session = Depends(get_db),
) -> GoogleBrowserProfileSummary:
    try:
        await validate_public_target_url(target_url)
        profile = get_profile_for_target(db, current_user.id, target_url)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if profile is None:
        raise HTTPException(status_code=404, detail="Google profile was not found")
    return _profile_summary(profile)


@router.post("/{profile_id}/prepare", response_model=GoogleProfilePrepareResponse)
async def prepare_profile(
    profile_id: str,
    payload: GoogleProfilePrepareRequest,
    current_user: UserResponse = Depends(get_current_user_required),
    db: Session = Depends(get_db),
) -> GoogleProfilePrepareResponse:
    try:
        await validate_public_target_url(str(payload.target_url))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        profile = get_owned_profile(db, profile_id, current_user.id, str(payload.target_url))
    except GoogleProfileAccessError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    credentials = payload.credentials
    result = await prepare_google_profile(
        db,
        profile,
        str(payload.target_url),
        credentials.email if credentials else None,
        credentials.password if credentials else None,
    )
    return GoogleProfilePrepareResponse(profile_id=profile.id, status=profile.status, **result)


@router.delete("/{profile_id}", response_model=DeleteResponse)
async def delete_profile(
    profile_id: str,
    current_user: UserResponse = Depends(get_current_user_required),
    db: Session = Depends(get_db),
) -> DeleteResponse:
    try:
        profile = get_owned_profile(db, profile_id, current_user.id)
    except GoogleProfileAccessError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    storage = GoogleProfileStorage()
    canonical_id = profile.id
    db.rollback()
    async with storage.operation_lock(canonical_id):
        profile = get_owned_profile(db, canonical_id, current_user.id)
        db.rollback()
        storage.delete(canonical_id)
        profile = get_owned_profile(db, canonical_id, current_user.id)
        db.delete(profile)
        db.commit()
    return DeleteResponse(message="Google profile deleted")
