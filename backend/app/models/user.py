"""User schemas for authentication and admin management."""

from pydantic import BaseModel, EmailStr, Field
from typing import Optional, Literal, List
from datetime import datetime

ReportViewMode = Literal["split", "sideBySide", "overlay", "difference"]
DifferenceHeightMode = Literal["expected", "full"]
DEFAULT_REPORT_VIEW_ORDER = ["split", "sideBySide", "overlay", "difference"]


class UserBase(BaseModel):
    """Base user schema."""
    email: EmailStr
    full_name: Optional[str] = None


class UserCreate(UserBase):
    """Schema for user registration."""
    password: str = Field(..., min_length=6)


class UserLogin(BaseModel):
    """Schema for user login."""
    email: EmailStr
    password: str


class UserResponse(UserBase):
    """Schema for user response (no password)."""
    id: str
    role: Literal["admin", "user"] = "user"
    is_active: bool = True
    comparison_count: int = 0
    comparison_limit: int = 100
    comparison_used: int = 0
    remaining_comparisons: int = 100
    profile_image: Optional[str] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class Token(BaseModel):
    """JWT token response."""
    access_token: str
    token_type: str = "bearer"


class PasswordChange(BaseModel):
    """Schema for password change."""
    current_password: str
    new_password: str = Field(..., min_length=6)


class ProfileUpdate(BaseModel):
    """Schema for profile update."""
    full_name: Optional[str] = None
    profile_image: Optional[str] = None  # Base64 encoded image or URL


class TokenData(BaseModel):
    """Data encoded in JWT token."""
    user_id: Optional[str] = None
    email: Optional[str] = None


# OTP Verification Schemas
class OTPRequest(BaseModel):
    """Schema for requesting OTP (signup step 1)."""
    email: EmailStr
    password: str = Field(..., min_length=6)
    full_name: Optional[str] = None


class OTPVerify(BaseModel):
    """Schema for verifying OTP (signup step 2)."""
    email: EmailStr
    otp: str = Field(..., min_length=6, max_length=6)


class OTPResend(BaseModel):
    """Schema for resending OTP."""
    email: EmailStr


class OTPResponse(BaseModel):
    """Response for OTP operations."""
    success: bool
    message: str
    expires_in_minutes: Optional[int] = None


# Password Reset Schemas
class ForgotPasswordRequest(BaseModel):
    """Schema for requesting password reset."""
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    """Schema for resetting password with token."""
    email: EmailStr
    token: str
    new_password: str = Field(..., min_length=6)


class AdminUserCreateRequest(UserBase):
    """Admin request schema for creating users."""
    password: str = Field(..., min_length=6)
    role: Literal["admin", "user"] = "user"
    is_active: bool = True
    comparison_limit: int = Field(100, ge=0)


class AdminUserUpdateRequest(BaseModel):
    """Admin request schema for updating user fields."""
    full_name: Optional[str] = None
    role: Optional[Literal["admin", "user"]] = None
    is_active: Optional[bool] = None
    comparison_limit: Optional[int] = Field(None, ge=0)
    comparison_used: Optional[int] = Field(None, ge=0)


class AdminUserPasswordUpdateRequest(BaseModel):
    """Admin request schema for resetting user password."""
    new_password: str = Field(..., min_length=6)


class AdminUserStatusUpdateRequest(BaseModel):
    """Admin request schema for user activation toggles."""
    is_active: bool


class AdminComparisonLimitUpdateRequest(BaseModel):
    """Admin request schema for comparison limit updates."""
    comparison_limit: int = Field(..., ge=0)


class AdminUserListResponse(BaseModel):
    """Admin response schema for paginated user list."""
    items: List[UserResponse]
    total: int


class AdminSystemConfigResponse(BaseModel):
    """Admin response schema for editable system config values."""
    free_comparisons_for_new_user: int = Field(..., ge=0)
    admin_comparison_limit: int = Field(..., ge=0)
    figma_request_cooldown_seconds: int = Field(..., ge=0)
    max_issue_previews: int = Field(..., ge=1)
    default_figma_source: Literal["link", "upload"] = "link"
    default_implementation_target: Literal["website", "app"] = "website"
    show_crop_screenshot_controls: bool = False
    show_crop_figma_status_bar_control: bool = False
    comparison_engine_v2: bool = False
    default_select_all_crop_controls: bool = False
    show_continue_with_google: bool = True
    website_report_view_order: List[ReportViewMode] = Field(default_factory=lambda: list(DEFAULT_REPORT_VIEW_ORDER))
    website_report_default_view: ReportViewMode = "split"
    website_difference_height_mode: DifferenceHeightMode = "expected"
    app_report_view_order: List[ReportViewMode] = Field(default_factory=lambda: list(DEFAULT_REPORT_VIEW_ORDER))
    app_report_default_view: ReportViewMode = "split"
    app_difference_height_mode: DifferenceHeightMode = "expected"


class AdminSystemConfigUpdateRequest(BaseModel):
    """Admin request schema for updating system config values."""
    free_comparisons_for_new_user: int = Field(..., ge=0)
    admin_comparison_limit: int = Field(..., ge=0)
    figma_request_cooldown_seconds: int = Field(..., ge=0)
    max_issue_previews: int = Field(..., ge=1)
    default_figma_source: Literal["link", "upload"] = "link"
    default_implementation_target: Literal["website", "app"] = "website"
    show_crop_screenshot_controls: bool = False
    show_crop_figma_status_bar_control: bool = False
    # None means "leave as configured" so an admin client that predates this field
    # cannot silently switch the engine off.
    comparison_engine_v2: Optional[bool] = None
    default_select_all_crop_controls: bool = False
    show_continue_with_google: bool = True
    website_report_view_order: List[ReportViewMode] = Field(default_factory=lambda: list(DEFAULT_REPORT_VIEW_ORDER))
    website_report_default_view: ReportViewMode = "split"
    website_difference_height_mode: DifferenceHeightMode = "expected"
    app_report_view_order: List[ReportViewMode] = Field(default_factory=lambda: list(DEFAULT_REPORT_VIEW_ORDER))
    app_report_default_view: ReportViewMode = "split"
    app_difference_height_mode: DifferenceHeightMode = "expected"


class ComparisonFormDefaultsResponse(BaseModel):
    """Public-safe comparison form defaults."""
    default_figma_source: Literal["link", "upload"] = "link"
    default_implementation_target: Literal["website", "app"] = "website"
    show_crop_screenshot_controls: bool = False
    show_crop_figma_status_bar_control: bool = False
    default_select_all_crop_controls: bool = False
    show_continue_with_google: bool = True


class ReportViewTargetDefaults(BaseModel):
    order: List[ReportViewMode] = Field(default_factory=lambda: list(DEFAULT_REPORT_VIEW_ORDER))
    default_view: ReportViewMode = "split"
    difference_height_mode: DifferenceHeightMode = "expected"


class ReportViewDefaultsResponse(BaseModel):
    website: ReportViewTargetDefaults = Field(default_factory=ReportViewTargetDefaults)
    app: ReportViewTargetDefaults = Field(default_factory=ReportViewTargetDefaults)
