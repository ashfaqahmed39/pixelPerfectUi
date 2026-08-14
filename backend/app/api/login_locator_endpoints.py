from fastapi import APIRouter, Depends, Response

from app.models.schemas import (
    LoginLocatorClickRequest,
    LoginLocatorClickResponse,
    LoginLocatorCompleteRequest,
    LoginLocatorDetectionResponse,
    LoginLocatorStartRequest,
    LoginLocatorStartResponse,
    LoginLocatorValuesRequest,
)
from app.models.user import UserResponse
from app.services.auth import get_current_user_required
from app.services.login_locator_picker import (
    click_login_locator_picker,
    close_login_locator_picker,
    complete_login_locator_picker,
    login_locator_screenshot,
    start_login_locator_picker,
    update_login_locator_values,
)


router = APIRouter(prefix="/login-locators", tags=["Login Locator Picker"])


@router.post("/start", response_model=LoginLocatorStartResponse)
async def start_picker(payload: LoginLocatorStartRequest, user: UserResponse = Depends(get_current_user_required)):
    return await start_login_locator_picker(str(payload.target_url), user.id, payload.username or "", payload.password or "")


@router.get("/{session_id}/screenshot")
async def get_picker_screenshot(session_id: str, user: UserResponse = Depends(get_current_user_required)):
    return Response(await login_locator_screenshot(session_id, user.id), media_type="image/png")


@router.post("/{session_id}/click", response_model=LoginLocatorClickResponse)
async def click_picker(session_id: str, payload: LoginLocatorClickRequest, user: UserResponse = Depends(get_current_user_required)):
    return await click_login_locator_picker(
        session_id,
        user.id,
        payload.x,
        payload.y,
        payload.image_width,
        payload.image_height,
        payload.field,
        payload.username,
        payload.password,
    )


@router.post("/{session_id}/values", response_model=LoginLocatorClickResponse)
async def update_picker_values(session_id: str, payload: LoginLocatorValuesRequest, user: UserResponse = Depends(get_current_user_required)):
    return await update_login_locator_values(session_id, user.id, payload.username, payload.password)


@router.post("/{session_id}/complete", response_model=LoginLocatorDetectionResponse)
async def complete_picker(session_id: str, payload: LoginLocatorCompleteRequest, user: UserResponse = Depends(get_current_user_required)):
    return await complete_login_locator_picker(session_id, user.id, payload.locators)


@router.delete("/{session_id}", status_code=204)
async def close_picker(session_id: str, user: UserResponse = Depends(get_current_user_required)):
    await close_login_locator_picker(session_id, user.id)
    return Response(status_code=204)
