"""SOFTWARE Ontology 검증 통계 — CodeTask + AdkCodeExecution 일간 집계."""
from __future__ import annotations

import re
import time
from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.adk_kb import AdkCodeExecution, AdkFailurePattern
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

# Fail-path feedback / error_message scan cap (keeps query cost bounded)
_FAIL_TASK_LIMIT = 200
_FEEDBACK_LIMIT = 400
_EXEC_FAIL_LIMIT = 200
_PATTERN_LIMIT = 8
_TOP_N = 8


def utc_today_floor(now: datetime | None = None) -> datetime:
    """UTC calendar-day floor (timezone-aware)."""
    n = now or datetime.now(timezone.utc)
    if n.tzinfo is None:
        n = n.replace(tzinfo=timezone.utc)
    else:
        n = n.astimezone(timezone.utc)
    return n.replace(hour=0, minute=0, second=0, microsecond=0)


def _extract_codes(text: str | None) -> list[str]:
    if not text:
        return []
    return [m.group(1) for m in _CODE_RE.finditer(text)]


def _pass_rate(passed: int, total: int) -> float:
    if total <= 0:
        return 1.0
    return float(round(passed / total, 4))


async def _code_task_slice(
    db: AsyncSession, start: datetime,
) -> tuple[OntologyDomainSlice, Counter[str]]:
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

    code_counter: Counter[str] = Counter()
    fail_task_ids = (
        (
            await db.execute(
                select(CodeTask.id).where(
                    CodeTask.created_at >= start,
                    CodeTask.ontology_passed.is_(False),
                ).limit(_FAIL_TASK_LIMIT),
            )
        )
        .scalars()
        .all()
    )
    if fail_task_ids:
        feedbacks = (
            (
                await db.execute(
                    select(TaskReview.feedback).where(
                        TaskReview.task_id.in_(fail_task_ids),
                        TaskReview.passed.is_(False),
                    ).limit(_FEEDBACK_LIMIT),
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
                .limit(_PATTERN_LIMIT),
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
        OntologyErrorBucket(code=c, count=n, message="실패 리뷰·패턴에서 추출")
        for c, n in code_counter.most_common(_TOP_N)
    ]
    slice_ = OntologyDomainSlice(
        domain="software",
        today_validations=int(total),
        pass_rate=_pass_rate(int(passed), int(total)),
        top_errors=top,
    )
    return slice_, code_counter


async def _execution_slice(
    db: AsyncSession, start: datetime,
) -> OntologyDomainSlice:
    """Optional daily stats from adk_code_executions (zero-vector fixtures OK)."""
    total = await db.scalar(
        select(func.count())
        .select_from(AdkCodeExecution)
        .where(AdkCodeExecution.created_at >= start),
    ) or 0
    passed = await db.scalar(
        select(func.count())
        .select_from(AdkCodeExecution)
        .where(
            AdkCodeExecution.created_at >= start,
            AdkCodeExecution.ontology_passed.is_(True),
        ),
    ) or 0

    code_counter: Counter[str] = Counter()
    fail_msgs = (
        (
            await db.execute(
                select(AdkCodeExecution.error_message).where(
                    AdkCodeExecution.created_at >= start,
                    AdkCodeExecution.ontology_passed.is_(False),
                ).limit(_EXEC_FAIL_LIMIT),
            )
        )
        .scalars()
        .all()
    )
    for msg in fail_msgs:
        codes = _extract_codes(msg)
        if codes:
            for c in codes:
                code_counter[c] += 1
        else:
            code_counter["ONT-SW-EXEC-FAIL"] += 1

    top = [
        OntologyErrorBucket(code=c, count=n, message="실행 이력 error_message에서 추출")
        for c, n in code_counter.most_common(_TOP_N)
    ]
    return OntologyDomainSlice(
        domain="software_executions",
        today_validations=int(total),
        pass_rate=_pass_rate(int(passed), int(total)),
        top_errors=top,
    )


async def build_software_ontology_stats(
    db: AsyncSession,
    *,
    now: datetime | None = None,
) -> OntologyStatsResponse:
    t0 = time.perf_counter()
    start = utc_today_floor(now)
    task_slice, _ = await _code_task_slice(db, start)
    exec_slice = await _execution_slice(db, start)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    # Soft latency budget for dashboard polling; log-worthy but never fails the API.
    if elapsed_ms > 1500:
        # import locally to avoid hard logging dependency in unit-ish calls
        import logging
        logging.getLogger("services.ontology_stats_service").warning(
            "ontology stats slow: %.1fms window=%s tasks=%s execs=%s",
            elapsed_ms,
            start.isoformat(),
            task_slice.today_validations,
            exec_slice.today_validations,
        )

    return OntologyStatsResponse(
        domain="software",
        today_validations=task_slice.today_validations,
        pass_rate=task_slice.pass_rate,
        top_errors=task_slice.top_errors,
        generated_at=datetime.now(timezone.utc).isoformat(),
        service="autonogada-adk",
        domains_detail=[task_slice, exec_slice],
        window_start_utc=start.isoformat(),
        execution_rows_today=exec_slice.today_validations,
    )


def yesterday_utc_floor(now: datetime | None = None) -> datetime:
    return utc_today_floor(now) - timedelta(days=1)
