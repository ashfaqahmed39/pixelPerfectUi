from pydantic import BaseModel, Field, HttpUrl, model_validator
from typing import Optional, List, Dict, Any, Literal
from enum import Enum
from datetime import datetime


class DifferenceType(str, Enum):
    """Types of differences that can be detected."""
    COLOR = "color"
    TYPOGRAPHY = "typography"
    SPACING = "spacing"
    DIMENSION = "dimension"
    LAYOUT = "layout"
    MISSING_ELEMENT = "missing_element"
    EXTRA_ELEMENT = "extra_element"
    VISUAL = "visual"


class SeverityLevel(str, Enum):
    """Severity levels for differences."""
    CRITICAL = "critical"
    WARNING = "warning"
    INFO = "info"


class FigmaInput(BaseModel):
    """Figma design input configuration."""
    type: Literal["url", "file", "api"] = Field(..., description="Input type for Figma design")
    value: str = Field(..., description="Figma URL, file path, or file ID")
    access_token: Optional[str] = Field(None, description="Figma API access token")
    node_id: Optional[str] = Field(None, description="Specific node/frame ID to compare")


class WebsiteInput(BaseModel):
    """Website input configuration."""
    type: Literal["url", "file"] = Field(..., description="Input type for website")
    value: str = Field(..., description="Website URL or file path")


class ViewportConfig(BaseModel):
    """Viewport configuration for website capture."""
    width: int = Field(1440, ge=320, le=3840)
    height: int = Field(1024, ge=240, le=2160)


class ToleranceConfig(BaseModel):
    """Tolerance settings for comparisons."""
    color: int = Field(5, ge=0, le=100, description="Color difference tolerance (Delta E)")
    spacing: int = Field(2, ge=0, le=20, description="Spacing tolerance in pixels")
    dimension: int = Field(2, ge=0, le=20, description="Dimension tolerance in pixels")


class ComparisonOptions(BaseModel):
    """Options for comparison process."""
    viewport: ViewportConfig = Field(default_factory=ViewportConfig)
    comparison_mode: Literal["structural", "visual", "hybrid"] = Field("hybrid")
    tolerance: ToleranceConfig = Field(default_factory=ToleranceConfig)
    include_screenshots: bool = Field(True, description="Include element screenshots in report")
    generate_html_report: bool = Field(True, description="Generate HTML report")
    force_refresh: bool = Field(False, description="Force refresh data from Figma, bypassing cache")
    login_script: Optional[str] = Field(None, description="Login script for private sites")
    google_profile_id: Optional[str] = Field(
        None, description="Saved Google browser profile to use for capture"
    )
    screenshot_mode: Literal["fullpage", "component"] = Field(
        "fullpage",
        description="Screenshot mode: full page or component-based selector capture"
    )
    component_selector: Optional[str] = Field(
        None,
        description="CSS selector used when screenshot_mode='component'"
    )
    app_normalization: Optional[Dict[str, Any]] = Field(
        None,
        description="Native app screenshot normalization options for system bars and scaling"
    )
    figma_normalization: Optional[Dict[str, Any]] = Field(
        None,
        description="Figma image normalization options applied before visual comparison"
    )

    @model_validator(mode="after")
    def validate_authentication_mode(self):
        if self.google_profile_id and self.login_script:
            raise ValueError("google_profile_id and login_script are mutually exclusive")
        return self


class LoginLocatorStartRequest(BaseModel):
    target_url: HttpUrl
    username: Optional[str] = Field(None, max_length=1024)
    password: Optional[str] = Field(None, max_length=4096)


class LoginLocatorStartResponse(BaseModel):
    session_id: str
    step: str
    can_complete: bool = False


class LoginLocatorClickRequest(BaseModel):
    x: float
    y: float
    image_width: float = Field(gt=0)
    image_height: float = Field(gt=0)
    username: Optional[str] = Field(None, max_length=1024)
    password: Optional[str] = Field(None, max_length=4096)
    field: Optional[str] = Field(
        None,
        pattern="^(username_css|password_css|submit_css|post_login_css)$",
    )


class LoginLocatorClickResponse(BaseModel):
    step: str
    selector: str = ""
    locators: Dict[str, str] = Field(default_factory=dict)
    can_complete: bool = False
    complete: bool = False


class LoginLocatorValuesRequest(BaseModel):
    username: Optional[str] = Field(None, max_length=1024)
    password: Optional[str] = Field(None, max_length=4096)


class LoginLocatorCompleteRequest(BaseModel):
    locators: Dict[str, str] = Field(default_factory=dict)


