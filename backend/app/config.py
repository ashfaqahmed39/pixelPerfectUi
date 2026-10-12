from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import field_validator
from functools import lru_cache
from typing import List, Optional


class Settings(BaseSettings):
    """Application configuration settings."""
    
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env", "/app/.env", "/app/backend/.env"),
        case_sensitive=True,
        extra="ignore"  # Ignore extra fields like OAuth config (handled by figma_oauth.py)
    )
    
    # Application
    APP_NAME: str = "Pixel Perfect UI"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = True
    
    # API
    API_V1_PREFIX: str = "/api/v1"
    
    # Frontend URL (for OAuth redirects)
    FRONTEND_URL: str = "http://localhost:5173"
    
    # CORS
    CORS_ORIGINS: List[str] = [
        "http://localhost:3000",
        "http://localhost:5173",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:5173",
        "https://pixelperfectui.io",
    ]
    
    @field_validator('CORS_ORIGINS', mode='before')
    def parse_cors_origins(cls, v):
        if isinstance(v, str):
            return [origin.strip() for origin in v.split(',')]
        return v
    
    # File Storage
    UPLOAD_DIR: str = "uploads"
    OUTPUT_DIR: str = "outputs"
    STATIC_DIR: str = "static"
    MAX_UPLOAD_SIZE: int = 50 * 1024 * 1024  # 50MB
    
    # Figma API
    FIGMA_API_BASE_URL: str = "https://api.figma.com/v1"
    FIGMA_DEFAULT_SCALE: int = 2  # 2x for retina
    
    # Website Capture
    PLAYWRIGHT_TIMEOUT: int = 30000  # 30 seconds
    DEFAULT_VIEWPORT_WIDTH: int = 1440
    DEFAULT_VIEWPORT_HEIGHT: int = 1024
    
    # Comparison Settings
    COLOR_TOLERANCE: int = 5  # Delta E tolerance
    SPACING_TOLERANCE: int = 2  # Pixels
    PIXEL_DIFF_THRESHOLD: float = 0.95  # SSIM threshold
    VISUAL_DIFF_MAX_HEIGHT: int = 2000  # Preview artifact cap (downscale only)

    # Comparison engine v2 ("align-v1"): geometric registration + pixel diff regions.
    COMPARISON_ENGINE_V2: bool = False
    COMPARISON_ENGINE_SHADOW: bool = False  # Run v2 alongside v1 without publishing it

    # Registration. Anchors verify the analytically-known export scale / capture DPR;
    # they never override it. Below MIN_CONFIDENCE we report "location unavailable"
    # rather than drawing a marker we do not trust.
    REGISTRATION_MIN_ANCHORS: int = 6
    REGISTRATION_INLIER_PX: float = 12.0
    REGISTRATION_MAX_ANISOTROPY: float = 0.08  # Beyond this, collapse to one scale
    REGISTRATION_MIN_CONFIDENCE: float = 0.45

    # Diff mask. The threshold pair is a CONJUNCTION: high delta-E with high SSIM is
    # font hinting, low SSIM with tiny delta-E is gradient banding. Requiring both
    # suppresses the two dominant false-positive classes.
    VISUAL_DELTA_E_THRESHOLD: float = 2.3  # CIEDE2000, the looks-same default
    VISUAL_SSIM_FLOOR: float = 0.90
    VISUAL_ANTIALIAS_DILATE_PX: int = 2
    VISUAL_MASK_BAND_PX: int = 4096  # Band height; full-canvas float32 maps blow up RAM

    # Region extraction and ranking.
    VISUAL_REGION_MIN_AREA_RATIO: float = 0.002
    VISUAL_REGION_WARNING_AREA_RATIO: float = 0.015
    VISUAL_REGION_CRITICAL_AREA_RATIO: float = 0.05
    VISUAL_REGION_MERGE_PROXIMITY_PX: int = 20
    VISUAL_REGION_MAX_REGIONS: int = 40
    
    # Database (PostgreSQL)
    DATABASE_URL: str = "postgresql://postgres:postgres@localhost:5432/pixel_perfect_ui"
    
    # Environment (development/production)
    ENVIRONMENT: str = "development"

    # Default admin bootstrap
    ADMIN_EMAIL: Optional[str] = None
    ADMIN_PASSWORD: Optional[str] = None
    ADMIN_FULL_NAME: str = "System Administrator"
    ADMIN_COMPARISON_LIMIT: int = 1000
    
    # AWS S3 Configuration (for production profile image storage)
    AWS_ACCESS_KEY_ID: Optional[str] = None
    AWS_SECRET_ACCESS_KEY: Optional[str] = None
    AWS_REGION: str = "ap-southeast-1"
    AWS_S3_BUCKET: Optional[str] = None
    AWS_S3_CUSTOM_DOMAIN: Optional[str] = None  # Optional: CloudFront or custom domain
    
    # Google OAuth Configuration
    GOOGLE_CLIENT_ID: Optional[str] = None
    GOOGLE_CLIENT_SECRET: Optional[str] = None
    GOOGLE_REDIRECT_URI: str = "http://localhost:8000/api/v1/auth/google/callback"

    # Google browser profile persistence
    GOOGLE_SESSION_STORAGE_DIR: str = "google-sessions"
    GOOGLE_SESSION_AGE_RECIPIENT: Optional[str] = None
    GOOGLE_SESSION_AGE_KEY_FILE: Optional[str] = None
    GOOGLE_SESSION_SETUP_TTL_SECONDS: int = 900
    GOOGLE_SESSION_SETUP_VIEWPORT_WIDTH: int = 1920
    GOOGLE_SESSION_SETUP_VIEWPORT_HEIGHT: int = 1080
    GOOGLE_SESSION_LOGIN_TIMEOUT_SECONDS: int = 180
    GOOGLE_SESSION_CHROME_CHANNEL: str = "chrome"
    GOOGLE_SESSION_ALLOW_BUNDLED_CHROMIUM_FALLBACK: bool = True
    GOOGLE_SESSION_SETUP_HEADLESS: bool = False
    GOOGLE_SESSION_CAPTURE_HEADLESS: bool = True

@lru_cache()
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()
