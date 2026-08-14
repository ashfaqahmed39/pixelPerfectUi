"""FastAPI application for Pixel Perfect UI - Figma to Website Comparison."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pathlib import Path
import asyncio
import logging

from app.config import get_settings
from app.api import admin_endpoints, app_endpoints, auth_endpoints, comparison_endpoints, google_profile_endpoints, history_endpoints, login_locator_endpoints, pdf_endpoints, oauth_endpoints, websocket
from app.db.base import init_db
from app.services.google_setup_service import google_setup_service

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)

# Get settings
settings = get_settings()

# Create FastAPI app
app = FastAPI(
    title="Pixel Perfect UI API",
    version=settings.APP_VERSION,
    description="""## Professional UI Comparison Tool

Pixel Perfect UI is an advanced automated testing platform that compares Figma designs with live websites to detect visual inconsistencies and UI differences.

### Key Features
- 🎨 **Visual Comparison**: Pixel-perfect comparison between Figma designs and live websites
- 📊 **Detailed Reports**: Comprehensive HTML and PDF reports with difference highlighting
- 📱 **Responsive Testing**: Multi-viewport comparison for responsive designs
- 🔍 **Smart Detection**: AI-powered detection of layout, color, spacing, and typography differences
- 🔐 **Secure Authentication**: JWT-based authentication with email verification
- 📈 **History Tracking**: Complete comparison history with filtering and search

### Getting Started
1. **Sign up** for an account using the authentication endpoints
2. **Create a comparison** by providing a Figma URL and website URL
3. **Monitor progress** using the WebSocket or polling endpoints
4. **View results** in HTML or download as PDF

### Support
For issues and feature requests, please visit our [GitHub repository](https://github.com/vivasoft/pixel-perfect-ui)
    """,
    contact={
        "name": "Pixel Perfect UI Support",
        "url": "https://github.com/vivasoft/pixel-perfect-ui",
        "email": "support@pixelperfectui.com"
    },
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_tags=[
        {
            "name": "Authentication",
            "description": "**🔐 User Management & Security**\n\nComplete authentication system with email verification, password management, and secure JWT-based sessions. Manage user profiles and account settings."
        },
        {
            "name": "🎨 Comparison",
            "description": "**UI Comparison Engine**\n\nCreate and manage visual comparison jobs between Figma designs and live websites. Supports single-page and responsive multi-viewport comparisons with real-time progress tracking."
        },
        {
            "name": "📊 Reports & History",
            "description": "**Results & Analytics**\n\nAccess comparison history, filter results, and retrieve detailed reports. View comprehensive metrics and visual differences with advanced search capabilities."
        },
        {
            "name": "📄 PDF Export",
            "description": "**Professional Documentation**\n\nGenerate and download publication-ready PDF reports with visual diffs, detailed metrics, CSS selectors, and actionable insights for your team."
        },
        {
            "name": "🔗 Integrations",
            "description": "**External Services**\n\nOAuth 2.0 integration with Figma for seamless design file access, higher API rate limits, and real-time WebSocket connections for live progress updates."
        },
        {
            "name": "💚 System",
            "description": "**Health & Monitoring**\n\nSystem health checks, status monitoring, and service availability endpoints for infrastructure monitoring and uptime tracking."
        }
    ]
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Create necessary directories
Path(settings.UPLOAD_DIR).mkdir(exist_ok=True)
Path(settings.OUTPUT_DIR).mkdir(exist_ok=True)
Path(settings.STATIC_DIR).mkdir(exist_ok=True)

# Mount static files
app.mount("/static", StaticFiles(directory=settings.OUTPUT_DIR), name="static")

# Mount uploads folder for profile images (local development)
app.mount("/uploads", StaticFiles(directory=settings.UPLOAD_DIR), name="uploads")

# Include routers in priority order
app.include_router(auth_endpoints.router, prefix=settings.API_V1_PREFIX)
app.include_router(admin_endpoints.router, prefix=settings.API_V1_PREFIX)
app.include_router(app_endpoints.router, prefix=settings.API_V1_PREFIX)
app.include_router(login_locator_endpoints.router, prefix=settings.API_V1_PREFIX)
app.include_router(google_profile_endpoints.router, prefix=settings.API_V1_PREFIX)
app.include_router(comparison_endpoints.router, prefix=settings.API_V1_PREFIX, tags=["🎨 Comparison", "💚 System"])
app.include_router(history_endpoints.router, prefix=settings.API_V1_PREFIX, tags=["📊 Reports & History"])
app.include_router(pdf_endpoints.router, prefix=settings.API_V1_PREFIX, tags=["📄 PDF Export"])
app.include_router(oauth_endpoints.router, prefix=settings.API_V1_PREFIX, tags=["🔗 Integrations"])
app.include_router(websocket.router, prefix=settings.API_V1_PREFIX, tags=["🔗 Integrations"])


@app.on_event("startup")
async def startup_event():
    """Run on application startup."""
    logger.info(f"Starting {settings.APP_NAME} v{settings.APP_VERSION}")
    logger.info(f"Debug mode: {settings.DEBUG}")
    app.state.google_setup_cleanup_task = asyncio.create_task(
        google_setup_service.cleanup_loop()
    )
    
    # Initialize database tables
    try:
        logger.info("Initializing database...")
        init_db()
        logger.info("Database initialized successfully")
    except Exception as e:
        logger.error(f"Failed to initialize database: {e}")
        logger.warning("Make sure PostgreSQL is running and DATABASE_URL is correct")
    
    # Install Playwright browsers if not already installed
    try:
        import subprocess
        logger.info("Checking Playwright browsers...")
        subprocess.run(["playwright", "install", "chromium"], check=False)
    except Exception as e:
        logger.warning(f"Could not auto-install Playwright browsers: {e}")
        logger.warning("Please run: playwright install chromium")


@app.on_event("shutdown")
async def shutdown_event():
    """Run on application shutdown."""
    logger.info("Shutting down application...")
    cleanup_task = getattr(app.state, "google_setup_cleanup_task", None)
    if cleanup_task:
        cleanup_task.cancel()
    await google_setup_service.close_all()


@app.get("/")
async def root():
    """Root endpoint."""
    return {
        "message": "Pixel Perfect UI API",
        "version": settings.APP_VERSION,
        "docs": "/api/docs",
        "health": "/api/v1/health"
    }


@app.get("/api")
async def api_root():
    """API root endpoint."""
    return {
        "message": "API v1",
        "endpoints": {
            "compare": f"{settings.API_V1_PREFIX}/compare",
            "report": f"{settings.API_V1_PREFIX}/report/{{job_id}}",
            "progress": f"{settings.API_V1_PREFIX}/progress/{{job_id}}",
            "jobs": f"{settings.API_V1_PREFIX}/jobs",
            "health": f"{settings.API_V1_PREFIX}/health"
        }
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.DEBUG
    )
