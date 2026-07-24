"""Job worker: polls processing_jobs and executes them. Run as a separate
process (`python -m app.worker`). Postgres claims use FOR UPDATE SKIP LOCKED so
several workers can run in parallel; jobs are idempotent and retried up to
JOB_MAX_ATTEMPTS with the error stored on the row."""
import logging
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal, is_postgres
from app.models import JobStatus, ProcessingJob, utcnow
from app.pipeline.ideas import generate_and_rank
from app.pipeline.report import build_report
from app.pipeline.stages import process_item

log = logging.getLogger("worker")


def claim_next_job(db: Session) -> ProcessingJob | None:
    q = select(ProcessingJob).where(ProcessingJob.status == JobStatus.QUEUED) \
        .order_by(ProcessingJob.created_at).limit(1)
    if is_postgres():
        q = q.with_for_update(skip_locked=True)
    job = db.scalars(q).first()
    if job is None:
        return None
    job.status = JobStatus.RUNNING
    job.attempts += 1
    job.updated_at = utcnow()
    db.commit()
    return job


def execute_job(db: Session, job: ProcessingJob) -> None:
    if job.kind == "process_item":
        process_item(db, job.content_item_id, job=job)
    elif job.kind == "generate_ideas":
        generate_and_rank(db, job.user_id, n=int(job.payload.get("n", 5)))
    elif job.kind == "generate_report":
        build_report(db, job.user_id, kind=job.payload.get("report_kind", "on_demand"))
    else:
        raise ValueError(f"unknown job kind: {job.kind}")


def run_job(db: Session, job: ProcessingJob) -> bool:
    try:
        execute_job(db, job)
        job.status = JobStatus.DONE
        job.error = None
        job.updated_at = utcnow()
        db.commit()
        return True
    except Exception as e:
        db.rollback()
        job = db.get(ProcessingJob, job.id)
        job.error = f"{e.__class__.__name__}: {e}"[:2000]
        job.status = (JobStatus.QUEUED if job.attempts < settings.job_max_attempts
                      else JobStatus.ERROR)
        job.updated_at = utcnow()
        db.commit()
        log.exception("job %s failed (attempt %s)", job.id, job.attempts)
        return False


def run_pending_once(db: Session | None = None, max_jobs: int = 50) -> int:
    """Drain the queue synchronously (used by tests and `--once` mode)."""
    own = db is None
    db = db or SessionLocal()
    done = 0
    try:
        for _ in range(max_jobs):
            job = claim_next_job(db)
            if job is None:
                break
            run_job(db, job)
            done += 1
    finally:
        if own:
            db.close()
    return done


def main() -> None:
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    from app.db import engine
    from migrations.runner import run as run_migrations
    run_migrations(engine)  # idempotent; protects against app/worker start races
    log.info("worker started (poll every %.1fs)", settings.worker_poll_seconds)
    while True:
        db = SessionLocal()
        try:
            job = claim_next_job(db)
            if job is None:
                time.sleep(settings.worker_poll_seconds)
                continue
            log.info("running job %s kind=%s item=%s attempt=%s",
                     job.id, job.kind, job.content_item_id, job.attempts)
            run_job(db, job)
        except Exception:
            log.exception("worker loop error")
            time.sleep(settings.worker_poll_seconds)
        finally:
            db.close()


if __name__ == "__main__":
    main()
