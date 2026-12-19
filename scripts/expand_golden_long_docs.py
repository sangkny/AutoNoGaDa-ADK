#!/usr/bin/env python3
"""Append long YAML/Markdown golden cases used to exercise the split-review path."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "fixtures" / "golden_yaml_md_review_v1.json"


def long_openapi_yaml(path_count: int = 120) -> str:
    lines = [
        "openapi: 3.0.3",
        "info:",
        "  title: Long Delivery Route API",
        "  version: 1.0.0",
        "  description: Complete OpenAPI used as a long-document review fixture.",
        "paths:",
    ]
    for i in range(path_count):
        lines.extend(
            [
                f"  /routes/{i}:",
                "    get:",
                f"      operationId: getRoute{i}",
                f"      summary: Fetch delivery route {i}",
                "      description: |",
                f"        Returns the planned stop list for route {i}.",
                "        The payload includes depot, eta, and vehicle assignment.",
                "      responses:",
                "        '200':",
                "          description: Route found",
                "        '404':",
                "          description: Route missing",
            ]
        )
    return "\n".join(lines) + "\n"


def long_korean_architecture_md(sections: int = 72) -> str:
    lines = [
        "# 배송 경로 아키텍처",
        "",
        "## 목적",
        "",
        "검증 서비스가 YAML 명세와 Markdown 설계 문서를 독립적으로 리뷰한다.",
        "판정은 마지막 VERDICT 줄과 json_schema 결과가 모두 있을 때만 확정한다.",
        "",
        "## 구성 요소",
        "",
        "- API: FastAPI 리뷰 엔드포인트",
        "- 저장소: PostgreSQL 상태 행",
        "- 런타임: 로컬 LM Studio E4B",
        "",
    ]
    for i in range(1, sections + 1):
        lines.extend(
            [
                f"## 구간 {i}",
                "",
                f"구간 {i}는 주문 수집, 경로 계산, 기사 배정, 도착 확인을 담당한다. "
                "운영 시간과 교통 혼잡, 차량 용량, 냉장 조건을 함께 고려한다.",
                f"입력은 배송 요청 {i}이고 출력은 확정 경로와 예상 도착 시각이다. "
                "경로가 바뀌면 이전 계획을 폐기하고 새 SHA로 다시 묶는다.",
                "실패하면 재시도 한도를 넘기지 않고 운영자에게 알린다. "
                "부분 성공을 전체 통과로 올리지 않으며 판정 불가는 사용 불가로 남긴다.",
                "이 구간은 이전 구간의 산출물을 입력으로 사용한다. "
                "의존 구간이 실패하면 후속 구간도 실패로 기록한다.",
                "",
                "### 데이터 흐름",
                "",
                f"클라이언트 → 게이트웨이 → 경로 서비스 {i} → 저장소.",
                "모든 쓰기는 SHA로 원문과 묶인다.",
                "",
            ]
        )
    lines.extend(
        [
            "## 실패 정책",
            "",
            "VERDICT 줄이 없으면 통과가 아니라 사용 불가로 처리한다.",
            "컨텍스트를 넘기면 파일·섹션 단위로 나눈 뒤 판정을 합친다.",
            "",
        ]
    )
    return "\n".join(lines)


def combined_payload(yaml_text: str, md_text: str) -> str:
    return (
        "# --- file: openapi.yaml ---\n"
        f"{yaml_text}\n"
        "# --- file: architecture.md ---\n"
        f"{md_text}\n"
    )


def main() -> int:
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    yaml_text = long_openapi_yaml()
    md_text = long_korean_architecture_md()
    yaml_lines = yaml_text.count("\n")
    md_lines = md_text.count("\n")
    if yaml_lines < 900:
        raise SystemExit(f"yaml lines {yaml_lines} < 900")
    if md_lines < 300:
        raise SystemExit(f"markdown lines {md_lines} < 300")
    new_cases = [
        {
            "id": "yaml_openapi_long_900",
            "language": "yaml",
            "expect_verdict": "PASS",
            "code": yaml_text,
        },
        {
            "id": "md_architecture_ko_300",
            "language": "markdown",
            "expect_verdict": "PASS",
            "code": md_text,
        },
        {
            "id": "doc_combined_long_yaml_md",
            "language": "yaml, markdown",
            "expect_verdict": "PASS",
            "code": combined_payload(yaml_text, md_text),
        },
    ]
    existing = {c["id"] for c in pack["cases"]}
    for case in new_cases:
        pack["cases"] = [c for c in pack["cases"] if c["id"] != case["id"]]
        pack["cases"].append(case)
        existing.add(case["id"])
    pack["version"] = "1.1"
    pack["description"] = (
        "YAML/Markdown review golden set for VERDICT-line reliability and "
        "long-document split review. Labels are human-authored. Do not invent scores."
    )
    PACK.write_text(json.dumps(pack, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("cases", len(pack["cases"]), "yaml_lines", yaml_lines, "md_lines", md_lines)
    print("yaml_chars", len(yaml_text), "md_chars", len(md_text), "combined_chars", len(combined_payload(yaml_text, md_text)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
