"""Pydantic 스키마 — 코드 작업·파이프라인."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1)
    language: str = Field(default="python", max_length=32)


class TaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, use_enum_values=True)

    id: str
    title: str
    description: str
    language: str
    status: str
    output_code: str | None = None
    ontology_passed: bool | None = None
    created_at: datetime


class PipelineRunRequest(BaseModel):
    """기존 작업 기준 파이프라인 실행."""

    task_id: str = Field(description="software_code_tasks.id")


class PipelineRunInlineRequest(BaseModel):
    """작업 없이 설명만으로 파이프라인 실행(데모)."""

    description: str
    language: str = Field(default="python")
    framework: str | None = Field(default=None, max_length=48)


class PipelineRunResponse(BaseModel):
    task_id: str
    status: str
    output_code: str | None = None
    ontology_passed: bool | None = None
    iterations: int = 0
    summary: str = ""
    quality_report: dict[str, Any] | None = None
    git: dict[str, Any] | None = Field(
        default=None,
        description="auto_commit 시 커밋 메타·PR 초안 (Week 5)",
    )


class PipelineGenerateRequest(BaseModel):
    """POST /pipeline/generate (WEEK4_PROMPTS 4-3-2)."""

    task: str = Field(description="생성할 함수/코드에 대한 자연어 설명")
    language: str = Field(default="python", max_length=32)
    framework: str | None = Field(default=None, max_length=48, description="fastapi·express·axum 등")


class PipelineValidateRequest(BaseModel):
    """POST /pipeline/validate — 폴리glot 문법(+POLYGLOT Ontology 선택)."""

    code: str = Field(min_length=1, description="소스 문자열")
    language: str = Field(default="python", max_length=32)
    ontology: bool = Field(
        default=True,
        description="True면 POLYGLOT OntologyValidator 함께 실행",
    )


class PipelineValidateResponse(BaseModel):
    valid: bool
    syntax_errors: list[str]
    style_warnings: list[str] = Field(default_factory=list)
    ontology_passed: bool | None = None
    ontology_summary: str = ""


class PipelineLanguagesResponse(BaseModel):
    languages: list[str]
    catalog: list[dict[str, Any]]
    sandbox_required: list[str]


class PipelineReviewRequest(BaseModel):
    code: str = Field(min_length=1, description="리뷰할 소스 코드")
    language: str = Field(default="python")
    context: str | None = Field(default=None, description="추가 리뷰 맥락")
    expected_sha256: str | None = Field(
        default=None,
        description=(
            "Optional client-side SHA-256 of LF-normalized source; "
            "mismatch → fail-closed LLM_UNAVAILABLE"
        ),
    )


class PipelineReviewResponse(BaseModel):
    passed: bool
    feedback: str = ""
    llm_review: str = ""
    ontology_passed: bool | None = None
    ontology_summary: str = ""
    verdict: str | None = Field(
        default=None,
        description='Review verdict: "PASS" | "FAIL" (fail-closed when LLM unavailable)',
    )
    llm_used: bool = Field(default=False, description="True when an LLM completion was obtained")
    model: str | None = Field(default=None, description="Resolved LM Studio / provider model id")
    static_errors: list[str] = Field(default_factory=list)
    code_sha256: str | None = Field(
        default=None,
        description="SHA-256 of the reviewed source (exact code version binding)",
    )
    artifact_hash: str | None = Field(
        default=None,
        description="Alias of code_sha256 for Completion Toolkit adapters",
    )
    latency_ms: int = 0
    tokens_estimated: int = 0
    tokens_input: int | None = None
    tokens_output: int | None = None
    tokens_source: str | None = Field(
        default=None,
        description='Token provenance: "provider" (LM Studio usage) or "estimated"',
    )
    sanitize_notes: list[str] = Field(default_factory=list)
    verdict_source: str | None = Field(
        default=None,
        description="dual_agree | text_only | json_schema_only | dual_conflict | agent_mock",
    )
    runtime_base_url: str | None = Field(
        default=None,
        description="LM Studio base URL or provider id used for this review (provenance)",
    )
    provider: str | None = Field(
        default=None,
        description="local | openai | google (backward compatible; default local)",
    )
    routing_policy: str | None = Field(
        default=None,
        description="LOCAL_ONLY | CREDIT_FIRST | QUALITY_FIRST | CONSENSUS",
    )
    route_attempts: list[dict[str, Any]] = Field(default_factory=list)
    deferred: bool = Field(
        default=False,
        description="True when work was deferred awaiting provider recovery",
    )
    review_meta: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Optional additive review diagnostics: language, finish_reason, "
            "verdict_requery, input truncation. Consumers may ignore."
        ),
    )


class PipelineFixRequest(BaseModel):
    code: str = Field(min_length=1)
    error_message: str = Field(min_length=1, description="오류 메시지 또는 수정 지시")
    context: str | None = Field(default=None)


class PipelineFixResponse(BaseModel):
    fixed_code: str | None = None
    error: str | None = None


class PipelineCorrectRequest(BaseModel):
    code: str = Field(min_length=1)
    language: str = Field(default="python")
    context: str | None = None
    max_retries: int = Field(
        default=2,
        ge=0,
        le=3,
        description="Fix attempts after the first review (bounded)",
    )
    expected_sha256: str | None = Field(
        default=None,
        description="Optional binding hash checked on the first review",
    )


class PipelineCorrectResponse(BaseModel):
    success: bool
    final_code: str
    final_code_sha256: str
    initial_code_sha256: str
    reviews: int = 0
    fixes: int = 0
    history: list[dict[str, Any]] = Field(default_factory=list)
    latency_ms_total: int = 0
    tokens_estimated_total: int = 0
    tokens_reviewer_total: int = 0
    tokens_fixer_total: int = 0
    stop_reason: str | None = None
    model: str | None = None
    last_review: dict[str, Any] | None = None


class PipelineEvidenceEvaluateRequest(BaseModel):
    code: str = Field(min_length=1)
    language: str = Field(default="python", max_length=32)
    task_id: str | None = None
    persist: bool = Field(default=True, description="Store row in adk_automation_evidence")


class PipelineEvidenceEvaluateResponse(BaseModel):
    evidence_id: str | None = None
    code_sha256: str
    passed: bool
    syntax_valid: bool
    ontology_passed: bool
    feedback: str = ""
    summary: str = ""
    flags: list[str] = Field(default_factory=list)
    latency_ms: int = 0
    tokens_estimated: int = 0
    evaluator: str = "local_fixture"


class PipelineEvidenceStaleRequest(BaseModel):
    evidence_id: str = Field(min_length=1)
    code: str = Field(min_length=1)


class PipelineEvidenceCycleRequest(BaseModel):
    code: str = Field(min_length=1)
    language: str = Field(default="python", max_length=32)
    max_iterations: int = Field(default=2, ge=1, le=3)
    task_id: str | None = None


class PipelineEvidenceCycleResponse(BaseModel):
    success: bool
    final_code: str
    final_code_sha256: str
    iterations: int
    corrections: int
    history: list[dict[str, Any]] = Field(default_factory=list)
    execution_evidence_id: str | None = None
    conflict_flags: list[str] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)


class PipelineEvidenceAccuracyResponse(BaseModel):
    review_accuracy: float | None = None
    labeled_cases: int = 0
    correct_cases: int = 0
    pack_id: str | None = None
    pack_missing: bool = False
    cases: list[dict[str, Any]] = Field(default_factory=list)
    evaluator: str = "local_fixture"


class ArchitectureDecideRequest(BaseModel):
    """POST /architecture/decide — DEBATE 로 아키텍처 선택."""

    requirement: str = Field(
        min_length=3,
        max_length=12_000,
        description="트레이드오프·요구 설명",
    )


class ArchitectureDecideResponse(BaseModel):
    decision_id: str
    orchestrator_task_id: str
    orchestrator_passed: bool
    recommendation: str
    rationale: str = ""
    strategy: str = "debate"
    domain: str = "software"
    debate_note: str = ""
    error: str | None = None
    lore_preview: list[dict[str, Any]] = Field(default_factory=list)
