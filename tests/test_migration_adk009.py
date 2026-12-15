"""adk009 migration path checks — existing DB upgrade + downgrade round-trip.

Head may be adk010+; this test verifies the adk009 table survives and that
downgrade below adk009 then upgrade to head restores both adk009 and later
revisions.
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


def test_adk009_downgrade_upgrade_roundtrip() -> None:
    """Existing-database path: head → adk008 → head again (via adk009)."""
    cur = _alembic("current")
    assert cur.returncode == 0, cur.stderr
    combined = _combined(cur)
    # Head is at least adk009; typically adk010_automation_evidence.
    assert (
        "adk010_automation_evidence" in combined
        or "adk009_stripe_webhook_events" in combined
    ), combined

    down = _alembic("downgrade", "adk008_stripe_r2")
    assert down.returncode == 0, down.stderr + down.stdout

    mid = _alembic("current")
    assert "adk008_stripe_r2" in _combined(mid)

    up = _alembic("upgrade", "head")
    assert up.returncode == 0, up.stderr + up.stdout

    final = _alembic("current")
    final_txt = _combined(final)
    assert "adk010_automation_evidence" in final_txt or (
        "adk009_stripe_webhook_events" in final_txt
    ), final_txt
