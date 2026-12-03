"""Queryable ontology evidence — DB rows only (no fabricated statistics)."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.adk_kb import AdkCodeExecution
from models.software import CodeTask
from schemas.ontology_dashboard import OntologyEvidenceItem, OntologyEvidenceResponse


async def list_ontology_evidence(
    db: AsyncSession,
    *,
    limit: int = 20,
) -> OntologyEvidenceResponse:
    lim = max(1, min(int(limit), 100))
    # Interleave by fetching recent from each source then merge-sort by created_at.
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

    items: list[OntologyEvidenceItem] = []
    for t in tasks:
        items.append(
            OntologyEvidenceItem(
                source="code_task",
                id=t.id,
                ontology_passed=t.ontology_passed,
                success=None,
                language=t.language,
                summary=(t.title or "")[:200],
                created_at=t.created_at.isoformat() if t.created_at else "",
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
