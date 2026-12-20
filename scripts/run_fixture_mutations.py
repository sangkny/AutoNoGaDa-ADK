"""Application-level mutation check on the authorized delivery-route fixture copies.

For every bug variant in fixtures/golden_delivery_route_review_v1.json: copy fixtures/delivery_route_src to a temp dir,
apply the recorded old->new replacement, run that fixture's own pytest suite. A mutant is KILLED when pytest fails.
Independent of any LLM. Needs: pytest, openpyxl, ortools in the interpreter that runs this script.

Usage: python scripts/run_fixture_mutations.py --out docs/benchmarks/fixture_mutation_results.json
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "fixtures" / "delivery_route_src"
PACK = ROOT / "fixtures" / "golden_delivery_route_review_v1.json"
# T-003 reviews cover excel tests; T-004 reviews cover optimizer tests. Run the whole suite and also the task subset.
TASK_TESTS = {"T-003": "tests/test_excel.py", "T-004": "tests/test_optimizer.py"}


def _pytest(cwd: Path, target: str | None) -> dict:
    cmd = [sys.executable, "-m", "pytest", "-q", "-x", "--tb=line", "-p", "no:cacheprovider", f"--basetemp={cwd / '.pt'}"]
    if target:
        cmd.append(target)
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600, env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"})
    tail = (p.stdout or "").strip().splitlines()[-3:]
    return {"returncode": p.returncode, "passed": p.returncode == 0, "tail": tail}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    rows = []
    with tempfile.TemporaryDirectory() as td:
        base = Path(td) / "base"
        shutil.copytree(SRC, base)
        baseline = {"full": _pytest(base, None)}
        for task, tgt in TASK_TESTS.items():
            baseline[task] = _pytest(base, tgt)
        for case in pack["cases"]:
            if case["kind"] != "bug":
                continue
            work = Path(td) / case["id"]
            shutil.copytree(SRC, work)
            bug = case["bug"]
            f = work / bug["file"]
            text = f.read_text(encoding="utf-8")
            if bug["old"] not in text:
                rows.append({"id": case["id"], "error": "old snippet not found"})
                continue
            f.write_text(text.replace(bug["old"], bug["new"], 1), encoding="utf-8")
            full = _pytest(work, None)
            task_run = _pytest(work, TASK_TESTS[case["task"]])
            rows.append(
                {
                    "id": case["id"],
                    "task": case["task"],
                    "bug_class": bug["class"],
                    "killed_by_full_suite": not full["passed"],
                    "killed_by_task_suite": not task_run["passed"],
                    "full_tail": full["tail"],
                }
            )
    killed = sum(1 for r in rows if r.get("killed_by_task_suite"))
    out = {
        "fixture": "fixtures/delivery_route_src (read-only copy of delivery-route-app @649c53f)",
        "baseline": baseline,
        "mutants": rows,
        "killed_by_task_suite": killed,
        "total": len(rows),
    }
    Path(args.out).write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("killed_by_task_suite", "total")}), json.dumps(baseline["full"]))
    for r in rows:
        print(r["id"], r.get("killed_by_task_suite"), r.get("bug_class"))


if __name__ == "__main__":
    main()
