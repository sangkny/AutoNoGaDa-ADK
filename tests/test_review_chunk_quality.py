"""Split-review chunk quality: packing, Python-aware split, context trim, merge, requery.

Offline only (LM Studio calls are mocked). Fixtures are read-only copies of the
delivery-route app (T-003 / T-004) in the SVG-PCT toolkit bundle format.
"""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path
from unittest.mock import patch

import pytest

from services import review_context as rc
from services.review_context import (
    estimate_review_tokens,
    input_token_budget,
    merge_chunk_verdicts,
    plan_review_chunks_ex,
    trim_review_context,
)
from services.review_llm import (
    VERDICT_REQUERY_INSTRUCTION,
    ModeResult,
    dual_review_code,
)

PACK = Path(__file__).resolve().parents[1] / "fixtures" / "golden_delivery_route_review_v1.json"


def _pack() -> dict:
    return json.loads(PACK.read_text(encoding="utf-8"))


def _case(case_id: str) -> dict:
    return next(c for c in _pack()["cases"] if c["id"] == case_id)


def _bundle(files: dict[str, str]) -> str:
    return "\n".join(f"# --- file: {rel} ---\n{text}\n" for rel, text in files.items())


PY_LANG = "python (multiple files, syntax pre-checked per file by pct): python, text"


def _many_functions(n: int, body_lines: int = 12) -> str:
    out = ['"""mod doc"""', "import os", "LIMIT = 5", ""]
    for i in range(n):
        out.append(f"def func_{i}(x):")
        out.append(f'    """doc {i}"""')
        out.extend(f"    y{j} = x + {j}" for j in range(body_lines))
        out.append(f"    return y0 + {i}")
        out.append("")
    return "\n".join(out)


# ---- A: packing ---------------------------------------------------------------


def test_small_files_pack_into_one_chunk_in_order() -> None:
    files = {
        "requirements.txt": "pytest\nopenpyxl\n",
        "pkg/__init__.py": '"""pkg"""\n',
        "pytest.ini": "[pytest]\ntestpaths = tests\n",
        "pkg/mod.py": "def a():\n    return 1\n",
    }
    code = _bundle(files)
    chunks, stats = plan_review_chunks_ex(
        code, language=PY_LANG, context=None, budget_tokens=5000
    )
    assert len(chunks) == 1
    assert chunks[0]["split"] == "none"
    assert chunks[0]["files"] == list(files)
    assert stats["window_splits"] == 0
    text = chunks[0]["text"]
    assert [text.index(f"file: {rel} ---") for rel in files] == sorted(
        text.index(f"file: {rel} ---") for rel in files
    )


def test_files_pack_greedily_and_keep_order_when_over_budget() -> None:
    files = {f"f{i}.py": _many_functions(3, 6) for i in range(6)}
    one = estimate_review_tokens(_bundle({"f0.py": files["f0.py"]}))
    chunks, stats = plan_review_chunks_ex(
        _bundle(files), language=PY_LANG, context=None, budget_tokens=int(one * 2.5)
    )
    assert 1 < len(chunks) < 6  # packed, not one chunk per file
    flat = [name for ch in chunks for name in ch["files"]]
    assert flat == list(files)
    assert stats["window_splits"] == 0
    assert all(ch["split"] == "file" for ch in chunks)
    assert all(ch["tokens_estimated"] <= int(one * 2.5) for ch in chunks)


# ---- B: Python-aware split ----------------------------------------------------


def test_python_file_splits_only_at_top_level_definitions() -> None:
    src = _many_functions(30, 10)
    code = _bundle({"big.py": src, "small.py": "def s():\n    return 1\n"})
    budget = estimate_review_tokens(src) // 4
    chunks, stats = plan_review_chunks_ex(
        code, language=PY_LANG, context=None, budget_tokens=budget
    )
    assert stats["window_splits"] == 0
    assert stats["python_ast_splits"] == 1
    big_chunks = [c for c in chunks if "big.py" in c["files"] and c["fragment"]]
    assert len(big_chunks) >= 3
    seen: list[str] = []
    for ch in big_chunks:
        body = ch["text"].split("# --- code of this part follows ---\n", 1)
        assert len(body) == 2, "every part carries an overview header"
        overview, part = body
        assert "# FILE OVERVIEW" in overview
        assert "import os" in overview and "LIMIT" in overview
        assert "func_0" in overview and "func_29" in overview  # names of the whole file
        assert part.lstrip().startswith(("def func_", '"""mod doc"""'))
        names = re.findall(r"^def (func_\d+)\(", part, re.MULTILINE)
        # a definition is never cut: its return line is in the same part
        for n in names:
            idx = int(n.split("_")[1])
            assert f"return y0 + {idx}" in part
        seen.extend(names)
        assert ch["notice"] == rc.NOTICE_FRAGMENT
    assert seen == [f"func_{i}" for i in range(30)]


