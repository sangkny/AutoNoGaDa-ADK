"""SOFTWARE Ontology 검증 통계 — CodeTask + TaskReview + FailurePattern 일간 집계."""
from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.adk_kb import AdkFailurePattern
from models.software import CodeTask, TaskReview
from schemas.ontology_dashboard import (
    OntologyDomainSlice,
    OntologyErrorBucket,
    OntologyStatsResponse,
)

# SW-SEM-001, POLY-STR-002, ONT-SW-UNSPEC 등
_CODE_RE = re.compile(
    r"\b([A-Z]{2,10}-(?:STR|SEM|SYN|FMT|DEP|SEC|BUS|POL|COS|SVG|POLY)-?\d+)\b",
)


def _utc_today_floor() -> datetime:
    n = datetime.now(timezone.utc)
    return n.replace(hour=0, minute=0, second=0, microsecond=0)


def _extract_codes(text: str | None) -> list[str]:
    if not text:
        return []
    return [m.group(1) for m in _CODE_RE.finditer(text)]


async def build_software_ontology_stats(db: AsyncSession) -> OntologyStatsResponse:
    start = _utc_today_floor()

    total = await db.scalar(
        select(func.count())
        .select_from(CodeTask)
        .where(
            CodeTask.created_at >= start,
            CodeTask.ontology_passed.is_not(None),
        ),
    ) or 0
    passed = await db.scalar(
        select(func.count())
        .select_from(CodeTask)
        .where(
            CodeTask.created_at >= start,
            CodeTask.ontology_passed.is_(True),
        ),
    ) or 0

    pr = (passed / total) if total else 1.0

    fail_task_ids = (
        (
            await db.execute(
                select(CodeTask.id).where(
                    CodeTask.created_at >= start,
                    CodeTask.ontology_passed.is_(False),
                ).limit(200),
            )
        )
        .scalars()
        .all()
    )

    code_counter: Counter[str] = Counter()
    if fail_task_ids:
        feedbacks = (
            (
                await db.execute(
                    select(TaskReview.feedback).where(
                        TaskReview.task_id.in_(fail_task_ids),
                        TaskReview.passed.is_(False),
                    ).limit(400),
                )
            )
            .scalars()
            .all()
        )
        for fb in feedbacks:
            codes = _extract_codes(fb)
            if codes:
                for c in codes:
                    code_counter[c] += 1
            else:
                code_counter["ONT-SW-UNSPEC"] += 1
        if not feedbacks:
            code_counter["ONT-SW-FAIL"] += len(fail_task_ids)

    patterns = (
        (
            await db.execute(
                select(AdkFailurePattern)
                .order_by(AdkFailurePattern.occurrence_count.desc())
                .limit(8),
            )
        )
        .scalars()
        .all()
    )
    for p in patterns:
        extracted = _extract_codes(p.signature) or _extract_codes(p.suggestion)
        label = extracted[0] if extracted else (p.signature[:64] or "PATTERN")
        code_counter[label] += int(p.occurrence_count or 0)

    top = [
        OntologyErrorBucket(
            code=c,
            count=n,
            message="실패 리뷰·패턴에서 추출",
        )
        for c, n in code_counter.most_common(8)
    ]

    now = datetime.now(timezone.utc).isoformat()
    slice_self = OntologyDomainSlice(
        domain="software",
        today_validations=int(total),
        pass_rate=float(round(pr, 4)),
        top_errors=top,
    )
    return OntologyStatsResponse(
        domain="software",
        today_validations=int(total),
        pass_rate=float(round(pr, 4)),
        top_errors=top,
        generated_at=now,
        service="autonogada-adk",
        domains_detail=[slice_self],
    )
