#!/usr/bin/env python3
"""YAML/Markdown review VERDICT reliability benchmark (local LM Studio only).

Never prints tokens or passwords. Writes JSON report under docs/benchmarks/.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "fixtures" / "golden_yaml_md_review_v1.json"
BASE = os.getenv("ADK_BENCH_BASE", "http://127.0.0.1:8002")

_VERDICT_LINE_RE = re.compile(
    r"^\s*\**VERDICT\**\s*:\s*\**(PASS|FAIL)\**\s*$",
    re.IGNORECASE | re.MULTILINE,
)


def parse_verdict(llm_review: str) -> str | None:
    if not llm_review or not str(llm_review).strip():
        return None
    matches = list(_VERDICT_LINE_RE.finditer(str(llm_review)))
    if not matches:
        return None
    return matches[-1].group(1).upper()


def _token() -> str:
    user = os.getenv("ADK_BENCH_USER", "developer")
    password = os.getenv("ADK_BENCH_PASSWORD", "dev123")
    data = urllib.parse.urlencode({"username": user, "password": password}).encode()
    req = urllib.request.Request(
        f"{BASE}/api/v1/auth/token",
        data=data,
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        body = json.loads(r.read().decode())
    tok = (body.get("access_token") or "").strip()
    if not tok:
        raise RuntimeError("auth token missing")
    return tok


def _review(tok: str, code: str, language: str) -> tuple[dict | None, int, int | None]:
    payload = json.dumps({"code": code, "language": language}).encode()
    req = urllib.request.Request(
        f"{BASE}/api/v1/pipeline/review",
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {tok}",
            "Content-Type": "application/json",
        },
    )
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            body = json.loads(r.read().decode())
            return body, int((time.perf_counter() - t0) * 1000), None
    except urllib.error.HTTPError as e:
        return None, int((time.perf_counter() - t0) * 1000), e.code


def classify_cause(body: dict | None, parsed: str | None) -> str:
    if body is None:
        return "http_error"
    fb = str(body.get("feedback") or "")
    llm = str(body.get("llm_review") or "")
    meta = body.get("review_meta") or {}
    fr = str(meta.get("text_finish_reason") or meta.get("finish_reason") or "")
    if "CONTEXT_EXCEEDED" in fb or "Context size has been exceeded" in fb:
        return "context_exceeded"
    if "finish_reason=length" in fb or fr.lower() == "length":
        return "truncated_length"
    if parsed is None:
        if "```" in llm and "VERDICT" in llm:
            return "fence_or_markdown_broke_final_line"
        if re.search(r"VERDICT\s*:\s*(PASS|FAIL)", llm, re.I) and parsed is None:
            return "verdict_present_but_not_final_line"
        return "missing_final_verdict_line"
    return "parsed"


def summarize(rows: list[dict]) -> dict:
    n = len(rows)
    parsed_n = sum(1 for r in rows if r["verdict_parsed"])
    match_n = sum(1 for r in rows if r["label_match"])
    length_n = sum(1 for r in rows if r["cause"] == "truncated_length")
    ctx_n = sum(
        1
        for r in rows
        if r["cause"] == "context_exceeded"
        or "CONTEXT_EXCEEDED" in str((r.get("review_meta") or {}))
    )
    fail_pass = [
        r
        for r in rows
        if r["expect_verdict"] == "FAIL" and r["api_verdict"] == "PASS" and r["passed"]
    ]
    causes: dict[str, int] = {}
    for r in rows:
        causes[r["cause"]] = causes.get(r["cause"], 0) + 1
    return {
        "reviews": n,
        "verdict_parse_success_rate": round(parsed_n / n, 4) if n else None,
        "label_match_rate": round(match_n / n, 4) if n else None,
        "finish_reason_length_rate": round(length_n / n, 4) if n else None,
        "context_exceeded_count": ctx_n,
        "fail_cases_with_pass": len(fail_pass),
        "causes": causes,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", default="baseline", choices=["baseline", "after"])
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument(
        "--out",
        default="",
        help="Output JSON path (default docs/benchmarks/yaml_md_review_<phase>.json)",
    )
    ap.add_argument(
        "--case-id",
        action="append",
        default=[],
        help="Optional case id filter (repeatable)",
    )
    args = ap.parse_args()
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    cases = pack["cases"]
    if args.case_id:
        wanted = set(args.case_id)
        cases = [c for c in cases if c["id"] in wanted]
    tok = _token()
    rows: list[dict] = []
    for rep in range(1, args.repeats + 1):
        for c in cases:
            body, wall_ms, err = _review(tok, c["code"], c["language"])
            if err == 401:
                tok = _token()
                body, wall_ms, err = _review(tok, c["code"], c["language"])
            llm = (body or {}).get("llm_review") or ""
            parsed = parse_verdict(llm)
            api_verdict = (body or {}).get("verdict")
            passed = bool((body or {}).get("passed"))
            expect = c["expect_verdict"]
            # Label match uses API verdict when available; UNAVAILABLE → not a match
            decisive = api_verdict in {"PASS", "FAIL"} and not str(
                (body or {}).get("feedback") or ""
            ).startswith("LLM_UNAVAILABLE:")
            label_match = bool(decisive and api_verdict == expect)
            cause = classify_cause(body, parsed)
            row = {
                "id": c["id"],
                "language": c["language"],
                "repeat": rep,
                "expect_verdict": expect,
                "verdict_parsed": parsed is not None,
                "parsed_verdict": parsed,
                "api_verdict": api_verdict,
                "passed": passed,
                "label_match": label_match,
                "unavailable": str((body or {}).get("feedback") or "").startswith(
                    "LLM_UNAVAILABLE:"
                ),
                "cause": cause,
                "http_error": err,
                "latency_ms": (body or {}).get("latency_ms") or wall_ms,
                "verdict_source": (body or {}).get("verdict_source"),
                "review_meta": (body or {}).get("review_meta"),
                "provider": (body or {}).get("provider"),
                "model": (body or {}).get("model"),
            }
            rows.append(row)
            provider = (body or {}).get("provider")
            if provider not in {None, "local"}:
                print("STOP: non-local provider", provider, flush=True)
                return 2
            print(
                args.phase,
                rep,
                c["id"],
                "parsed" if parsed else "NO_VERDICT",
                api_verdict,
                cause,
                flush=True,
            )
    report = {
        "phase": args.phase,
        "base": BASE,
        "pack_id": pack["pack_id"],
        "repeats": args.repeats,
        "cases": len(cases),
        "summary": summarize(rows),
        "rows": rows,
        "provider_constraint": "local LM Studio only via ADK review API",
    }
    out = Path(args.out) if args.out else (
        ROOT / "docs" / "benchmarks" / f"yaml_md_review_{args.phase}.json"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("wrote", out)
    print("summary", json.dumps(report["summary"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
