"""Google profile ownership, prepare, and authenticated comparison orchestration."""

from datetime import datetime
from pathlib import Path
from typing import Awaitable, Callable, Optional

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import GoogleBrowserProfile
from app.services.google_browser_runtime import (
    GoogleActionRequired,
    GoogleBrowserRuntime,
    GoogleSessionInvalid,
    automatic_google_login,
    normalize_origin,
    verify_target_page,
)
from app.services.google_profile_storage import GoogleProfileStorage
from app.services.google_url_security import validate_public_target_url
from app.services.web_analyzer import WebsiteAnalyzer


class GoogleProfileAccessError(ValueError):
    pass


class GoogleComparisonActionRequired(RuntimeError):
    code = "GOOGLE_ACTION_REQUIRED"


def get_owned_profile(
    db: Session,
    profile_id: str,
    owner_id: str,
    target_url: Optional[str] = None,
) -> GoogleBrowserProfile:
    profile = db.query(GoogleBrowserProfile).filter_by(id=profile_id, user_id=owner_id).first()
    if profile is None:
        raise GoogleProfileAccessError("Google profile was not found")
    if target_url and normalize_origin(target_url) != profile.target_origin:
        raise GoogleProfileAccessError("Google profile belongs to another target origin")
    return profile


def get_profile_for_target(db: Session, owner_id: str, target_url: str) -> Optional[GoogleBrowserProfile]:
    return db.query(GoogleBrowserProfile).filter_by(
        user_id=owner_id, target_origin=normalize_origin(target_url)
    ).first()


async def _launch_profile(
    profile_id: str,
    viewport: dict,
    dpr: float,
    headless: bool,
    storage: GoogleProfileStorage,
) -> GoogleBrowserRuntime:
    return await GoogleBrowserRuntime.launch(
        viewport=viewport,
        headless=headless,
        profile_id=profile_id,
        restore=True,
        device_scale_factor=dpr,
        storage=storage,
    )


async def prepare_google_profile(
    db: Session,
    profile: GoogleBrowserProfile,
    target_url: str,
    email: Optional[str] = None,
    password: Optional[str] = None,
) -> dict:
    settings = get_settings()
    storage = GoogleProfileStorage(settings)
    runtime = None
    message = "Saved Google session is ready."
    profile_id = profile.id
    owner_id = profile.user_id
    target_url = await validate_public_target_url(target_url)
    if normalize_origin(target_url) != profile.target_origin:
        raise GoogleProfileAccessError("Google profile belongs to another target origin")
    db.rollback()
    try:
        async with storage.operation_lock(profile_id):
            get_owned_profile(db, profile_id, owner_id, target_url)
            db.rollback()
            try:
                runtime = await _launch_profile(
                    profile_id,
                    {
                        "width": settings.GOOGLE_SESSION_SETUP_VIEWPORT_WIDTH,
                        "height": settings.GOOGLE_SESSION_SETUP_VIEWPORT_HEIGHT,
                    },
                    1,
                    settings.GOOGLE_SESSION_CAPTURE_HEADLESS,
                    storage,
                )
                await runtime.navigate_target(target_url, verify=True)
            except Exception as restore_error:
                if runtime:
                    await runtime.close()
                    runtime = None
                if not email or password is None:
                    raise GoogleActionRequired(
                        "The saved Google session expired. Reconnect the profile to continue."
                    ) from restore_error
                runtime = await GoogleBrowserRuntime.launch(
                    viewport={
                        "width": settings.GOOGLE_SESSION_SETUP_VIEWPORT_WIDTH,
                        "height": settings.GOOGLE_SESSION_SETUP_VIEWPORT_HEIGHT,
                    },
                    headless=settings.GOOGLE_SESSION_CAPTURE_HEADLESS,
                    device_scale_factor=1,
                    storage=storage,
                    settings=settings,
                )
                await automatic_google_login(runtime, target_url, email, password)
                message = "Google session was refreshed and is ready."

            archive = await runtime.persist_and_close(profile_id, storage)
            runtime = None
            profile = get_owned_profile(db, profile_id, owner_id, target_url)
        now = datetime.utcnow()
        profile.status = "ready"
        profile.encrypted_profile_path = str(archive)
        profile.last_saved_at = now
        profile.last_verified_at = now
        profile.last_error = None
        db.commit()
        return {"ready": True, "action_required": False, "message": message}
    except GoogleActionRequired as exc:
        if runtime:
            await runtime.close()
        profile = get_owned_profile(db, profile_id, owner_id)
        profile.status = "invalid"
        profile.last_error = str(exc)
        db.commit()
        return {"ready": False, "action_required": True, "message": str(exc)}
    except Exception:
        if runtime:
            await runtime.close()
        profile = get_owned_profile(db, profile_id, owner_id)
        profile.status = "error"
        profile.last_error = "The Google profile could not be prepared."
        db.commit()
        return {
            "ready": False,
            "action_required": True,
            "message": "The Google profile could not be prepared. Reconnect it to continue.",
        }