def test_oversized_single_function_is_the_only_line_window_case() -> None:
    src = "import os\n\n\ndef giant(x):\n" + "".join(
        f"    v{i} = x + {i}\n" for i in range(400)
    ) + "    return v0\n\n\ndef tiny():\n    return 1\n"
    chunks, stats = plan_review_chunks_ex(
        src, language="python", context=None, budget_tokens=500
    )
    assert stats["window_splits"] >= 1
    assert stats["python_ast_splits"] == 1
    assert len(chunks) >= 3


def test_python_syntax_error_falls_back_to_blank_line_boundaries() -> None:
    src = "import os\n\n\ndef a(:\n    pass\n\n\n" + "\n\n".join(
        f"def b{i}():\n    return {i}\n    x = (" for i in range(40)
    )
    chunks, stats = plan_review_chunks_ex(
        src, language="python", context=None, budget_tokens=250
    )
    assert stats.get("python_blank_line_splits", 0) == 1
    assert stats.get("python_ast_splits", 0) == 0
    assert len(chunks) > 1


def test_class_larger_than_budget_splits_between_methods() -> None:
    methods = "".join(
        f"    def m{i}(self):\n" + "".join(f"        a{j} = {j}\n" for j in range(15))
        + f"        return a0 + {i}\n\n"
        for i in range(12)
    )
    src = f"class Big:\n    '''doc'''\n\n{methods}"
    chunks, stats = plan_review_chunks_ex(
        src, language="python", context=None, budget_tokens=400
    )
    assert stats["window_splits"] == 0
    assert len(chunks) > 2
    for ch in chunks[1:]:
        part = ch["text"].split("# --- code of this part follows ---\n", 1)[1]
        # method-only parts get a class header so the part itself parses
        ast.parse(part)


def test_yaml_chunks_carry_the_document_header_exactly_once() -> None:
    src = (
        "openapi: 3.0.3\ninfo:\n  title: T\n  version: 1.0.0\npaths:\n"
        + "".join(
            f"  /r/{i}:\n    get:\n      summary: s{i}\n      responses:\n"
            "        '200':\n          description: OK\n"
            for i in range(60)
        )
    )
    chunks, stats = plan_review_chunks_ex(
        src, language="yaml", context=None, budget_tokens=300
    )
    assert len(chunks) > 2 and stats["window_splits"] == 0
    seen: list[str] = []
    for ch in chunks:
        assert ch["text"].count("openapi: 3.0.3") == 1  # header never repeated inside a chunk
        assert ch["text"].count("paths:") == 1
        seen += re.findall(r"^  (/r/\d+):", ch["text"], re.MULTILINE)
    assert seen == [f"/r/{i}" for i in range(60)]


def test_markdown_file_parts_use_html_comment_not_a_heading() -> None:
    md = "# T\n\n" + "".join(f"## S{i}\n\n" + "text line\n" * 30 + "\n" for i in range(20))
    code = _bundle({"a.md": md, "b.md": "# B\n\nbody\n"})
    chunks, _stats = plan_review_chunks_ex(
        code, language="markdown", context=None, budget_tokens=400
    )
    assert len(chunks) > 2
    for ch in chunks:
        assert not re.search(r"^# --- file: a\.md \(part", ch["text"], re.MULTILINE)
    parts = [c["text"] for c in chunks if "<!-- file: a.md (part" in c["text"]]
    assert parts, "later parts of a split markdown file are labelled with an HTML comment"


# ---- fixtures: delivery-route T-003 / T-004 -----------------------------------


@pytest.mark.parametrize("case_id", ["dr_t003_normal", "dr_t004_normal"])
@pytest.mark.parametrize("window,max_tokens", [(32768, 2048), (32768, 1024), (8192, 1024)])
def test_delivery_route_inputs_fit_two_chunks_without_line_windows(
    case_id: str, window: int, max_tokens: int
) -> None:
    case = _case(case_id)
    ctx = _pack()["contexts"][f"{case['task']}:std"]
    budget = input_token_budget(window, max_tokens)
    chunks, stats = plan_review_chunks_ex(
        case["code"], language=case["language"], context=ctx, budget_tokens=budget
    )
    assert len(chunks) <= 2
    assert stats["window_splits"] == 0
    if window == 32768:
        assert len(chunks) == 1


def test_budget_formula_keeps_32k_and_relaxes_small_windows() -> None:
    assert input_token_budget(32768, 2048) == 25724  # unchanged from before
    assert input_token_budget(8192, 1024) == 5244  # was 2172 with a fixed 4096 margin


