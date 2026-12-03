"""SOFTWARE Ontology 대시보드 통계 응답.

Parent Dashboard 호환: 기존 필드 유지. ``domains_detail`` 에 실행 슬라이스를
추가해도 top-level ``domain`` / ``today_validations`` / ``pass_rate`` 계약은
CodeTask 기반 값을 유지한다.
"""
from __future__ import annotations

from pydantic import BaseModel, Field


class OntologyErrorBucket(BaseModel):
    code: str = Field(description="오류 코드 또는 실패 시그니처")
    count: int = Field(ge=0)
    message: str = ""


class OntologyDomainSlice(BaseModel):
    domain: str
    today_validations: int = Field(ge=0)
    pass_rate: float = Field(ge=0, le=1)
    top_errors: list[OntologyErrorBucket] = Field(default_factory=list)


class OntologyStatsResponse(BaseModel):
    domain: str = Field(default="software")
    today_validations: int = Field(ge=0)
    pass_rate: float = Field(ge=0, le=1)
    top_errors: list[OntologyErrorBucket]
    generated_at: str = ""
    service: str = Field(default="autonogada-adk")
    domains_detail: list[OntologyDomainSlice] = Field(
        default_factory=list,
        description="도메인별 슬라이스 (software CodeTask + software_executions)",
    )
    # Additive metadata — optional for older Dashboard clients
    window_start_utc: str = Field(
        default="",
        description="UTC day floor used for today_* aggregation",
    )
    execution_rows_today: int = Field(
        default=0,
        ge=0,
        description="adk_code_executions rows in window (labeled fixtures OK)",
    )


class OntologyEvidenceItem(BaseModel):
    """Single DB-backed evidence row — never synthesized metrics."""

    source: str = Field(description="code_task | code_execution")
    id: str
    ontology_passed: bool | None = None
    success: bool | None = None
    language: str | None = None
    summary: str = ""
    created_at: str = ""
    # Additive — latest TaskReview.feedback for code_task rows (empty if none)
    review_feedback: str = ""
    review_passed: bool | None = None


class OntologyEvidenceResponse(BaseModel):
    service: str = Field(default="autonogada-adk")
    limit: int = Field(ge=1, le=100)
    count: int = Field(ge=0)
    items: list[OntologyEvidenceItem]
    generated_at: str = ""
    note: str = Field(
        default=(
            "Rows are read from software_code_tasks / adk_code_executions; "
            "optional review_feedback from software_task_reviews."
        ),
    )