async def analyze_with_google_profile(
    *,
    db: Session,
    profile: GoogleBrowserProfile,
    target_url: str,
    output_dir: Path,
    viewport: dict,
    timeout: int,
    screenshot_mode: str,
    component_selector: Optional[str],
    selector_resolution_callback: Optional[Callable[[list[str]], Awaitable[Optional[str]]]],
) -> dict:
    settings = get_settings()
    storage = GoogleProfileStorage(settings)
    runtime = None
    dpr = 2 if screenshot_mode in {"fullpage", "component"} else 1
    profile_id = profile.id
    owner_id = profile.user_id
    target_url = await validate_public_target_url(target_url)
    if normalize_origin(target_url) != profile.target_origin:
        raise GoogleProfileAccessError("Google profile belongs to another target origin")
    db.rollback()
    try:
        async with storage.operation_lock(profile_id):
            profile = get_owned_profile(db, profile_id, owner_id, target_url)
            if profile.status != "ready" or not profile.encrypted_profile_path:
                raise GoogleComparisonActionRequired("The Google profile is not ready.")
            if not storage.archive_path(profile_id).is_file():
                raise GoogleComparisonActionRequired("The Google profile archive is missing.")
            db.rollback()
            runtime = await _launch_profile(
                profile_id, viewport, dpr, settings.GOOGLE_SESSION_CAPTURE_HEADLESS, storage
            )
            await runtime.navigate_target(target_url, verify=True)

            async def validate(page, expected_url: str) -> None:
                await validate_public_target_url(page.url)
                await verify_target_page(page, expected_url)

            async with WebsiteAnalyzer(
                timeout=timeout,
                browser_context=runtime.context,
                page_validator=validate,
            ) as analyzer:
                result = await analyzer.analyze_website(
                    target_url,
                    output_dir,
                    viewport=viewport,
                    screenshot_mode=screenshot_mode,
                    component_selector=component_selector,
                    selector_resolution_callback=selector_resolution_callback,
                )
            archive = await runtime.persist_and_close(profile_id, storage)
            runtime = None
            profile = get_owned_profile(db, profile_id, owner_id, target_url)
        now = datetime.utcnow()
        profile.encrypted_profile_path = str(archive)
        profile.last_saved_at = now
        profile.last_verified_at = now
        profile.last_used_at = now
        profile.last_error = None
        profile.status = "ready"
        db.commit()
        return result
    except (GoogleSessionInvalid, GoogleActionRequired, FileNotFoundError) as exc:
        if runtime:
            await runtime.close()
        profile = get_owned_profile(db, profile_id, owner_id)
        profile.status = "invalid"
        profile.last_error = "The saved Google session requires reconnection."
        db.commit()
        raise GoogleComparisonActionRequired(
            "The saved Google session is no longer valid. Reconnect the profile before capture."
        ) from exc
    except Exception:
        if runtime:
            await runtime.close()
        raise
