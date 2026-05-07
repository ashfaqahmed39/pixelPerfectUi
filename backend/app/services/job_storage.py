"""PostgreSQL-based job storage for comparison results and progress."""

import json
import logging
import threading
from typing import Dict, Optional, Any, Mapping
from datetime import datetime, timedelta

from ..models.schemas import DiffReport, ProgressUpdate
from ..db.base import SessionLocal
from ..db.models import Job

logger = logging.getLogger(__name__)

# Job expiry time
JOB_EXPIRY_HOURS = 24


class JobStorage:
    """
    PostgreSQL-based storage for job results and progress.
    Uses SQLAlchemy for database operations.
    """
    
    def __init__(self):
        self._in_memory_progress: Dict[str, dict] = {}  # Fast in-memory cache for progress
        self._in_memory_results: Dict[str, dict] = {}   # Fast in-memory cache for results
        self._cancelled_jobs: set[str] = set()
        self._cancel_refund_claimed_jobs: set[str] = set()
        self._cancel_refund_lock = threading.Lock()
        logger.info("JobStorage initialized with PostgreSQL backend")
    
    def _get_db(self):
        """Get a database session."""
        return SessionLocal()

    @staticmethod
    def _normalize_progress_payload(job_id: str, raw_data: Mapping[str, Any]) -> Dict[str, Any]:
        """Normalize progress payloads from legacy/new formats into ProgressUpdate schema."""
        progress_value = raw_data.get("progress", raw_data.get("percent", 0))
        try:
            progress_int = int(progress_value)
        except (TypeError, ValueError):
            progress_int = 0
        progress_int = max(0, min(100, progress_int))

        status = raw_data.get("status")
        if status == "running":
            status = "processing"
        if not status:
            if progress_int >= 100:
                status = "completed"
            elif progress_int <= 0:
                status = "queued"
            else:
                status = "processing"

        message = raw_data.get("message")
        if not message:
            default_messages = {
                "completed": "Completed",
                "failed": "Failed",
                "queued": "Queued",
                "processing": "Processing...",
            }
            message = default_messages.get(status, "Processing...")

        normalized = {
            "job_id": raw_data.get("job_id") or job_id,
            "status": status,
            "progress": progress_int,
            "message": message,
            "current_step": raw_data.get("current_step") or raw_data.get("step"),
        }
        return normalized
    
    # ============ Progress Storage ============
    
    def set_progress(self, job_id: str, progress: ProgressUpdate):
        """Store job progress."""
        data = self._normalize_progress_payload(job_id, progress.model_dump(mode='json'))
        
        # Always update in-memory cache for fast access
        self._in_memory_progress[job_id] = data
        
        # Also persist to database
        try:
            db = self._get_db()
            try:
                job = db.query(Job).filter(Job.id == job_id).first()
                if not job:
                    job = Job(
                        id=job_id,
                        expires_at=datetime.now() + timedelta(hours=JOB_EXPIRY_HOURS)
                    )
                    db.add(job)
                
                job.progress_percent = data.get('progress', 0)
                job.progress_step = data.get('current_step')
                job.progress_message = data.get('message')
                job.progress_details = None
                job.status = data.get("status", "processing")
                job.updated_at = datetime.now()
                
                db.commit()
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Database error storing progress: {e}")
    
    def get_progress(self, job_id: str) -> Optional[ProgressUpdate]:
        """Get job progress."""
        # First check in-memory cache
        data = self._in_memory_progress.get(job_id)
        
        if data is None:
            # Fall back to database
            try:
                db = self._get_db()
                try:
                    job = db.query(Job).filter(Job.id == job_id).first()
                    if job:
                        data = {
                            "job_id": job.id,
                            "progress": job.progress_percent or 0,
                            "current_step": job.progress_step,
                            "message": job.progress_message,
                            "status": job.status,
                        }
                        # Cache it
                        self._in_memory_progress[job_id] = data
                finally:
                    db.close()
            except Exception as e:
                logger.error(f"Database error getting progress: {e}")
        
        if data:
            normalized = self._normalize_progress_payload(job_id, data)
            self._in_memory_progress[job_id] = normalized
            return ProgressUpdate(**normalized)
        return None
    
    def update_progress(self, job_id: str, **kwargs):
        """Update specific fields of job progress."""
        progress = self.get_progress(job_id)
        payload: Dict[str, Any]
        if progress:
            payload = progress.model_dump(mode='json')
        else:
            payload = {
                "job_id": job_id,
                "status": "processing",
                "progress": 0,
                "message": "Processing...",
            }

        for key, value in kwargs.items():
            if key == "percent":
                payload["progress"] = value
            elif key == "step":
                payload["current_step"] = value
            else:
                payload[key] = value

        normalized = self._normalize_progress_payload(job_id, payload)
        self.set_progress(job_id, ProgressUpdate(**normalized))
    
    # ============ Result Storage ============
    
    def set_result(self, job_id: str, report: DiffReport):
        """Store job result."""
        data = report.model_dump(mode='json')
        
        # Update in-memory cache
        self._in_memory_results[job_id] = data
        
        # Persist to database
        try:
            db = self._get_db()
            try:
                job = db.query(Job).filter(Job.id == job_id).first()
                if not job:
                    job = Job(
                        id=job_id,
                        expires_at=datetime.now() + timedelta(hours=JOB_EXPIRY_HOURS)
                    )
                    db.add(job)
                
                job.result_json = data
                job.status = "completed"
                job.progress_percent = 100
                job.updated_at = datetime.now()
                
                db.commit()
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Database error storing result: {e}")
    
    def get_result(self, job_id: str) -> Optional[DiffReport]:
        """Get job result."""
        # First check in-memory cache
        data = self._in_memory_results.get(job_id)

        # If visual enrichment is in progress, refresh from DB on every read.
        # This prevents stale in-memory cache from keeping visual_status="processing" forever
        # when another worker/thread has already written the completed report.
        should_refresh_from_db = bool(
            isinstance(data, dict)
            and (
                data.get("visual_processing") is True
                or str(data.get("visual_status") or "").lower() == "processing"
            )
        )

        if data is None or should_refresh_from_db:
            # Fall back to database
            try:
                db = self._get_db()
                try:
                    job = db.query(Job).filter(Job.id == job_id).first()
                    if job and job.result_json:
                        data = job.result_json
                        # Cache it
                        self._in_memory_results[job_id] = data
                finally:
                    db.close()
            except Exception as e:
                logger.error(f"Database error getting result: {e}")
        
        if data:
            # Handle datetime parsing
            if 'created_at' in data and isinstance(data['created_at'], str):
                try:
                    data['created_at'] = datetime.fromisoformat(data['created_at'].replace('Z', '+00:00'))
                except:
                    pass
            if 'completed_at' in data and isinstance(data['completed_at'], str):
                try:
                    data['completed_at'] = datetime.fromisoformat(data['completed_at'].replace('Z', '+00:00'))
                except:
                    pass
            return DiffReport(**data)
        return None
    
    def has_result(self, job_id: str) -> bool:
        """Check if job result exists."""
        if job_id in self._in_memory_results:
            return True
        
        try:
            db = self._get_db()
            try:
                job = db.query(Job).filter(Job.id == job_id).first()
                return job is not None and job.result_json is not None
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Database error checking result: {e}")
        
        return False
    
    def delete_job(self, job_id: str):
        """Delete job data."""
        # Remove from in-memory cache
        self._in_memory_progress.pop(job_id, None)
        self._in_memory_results.pop(job_id, None)
        self._cancelled_jobs.discard(job_id)
        with self._cancel_refund_lock:
            self._cancel_refund_claimed_jobs.discard(job_id)
        
        # Remove from database
        try:
            db = self._get_db()
            try:
                db.query(Job).filter(Job.id == job_id).delete()
                db.commit()
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Database error deleting job: {e}")

    def cancel_job(self, job_id: str, message: str = "Comparison stopped by user"):
        """Mark a job as cancelled so workers can stop further processing."""
        self._cancelled_jobs.add(job_id)
        self.set_progress(job_id, ProgressUpdate(
            job_id=job_id,
            status="cancelled",
            progress=0,
            message=message,
            current_step="cancelled",
        ))

    def is_cancelled(self, job_id: str) -> bool:
        """Check whether a job has been cancelled by user."""
        return job_id in self._cancelled_jobs

    def claim_cancel_refund(self, job_id: str) -> bool:
        """Allow cancellation refund exactly once per job."""
        with self._cancel_refund_lock:
            if job_id in self._cancel_refund_claimed_jobs:
                return False
            self._cancel_refund_claimed_jobs.add(job_id)
            return True
    
    # ============ Utility Methods ============
    
    def list_jobs(self, pattern: str = "*") -> list:
        """List all job IDs."""
        jobs = set()
        
        try:
            db = self._get_db()
            try:
                db_jobs = db.query(Job.id).all()
                jobs.update([j[0] for j in db_jobs])
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Database error listing jobs: {e}")
        
        # Add in-memory jobs
        jobs.update(self._in_memory_results.keys())
        
        return list(jobs)
    
    def get_stats(self) -> dict:
        """Get storage statistics."""
        stats = {
            "storage_type": "postgresql",
            "in_memory_results_count": len(self._in_memory_results),
            "in_memory_progress_count": len(self._in_memory_progress),
        }
        
        try:
            db = self._get_db()
            try:
                stats["db_jobs_count"] = db.query(Job).count()
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Database error getting stats: {e}")
            stats["db_jobs_count"] = 0
        
        return stats
    
    def cleanup_expired(self) -> int:
        """Delete expired jobs. Returns count of deleted jobs."""
        try:
            db = self._get_db()
            try:
                expired = db.query(Job).filter(Job.expires_at < datetime.now()).all()
                count = len(expired)
                for job in expired:
                    self._in_memory_progress.pop(job.id, None)
                    self._in_memory_results.pop(job.id, None)
                    db.delete(job)
                db.commit()
                return count
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Database error cleaning up expired jobs: {e}")
            return 0


# Global instance
job_storage = JobStorage()
