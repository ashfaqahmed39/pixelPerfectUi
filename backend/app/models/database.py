"""
Redirect module for backward compatibility.
SQLite has been replaced with PostgreSQL.
All database operations now use SQLAlchemy ORM.
"""

# Import from the new PostgreSQL-based service
from app.services.comparison_service import history_db

__all__ = ['history_db']
