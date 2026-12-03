"""
SOFTWARE Ontology 대시보드 통계

GET /api/v1/ontology/stats — 일간 코드 작업 검증 건수·통과율·상위 오류
"""
import logging

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from schemas.ontology_dashboard import OntologyStatsResponse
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
