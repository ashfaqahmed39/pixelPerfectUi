"""SQLAlchemy database configuration and session management."""

import os
import logging

import bcrypt
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from typing import Generator

from app.config import get_settings

logger = logging.getLogger(__name__)

# Database URL from environment variable
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://postgres:postgres@localhost:5432/pixel_perfect_ui"
)

# Handle Heroku-style postgres:// URLs
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

# Create SQLAlchemy engine
engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,  # Enable connection health checks
    pool_size=10,
    max_overflow=20,
    echo=os.getenv("DEBUG", "False").lower() == "true"
)

# Create session factory
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Create declarative base
Base = declarative_base()


def get_db() -> Generator:
    """
    Dependency that provides a database session.
    Yields a session and ensures it's closed after use.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """Initialize database tables."""
    from . import models  # Import models to register them
    Base.metadata.create_all(bind=engine)
    _ensure_user_schema_columns()
    _ensure_comparison_schema_columns()
    _ensure_system_config_defaults()
    _seed_default_admin_user()


def _ensure_user_schema_columns():
    """Ensure the users table has role and quota columns in existing deployments."""
    inspector = inspect(engine)
    if "users" not in inspector.get_table_names():
        return

    existing_columns = {column["name"] for column in inspector.get_columns("users")}

    migrations = []
    if "role" not in existing_columns:
        migrations.append("ALTER TABLE users ADD COLUMN role VARCHAR(20) NOT NULL DEFAULT 'user'")
    if "comparison_limit" not in existing_columns:
        migrations.append("ALTER TABLE users ADD COLUMN comparison_limit INTEGER NOT NULL DEFAULT 100")
    if "comparison_used" not in existing_columns:
        migrations.append("ALTER TABLE users ADD COLUMN comparison_used INTEGER NOT NULL DEFAULT 0")
    if "comparison_count" not in existing_columns:
        migrations.append("ALTER TABLE users ADD COLUMN comparison_count INTEGER NOT NULL DEFAULT 0")

    with engine.begin() as connection:
        for migration_sql in migrations:
            connection.execute(text(migration_sql))

        connection.execute(text("UPDATE users SET role = 'user' WHERE role IS NULL"))
        connection.execute(text("UPDATE users SET is_active = TRUE WHERE is_active IS NULL"))
        connection.execute(
            text(
                "UPDATE users "
                "SET comparison_used = COALESCE(comparison_used, comparison_count, 0), "
                "comparison_count = COALESCE(comparison_count, comparison_used, 0), "
                "comparison_limit = COALESCE(comparison_limit, 100)"
            )
        )


def _ensure_comparison_schema_columns():
    """Ensure comparisons table has target metadata columns in existing deployments."""
    inspector = inspect(engine)
    if "comparisons" not in inspector.get_table_names():
        return

    existing_columns = {column["name"] for column in inspector.get_columns("comparisons")}

    migrations = []
    if "implementation_target" not in existing_columns:
        migrations.append("ALTER TABLE comparisons ADD COLUMN implementation_target VARCHAR(20) NOT NULL DEFAULT 'website'")
    if "implementation_source" not in existing_columns:
        migrations.append("ALTER TABLE comparisons ADD COLUMN implementation_source VARCHAR(30) NOT NULL DEFAULT 'website_url'")

    with engine.begin() as connection:
        for migration_sql in migrations:
            connection.execute(text(migration_sql))

        connection.execute(
            text(
                "UPDATE comparisons "
                "SET implementation_target = 'website' "
                "WHERE implementation_target IS NULL OR implementation_target NOT IN ('website', 'app')"
            )
        )
        connection.execute(
            text(
                "UPDATE comparisons "
                "SET implementation_source = CASE "
                "WHEN implementation_target = 'app' AND website_url LIKE 'file://%' THEN 'app_capture' "
                "WHEN implementation_target = 'website' AND website_url LIKE 'file://%' THEN 'website_upload' "
                "ELSE 'website_url' END "
                "WHERE implementation_source IS NULL "
                "OR implementation_source NOT IN ('website_url', 'website_upload', 'app_capture', 'app_upload')"
            )
        )


def _seed_default_admin_user():
    """Seed a default admin user if configured and no admin exists."""
    settings = get_settings()
    from app.services.system_config_service import system_config_service

    admin_comparison_limit = system_config_service.get_admin_comparison_limit()
    admin_email = (settings.ADMIN_EMAIL or "").strip().lower()
    admin_password = settings.ADMIN_PASSWORD or ""

    if not admin_email or not admin_password:
        return

    from app.db.models import User

    db = SessionLocal()
    try:
        existing_admin = db.query(User).filter(User.role == "admin").first()
        if existing_admin:
            return

        existing_user = db.query(User).filter(User.email == admin_email).first()
        if existing_user:
            existing_user.role = "admin"
            existing_user.is_active = True
            if existing_user.comparison_limit < admin_comparison_limit:
                existing_user.comparison_limit = admin_comparison_limit
            db.commit()
            logger.info("Promoted existing user to admin: %s", admin_email)
            return

        password_hash = bcrypt.hashpw(admin_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
        admin_user = User(
            email=admin_email,
            password_hash=password_hash,
            full_name=settings.ADMIN_FULL_NAME,
            role="admin",
            is_active=True,
            comparison_limit=admin_comparison_limit,
            comparison_used=0,
            comparison_count=0,
        )
        db.add(admin_user)
        db.commit()

        logger.info("Created default admin user: %s", admin_email)
    except Exception as exc:
        db.rollback()
        logger.error("Failed to seed default admin user: %s", exc)
    finally:
        db.close()


def _ensure_system_config_defaults():
    """Ensure required system config keys exist."""
    inspector = inspect(engine)
    if "system_configs" not in inspector.get_table_names():
        return

    from app.services.system_config_service import SYSTEM_CONFIG_DEFAULTS

    insert_sql = text(
        """
        INSERT INTO system_configs (key, value, description, created_at, updated_at)
        SELECT :key, :value, :description, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
        WHERE NOT EXISTS (
            SELECT 1 FROM system_configs WHERE key = :key
        )
        """
    )

    with engine.begin() as connection:
        for key, cfg in SYSTEM_CONFIG_DEFAULTS.items():
            connection.execute(
                insert_sql,
                {
                    "key": key,
                    "value": cfg["value"],
                    "description": cfg["description"],
                },
            )
