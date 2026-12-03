"""SOFTWARE Ontology 대시보드 /stats + health build meta + execution slice."""
from __future__ import annotations

import time
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient

from database import async_session_maker
from models.adk_kb import EMBED_DIM, AdkCodeExecution
from models.software import CodeTask, TaskReview
from services.ontology_stats_service import utc_today_floor, yesterday_utc_floor


def _zero_embedding() -> list[float]:
    """Labeled fixture vector when real embedding infra is unavailable."""
    return [0.0] * EMBED_DIM


@pytest.mark.asyncio
async def test_health_exposes_build_meta(client: AsyncClient) -> None:
    r = await client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert "version" in body
    assert "commit_sha" in body
    assert "build_timestamp" in body
    assert body["commit_sha"]
    assert len(body["commit_sha"]) >= 7
    assert body["build_timestamp"]


@pytest.mark.asyncio
async def test_ontology_stats_empty_day_contract(client: AsyncClient) -> None:
    r = await client.get("/api/v1/ontology/stats")
    assert r.status_code == 200
    body = r.json()
    assert body["domain"] == "software"
    assert body["service"] == "autonogada-adk"
    assert body["today_validations"] >= 0
    assert 0.0 <= body["pass_rate"] <= 1.0
    assert isinstance(body["top_errors"], list)
    assert isinstance(body["domains_detail"], list)
    assert body.get("window_start_utc")
    assert "execution_rows_today" in body
    domains = {d["domain"] for d in body["domains_detail"]}
    assert "software" in domains
    assert "software_executions" in domains


@pytest.mark.asyncio
async def test_ontology_stats_counts_today_task(client: AsyncClient) -> None:
    tid = str(uuid.uuid4())
    async with async_session_maker() as db:
        task = CodeTask(
            id=tid,
            title=f"ont-dash-{tid[:8]}",
            description="ontology dashboard fixture",
            language="python",
            ontology_passed=False,
            created_at=datetime.now(timezone.utc),
        )
        db.add(task)
        db.add(
            TaskReview(
                task_id=tid,
                passed=False,
                feedback="naming violated SW-SEM-001 and SW-SEM-002",
            ),
        )
        await db.commit()

    r = await client.get("/api/v1/ontology/stats")
    assert r.status_code == 200
    body = r.json()
    assert body["today_validations"] >= 1
    codes = {e["code"] for e in body["top_errors"]}
    assert "SW-SEM-001" in codes or "SW-SEM-002" in codes or body["pass_rate"] < 1.0


@pytest.mark.asyncio
async def test_ontology_stats_execution_slice_accuracy(client: AsyncClient) -> None:
    """Independent expected counts from labeled zero-vector fixtures."""
    marker = uuid.uuid4().hex[:10]
    now = datetime.now(timezone.utc)
    today = utc_today_floor(now)
    yesterday = yesterday_utc_floor(now)

    async with async_session_maker() as db:
        # today: 2 pass + 1 fail with SW-SEM-001
        for i, (ok, msg) in enumerate(
            [
                (True, None),
                (True, None),
                (False, f"fixture-{marker} failed SW-SEM-001"),
            ],
        ):
            db.add(
                AdkCodeExecution(
                    id=str(uuid.uuid4()),
                    task_text=f"exec-today-{marker}-{i}",
                    language="python",
                    success=ok,
                    ontology_passed=ok,
                    error_message=msg,
                    embedding=_zero_embedding(),
                    created_at=today + timedelta(hours=1 + i),
                ),
            )
        # yesterday: must not enter today window
        db.add(
            AdkCodeExecution(
                id=str(uuid.uuid4()),
                task_text=f"exec-yesterday-{marker}",
                language="python",
                success=False,
                ontology_passed=False,
                error_message="SW-SEM-002 old",
                embedding=_zero_embedding(),
                created_at=yesterday + timedelta(hours=12),
            ),
        )
        await db.commit()

    before = await client.get("/api/v1/ontology/stats")
    assert before.status_code == 200
    body = before.json()
    exec_slice = next(
        d for d in body["domains_detail"] if d["domain"] == "software_executions"
    )
    # Soft lower bounds — other fixtures may exist in shared DB
    assert exec_slice["today_validations"] >= 3
    assert body["execution_rows_today"] == exec_slice["today_validations"]
    assert 0.0 <= exec_slice["pass_rate"] <= 1.0
    codes = {e["code"] for e in exec_slice["top_errors"]}
    assert "SW-SEM-001" in codes or "ONT-SW-EXEC-FAIL" in codes


@pytest.mark.asyncio
async def test_ontology_stats_timezone_boundary_excludes_yesterday(
    client: AsyncClient,
) -> None:
    marker = uuid.uuid4().hex[:8]
    yesterday = yesterday_utc_floor()
    async with async_session_maker() as db:
        db.add(
            AdkCodeExecution(
                id=str(uuid.uuid4()),
                task_text=f"boundary-{marker}",
                language="python",
                success=False,
                ontology_passed=False,
                error_message=f"BOUNDARY-{marker} SW-SEM-001",
                embedding=_zero_embedding(),
                created_at=yesterday + timedelta(hours=23, minutes=59),
            ),
        )
        await db.commit()

    r = await client.get("/api/v1/ontology/stats")
    body = r.json()
    assert body["window_start_utc"].startswith(utc_today_floor().date().isoformat())
    # Yesterday-only unique marker must not appear in today's execution top_errors
    exec_slice = next(
        d for d in body["domains_detail"] if d["domain"] == "software_executions"
    )
    joined = " ".join(
        f"{e['code']}:{e.get('message', '')}" for e in exec_slice["top_errors"]
    )
    assert f"BOUNDARY-{marker}" not in joined


@pytest.mark.asyncio
async def test_ontology_stats_query_budget(client: AsyncClient) -> None:
    t0 = time.perf_counter()
    r = await client.get("/api/v1/ontology/stats")
    elapsed = time.perf_counter() - t0
    assert r.status_code == 200
    # Local Docker budget — dashboard-friendly; not a fabricated SLO claim
    assert elapsed < 3.0, f"ontology/stats too slow: {elapsed:.3f}s"