# ---- C: context trim ----------------------------------------------------------


def test_context_over_quarter_of_budget_is_trimmed_head_and_tail() -> None:
    head = "HEAD-MARK " + "a" * 400
    tail = "b" * 400 + " TAIL-MARK"
    context = head + ("\n" + "m" * 80) * 600 + "\n" + tail
    budget = 4000
    out, trimmed = trim_review_context(context, budget)
    assert trimmed is True
    assert out.startswith("HEAD-MARK") and out.endswith("TAIL-MARK")
    assert "context trimmed by ADK" in out
    assert estimate_review_tokens(out) <= int(budget * 0.25)


def test_short_context_is_untouched() -> None:
    out, trimmed = trim_review_context("short task prompt", 4000)
    assert out == "short task prompt" and trimmed is False
    assert trim_review_context(None, 4000) == (None, False)


@pytest.mark.asyncio
async def test_dual_review_code_records_context_trimmed() -> None:
    async def fake_chat(**kwargs):
        if kwargs.get("response_format"):
            return ModeResult(
                "json_schema", content='{"verdict":"PASS","feedback":"ok"}', finish_reason="stop"
            )
        return ModeResult("text", content="ok\nVERDICT: PASS\n", finish_reason="stop")

    big_ctx = "task prompt line\n" * 4000
    with patch(
        "services.review_llm.resolve_review_context_tokens", return_value=(8192, "config")
    ), patch("services.review_llm._chat_completion", side_effect=fake_chat):
        out = await dual_review_code(
            "def a():\n    return 1\n", context=big_ctx, language="python", max_tokens=1024
        )
    assert out.verdict == "PASS"
    assert out.review_meta["context_trimmed"] is True
    assert out.review_meta["chunk_count"] == 1


# ---- E: merge priority --------------------------------------------------------


def test_merge_confirmed_fail_wins_over_undecidable() -> None:
    v, unavail, note = merge_chunk_verdicts(
        [{"verdict": None, "unavailable": True}, {"verdict": "FAIL"}, {"verdict": "PASS"}]
    )
    assert v == "FAIL" and unavail is None
    assert note == "chunk_any_fail_with_undecided"


def test_merge_undecidable_without_fail_is_unavailable() -> None:
    v, unavail, _ = merge_chunk_verdicts(
        [{"verdict": "PASS"}, {"verdict": None, "unavailable": True}]
    )
    assert v is None and unavail and unavail.startswith("LLM_UNAVAILABLE:")


def test_merge_pass_only_when_all_pass() -> None:
    assert merge_chunk_verdicts([{"verdict": "PASS"}, {"verdict": "PASS"}])[0] == "PASS"
    assert merge_chunk_verdicts([{"verdict": "PASS"}, {"verdict": "PASS"}, {"verdict": None}])[0] is None
    assert merge_chunk_verdicts([])[0] is None


@pytest.mark.asyncio
async def test_context_exceeded_does_not_hide_confirmed_fail() -> None:
    calls = {"n": 0}

    async def fake_chat(**kwargs):
        calls["n"] += 1
        text = kwargs["messages"][1]["content"]
        if "chunk 1/" in text:
            if kwargs.get("response_format"):
                return ModeResult("json_schema", content='{"verdict":"FAIL","feedback":"bad"}', finish_reason="stop")
            return ModeResult("text", content="bad\nVERDICT: FAIL\n", finish_reason="stop")
        return ModeResult("text" if not kwargs.get("response_format") else "json_schema", error="CONTEXT_EXCEEDED")

    src = _many_functions(30, 10)
    with patch(
        "services.review_llm.resolve_review_context_tokens", return_value=(3000, "config")
    ), patch("services.review_llm._chat_completion", side_effect=fake_chat):
        out = await dual_review_code(src, language="python", max_tokens=256)
    assert out.review_meta["chunk_count"] > 1
    assert out.verdict == "FAIL"
    assert out.unavailable_reason is None


# ---- F: per-chunk conflict requery -------------------------------------------


def _conflict_chat(requery_verdict: str | None, requery_calls: list[int]):
    async def fake_chat(**kwargs):
        user = kwargs["messages"][1]["content"]
        if "Two earlier reviews of this text disagreed" in user:
            requery_calls.append(1)
            assert VERDICT_REQUERY_INSTRUCTION in user
            assert "chunk 2/" in user  # the chunk hint is carried into the requery
            content = f"VERDICT: {requery_verdict}\n" if requery_verdict else "no idea"
            return ModeResult("text", content=content, finish_reason="stop")
        is_json = bool(kwargs.get("response_format"))
        conflict_chunk = "chunk 2/" in user
        if is_json:
            return ModeResult("json_schema", content='{"verdict":"PASS","feedback":"ok"}', finish_reason="stop")
        verdict = "FAIL" if conflict_chunk else "PASS"
        return ModeResult("text", content=f"notes\nVERDICT: {verdict}\n", finish_reason="stop")

    return fake_chat


