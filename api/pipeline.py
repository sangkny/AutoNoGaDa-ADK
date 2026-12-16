"""에이전트 파이프라인 — 생성 · 리뷰 · 수정 · 실행."""
from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from auth.dependencies import require_role, optional_user
from auth.policy import policy_require
from auth.audit import log_with_ontology
from database import get_db
from config import get_settings
from services.llm_platform import idempotency as idem
from schemas.software import (
    PipelineCorrectRequest,
    PipelineCorrectResponse,
    PipelineEvidenceAccuracyResponse,
    PipelineEvidenceCycleRequest,
    PipelineEvidenceCycleResponse,
    PipelineEvidenceEvaluateRequest,
    PipelineEvidenceEvaluateResponse,
    PipelineEvidenceStaleRequest,
    PipelineFixRequest,
    PipelineFixResponse,
    PipelineGenerateRequest,
    PipelineLanguagesResponse,
    PipelineReviewRequest,
    PipelineReviewResponse,
    PipelineRunRequest,
    PipelineRunInlineRequest,
    PipelineRunResponse,
    PipelineValidateRequest,
    PipelineValidateResponse,
)
from services.evidence_automation import EvidenceAutomationService
from services.golden_review_accuracy import measure_review_accuracy
from services.pipeline_runner import PipelineRunner
from services.polyglot_executor import (
    PolyglotExecutor,
    SUPPORTED_LANGUAGES,
    list_supported_languages,
    normalize_language,
)
from services.quota import QuotaContext, enforce_quota

router = APIRouter()
_runner = PipelineRunner()


def _evidence_svc() -> EvidenceAutomationService:
    settings = get_settings()
    return EvidenceAutomationService(sandbox_url=settings.code_sandbox_url or None)


# ── WEEK4 4-3-2: generate / review / fix ───────────────────────────

@router.post(
    "/generate",
    response_model=PipelineRunResponse,
    summary="코드 생성 (PIPELINE + SOFTWARE Ontology)",
)
async def pipeline_generate(
    req: PipelineGenerateRequest,
    db:  AsyncSession = Depends(get_db),
    auto_commit: bool = Query(
        False,
        description="True 이면 생성 코드를 generated/snippets 에 쓰고 git commit",
    ),
    _: dict = Depends(policy_require("autonogada", "generate")),
    quota: QuotaContext = Depends(enforce_quota("generate")),
) -> PipelineRunResponse:
    try:
        out = await _runner.generate(
            db,
            req.task,
            req.language,
            auto_commit=auto_commit,
            framework=req.framework,
            quota=quota,
        )
        return PipelineRunResponse(**out)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        ) from e
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)[:500],
        ) from e


@router.get(
    "/languages",
    response_model=PipelineLanguagesResponse,
    summary="지원 언어·프레임워크·예시",
)
async def pipeline_languages() -> PipelineLanguagesResponse:
    d = list_supported_languages()
    return PipelineLanguagesResponse(**d)


@router.post(
    "/validate",
    response_model=PipelineValidateResponse,
    summary="폴리glot 문법 검증 + POLYGLOT Ontology(선택)",
)
async def pipeline_validate(
    req: PipelineValidateRequest,
    user: dict | None = Depends(optional_user),
) -> PipelineValidateResponse:
    settings = get_settings()
    pe = PolyglotExecutor(settings.code_sandbox_url or None)
    norm = normalize_language(req.language)
    if norm not in SUPPORTED_LANGUAGES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"unsupported language: {req.language}",
        )
    syn = await pe.validate_syntax(req.code, norm)
    ont_pass: bool | None = None
    ont_sum = ""
    if req.ontology:
        ov = await pe.validate_polyglot_ontology(req.code, norm)
        ont_pass = bool(ov.passed)
        ont_sum = ov.summary
    valid = syn.valid and (ont_pass is not False)
    if req.ontology and ont_pass is False:
        valid = False

    log_with_ontology(
        (user or {}).get("user_id") or "anonymous",
        "POST /api/v1/pipeline/validate",
        {
            "passed": valid,
            "ontology_passed": ont_pass,
            "summary": ont_sum,
            "code": req.code[:4000],
        },
        redis_url=(settings.redis_url or "").strip() or None,
    )

    return PipelineValidateResponse(
        valid=valid,
        syntax_errors=syn.syntax_errors,
        style_warnings=syn.style_warnings,
        ontology_passed=ont_pass,
        ontology_summary=ont_sum,
    )


@router.post(
    "/review",
    response_model=PipelineReviewResponse,
    summary="코드 리뷰 (ReviewerAgent HEAVY)",
)
async def pipeline_review(
    req: PipelineReviewRequest,
    db: AsyncSession = Depends(get_db),
    quota: QuotaContext = Depends(enforce_quota("review")),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> PipelineReviewResponse:
    body_sha = idem.body_sha256(req.model_dump_json())
    hit = idem.lookup(idempotency_key, body_sha)
    if hit.conflict:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Idempotency-Key reused with different body",
        )
    if hit.found and hit.response is not None:
        return PipelineReviewResponse(**hit.response)
    try:
        out = await _runner.review_code(
            req.code,
            req.language,
            req.context,
            quota=quota,
            db=db,
            expected_sha256=req.expected_sha256,
        )
        idem.store(idempotency_key, body_sha, out)
        return PipelineReviewResponse(**out)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)[:500],
        ) from e


