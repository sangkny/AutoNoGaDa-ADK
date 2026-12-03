"""
SOFTWARE Ontology 대시보드 통계 / evidence

GET /api/v1/ontology/stats — 일간 코드 작업 검증 건수·통과율·상위 오류
GET /api/v1/ontology/evidence — DB-backed evidence rows (no fabricated metrics)
"""
import logging

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from schemas.ontology_dashboard import OntologyEvidenceResponse, OntologyStatsResponse
from services.ontology_evidence_service import list_ontology_evidence
from services.ontology_stats_service import build_software_ontology_stats

log = logging.getLogger("api.ontology_dashboard")
router = APIRouter()


@router.get(
    "/stats",
    response_model=OntologyStatsResponse,
    summary="Ontology 일간 통계 (software)",
)
async def ontology_stats(
    db: AsyncSession = Depends(get_db),
) -> OntologyStatsResponse:
    return await build_software_ontology_stats(db)


@router.get(
    "/evidence",
    response_model=OntologyEvidenceResponse,
    summary="Ontology evidence list (DB rows only)",
)
async def ontology_evidence(
    db: AsyncSession = Depends(get_db),
    limit: int = Query(default=20, ge=1, le=100),
) -> OntologyEvidenceResponse:
    return await list_ontology_evidence(db, limit=limit)