class GoogleBrowserProfileStatus(str, Enum):
    PENDING = "pending"
    SETTING_UP = "setting_up"
    READY = "ready"
    INVALID = "invalid"
    ERROR = "error"


class GoogleProfileSetupStatus(str, Enum):
    STARTING = "starting"
    ACTIVE = "active"
    COMPLETED = "completed"
    FAILED = "failed"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class GoogleProfileCredentials(BaseModel):
    email: str = Field(..., max_length=320, repr=False)
    password: str = Field(..., max_length=4096, repr=False)


class GoogleProfileSetupStartRequest(BaseModel):
    target_url: HttpUrl
    email: str = Field(..., max_length=320, repr=False)
    password: str = Field(..., max_length=4096, repr=False)


class GoogleProfileSetupStartResponse(BaseModel):
    setup_id: str
    profile_id: str
    status: GoogleProfileSetupStatus
    expires_at: datetime


class GoogleProfileSetupStatusResponse(BaseModel):
    setup_id: str
    profile_id: str
    status: GoogleProfileSetupStatus
    stage: str
    ready: bool
    auth_flow_started: bool = False
    current_url: Optional[str] = None
    expires_at: datetime
    error: Optional[str] = None


class GoogleProfileSetupClickRequest(BaseModel):
    x: float = Field(ge=0)
    y: float = Field(ge=0)
    display_width: float = Field(gt=0)
    display_height: float = Field(gt=0)


class GoogleProfileSetupTypeRequest(BaseModel):
    text: str = Field(..., max_length=4096, repr=False)


class GoogleProfileSetupKeyRequest(BaseModel):
    key: str = Field(..., min_length=1, max_length=100)


class GoogleProfileSetupScrollRequest(BaseModel):
    delta_x: float = 0
    delta_y: float


class GoogleProfileSetupInteractionResponse(BaseModel):
    setup_id: str
    status: GoogleProfileSetupStatus
    stage: str
    ready: bool
    auth_flow_started: bool = False
    current_url: Optional[str] = None


class GoogleProfileSetupCompleteResponse(BaseModel):
    profile_id: str
    status: GoogleBrowserProfileStatus
    masked_email: str
    target_origin: str


class GoogleBrowserProfileSummary(BaseModel):
    id: str
    target_origin: str
    login_url: Optional[str] = None
    masked_email: str
    status: GoogleBrowserProfileStatus
    last_saved_at: Optional[datetime] = None
    last_verified_at: Optional[datetime] = None
    last_used_at: Optional[datetime] = None
    last_error: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class GoogleProfilePrepareRequest(BaseModel):
    target_url: HttpUrl
    credentials: Optional[GoogleProfileCredentials] = Field(None, repr=False)


class GoogleProfilePrepareResponse(BaseModel):
    profile_id: str
    status: GoogleBrowserProfileStatus
    ready: bool
    action_required: bool = False
    message: Optional[str] = None


class LoginLocatorDetectionResponse(BaseModel):
    username_css: str = ""
    password_css: str = ""
    submit_css: str = ""
    post_login_css: str = ""


class WebsiteInput(BaseModel):
    """Website input configuration."""
    type: Literal["url", "file"] = Field(..., description="Input type for website")
    value: str = Field(..., description="Website URL or file path")


class ComparisonRequest(BaseModel):
    """Request model for comparison API."""
    figma_input: FigmaInput
    website_input: WebsiteInput
    implementation_target: Literal["website", "app"] = "website"
    implementation_source: Literal["website_url", "website_upload", "app_capture", "app_upload"] = "website_url"
    options: Optional[ComparisonOptions] = Field(default_factory=ComparisonOptions)


