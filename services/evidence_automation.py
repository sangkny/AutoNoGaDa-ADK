"""Evidence-driven review → correction → verification (local-first).

Binds evaluations to sha256(code). Detects stale reviews, missing evidence,
failed reviews, and conflicting execution results. Does not invent LLM output.
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from services.code_analyzer import CodeAnalyzer
from services.polyglot_executor import PolyglotExecutor, normalize_language

log = logging.getLogger("services.evidence_automation")

# Bounded local correction: strip eval/exec and rename single-letter defs — labeled heuristics only
_MAX_CYCLE = 3


def normalize_source_for_hash(code: str) -> str:
    """Normalize newlines and trailing EOF newline before hashing.

    CRLF/CR → LF; strip trailing blank lines; ensure a single trailing ``\\n``
    when content is non-empty so fenced extracts match file-like sources.
    """
    text = (code or "").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        return ""
    return text.rstrip("\n") + "\n"


def code_sha256(code: str) -> str:
    normalized = normalize_source_for_hash(code)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def estimate_tokens(*parts: str) -> int:
    return sum(max(0, len(p or "") // 4) for p in parts)


@dataclass
class EvalOutcome:
    code_sha256: str
    syntax_valid: bool
    ontology_passed: bool
    passed: bool
    feedback: str
    summary: str
    latency_ms: int
    tokens_estimated: int
    flags: list[str] = field(default_factory=list)
    syntax_errors: list[str] = field(default_factory=list)


class EvidenceAutomationService:
    def __init__(
        self,
        *,
        sandbox_url: str | None = None,
        analyzer: CodeAnalyzer | None = None,
    ) -> None:
        self._pe = PolyglotExecutor(sandbox_url)
        self._analyzer = analyzer or CodeAnalyzer()

    async def evaluate_local(
        self,
        code: str,
        language: str = "python",
    ) -> EvalOutcome:
        """Local fixture evaluator: sandbox/AST syntax + SOFTWARE ontology."""
        t0 = time.perf_counter()
        lang = normalize_language(language)
        syn = await self._pe.validate_syntax(code, lang)
        vr = await self._analyzer.validate_snippet(code, lang)
        ont_pass = bool(getattr(vr, "passed", False))
        flags: list[str] = []
        if not syn.valid:
            flags.append("syntax_fail")
        if not ont_pass:
            flags.append("failed_review")
        # Local security policy (independent of ontology rule pack version)
        policy_hits = [
            name
            for name, needle in (
                ("eval", "eval("),
                ("exec", "exec("),
                ("os_system", "os.system("),
            )
            if needle in (code or "")
        ]
        if policy_hits:
            flags.append("failed_review")
            flags.append("local_policy_deny")
        feedback_parts: list[str] = []
        if syn.syntax_errors:
            feedback_parts.append("syntax: " + "; ".join(syn.syntax_errors[:5]))
        if policy_hits:
            feedback_parts.append("policy_deny: " + ",".join(policy_hits))
        errs = getattr(vr, "errors", None) or []
        for e in errs[:8]:
            code_s = getattr(e, "code", "?")
            msg = getattr(e, "message", str(e))
            feedback_parts.append(f"{code_s}: {msg}")
        feedback = " | ".join(feedback_parts) if feedback_parts else "local evaluate ok"
        summary = getattr(vr, "summary", "") or feedback[:200]
        passed = bool(syn.valid and ont_pass and not policy_hits)
        return EvalOutcome(
            code_sha256=code_sha256(code),
            syntax_valid=bool(syn.valid),
            ontology_passed=ont_pass,
            passed=passed,
            feedback=feedback,
            summary=str(summary),
            latency_ms=int((time.perf_counter() - t0) * 1000.0),
            tokens_estimated=estimate_tokens(code, feedback),
            flags=flags,
            syntax_errors=list(syn.syntax_errors or []),
        )

    async def persist(
        self,
        db: AsyncSession,
        *,
        stage: str,
        outcome: EvalOutcome,
        task_id: str | None = None,
        parent_evidence_id: str | None = None,
        related_code_sha256: str | None = None,
        extra_flags: list[str] | None = None,
        evaluator: str = "local_fixture",
    ):
        from models.automation_evidence import AutomationEvidence

        flags = list(outcome.flags)
        if extra_flags:
            flags.extend(extra_flags)
        row = AutomationEvidence(
            task_id=task_id,
            stage=stage,
            code_sha256=outcome.code_sha256,
            related_code_sha256=related_code_sha256,
            parent_evidence_id=parent_evidence_id,
            passed=outcome.passed,
            ontology_passed=outcome.ontology_passed,
            syntax_valid=outcome.syntax_valid,
            feedback=outcome.feedback,
            summary=outcome.summary,
            flags_json=json.dumps(sorted(set(flags)), ensure_ascii=False),
            latency_ms=outcome.latency_ms,
            tokens_estimated=outcome.tokens_estimated,
            evaluator=evaluator,
        )
        db.add(row)
        await db.flush()
        return row

    async def latest_for_sha(
        self,
        db: AsyncSession,
        code_digest: str,
        *,
        stage: str | None = None,
    ):
        from models.automation_evidence import AutomationEvidence

        stmt = select(AutomationEvidence).where(
            AutomationEvidence.code_sha256 == code_digest,
        )
        if stage:
            stmt = stmt.where(AutomationEvidence.stage == stage)
        stmt = stmt.order_by(AutomationEvidence.created_at.desc()).limit(1)
        return (await db.execute(stmt)).scalar_one_or_none()

    async def check_stale(
        self,
        db: AsyncSession,
        *,
        evidence_id: str,
        current_code: str,
    ) -> dict[str, Any]:
        from models.automation_evidence import AutomationEvidence

        row = await db.get(AutomationEvidence, evidence_id)
        if row is None:
            return {
                "stale": True,
                "missing_evidence": True,
                "flags": ["missing_evidence"],
                "evidence_id": evidence_id,
                "current_sha256": code_sha256(current_code),
            }
        current = code_sha256(current_code)
        stale = row.code_sha256 != current
        flags = ["stale_review"] if stale else []
        if row.passed is False:
            flags.append("failed_review")
        return {
            "stale": stale,
            "missing_evidence": False,
            "flags": flags,
            "evidence_id": row.id,
            "evidence_sha256": row.code_sha256,
            "current_sha256": current,
            "stage": row.stage,
            "passed": row.passed,
        }

    def detect_conflicts(
        self,
        *,
        review: EvalOutcome | None,
        execution: EvalOutcome | None,
    ) -> list[str]:
        flags: list[str] = []
        if review is None:
            flags.append("missing_evidence")
        elif not review.passed:
            flags.append("failed_review")
        if execution is None:
            flags.append("missing_execution")
        elif review is not None and review.passed and not execution.passed:
            flags.append("conflict_execution")
        elif (
            review is not None
            and execution is not None
            and review.code_sha256 != execution.code_sha256
        ):
            flags.append("stale_review")
        return flags

    def apply_local_correction(self, code: str, language: str = "python") -> str:
        """Deterministic labeled correction for fixture mode (no LLM)."""
        lang = normalize_language(language)
        out = code or ""
        # Remove dangerous builtins calls often flagged in SOFTWARE policy demos
        for bad in ("eval(", "exec(", "os.system("):
            if bad in out:
                out = out.replace(bad, f"# blocked_{bad[:-1]}(")
        if lang == "python" and "def " in out and "->" not in out:
            # Add a trivial return annotation on first def line if missing
            lines = out.splitlines()
            for i, line in enumerate(lines):
                if line.lstrip().startswith("def ") and "->" not in line and line.rstrip().endswith(":"):
                    lines[i] = line[:-1] + " -> Any:"
                    if "from typing import Any" not in out and "import typing" not in out:
                        lines.insert(0, "from typing import Any")
                    break
            out = "\n".join(lines)
            if not out.endswith("\n"):
                out += "\n"
        return out

    async def bounded_cycle(
        self,
        db: AsyncSession,
        *,
        code: str,
        language: str = "python",
        max_iterations: int = 2,
        task_id: str | None = None,
    ) -> dict[str, Any]:
        """review → (optional local fix) → re-verify, capped iterations."""
        iters = max(1, min(int(max_iterations), _MAX_CYCLE))
        current = code
        history: list[dict[str, Any]] = []
        parent_id: str | None = None
        t_all = time.perf_counter()
        total_tokens = 0
        total_latency = 0
        corrections = 0
        success = False

        for i in range(iters):
            review = await self.evaluate_local(current, language)
            rev_row = await self.persist(
                db,
                stage="review" if i == 0 else "verify",
                outcome=review,
                task_id=task_id,
                parent_evidence_id=parent_id,
            )
            parent_id = rev_row.id
            total_tokens += review.tokens_estimated
            total_latency += review.latency_ms
            step = {
                "iteration": i + 1,
                "stage": rev_row.stage,
                "evidence_id": rev_row.id,
                "code_sha256": review.code_sha256,
                "passed": review.passed,
                "flags": review.flags,
                "latency_ms": review.latency_ms,
                "tokens_estimated": review.tokens_estimated,
            }
            history.append(step)
            if review.passed:
                success = True
                break

            if i + 1 >= iters:
                break

            fixed = self.apply_local_correction(current, language)
            if fixed == current:
                history.append(
                    {
                        "iteration": i + 1,
                        "stage": "fix",
                        "skipped": True,
                        "reason": "no_local_correction_applicable",
                    },
                )
                break

            fix_outcome = EvalOutcome(
                code_sha256=code_sha256(current),
                syntax_valid=True,
                ontology_passed=False,
                passed=False,
                feedback="local_fixture correction applied",
                summary="local_fixture correction",
                latency_ms=0,
                tokens_estimated=estimate_tokens(current, fixed),
                flags=["correction_applied"],
            )
            fix_row = await self.persist(
                db,
                stage="fix",
                outcome=fix_outcome,
                task_id=task_id,
                parent_evidence_id=parent_id,
                related_code_sha256=code_sha256(fixed),
            )
            corrections += 1
            parent_id = fix_row.id
            total_tokens += fix_outcome.tokens_estimated
            history.append(
                {
                    "iteration": i + 1,
                    "stage": "fix",
                    "evidence_id": fix_row.id,
                    "from_sha256": fix_outcome.code_sha256,
                    "to_sha256": code_sha256(fixed),
                },
            )
            current = fixed

        # Final execution-shaped check (= re-evaluate current revision)
        execution = await self.evaluate_local(current, language)
        conflict_flags = self.detect_conflicts(
            review=review if history else None,
            execution=execution,
        )
        exec_row = await self.persist(
            db,
            stage="execution",
            outcome=execution,
            task_id=task_id,
            parent_evidence_id=parent_id,
            extra_flags=conflict_flags,
        )
        total_tokens += execution.tokens_estimated
        total_latency += execution.latency_ms
        success = bool(execution.passed)

        return {
            "success": success,
            "final_code": current,
            "final_code_sha256": execution.code_sha256,
            "iterations": len([h for h in history if h.get("stage") in {"review", "verify"}]),
            "corrections": corrections,
            "history": history,
            "execution_evidence_id": exec_row.id,
            "conflict_flags": conflict_flags,
            "metrics": {
                "task_success": success,
                "review_accuracy": None,  # requires labeled golden set; not fabricated
                "correction_effectiveness": (
                    (1.0 if success and corrections > 0 else 0.0)
                    if corrections > 0
                    else None
                ),
                "latency_ms_total": int((time.perf_counter() - t_all) * 1000.0),
                "latency_ms_sum_steps": total_latency,
                "tokens_estimated_total": total_tokens,
            },
        }