async def _run_conflict(requery_verdict: str | None):
    calls: list[int] = []
    src = _many_functions(30, 10)
    with patch(
        "services.review_llm.resolve_review_context_tokens", return_value=(3500, "config")
    ), patch(
        "services.review_llm._chat_completion",
        side_effect=_conflict_chat(requery_verdict, calls),
    ):
        out = await dual_review_code(src, language="python", max_tokens=256)
    return out, calls


@pytest.mark.asyncio
async def test_conflicting_chunk_is_requeried_once_and_only_that_chunk() -> None:
    out, calls = await _run_conflict("PASS")
    n = out.review_meta["chunk_count"]
    assert n > 2
    assert len(calls) == 1  # only chunk 2 conflicts; no other chunk is requeried
    rows = out.review_meta["chunks"]
    conflicted = [r for r in rows if r["conflict_initial"]]
    assert len(conflicted) == len(calls)
    assert all(r["conflict_resolved"] for r in conflicted)
    assert out.verdict == "PASS"  # json PASS + requery PASS agree; others dual_agree


@pytest.mark.asyncio
async def test_conflict_surviving_requery_stays_unavailable() -> None:
    out, calls = await _run_conflict("FAIL")
    # requery FAIL replaces text FAIL; json PASS still disagrees -> undecidable chunk
    assert out.verdict is None
    assert out.unavailable_reason and out.unavailable_reason.startswith("LLM_UNAVAILABLE:")
    assert all(not r["conflict_resolved"] for r in out.review_meta["chunks"] if r["conflict_initial"])


@pytest.mark.asyncio
async def test_requery_without_verdict_never_passes() -> None:
    out, _calls = await _run_conflict(None)
    assert out.verdict is None
    assert out.unavailable_reason


@pytest.mark.asyncio
async def test_unsplit_review_has_no_conflict_requery() -> None:
    seen: list[str] = []

    async def fake_chat(**kwargs):
        seen.append(kwargs["messages"][1]["content"])
        if kwargs.get("response_format"):
            return ModeResult("json_schema", content='{"verdict":"PASS","feedback":"ok"}', finish_reason="stop")
        return ModeResult("text", content="x\nVERDICT: FAIL\n", finish_reason="stop")

    with patch(
        "services.review_llm.resolve_review_context_tokens", return_value=(32768, "config")
    ), patch("services.review_llm._chat_completion", side_effect=fake_chat):
        out = await dual_review_code("def a():\n    return 1\n", language="python")
    assert out.verdict is None
    assert not any("Two earlier reviews" in s for s in seen)


# ---- G: completion budget for multi-file bundles ------------------------------


def test_multi_file_bundle_gets_the_document_token_floor() -> None:
    from services.review_static import review_response_max_tokens

    bundle = _bundle({"a.py": "x = 1\n", "b.py": "y = 2\n"})
    assert review_response_max_tokens(1024, PY_LANG, bundle) == 2048
    assert review_response_max_tokens(1024, "python", "def a():\n    return 1\n") == 1024
    assert review_response_max_tokens(1024, "python", _bundle({"a.py": "x = 1\n"})) == 1024
    assert review_response_max_tokens(1024, "yaml", "a: 1\n") == 2048
    assert review_response_max_tokens(4096, PY_LANG, bundle) == 4096  # never lowers


# ---- D: estimator calibration knob -------------------------------------------


def test_estimate_scale_default_and_override(monkeypatch) -> None:
    text = "a" * 300 + "한" * 10
    monkeypatch.delenv("LOCAL_LLM_REVIEW_TOKEN_ESTIMATE_SCALE", raising=False)
    base = estimate_review_tokens(text)
    assert base == 100 + 10
    monkeypatch.setenv("LOCAL_LLM_REVIEW_TOKEN_ESTIMATE_SCALE", "0.5")
    assert estimate_review_tokens(text) == 55
    monkeypatch.setenv("LOCAL_LLM_REVIEW_TOKEN_ESTIMATE_SCALE", "0.1")  # out of range -> ignored
    assert estimate_review_tokens(text) == base
    monkeypatch.setenv("LOCAL_LLM_REVIEW_TOKEN_ESTIMATE_SCALE", "nope")
    assert estimate_review_tokens(text) == base