class Difference(BaseModel):
    """Individual difference found during comparison."""
    id: str = Field(..., description="Unique identifier for this difference")
    type: DifferenceType
    severity: SeverityLevel
    element_selector: Optional[str] = Field(None, description="CSS selector for the element")
    element_name: Optional[str] = Field(None, description="Element name or description")
    figma_value: Any = Field(None, description="Value from Figma design")
    website_value: Any = Field(None, description="Value from website")
    delta: Optional[str] = Field(None, description="Calculated difference/delta")
    description: str = Field(..., description="Human-readable description of the difference")
    screenshot_url: Optional[str] = Field(None, description="URL to difference screenshot")
    coordinates: Optional[Dict[str, int]] = Field(None, description="Element coordinates")
    figma_coordinates: Optional[Dict[str, int]] = Field(None, description="Figma element coordinates and size")
    website_coordinates: Optional[Dict[str, int]] = Field(None, description="Website element coordinates and size")
    figma_marker_image_url: Optional[str] = Field(None, description="Figma screenshot with marked issue")
    website_marker_image_url: Optional[str] = Field(None, description="Website screenshot with marked issue")
    figma_crop_image_url: Optional[str] = Field(None, description="Cropped Figma issue preview")
    website_crop_image_url: Optional[str] = Field(None, description="Cropped website issue preview")

    # --- Evidence localization (align-v1) ---
    # `figma_coordinates` / `website_coordinates` above stay in their SOURCE spaces
    # (Figma canvas units, CSS pixels) because that is what the semantic layer
    # measures in. The fields below are those boxes mapped into IMAGE pixels via
    # the report's registration, which is what markers and crops are drawn from.
    region_id: Optional[str] = Field(None, description="Linked pixel diff region, if any")
    figma_image_coordinates: Optional[Dict[str, int]] = Field(
        None, description="Issue box in exported Figma PNG pixels"
    )
    website_image_coordinates: Optional[Dict[str, int]] = Field(
        None, description="Issue box in website screenshot pixels"
    )
    evidence_provenance: Literal[
        "diff_region", "registered_dom", "registered_affine", "approximate", "unavailable"
    ] = Field("unavailable", description="How this issue's location was determined")
    evidence_confidence: float = Field(
        0.0, ge=0.0, le=1.0, description="Confidence in the reported location"
    )
    evidence_skip_reason: Optional[str] = Field(
        None, description="Why no location could be reported"
    )


class ComparisonSummary(BaseModel):
    """Summary statistics for comparison results."""
    total_differences: int = 0
    critical: int = 0
    warnings: int = 0
    info: int = 0
    match_score: float = Field(0.0, ge=0.0, le=100.0, description="Overall match percentage")


class DiffReport(BaseModel):
    """Complete difference report."""
    job_id: str
    status: Literal["processing", "completed", "failed"] = "processing"
    implementation_target: Literal["website", "app"] = "website"
    implementation_source: Literal["website_url", "website_upload", "app_capture", "app_upload"] = "website_url"
    created_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None
    summary: ComparisonSummary = Field(default_factory=ComparisonSummary)
    differences: List[Difference] = Field(default_factory=list)
    figma_screenshot_url: Optional[str] = None
    website_screenshot_url: Optional[str] = None
    visual_diff_url: Optional[str] = None
    visual_processing: bool = False
    visual_status: Literal["not_started", "processing", "completed", "failed"] = "not_started"
    issue_preview_processing: bool = False
    issue_preview_status: Literal["not_started", "processing", "completed", "failed"] = "not_started"
    report_html_url: Optional[str] = None
    report_version: str = "2.0"
    report_mode: Literal["detailed", "early_exit"] = "detailed"
    stage_0_basic_match: Optional[bool] = None
    stage_0_basic_match_score: float = 0.0
    stage_1_detail_score: Optional[float] = None
    ignored_difference_ids: List[str] = Field(default_factory=list)
    ignored_count: int = 0
    early_exit_reason: Optional[Dict[str, Any]] = None
    matched_elements: Optional[Dict[str, Any]] = None
    matched_element_coverage: Optional[Dict[str, Any]] = None
    content_differences: List[Difference] = Field(default_factory=list)
    style_differences: List[Difference] = Field(default_factory=list)
    severity_summary: Dict[str, int] = Field(default_factory=dict)
    decision_trace: Dict[str, Any] = Field(default_factory=dict)
    overall_match_score: float = Field(0.0, ge=0.0, le=100.0)
    error: Optional[str] = None

    # --- Engine v2 (align-v1) ---
    # `registration` is serialized in the SYNCHRONOUS pass and read back by the
    # background enrichment thread, so both derive coordinates from one transform
    # instead of computing their own and disagreeing.
    registration: Optional[Dict[str, Any]] = Field(
        None, description="Geometric registration between design and implementation"
    )
    diff_regions: List[Dict[str, Any]] = Field(
        default_factory=list, description="Pixel-derived diff regions with bounding boxes"
    )
    engine_version: str = Field("v1", description="Comparison engine that produced this report")


class ComparisonResponse(BaseModel):
    """Response model for comparison API."""
    job_id: str
    status: Literal["queued", "processing", "completed", "failed"]
    message: str
    progress_url: Optional[str] = None
    report_url: Optional[str] = None
    figma_token_cooldown_seconds: Optional[int] = None


