"""Resumable LLM jobs when providers are quota/credit blocked."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.llm_platform import DeferredLlmJob
from services.evidence_automation import code_sha256, normalize_source_for_hash

log = logging.getLogger("services.llm_platform.deferred")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


async def enqueue_job(
    db: AsyncSession,
    *,
    job_type: str,
    code: str,
    language: str = "python",
    payload: dict[str, Any] | None = None,
    preferred_provider: str | None = None,
    blocked_reason: str | None = None,
    resume_after: datetime | None = None,
    max_attempts: int = 5,
) -> DeferredLlmJob:
    digest = code_sha256(normalize_source_for_hash(code))
    body = dict(payload or {})
    body.setdefault("code", code)
    body.setdefault("language", language)
    job = DeferredLlmJob(
        job_type=job_type,
        status="deferred",
        code_sha256=digest,
        language=language,
        payload_json=json.dumps(body, ensure_ascii=False),
        preferred_provider=preferred_provider,
        blocked_reason=blocked_reason,
        resume_after=resume_after,
        max_attempts=max_attempts,
        attempts=0,
    )
    db.add(job)
    await db.flush()
    return job


async def list_resumable(db: AsyncSession, *, limit: int = 50) -> list[DeferredLlmJob]:
    now = _utcnow()
    q = (
        select(DeferredLlmJob)
        .where(DeferredLlmJob.status == "deferred")
        .order_by(DeferredLlmJob.created_at.asc())
        .limit(limit)
    )
    rows = list(await db.scalars(q))
    out: list[DeferredLlmJob] = []
    for j in rows:
        if j.resume_after is not None and j.resume_after > now:
            continue
        out.append(j)
    return out


async def mark_running(db: AsyncSession, job: DeferredLlmJob) -> None:
    job.status = "running"
    job.attempts = int(job.attempts or 0) + 1
    await db.flush()


async def mark_completed(
    db: AsyncSession, job: DeferredLlmJob, result: dict[str, Any]
) -> None:
    job.status = "completed"
    job.result_json = json.dumps(result, ensure_ascii=False)
    await db.flush()


async def mark_failed(
    db: AsyncSession,
    job: DeferredLlmJob,
    *,
    error: str,
    requeue: bool = False,
    resume_after: datetime | None = None,
    blocked_reason: str | None = None,
) -> None:
    if requeue and int(job.attempts or 0) < int(job.max_attempts or 5):
        job.status = "deferred"
        job.resume_after = resume_after
        job.blocked_reason = blocked_reason or job.blocked_reason
        job.result_json = json.dumps({"last_error": error[:500]}, ensure_ascii=False)
    else:
        job.status = "failed"
        job.result_json = json.dumps({"error": error[:1000]}, ensure_ascii=False)
    await db.flush()


def job_as_dict(job: DeferredLlmJob) -> dict[str, Any]:
    return {
        "id": job.id,
        "job_type": job.job_type,
        "status": job.status,
        "code_sha256": job.code_sha256,
        "language": job.language,
        "preferred_provider": job.preferred_provider,
        "blocked_reason": job.blocked_reason,
        "attempts": job.attempts,
        "max_attempts": job.max_attempts,
        "resume_after": job.resume_after.isoformat() if job.resume_after else None,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "updated_at": job.updated_at.isoformat() if job.updated_at else None,
        "has_result": bool(job.result_json),
    }


async def resume_due_jobs(
    db: AsyncSession,
    *,
    runner: Any,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Resume deferred review/correct jobs when providers may be available."""
    jobs = await list_resumable(db, limit=limit)
    results: list[dict[str, Any]] = []
    for job in jobs:
        await mark_running(db, job)
        try:
            payload = json.loads(job.payload_json)
            code = payload.get("code") or ""
            language = payload.get("language") or job.language or "python"
            if job.job_type == "review":
                out = await runner.review_code(
                    code,
                    language,
                    payload.get("context"),
                    db=db,
                    expected_sha256=payload.get("expected_sha256"),
                )
            elif job.job_type == "correct":
                out = await runner.correct_until_pass(
                    code,
                    language,
                    max_retries=int(payload.get("max_retries") or 2),
                    context=payload.get("context"),
                    db=db,
                    expected_sha256=payload.get("expected_sha256"),
                )
            else:
                await mark_failed(db, job, error=f"unknown job_type={job.job_type}")
                results.append({"id": job.id, "status": "failed", "error": "unknown type"})
                continue

            fb = str((out or {}).get("feedback") or "")
            if fb.startswith("LLM_UNAVAILABLE:") and "quota" in fb.lower():
                await mark_failed(
                    db,
                    job,
                    error=fb,
                    requeue=True,
                    blocked_reason="daily_quota",
                )
                results.append({"id": job.id, "status": "deferred", "error": fb[:160]})
            else:
                await mark_completed(db, job, out if isinstance(out, dict) else {"raw": str(out)})
                results.append({"id": job.id, "status": "completed"})
        except Exception as exc:
            await mark_failed(db, job, error=str(exc), requeue=True)
            results.append({"id": job.id, "status": "failed", "error": str(exc)[:160]})
            log.exception("resume job %s failed", job.id)
    return results
