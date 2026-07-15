"""Comparison service for database operations using PostgreSQL."""

from typing import Optional, Dict, Any, List
from datetime import datetime
import logging
import json

from sqlalchemy.orm import Session, load_only
from sqlalchemy import desc, or_, and_, func

from ..db.base import SessionLocal
from ..db.models import Comparison, ViewportResult
from ..db.repositories import ComparisonRepository, ViewportResultRepository

logger = logging.getLogger(__name__)


class ComparisonService:
    """
    Service class for comparison-related database operations.
    Replaces the old SQLite-based ComparisonHistory class.
    """
    
    def __init__(self):
        pass
    
    def _get_db(self) -> Session:
        """Get a database session."""
        return SessionLocal()
    
    def save_comparison(
        self,
        job_id: str,
        figma_url: str,
        website_url: str,
        viewport: Dict[str, int],
        implementation_target: str = "website",
        implementation_source: str = "website_url",
        viewport_name: str = "desktop",
        project_name: Optional[str] = None,
        tags: Optional[List[str]] = None,
        user_id: Optional[str] = None
    ) -> str:
        """
        Save a new comparison to history.
        
        Returns:
            The comparison ID
        """
        try:
            db = self._get_db()
            try:
                repo = ComparisonRepository(db)
                
                # Get the next comparison number by counting actual comparisons for this user
                comparison_number = repo.get_user_comparison_count(user_id) + 1 if user_id else None
                
                comparison = repo.create_comparison(
                    job_id=job_id,
                    user_id=user_id,
                    figma_url=figma_url,
                    website_url=website_url,
                    implementation_target=implementation_target if implementation_target in {"website", "app"} else "website",
                    implementation_source=implementation_source if implementation_source in {"website_url", "website_upload", "app_capture", "app_upload"} else "website_url",
                    viewport_width=viewport.get("width", 1440),
                    viewport_height=viewport.get("height", 1024),
                    viewport_name=viewport_name,
                    project_name=project_name,
                    tags=tags,
                    comparison_number=comparison_number,
                    status="processing"
                )
                
                logger.info(f"Saved comparison {job_id} (#{comparison_number}) to history for user {user_id}")
                return comparison.id
                
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Error saving comparison: {e}")
            raise
    
    def update_comparison_result(
        self,
        job_id: str,
        match_score: float = 0.0,
        total_differences: int = 0,
        critical_count: int = 0,
        warning_count: int = 0,
        info_count: int = 0,
        status: str = "completed",
        report_json: Optional[Dict] = None,
        figma_screenshot_url: Optional[str] = None,
        website_screenshot_url: Optional[str] = None,
        visual_diff_url: Optional[str] = None,
        error_message: Optional[str] = None
    ):
        """Update comparison with results."""
        try:
            db = self._get_db()
            try:
                repo = ComparisonRepository(db)
                
                update_data = {
                    "match_score": match_score,
                    "total_differences": total_differences,
                    "critical_count": critical_count,
                    "warning_count": warning_count,
                    "info_count": info_count,
                    "status": status
                }
                
                if status == "completed":
                    update_data["completed_at"] = datetime.now()
                
                if report_json:
                    update_data["report_json"] = report_json
                
                if figma_screenshot_url:
                    update_data["figma_screenshot_url"] = figma_screenshot_url
                
                if website_screenshot_url:
                    update_data["website_screenshot_url"] = website_screenshot_url
                
                if visual_diff_url:
                    update_data["visual_diff_url"] = visual_diff_url
                
                if error_message:
                    update_data["error_message"] = error_message
                
                repo.update_results(job_id, **update_data)
                logger.info(f"Updated comparison {job_id} with results")
                
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Error updating comparison: {e}")
            raise
    
    def get_comparison(self, job_id: str) -> Optional[Dict[str, Any]]:
        """Get a single comparison by job ID."""
        try:
            db = self._get_db()
            try:
                repo = ComparisonRepository(db)
                comparison = repo.get_by_job_id(job_id)
                
                if comparison:
                    return self._comparison_to_dict(comparison)
                return None
                
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Error getting comparison: {e}")
            return None
    
    def get_history(
        self,
        limit: int = 50,
        offset: int = 0,
        website_url: Optional[str] = None,
        project_name: Optional[str] = None,
        status: Optional[str] = None,
        user_id: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Get comparison history with optional filters.
        """
        try:
            db = self._get_db()
            try:
                query = db.query(Comparison).options(
                    load_only(
                        Comparison.id,
                        Comparison.job_id,
                        Comparison.user_id,
                        Comparison.comparison_number,
                        Comparison.figma_url,
                        Comparison.website_url,
                        Comparison.implementation_target,
                        Comparison.implementation_source,
                        Comparison.viewport_width,
                        Comparison.viewport_height,
                        Comparison.viewport_name,
                        Comparison.comparison_mode,
                        Comparison.match_score,
                        Comparison.total_differences,
                        Comparison.critical_count,
                        Comparison.warning_count,
                        Comparison.info_count,
                        Comparison.status,
                        Comparison.error_message,
                        Comparison.figma_screenshot_url,
                        Comparison.website_screenshot_url,
                        Comparison.visual_diff_url,
                        Comparison.report_json,
                        Comparison.project_name,
                        Comparison.tags,
                        Comparison.created_at,
                        Comparison.completed_at,
                        Comparison.updated_at,
                    )
                )
                
                # Apply filters
                if user_id:
                    query = query.filter(Comparison.user_id == user_id)
                
                if website_url:
                    query = query.filter(Comparison.website_url.like(f"%{website_url}%"))
                
                if project_name:
                    query = query.filter(Comparison.project_name == project_name)
                
                if status:
                    query = query.filter(Comparison.status == status)
                
                # Order by most recent first
                query = query.order_by(desc(Comparison.created_at))
                
                # Apply pagination
                comparisons = query.offset(offset).limit(limit).all()
                
                return [self._comparison_to_dict(c, include_report_json=False) for c in comparisons]
                
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Error getting history: {e}")
            return []
    
    def get_history_count(
        self,
        website_url: Optional[str] = None,
        project_name: Optional[str] = None,
        status: Optional[str] = None,
        user_id: Optional[str] = None
    ) -> int:
        """Get total count of comparisons matching filters."""
        try:
            db = self._get_db()
            try:
                query = db.query(Comparison)
                
                if user_id:
                    query = query.filter(Comparison.user_id == user_id)
                
                if website_url:
                    query = query.filter(Comparison.website_url.like(f"%{website_url}%"))
                
                if project_name:
                    query = query.filter(Comparison.project_name == project_name)
                
                if status:
                    query = query.filter(Comparison.status == status)
                
                return query.count()
                
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Error getting history count: {e}")
            return 0
    
    def delete_comparison(self, job_id: str, user_id: Optional[str] = None) -> bool:
        """Delete a comparison by job ID (optionally scoped to owner)."""
        try:
            db = self._get_db()
            try:
                repo = ComparisonRepository(db)
                comparison = repo.get_by_job_id(job_id)
                if not comparison:
                    return False

                if user_id and comparison.user_id != user_id:
                    return False

                return repo.delete(comparison)
                
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Error deleting comparison: {e}")
            return False

    def delete_all(self, user_id: Optional[str] = None) -> int:
        """Delete all comparisons, or only for a specific user."""
        try:
            db = self._get_db()
            try:
                query = db.query(Comparison)
                if user_id:
                    query = query.filter(Comparison.user_id == user_id)

                ids_to_delete = [row[0] for row in query.with_entities(Comparison.id).all()]
                count = len(ids_to_delete)
                if count == 0:
                    return 0

                db.query(ViewportResult).filter(ViewportResult.comparison_id.in_(ids_to_delete)).delete(synchronize_session=False)
                query.delete(synchronize_session=False)
                db.commit()
                return count
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Error deleting all comparisons: {e}")
            return 0

    def get_stats(self, user_id: Optional[str] = None) -> Dict[str, Any]:
        """Get aggregate comparison history stats."""
        try:
            db = self._get_db()
            try:
                query = db.query(Comparison)
                if user_id:
                    query = query.filter(Comparison.user_id == user_id)

                total_comparisons = query.count()
                if total_comparisons == 0:
                    return {
                        "total_comparisons": 0,
                        "avg_match_score": 0.0,
                        "total_differences_found": 0,
                        "unique_websites": 0,
                        "figma_upload_files": 0,
                    }

                completed_query = query.filter(Comparison.status == "completed")

                avg_match_score = completed_query.with_entities(func.avg(Comparison.match_score)).scalar() or 0.0
                total_differences_found = completed_query.with_entities(func.sum(Comparison.total_differences)).scalar() or 0

                website_url_query = query.filter(
                    or_(
                        Comparison.website_url.ilike("http://%"),
                        Comparison.website_url.ilike("https://%"),
                    )
                )
                unique_websites = website_url_query.with_entities(
                    func.count(func.distinct(Comparison.website_url))
                ).scalar() or 0

                figma_upload_files = query.filter(
                    and_(
                        Comparison.figma_url.is_not(None),
                        Comparison.figma_url != "",
                        ~Comparison.figma_url.ilike("http://%"),
                        ~Comparison.figma_url.ilike("https://%"),
                    )
                ).with_entities(
                    func.count(func.distinct(Comparison.figma_url))
                ).scalar() or 0

                return {
                    "total_comparisons": int(total_comparisons),
                    "avg_match_score": float(avg_match_score),
                    "total_differences_found": int(total_differences_found),
                    "unique_websites": int(unique_websites),
                    "figma_upload_files": int(figma_upload_files),
                }
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Error getting history stats: {e}")
            return {
                "total_comparisons": 0,
                "avg_match_score": 0.0,
                "total_differences_found": 0,
                "unique_websites": 0,
                "figma_upload_files": 0,
            }
    
    def save_viewport_result(
        self,
        comparison_id: str,
        viewport_name: str,
        viewport_width: int,
        viewport_height: int,
        match_score: float = 0.0,
        total_differences: int = 0,
        figma_screenshot_url: Optional[str] = None,
        website_screenshot_url: Optional[str] = None,
        visual_diff_url: Optional[str] = None,
        report_json: Optional[Dict] = None
    ) -> Optional[str]:
        """Save viewport-specific results for responsive comparisons."""
        try:
            db = self._get_db()
            try:
                repo = ViewportResultRepository(db)
                
                viewport_result = repo.create_viewport_result(
                    comparison_id=comparison_id,
                    viewport_name=viewport_name,
                    viewport_width=viewport_width,
                    viewport_height=viewport_height,
                    match_score=match_score,
                    total_differences=total_differences,
                    figma_screenshot_url=figma_screenshot_url,
                    website_screenshot_url=website_screenshot_url,
                    visual_diff_url=visual_diff_url,
                    report_json=report_json
                )
                
                logger.info(f"Saved viewport result for {viewport_name} in comparison {comparison_id}")
                return str(viewport_result.id)
                
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Error saving viewport result: {e}")
            return None
    
    def get_viewport_results(self, comparison_id: str) -> List[Dict[str, Any]]:
        """Get all viewport results for a comparison."""
        try:
            db = self._get_db()
            try:
                repo = ViewportResultRepository(db)
                results = repo.get_by_comparison(comparison_id)
                
                return [self._viewport_result_to_dict(r) for r in results]
                
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Error getting viewport results: {e}")
            return []
    
    def _comparison_to_dict(
        self,
        comparison: Comparison,
        include_report_json: bool = True,
    ) -> Dict[str, Any]:
        """Convert Comparison model to dictionary."""
        data = {
            "id": comparison.id,
            "job_id": comparison.job_id,
            "user_id": comparison.user_id,
            "comparison_number": comparison.comparison_number,
            "figma_url": comparison.figma_url,
            "website_url": comparison.website_url,
            "implementation_target": comparison.implementation_target or "website",
            "implementation_source": comparison.implementation_source or "website_url",
            "viewport_width": comparison.viewport_width,
            "viewport_height": comparison.viewport_height,
            "viewport_name": comparison.viewport_name,
            "comparison_mode": comparison.comparison_mode,
            "match_score": comparison.match_score,
            "total_differences": comparison.total_differences,
            "critical_count": comparison.critical_count,
            "warning_count": comparison.warning_count,
            "info_count": comparison.info_count,
            "ignored_count": 0,
            "screenshot_mode": "fullpage",
            "login_script_used": False,
            "status": comparison.status,
            "error_message": comparison.error_message,
            "figma_screenshot_url": comparison.figma_screenshot_url,
            "website_screenshot_url": comparison.website_screenshot_url,
            "visual_diff_url": comparison.visual_diff_url,
            "project_name": comparison.project_name,
            "tags": comparison.tags,
            "created_at": comparison.created_at.isoformat() if comparison.created_at else None,
            "completed_at": comparison.completed_at.isoformat() if comparison.completed_at else None,
            "updated_at": comparison.updated_at.isoformat() if comparison.updated_at else None
        }

        try:
            report_json = comparison.report_json or {}
            if isinstance(report_json, dict):
                ignored_count = report_json.get("ignored_count")
                if ignored_count is None:
                    ignored_ids = report_json.get("ignored_difference_ids") or []
                    ignored_count = len(ignored_ids) if isinstance(ignored_ids, list) else 0
                data["ignored_count"] = int(ignored_count or 0)
                run_context = report_json.get("run_context") or {}
                if isinstance(run_context, dict):
                    mode = str(run_context.get("screenshot_mode") or "").strip().lower()
                    data["screenshot_mode"] = mode if mode in {"fullpage", "component"} else "fullpage"
                    data["login_script_used"] = bool(run_context.get("login_script_used"))
                    target = str(run_context.get("implementation_target") or "").strip().lower()
                    if target in {"website", "app"}:
                        data["implementation_target"] = target
                    source = str(run_context.get("implementation_source") or "").strip().lower()
                    if source in {"website_url", "website_upload", "app_capture", "app_upload"}:
                        data["implementation_source"] = source
        except Exception:
            data["ignored_count"] = 0

        if include_report_json:
            data["report_json"] = comparison.report_json
        return data
    
    def _viewport_result_to_dict(self, result: ViewportResult) -> Dict[str, Any]:
        """Convert ViewportResult model to dictionary."""
        return {
            "id": result.id,
            "comparison_id": result.comparison_id,
            "viewport_name": result.viewport_name,
            "viewport_width": result.viewport_width,
            "viewport_height": result.viewport_height,
            "match_score": result.match_score,
            "total_differences": result.total_differences,
            "figma_screenshot_url": result.figma_screenshot_url,
            "website_screenshot_url": result.website_screenshot_url,
            "visual_diff_url": result.visual_diff_url,
            "report_json": result.report_json,
            "created_at": result.created_at.isoformat() if result.created_at else None
        }


# Global instance for backward compatibility
comparison_service = ComparisonService()


# Backward-compatible wrapper (matches old history_db API)
class ComparisonHistory:
    """Backward-compatible wrapper for ComparisonService."""
    
    def save_comparison(self, job_id: str, figma_url: str, website_url: str, viewport: Dict[str, int],
                       viewport_name: str = "desktop", project_name: Optional[str] = None,
                       tags: Optional[List[str]] = None, user_id: Optional[str] = None,
                       implementation_target: str = "website", implementation_source: str = "website_url") -> str:
        return comparison_service.save_comparison(
            job_id, figma_url, website_url, viewport, implementation_target, implementation_source, viewport_name, project_name, tags, user_id
        )
    
    def update_comparison_result(self, job_id: str, match_score: float = 0.0, total_differences: int = 0,
                                critical_count: int = 0, warning_count: int = 0, info_count: int = 0,
                                status: str = "completed", report_json: Optional[Dict] = None,
                                figma_screenshot_url: Optional[str] = None,
                                website_screenshot_url: Optional[str] = None,
                                visual_diff_url: Optional[str] = None,
                                error_message: Optional[str] = None):
        return comparison_service.update_comparison_result(
            job_id, match_score, total_differences, critical_count, warning_count, info_count,
            status, report_json, figma_screenshot_url, website_screenshot_url, visual_diff_url, error_message
        )
    
    def get_comparison(self, job_id: str) -> Optional[Dict[str, Any]]:
        return comparison_service.get_comparison(job_id)
    
    def get_history(self, limit: int = 50, offset: int = 0, website_url: Optional[str] = None,
                   project_name: Optional[str] = None, status: Optional[str] = None,
                   user_id: Optional[str] = None) -> List[Dict[str, Any]]:
        return comparison_service.get_history(limit, offset, website_url, project_name, status, user_id)
    
    def get_history_count(self, website_url: Optional[str] = None, project_name: Optional[str] = None,
                         status: Optional[str] = None, user_id: Optional[str] = None) -> int:
        return comparison_service.get_history_count(website_url, project_name, status, user_id)
    
    def delete_comparison(self, job_id: str, user_id: Optional[str] = None) -> bool:
        return comparison_service.delete_comparison(job_id, user_id=user_id)

    def delete_all(self, user_id: Optional[str] = None) -> int:
        return comparison_service.delete_all(user_id=user_id)

    def get_stats(self, user_id: Optional[str] = None) -> Dict[str, Any]:
        return comparison_service.get_stats(user_id=user_id)
    
    def save_viewport_result(self, comparison_id: str, viewport_name: str, viewport_width: int,
                            viewport_height: int, match_score: float = 0.0, total_differences: int = 0,
                            figma_screenshot_url: Optional[str] = None,
                            website_screenshot_url: Optional[str] = None,
                            visual_diff_url: Optional[str] = None,
                            report_json: Optional[Dict] = None) -> Optional[str]:
        return comparison_service.save_viewport_result(
            comparison_id, viewport_name, viewport_width, viewport_height, match_score,
            total_differences, figma_screenshot_url, website_screenshot_url, visual_diff_url, report_json
        )
    
    def get_viewport_results(self, comparison_id: str) -> List[Dict[str, Any]]:
        return comparison_service.get_viewport_results(comparison_id)


# Global instance matching old API
history_db = ComparisonHistory()
