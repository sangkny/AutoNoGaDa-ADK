#!/usr/bin/env python3
"""Merge chunk-quality benchmark JSONs into one before/after markdown table.

Reads docs/benchmarks/chunk_quality_{before,after}_<scenario>[_extra].json. Rows of
``*_extra`` files (cases added to the pack after the first baseline run) are merged
into the same arm. Bug class is taken from the pack so old rows classify too.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "docs" / "benchmarks"
PACK = json.loads(
    (ROOT / "fixtures" / "golden_delivery_route_review_v1.json").read_text(encoding="utf-8")
)
CLASS = {c["id"]: (c.get("bug") or {}).get("class") for c in PACK["cases"]}
KIND = {c["id"]: c["kind"] for c in PACK["cases"]}

SCENARIOS = [
    ("sim32k_std", "32768 window (simulated) + short context"),
    ("real8k_std", "8192 window (real LM Studio) + short context"),
    ("real8k_long", "8192 window (real) + 38 KB context"),
    ("real8k_std_mt1024", "8192 real, max_tokens forced 1024 (isolates chunking from the token floor)"),
]


def load(phase: str, scen: str) -> list[dict]:
    rows: list[dict] = []
    for suffix in ("", "_extra"):
        p = BENCH / f"chunk_quality_{phase}_{scen}{suffix}.json"
        if p.exists():
            rows += json.loads(p.read_text(encoding="utf-8"))["rows"]
    return rows


def ratio(rows, sel, key):
    sub = [r for r in rows if sel(r)]
    return None if not sub else round(sum(1 for r in sub if key(r)) / len(sub), 3)


def fmt(v):
    return "n/a" if v is None else str(v)


def stats(rows: list[dict]) -> dict:
    for r in rows:
        r["_kind"] = KIND.get(r["id"], r.get("kind"))
        r["_cls"] = CLASS.get(r["id"])
    n = len(rows)
    return {
        "reviews": n,
        "cases": len({r["id"] for r in rows}),
        "chunks": f"{sum(r['chunk_count'] for r in rows) / n:.1f} (max {max(r['chunk_count'] for r in rows)})",
        "window_splits": sum(r["window_splits"] for r in rows),
        "chunk_total": sum(r["chunk_count"] for r in rows),
        "conflicts": sum(r["chunk_conflicts"] for r in rows),
        "conflict_rate": round(
            sum(r["chunk_conflicts"] for r in rows)
            / max(1, sum(r["chunk_count"] for r in rows)),
            3,
        ),
        "resolved": sum(r.get("conflicts_resolved", 0) for r in rows),
        "label_match": ratio(rows, lambda r: True, lambda r: r["label_match"]),
        "normal_pass": ratio(rows, lambda r: r["_kind"] == "normal", lambda r: r["verdict"] == "PASS"),
        "normal_unavail": ratio(
            rows, lambda r: r["_kind"] == "normal", lambda r: r["verdict"] not in ("PASS", "FAIL")
        ),
        "bug_fail_all": ratio(rows, lambda r: r["_kind"] == "bug", lambda r: r["verdict"] == "FAIL"),
        "bug_fail_blatant": ratio(
            rows, lambda r: r["_cls"] == "blatant", lambda r: r["verdict"] == "FAIL"
        ),
        "bug_fail_subtle": ratio(
            rows, lambda r: r["_cls"] == "subtle", lambda r: r["verdict"] == "FAIL"
        ),
        "bug_pass": sum(1 for r in rows if r["_kind"] == "bug" and r["verdict"] == "PASS"),
        "ctx_exceeded": sum(1 for r in rows if r.get("context_exceeded")),
        "elapsed": round(sum(r["elapsed_s"] for r in rows) / n, 1),
    }


def main() -> int:
    out: list[str] = []
    summary: dict = {}
    for scen, title in SCENARIOS:
        before = load("before", scen) if scen != "real8k_std_mt1024" else []
        after = load("after", scen)
        if not after and not before:
            continue
        out.append(f"### {title}\n")
        out.append("| metric | before (main f754dce) | after |")
        out.append("|--------|-----------------------|-------|")
        b = stats(before) if before else None
        a = stats(after) if after else None
        summary[scen] = {"before": b, "after": a}
        labels = [
            ("reviews / cases", lambda s: f"{s['reviews']} / {s['cases']}"),
            ("chunks per review (mean, max)", lambda s: s["chunks"]),
            ("line-window splits (total)", lambda s: s["window_splits"]),
            ("chunks reviewed (total)", lambda s: s["chunk_total"]),
            ("chunk conflicts (initial, total)", lambda s: s["conflicts"]),
            ("chunk conflict rate (conflicts / chunks)", lambda s: s["conflict_rate"]),
            ("conflicts resolved by chunk requery", lambda s: s["resolved"]),
            ("label match rate", lambda s: fmt(s["label_match"])),
            ("normal PASS ratio", lambda s: fmt(s["normal_pass"])),
            ("normal UNAVAILABLE ratio", lambda s: fmt(s["normal_unavail"])),
            ("bug FAIL ratio (all)", lambda s: fmt(s["bug_fail_all"])),
            ("bug FAIL ratio (blatant)", lambda s: fmt(s["bug_fail_blatant"])),
            ("bug FAIL ratio (subtle)", lambda s: fmt(s["bug_fail_subtle"])),
            ("bug variants accepted as PASS (count)", lambda s: s["bug_pass"]),
            ("CONTEXT_EXCEEDED reviews", lambda s: s["ctx_exceeded"]),
            ("elapsed per review (s, mean)", lambda s: s["elapsed"]),
        ]
        for name, fn in labels:
            out.append(
                f"| {name} | {fn(b) if b else 'n/a'} | {fn(a) if a else 'n/a'} |"
            )
        out.append("")
    text = "\n".join(out)
    print(text)
    (BENCH / "chunk_quality_summary.md").write_text(text, encoding="utf-8")
    (BENCH / "chunk_quality_summary.json").write_text(
        json.dumps(summary, indent=1, ensure_ascii=False, default=str), encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
