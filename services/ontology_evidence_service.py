"""Queryable ontology evidence — DB rows only (no fabricated statistics)."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.adk_kb import AdkCodeExecution
from models.software import CodeTask, TaskReview
from schemas.ontology_dashboard import OntologyEvidenceItem, OntologyEvidenceResponse


async def _latest_reviews_by_task(
    db: AsyncSession, task_ids: list[str],
) -> dict[str, TaskReview]:
    """Map task_id -> newest TaskReview (DB order). Missing tasks omitted."""
    if not task_ids:
        return {}
    rows = (
        (
            await db.execute(
                select(TaskReview)
                .where(TaskReview.task_id.in_(task_ids))
                .order_by(TaskReview.created_at.desc()),
            )
        )
        .scalars()
        .all()
    )
    out: dict[str, TaskReview] = {}
    for r in rows:
        if r.task_id not in out:
            out[r.task_id] = r
    return out


async def list_ontology_evidence(
    db: AsyncSession,
    *,
    limit: int = 20,
) -> OntologyEvidenceResponse:
    lim = max(1, min(int(limit), 100))
    tasks = (
        (
            await db.execute(
                select(CodeTask)
                .where(CodeTask.ontology_passed.is_not(None))
                .order_by(CodeTask.created_at.desc())
                .limit(lim),
            )
        )
        .scalars()
        .all()
    )
    execs = (
        (
            await db.execute(
                select(AdkCodeExecution)
                .order_by(AdkCodeExecution.created_at.desc())
                .limit(lim),
            )
        )
        .scalars()
        .all()
    )

    reviews = await _latest_reviews_by_task(db, [t.id for t in tasks])

    items: list[OntologyEvidenceItem] = []
    for t in tasks:
        rev = reviews.get(t.id)
        feedback = ((rev.feedback if rev else None) or "").strip()
        items.append(
            OntologyEvidenceItem(
                source="code_task",
                id=t.id,
                ontology_passed=t.ontology_passed,
                success=None,
                language=t.language,
                summary=(t.title or "")[:200],
                created_at=t.created_at.isoformat() if t.created_at else "",
                review_feedback=feedback[:500],
                review_passed=(rev.passed if rev is not None else None),
            ),
        )
    for e in execs:
        summary = (e.error_message or e.task_text or "")[:200]
        items.append(
            OntologyEvidenceItem(
                source="code_execution",
                id=e.id,
                ontology_passed=e.ontology_passed,
                success=e.success,
                language=e.language,
                summary=summary,
                created_at=e.created_at.isoformat() if e.created_at else "",
            ),
        )

    items.sort(key=lambda x: x.created_at or "", reverse=True)
    items = items[:lim]
    return OntologyEvidenceResponse(
        limit=lim,
        count=len(items),
        items=items,
        generated_at=datetime.now(timezone.utc).isoformat(),
    )
