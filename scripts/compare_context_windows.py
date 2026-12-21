"""Compare ACTUAL 8192 (PR #7 run) vs ACTUAL 32768 (smoke) review rows for the same golden cases.

Reads docs/benchmarks/chunk_quality_after_real8k_std.json and docs/benchmarks/smoke32k_<case>.json
(written by run_chunk_quality_benchmark.py). Writes docs/benchmarks/e4b_ctx32768_smoke.{json,md}.
No model calls; pure post-processing of measured rows.
"""

from __future__ import annotations

import json
import statistics as st
from pathlib import Path

BENCH = Path(__file__).resolve().parent.parent / "docs" / "benchmarks"
IDS = [
    ("dr_t003_normal", "normal", "-"),
    ("dr_t004_normal", "normal", "-"),
    ("dr_t003_bug_stub_not_implemented", "bug", "blatant"),
    ("dr_t003_bug_eval_hazard", "bug", "blatant"),
    ("dr_t003_bug_completed_label_inverted", "bug", "subtle"),
    ("dr_t004_bug_round_trip_inverted", "bug", "subtle"),
]


def _load8() -> list[dict]:
    d = json.loads((BENCH / "chunk_quality_after_real8k_std.json").read_text(encoding="utf-8"))
    ids = {i for i, _, _ in IDS}
    return [r for r in d["rows"] if r["id"] in ids]


def _load32() -> list[dict]:
    rows: list[dict] = []
    for i, _, _ in IDS:
        p = BENCH / f"smoke32k_{i}.json"
        rows += json.loads(p.read_text(encoding="utf-8"))["rows"]
    return rows


def _cls(r: dict) -> str:
    v = r.get("verdict")
    if r.get("unavailable_reason") or v not in {"PASS", "FAIL"}:
        return "UNAVAILABLE"
    return v


def _tok(r: dict) -> int | None:
    vals = [c.get("tokens_input") for c in r.get("chunk_rows") or [] if c.get("tokens_input")]
    return sum(vals) if vals else None


def _stats(rows: list[dict]) -> dict:
    normal = [r for r in rows if r["kind"] == "normal"]
    bug = [r for r in rows if r["kind"] == "bug"]

    def rate(rs, want):
        return round(sum(_cls(r) == want for r in rs) / len(rs), 3) if rs else None

    out = {
        "reviews": len(rows),
        "normal_reviews": len(normal),
        "bug_reviews": len(bug),
        "normal_pass_rate": rate(normal, "PASS"),
        "normal_unavailable_rate": rate(normal, "UNAVAILABLE"),
        "bug_fail_rate": rate(bug, "FAIL"),
        "bug_false_pass_rate": rate(bug, "PASS"),
        "bug_unavailable_rate": rate(bug, "UNAVAILABLE"),
        "chunks_mean": round(st.mean(r["chunk_count"] for r in rows), 2),
        "window_splits": sum(r["window_splits"] for r in rows),
        "chunk_conflicts": sum(r["chunk_conflicts"] for r in rows),
        "elapsed_s_mean": round(st.mean(r["elapsed_s"] for r in rows), 1),
        "prompt_tokens_sum_mean": None,
    }
    toks = [t for t in map(_tok, rows) if t]
    if toks:
        out["prompt_tokens_sum_mean"] = round(st.mean(toks))
    for sev in ("blatant", "subtle"):
        sub = [r for r in bug if r["bug_class"] == sev or (r.get("bug_class") or "").startswith(sev)]
        out[f"{sev}_reviews"] = len(sub)
        out[f"{sev}_fail_rate"] = rate(sub, "FAIL")
        out[f"{sev}_false_pass_rate"] = rate(sub, "PASS")
    return out


def main() -> None:
    r8, r32 = _load8(), _load32()
    per_case = {}
    for i, kind, sev in IDS:
        per_case[i] = {
            "kind": kind,
            "severity": sev,
            "8192": [_cls(r) for r in r8 if r["id"] == i],
            "32768": [_cls(r) for r in r32 if r["id"] == i],
        }
    result = {
        "pack": "golden_delivery_route_review_v1 (6-case smoke subset)",
        "8192_source": "chunk_quality_after_real8k_std.json (PR #7 run, ACTUAL loaded 8192, 3 repeats)",
        "32768_source": "smoke32k_<case>.json (ACTUAL loaded 32768 verified, 2 repeats)",
        "stats_8192": _stats(r8),
        "stats_32768": _stats(r32),
        "per_case": per_case,
    }
    (BENCH / "e4b_ctx32768_smoke.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    lines = ["| case | kind | sev | 8192 (3 runs) | 32768 (2 runs) |", "|---|---|---|---|---|"]
    for i, c in per_case.items():
        lines.append(f"| `{i}` | {c['kind']} | {c['severity']} | {' '.join(c['8192'])} | {' '.join(c['32768'])} |")
    (BENCH / "e4b_ctx32768_smoke.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(result["stats_8192"], indent=1))
    print(json.dumps(result["stats_32768"], indent=1))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