@router.post(
    "/fix",
    response_model=PipelineFixResponse,
    summary="코드 자동 수정 (FixerAgent)",
)
async def pipeline_fix(
    req: PipelineFixRequest,
    db: AsyncSession = Depends(get_db),
    quota: QuotaContext = Depends(enforce_quota("fix")),
) -> PipelineFixResponse:
    try:
        out = await _runner.fix_code(
            req.code, req.error_message, req.context, quota=quota, db=db
        )
        return PipelineFixResponse(**out)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)[:500],
        ) from e


@router.post(
    "/correct",
    response_model=PipelineCorrectResponse,
    summary="Bounded review→fix→re-review (SVG Completion Toolkit)",
)
async def pipeline_correct(
    req: PipelineCorrectRequest,
    db: AsyncSession = Depends(get_db),
    quota: QuotaContext = Depends(enforce_quota("review")),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> PipelineCorrectResponse:
    """Fail-closed correction loop. Binds each step to code_sha256."""
    body_sha = idem.body_sha256(req.model_dump_json())
    hit = idem.lookup(idempotency_key, body_sha)
    if hit.conflict:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Idempotency-Key reused with different body",
        )
    if hit.found and hit.response is not None:
        return PipelineCorrectResponse(**hit.response)
    try:
        out = await _runner.correct_until_pass(
            req.code,
            req.language,
            max_retries=req.max_retries,
            context=req.context,
            quota=quota,
            db=db,
            expected_sha256=req.expected_sha256,
        )
        idem.store(idempotency_key, body_sha, out)
        return PipelineCorrectResponse(**out)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)[:500],
        ) from e


# ── Evidence-driven local automation ───────────────────────────────

@router.post(
    "/evidence/evaluate",
    response_model=PipelineEvidenceEvaluateResponse,
    summary="Bind local review/execution checks to code SHA (no fabricated LLM)",
)
async def pipeline_evidence_evaluate(
    req: PipelineEvidenceEvaluateRequest,
    db: AsyncSession = Depends(get_db),
) -> PipelineEvidenceEvaluateResponse:
    svc = _evidence_svc()
    outcome = await svc.evaluate_local(req.code, req.language)
    evidence_id = None
    if req.persist:
        row = await svc.persist(
            db,
            stage="review",
            outcome=outcome,
            task_id=req.task_id,
        )
        evidence_id = row.id
    return PipelineEvidenceEvaluateResponse(
        evidence_id=evidence_id,
        code_sha256=outcome.code_sha256,
        passed=outcome.passed,
        syntax_valid=outcome.syntax_valid,
        ontology_passed=outcome.ontology_passed,
        feedback=outcome.feedback,
        summary=outcome.summary,
        flags=outcome.flags,
        latency_ms=outcome.latency_ms,
        tokens_estimated=outcome.tokens_estimated,
        evaluator="local_fixture",
    )


@router.post(
    "/evidence/stale-check",
    summary="Detect stale or missing review evidence vs current code",
)
async def pipeline_evidence_stale(
    req: PipelineEvidenceStaleRequest,
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await _evidence_svc().check_stale(
        db, evidence_id=req.evidence_id, current_code=req.code,
    )


@router.post(
    "/evidence/cycle",
    response_model=PipelineEvidenceCycleResponse,
    summary="Bounded local correction + re-verification cycle",
)
async def pipeline_evidence_cycle(
    req: PipelineEvidenceCycleRequest,
    db: AsyncSession = Depends(get_db),
) -> PipelineEvidenceCycleResponse:
    out = await _evidence_svc().bounded_cycle(
        db,
        code=req.code,
        language=req.language,
        max_iterations=req.max_iterations,
        task_id=req.task_id,
    )
    return PipelineEvidenceCycleResponse(**out)


@router.get(
    "/evidence/accuracy",
    response_model=PipelineEvidenceAccuracyResponse,
    summary="Measure review_accuracy against offline golden labels (null if pack missing)",
)
async def pipeline_evidence_accuracy() -> PipelineEvidenceAccuracyResponse:
    settings = get_settings()
    svc = _evidence_svc()
    sandbox_available = bool((settings.code_sandbox_url or "").strip())
    out = await measure_review_accuracy(
        svc,
        sandbox_available=sandbox_available,
    )
    return PipelineEvidenceAccuracyResponse(
        review_accuracy=out["review_accuracy"],
        labeled_cases=out["labeled_cases"],
        correct_cases=out["correct_cases"],
        pack_id=out["pack_id"],
        pack_missing=out["pack_missing"],
        cases=out["cases"],
        evaluator="local_fixture",
    )


# ── 기존 실행 경로 ─────────────────────────────────────────────────

@router.post(
    "/run",
    response_model=PipelineRunResponse,
    summary="등록된 작업으로 PIPELINE 실행",
)
async def run_pipeline(
    req: PipelineRunRequest,
    db:  AsyncSession = Depends(get_db),
) -> PipelineRunResponse:
    task = await _runner.load_task(db, req.task_id)
    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="task_id 없음",
        )
    try:
        out = await _runner.run_task(db, task)
        return PipelineRunResponse(**out)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        ) from e
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)[:500],
        ) from e


@router.post(
    "/run-inline",
    response_model=PipelineRunResponse,
    summary="설명만으로 PIPELINE 실행(데모)",
)
async def run_inline(
    req: PipelineRunInlineRequest,
    db: AsyncSession = Depends(get_db),
) -> PipelineRunResponse:
    try:
        out = await _runner.run_inline(
            db,
            req.description,
            req.language,
            framework=req.framework,
        )
        return PipelineRunResponse(**out)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        ) from e
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)[:500],
        ) from e
