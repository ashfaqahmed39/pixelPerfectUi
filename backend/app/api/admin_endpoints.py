"""Admin-only user management endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.models.user import (
    AdminUserCreateRequest,
    AdminUserListResponse,
    AdminUserPasswordUpdateRequest,
    AdminUserStatusUpdateRequest,
    AdminUserUpdateRequest,
    AdminComparisonLimitUpdateRequest,
    AdminSystemConfigResponse,
    AdminSystemConfigUpdateRequest,
    UserResponse,
)
from app.services.auth import get_current_admin_user, get_password_hash
from app.services.system_config_service import system_config_service
from app.services.user_service import user_db

router = APIRouter(prefix="/admin", tags=["Admin"])


def _to_user_response(user: dict) -> UserResponse:
    """Map user dictionary to API response model."""
    return UserResponse(
        id=user["id"],
        email=user["email"],
        full_name=user.get("full_name"),
        role=user.get("role", "user"),
        is_active=bool(user.get("is_active", True)),
        comparison_count=user.get("comparison_count", 0),
        comparison_limit=user.get("comparison_limit", 100),
        comparison_used=user.get("comparison_used", 0),
        remaining_comparisons=user.get("remaining_comparisons", 100),
        profile_image=user.get("profile_image"),
        created_at=user.get("created_at"),
    )


@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def create_user(
    payload: AdminUserCreateRequest,
    _: UserResponse = Depends(get_current_admin_user),
) -> UserResponse:
    """Create a new user as admin."""
    existing = user_db.get_user_by_email(payload.email)
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")

    user = user_db.create_user(
        email=payload.email,
        password_hash=get_password_hash(payload.password),
        full_name=payload.full_name,
        role=payload.role,
        is_active=payload.is_active,
        comparison_limit=payload.comparison_limit,
        comparison_used=0,
    )

    if not user:
        raise HTTPException(status_code=400, detail="Failed to create user")

    return _to_user_response(user)


@router.get("/users", response_model=AdminUserListResponse)
async def list_users(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    _: UserResponse = Depends(get_current_admin_user),
) -> AdminUserListResponse:
    """List users for admin panel."""
    users = user_db.list_users(limit=limit, offset=offset)
    total = user_db.count_users()
    return AdminUserListResponse(items=[_to_user_response(user) for user in users], total=total)


@router.get("/users/{user_id}", response_model=UserResponse)
async def get_user(
    user_id: str,
    _: UserResponse = Depends(get_current_admin_user),
) -> UserResponse:
    """Get single user details."""
    user = user_db.get_user_by_id(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return _to_user_response(user)


@router.put("/users/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: str,
    payload: AdminUserUpdateRequest,
    _: UserResponse = Depends(get_current_admin_user),
) -> UserResponse:
    """Update user details as admin."""
    current = user_db.get_user_by_id(user_id)
    if not current:
        raise HTTPException(status_code=404, detail="User not found")

    update_data = payload.model_dump(exclude_unset=True)
    if "comparison_used" in update_data and "comparison_count" not in update_data:
        update_data["comparison_count"] = update_data["comparison_used"]

    updated = user_db.update_user(user_id, **update_data)
    if not updated:
        raise HTTPException(status_code=400, detail="Failed to update user")
    return _to_user_response(updated)


@router.put("/users/{user_id}/password")
async def update_user_password(
    user_id: str,
    payload: AdminUserPasswordUpdateRequest,
    _: UserResponse = Depends(get_current_admin_user),
) -> dict:
    """Reset or change user password as admin."""
    user = user_db.get_user_by_id(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    updated = user_db.update_password(user_id, get_password_hash(payload.new_password))
    if not updated:
        raise HTTPException(status_code=400, detail="Failed to update password")

    return {"message": "Password updated successfully"}


@router.patch("/users/{user_id}/status", response_model=UserResponse)
async def update_user_status(
    user_id: str,
    payload: AdminUserStatusUpdateRequest,
    _: UserResponse = Depends(get_current_admin_user),
) -> UserResponse:
    """Activate or deactivate a user."""
    user = user_db.update_user(user_id, is_active=payload.is_active)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return _to_user_response(user)


@router.patch("/users/{user_id}/comparison-limit", response_model=UserResponse)
async def update_comparison_limit(
    user_id: str,
    payload: AdminComparisonLimitUpdateRequest,
    _: UserResponse = Depends(get_current_admin_user),
) -> UserResponse:
    """Update user's comparison limit."""
    user = user_db.update_user(user_id, comparison_limit=payload.comparison_limit)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return _to_user_response(user)


@router.get("/config", response_model=AdminSystemConfigResponse)
async def get_system_config(
    _: UserResponse = Depends(get_current_admin_user),
) -> AdminSystemConfigResponse:
    """Get current admin-editable system configuration."""
    config = system_config_service.get_admin_config()
    return AdminSystemConfigResponse(**config)


@router.put("/config", response_model=AdminSystemConfigResponse)
async def update_system_config(
    payload: AdminSystemConfigUpdateRequest,
    _: UserResponse = Depends(get_current_admin_user),
) -> AdminSystemConfigResponse:
    """Update admin-editable system configuration values."""
    try:
        updated_config = system_config_service.update_admin_config(
            payload.model_dump(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return AdminSystemConfigResponse(**updated_config)
