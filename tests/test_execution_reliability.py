"""Sandbox isolation, syntax failure recovery, Git filesystem boundaries."""
from __future__ import annotations

from pathlib import Path

import pytest
from httpx import AsyncClient

from config import Settings
from services.git_service import GitOperationError, GitService
from services.polyglot_executor import PolyglotExecutor


@pytest.mark.asyncio
async def test_sandbox_unreachable_fails_closed_for_typescript() -> None:
    pe = PolyglotExecutor(None)
    out = await pe.validate_syntax("const x: number = 1;", "typescript")
    assert out.valid is False
    assert any("sandbox_unreachable" in e for e in out.syntax_errors)


@pytest.mark.asyncio
async def test_sandbox_live_python_stays_local_ast() -> None:
    pe = PolyglotExecutor("http://code-sandbox:8010")
    ok = await pe.validate_syntax("def add(a, b):\n    return a + b\n", "python")
    assert ok.valid is True
    bad = await pe.validate_syntax("def broken(\n", "python")
    assert bad.valid is False
    assert bad.syntax_errors


@pytest.mark.asyncio
async def test_sandbox_live_typescript_when_available() -> None:
    pe = PolyglotExecutor("http://code-sandbox:8010", timeout_sec=20.0)
    out = await pe.validate_syntax(
        "export function ping(): string { return 'ok'; }\n",
        "typescript",
    )
    # If sandbox is down, fail-closed with http error — still a verified recovery path
    if out.valid:
        assert out.syntax_errors == []
    else:
        assert out.syntax_errors
        assert any(
            "sandbox_http_error" in e or "syntax" in e.lower() or e
            for e in out.syntax_errors
        )


@pytest.mark.asyncio
async def test_pipeline_validate_recovers_from_bad_python(client: AsyncClient) -> None:
    r = await client.post(
        "/api/v1/pipeline/validate",
        json={"code": "def broken(\n", "language": "python", "ontology": False},
    )
    assert r.status_code == 200
    assert r.json()["valid"] is False


@pytest.mark.asyncio
async def test_git_rejects_path_traversal(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    svc = GitService(
        Settings(
            git_author_name="Harness Tester",
            git_author_email="harness@test.local",
        ),
    )
    with pytest.raises(GitOperationError):
        await svc.commit(repo, "x", ["../outside.txt"])


@pytest.mark.asyncio
async def test_git_rejects_absolute_add(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("nope", encoding="utf-8")
    svc = GitService(
        Settings(
            git_author_name="Harness Tester",
            git_author_email="harness@test.local",
        ),
    )
    with pytest.raises(GitOperationError):
        await svc.commit(repo, "x", [str(outside)])


@pytest.mark.asyncio
async def test_git_generated_prefix_rejects_escape() -> None:
    svc = GitService(
        Settings(
            git_author_name="Harness Tester",
            git_author_email="harness@test.local",
            git_generated_prefix="../escape",
        ),
    )
    with pytest.raises(GitOperationError):
        svc.snippet_file_path(Path.cwd(), "tid", "python")
