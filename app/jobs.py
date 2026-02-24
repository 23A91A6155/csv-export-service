import uuid
from datetime import datetime
from typing import Dict, Optional

# In-memory job store
jobs: Dict[str, dict] = {}

def create_job() -> dict:
    job_id = str(uuid.uuid4())
    job = {
        "exportId": job_id,
        "status": "pending",  # pending | processing | completed | failed | cancelled
        "progress": {
            "totalRows": 0,
            "processedRows": 0,
            "percentage": 0
        },
        "error": None,
        "createdAt": datetime.utcnow().isoformat(),
        "completedAt": None,
        "cancelRequested": False,   # 👈 NEW: cancellation flag
    }
    jobs[job_id] = job
    return job

def get_job(job_id: str) -> Optional[dict]:
    return jobs.get(job_id)

def set_status(job_id: str, status: str):
    if job_id in jobs:
        jobs[job_id]["status"] = status
        if status in ("completed", "failed", "cancelled"):
            jobs[job_id]["completedAt"] = datetime.utcnow().isoformat()

def set_progress(job_id: str, total: int, processed: int):
    if job_id in jobs:
        percentage = int((processed / total) * 100) if total > 0 else 0
        jobs[job_id]["progress"] = {
            "totalRows": total,
            "processedRows": processed,
            "percentage": percentage
        }

def set_error(job_id: str, error: str):
    if job_id in jobs:
        jobs[job_id]["status"] = "failed"
        jobs[job_id]["error"] = error
        jobs[job_id]["completedAt"] = datetime.utcnow().isoformat()

# -------------------------
# ✅ Cancellation support
# -------------------------

def cancel_job(job_id: str) -> bool:
    """
    Mark a job as cancelled. The background worker should stop when it sees this.
    """
    job = jobs.get(job_id)
    if not job:
        return False

    # If already finished, cannot cancel
    if job["status"] in ("completed", "failed", "cancelled"):
        return False

    job["cancelRequested"] = True
    job["status"] = "cancelled"
    job["completedAt"] = datetime.utcnow().isoformat()
    return True

def is_cancelled(job_id: str) -> bool:
    job = jobs.get(job_id)
    if not job:
        return True
    return job.get("cancelRequested", False)