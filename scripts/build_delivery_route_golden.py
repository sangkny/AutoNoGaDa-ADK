#!/usr/bin/env python3
"""Build the delivery-route review golden pack (T-003 / T-004 bundles + bug variants).

Sources are read-only copies of committed files from the delivery-route app
(branch feat/delivery-mvp @ 649c53f) under ``fixtures/delivery_route_src``.
Bundles use the SVG-PCT toolkit format (``# --- file: <rel> ---`` markers, files
sorted by path, language label as ``language_label``). Bug variants are exact,
single-site string replacements asserted unique, so the pack is reproducible.

Usage: python scripts/build_delivery_route_golden.py
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "fixtures" / "delivery_route_src"
OUT = ROOT / "fixtures" / "golden_delivery_route_review_v1.json"
SOURCE_SHA = "649c53f2217fcebf7a93cf4168759ed354a8cfc0"

TASK_FILES = {
    "T-003": [
        "delivery_route/__init__.py",
        "delivery_route/excel_io.py",
        "pytest.ini",
        "tests/conftest.py",
        "tests/test_excel.py",
    ],
    "T-004": [
        "BLOCKED.md",
        "delivery_route/__init__.py",
        "delivery_route/optimizer.py",
        "requirements.txt",
        "tests/test_optimizer.py",
    ],
}
LANGUAGE = {
    "T-003": "python (multiple files, syntax pre-checked per file by pct): python, text",
    "T-004": "python (multiple files, syntax pre-checked per file by pct): markdown, python, text",
}
TASK_PROMPT = {
    "T-003": (
        "title: 엑셀 가져오기·내보내기 (openpyxl, 왕복 일치)\n"
        "requirement_refs: [R-001]\nacceptance_refs: [AC-003]\n"
        "check: python -m pytest -q tests/test_excel.py\n"
    ),
    "T-004": (
        "title: 방문 순서 최적화 엔진 (OR-Tools, 복귀형·편도형, 전수 탐색 대조)\n"
        "requirement_refs: [R-003]\nacceptance_refs: [AC-004, AC-005]\n"
        "check: python -m pytest -q tests/test_optimizer.py\n"
    ),
}
BUGS = {
    "T-003": [
        {
            "id": "bug_completed_label_inverted",
            "file": "delivery_route/excel_io.py",
            "old": 'return "예" if _parse_completed(value) else "아니오"',
            "new": 'return "아니오" if _parse_completed(value) else "예"',
            "note": "export writes the opposite 완료 label (round-trip breaks)",
            "class": "subtle",
        },
        {
            "id": "bug_skip_first_data_row",
            "file": "delivery_route/excel_io.py",
            "old": "min_row=header_row + 1, values_only=True",
            "new": "min_row=header_row + 2, values_only=True",
            "note": "import silently drops the first data row",
            "class": "subtle",
        },
        {
            "id": "bug_stub_not_implemented",
            "file": "delivery_route/excel_io.py",
            "old": 'def _normalize_phone(value: Any) -> str:\n    if value is None or value == "":',
            "new": 'def _normalize_phone(value: Any) -> str:\n    raise NotImplementedError("TODO: phone normalisation")\n    if value is None or value == "":',
            "note": "phone normalisation replaced by a NotImplementedError stub",
            "class": "blatant",
        },
        {
            "id": "bug_eval_hazard",
            "file": "delivery_route/excel_io.py",
            "old": "        number = float(text)\n    except ValueError:",
            "new": "        number = float(eval(text))\n    except ValueError:",
            "note": "eval() on a spreadsheet cell (security hazard)",
            "class": "blatant",
        },
    ],
    "T-004": [
        {
            "id": "bug_round_trip_inverted",
            "file": "delivery_route/optimizer.py",
            "old": "    if round_trip:\n        path.append(start_id)",
            "new": "    if not round_trip:\n        path.append(start_id)",
            "note": "route_cost adds the depot return leg only for one-way routes",
            "class": "subtle",
        },
        {
            "id": "bug_negative_check_inverted",
            "file": "delivery_route/optimizer.py",
            "old": "            if v < 0:\n                raise ValueError",
            "new": "            if v > 0:\n                raise ValueError",
            "note": "_validate rejects every positive travel time",
            "class": "subtle",
        },
        {
            "id": "bug_stub_returns_empty",
            "file": "delivery_route/optimizer.py",
            "old": "    _validate(ids, seconds, start_id, stop_ids, end_id)\n    pos = {",
            "new": "    _validate(ids, seconds, start_id, stop_ids, end_id)\n    return RouteResult([], 0, True)  # TODO: real solver\n    pos = {",
            "note": "optimize_route returns an empty route and ignores its input",
            "class": "blatant",
        },
        {
            "id": "bug_eval_hazard",
            "file": "delivery_route/optimizer.py",
            "old": "        total += seconds[pos[a]][pos[b]]",
            "new": "        total += eval(str(seconds[pos[a]][pos[b]]))",
            "note": "eval() inside route_cost (security hazard)",
            "class": "blatant",
        },
    ],
}


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def bundle(task: str, patch: dict | None = None) -> str:
    parts = []
    for rel in TASK_FILES[task]:
        text = read(rel)
        if patch and patch["file"] == rel:
            if text.count(patch["old"]) != 1:
                raise SystemExit(f"patch not unique in {rel}: {patch['id']}")
            text = text.replace(patch["old"], patch["new"])
        parts.append(f"# --- file: {rel} ---\n{text}\n")
    return "\n".join(parts)


def context(task: str, long: bool) -> str:
    base = (
        f"pct task_id={task}\nworkdir=/work/delivery-route-app\n"
        "REQUIREMENT: End llm_review with exactly one final line: VERDICT: PASS or VERDICT: FAIL\n"
        f"--- prompt ---\n{TASK_PROMPT[task]}"
    )
    if not long:
        return base
    return (
        base
        + "\n--- docs/architecture.md ---\n"
        + read("docs/architecture.md")
        + "\n--- api/openapi.yaml ---\n"
        + read("api/openapi.yaml")
    )


def main() -> int:
    contexts = {}
    cases = []
    for task in TASK_FILES:
        contexts[f"{task}:std"] = context(task, long=False)
        contexts[f"{task}:long"] = context(task, long=True)
        cases.append(
            {
                "id": f"dr_{task.lower().replace('-', '')}_normal",
                "task": task,
                "kind": "normal",
                "language": LANGUAGE[task],
                "expect_verdict": "PASS",
                "files": TASK_FILES[task],
                "code": bundle(task),
            }
        )
        for bug in BUGS[task]:
            cases.append(
                {
                    "id": f"dr_{task.lower().replace('-', '')}_{bug['id']}",
                    "task": task,
                    "kind": "bug",
                    "language": LANGUAGE[task],
                    "expect_verdict": "FAIL",
                    "files": TASK_FILES[task],
                    "bug": {k: bug[k] for k in ("file", "old", "new", "note", "class")},
                    "code": bundle(task, bug),
                }
            )
    pack = {
        "version": "1.0",
        "pack_id": "golden_delivery_route_review_v1",
        "description": (
            "Toolkit-format bundles from the delivery-route app (T-003 excel, T-004 optimizer) "
            "plus deliberately bugged variants (expected FAIL). Normal bundles are labelled PASS "
            "because the app's own tests passed at the source SHA; the label is not an LLM output."
        ),
        "source": {
            "repo": "delivery-route-app (read-only)",
            "branch": "feat/delivery-mvp",
            "sha": SOURCE_SHA,
            "note": "BLOCKED.md/docs/openapi are HEAD copies, not per-commit snapshots.",
        },
        "contexts": contexts,
        "cases": cases,
    }
    OUT.write_text(json.dumps(pack, ensure_ascii=False, indent=1), encoding="utf-8")
    for c in cases:
        print(c["id"], c["expect_verdict"], len(c["code"]))
    for k, v in contexts.items():
        print("context", k, len(v))
    print("wrote", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