class ProgressUpdate(BaseModel):
    """WebSocket progress update."""
    job_id: str
    status: str
    progress: int = Field(0, ge=0, le=100)
    message: str
    current_step: Optional[str] = None


# ============ New Schemas for Enhanced Features ============

class ResponsiveViewport(BaseModel):
    """Viewport configuration for responsive testing."""
    name: str = Field(..., description="Viewport name (e.g., 'mobile', 'tablet', 'desktop')")
    width: int = Field(..., ge=320, le=3840)
    height: int = Field(..., ge=240, le=2160)


class ResponsiveComparisonRequest(BaseModel):
    """Request model for responsive (multi-viewport) comparison."""
    figma_input: FigmaInput
    website_input: WebsiteInput
    viewports: List[ResponsiveViewport] = Field(
        default=[
            ResponsiveViewport(name="mobile", width=375, height=667),
            ResponsiveViewport(name="tablet", width=768, height=1024),
            ResponsiveViewport(name="desktop", width=1440, height=1024),
        ],
        description="List of viewports to test"
    )
    options: Optional[ComparisonOptions] = Field(default_factory=ComparisonOptions)
    project_name: Optional[str] = Field(None, description="Project name for grouping")
    tags: Optional[List[str]] = Field(None, description="Tags for filtering")


class ViewportResult(BaseModel):
    """Result for a single viewport in responsive comparison."""
    viewport_name: str
    viewport_width: int
    viewport_height: int
    match_score: float = 0.0
    total_differences: int = 0
    critical: int = 0
    warnings: int = 0
    info: int = 0
    figma_screenshot_url: Optional[str] = None
    website_screenshot_url: Optional[str] = None
    visual_diff_url: Optional[str] = None
    differences: List[Difference] = Field(default_factory=list)


class ResponsiveReport(BaseModel):
    """Complete responsive comparison report."""
    job_id: str
    status: Literal["processing", "completed", "failed"] = "processing"
    created_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None
    figma_url: Optional[str] = None
    website_url: str
    project_name: Optional[str] = None
    viewport_results: List[ViewportResult] = Field(default_factory=list)
    overall_match_score: float = 0.0
    total_differences: int = 0
    report_pdf_url: Optional[str] = None
    error: Optional[str] = None


class HistoryItem(BaseModel):
    """Comparison history item."""
    id: str
    job_id: str
    figma_url: Optional[str] = None
    website_url: str
    implementation_target: Literal["website", "app"] = "website"
    implementation_source: Literal["website_url", "website_upload", "app_capture", "app_upload"] = "website_url"
    viewport_name: str = "desktop"
    viewport_width: int = 1440
    viewport_height: int = 1024
    match_score: float = 0.0
    total_differences: int = 0
    critical_count: int = 0
    warning_count: int = 0
    info_count: int = 0
    ignored_count: int = 0
    screenshot_mode: Literal["fullpage", "component"] = "fullpage"
    login_script_used: bool = False
    status: str = "pending"
    project_name: Optional[str] = None
    tags: Optional[List[str]] = None
    created_at: datetime
    completed_at: Optional[datetime] = None


class HistoryResponse(BaseModel):
    """Response for history listing."""
    items: List[HistoryItem]
    total: int
    page: int = 1
    limit: int = 50


class HistoryStats(BaseModel):
    """Overall statistics for comparison history."""
    total_comparisons: int = 0
    avg_match_score: float = 0.0
    total_differences_found: int = 0
    unique_websites: int = 0
    figma_upload_files: int = 0


class HealthCheckResponse(BaseModel):
    """Health check response."""
    status: str
    service: str
    version: str


class JobListItem(BaseModel):
    """Job list item."""
    status: str
    progress: int
    message: str


class JobListResponse(BaseModel):
    """Job list response."""
    jobs: Dict[str, JobListItem]
    storage_stats: Dict[str, Any]


class DeleteResponse(BaseModel):
    """Generic delete response."""
    message: str


class OAuthStatusResponse(BaseModel):
    """OAuth status response."""
    configured: bool
    authenticated: bool
    message: str


class OAuthAuthorizationResponse(BaseModel):
    """OAuth authorization response."""
    authorization_url: str
    state: str
    message: str


class OAuthTokenResponse(BaseModel):
    """OAuth token response."""
    access_token: str
    token_type: str


class OAuthRefreshResponse(BaseModel):
    """OAuth refresh response."""
    success: bool
    expires_at: Optional[str]
    message: str


class OAuthLogoutResponse(BaseModel):
    """OAuth logout response."""
    success: bool
    message: str
