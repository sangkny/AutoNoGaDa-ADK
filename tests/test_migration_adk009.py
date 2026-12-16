"""Migration path checks — existing DB upgrade + downgrade round-trip.

Head may be adk011+; verifies adk009/adk010/adk011 tables survive and that
downgrade below adk009 then upgrade to head restores later revisions.
"""
from __future__ import annotations

import subprocess

import pytest
from sqlalchemy import text

from database import engine


def _alembic(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["alembic", *args],
        cwd="/app",
        capture_output=True,
        text=True,
        check=False,
    )


def _combined(proc: subprocess.CompletedProcess[str]) -> str:
    return (proc.stdout or "") + (proc.stderr or "")


def _head_ok(txt: str) -> bool:
    return any(
        rev in txt
        for rev in (
            "adk012_provider_balance_source",
            "adk011_llm_platform",
            "adk010_automation_evidence",
            "adk009_stripe_webhook_events",
        )
    )


@pytest.mark.asyncio
async def test_adk009_table_exists_on_current_head() -> None:
    async with engine.connect() as conn:
        row = await conn.execute(
            text(
                "SELECT to_regclass('public.stripe_webhook_events') IS NOT NULL",
            ),
        )
        assert row.scalar() is True


@pytest.mark.asyncio
async def test_adk010_evidence_table_exists_on_current_head() -> None:
    async with engine.connect() as conn:
        row = await conn.execute(
            text(
                "SELECT to_regclass('public.adk_automation_evidence') IS NOT NULL",
            ),
        )
        assert row.scalar() is True


@pytest.mark.asyncio
async def test_adk011_llm_platform_tables_exist_on_current_head() -> None:
    async with engine.connect() as conn:
        for table in ("adk_provider_status", "adk_deferred_llm_jobs"):
            row = await conn.execute(
                text(f"SELECT to_regclass('public.{table}') IS NOT NULL"),
            )
            assert row.scalar() is True, table


def test_adk009_downgrade_upgrade_roundtrip() -> None:
    """Existing-database path: head → adk008 → head again."""
    cur = _alembic("current")
    assert cur.returncode == 0, cur.stderr
    combined = _combined(cur)
    assert _head_ok(combined), combined

    down = _alembic("downgrade", "adk008_stripe_r2")
    assert down.returncode == 0, down.stderr + down.stdout

    mid = _alembic("current")
    assert "adk008_stripe_r2" in _combined(mid)

    up = _alembic("upgrade", "head")
    assert up.returncode == 0, up.stderr + up.stdout

    final = _alembic("current")
    final_txt = _combined(final)
    assert _head_ok(final_txt), final_txt
