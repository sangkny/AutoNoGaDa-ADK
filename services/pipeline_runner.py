"""Orchestrator PIPELINE — 코드 생성·리뷰·수정 (SOFTWARE 도메인)."""
from __future__ import annotations

import logging
import time
import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agents.fixer import FixerAgent
from agents.orchestrator import Orchestrator, OrchestraStrategy
from agents.reviewer import ReviewResult, ReviewerAgent
from ontology.base import OntologyDomain, ValidationError

from events import EVENT_CODE_GENERATED, publish_platform_event
from config import get_settings
from models.software import CodeTask, TaskReview, TaskStatusEnum
from services.code_analyzer import CodeAnalyzer
from services.cost_optimizer import CostOptimizerService
from services.git_service import GitOperationError, GitService, commit_result_as_dict
from services.knowledge_agent import KnowledgeAgent
from services.pipeline_monitor import get_pipeline_monitor
from services.polyglot_executor import (
    PolyglotExecutor,
    SUPPORTED_LANGUAGES,
    extract_fenced_code,
    normalize_language,
)

if TYPE_CHECKING:
    from services.quota import QuotaContext

log = logging.getLogger("services.pipeline_runner")

_CONFIDENTIAL_MARKERS = ("confidential", "clinical", "phi", "hipaa", "ehr")


def _effective_allow_external(settings: Any, *, context: str | None = None) -> bool:
    """External providers require review_allow_external; confidential needs extra flag."""
    if not bool(getattr(settings, "review_allow_external", False)):
        return False
    ctx = (context or "").lower()
    if any(m in ctx for m in _CONFIDENTIAL_MARKERS):
        return bool(getattr(settings, "confidential_external_allowed", False))
    return True


class PipelineRunner:
    """생성(generate) · 리뷰(review) · 수정(fix)."""

    def __init__(self) -> None:
        self._analyzer = CodeAnalyzer()

    _E4B_MODEL = "google/gemma-4-e4b"

    @classmethod
    def _resolve_review_model(cls, settings: Any) -> str:
        """Force E4B for review/correct — never load A4B on this path."""
        raw = (getattr(settings, "review_model", None) or "").strip() or cls._E4B_MODEL
        if "a4b" in raw.lower() or "26b" in raw.lower():
            log.warning(
                "review model %s rejected (E4B-only policy); using %s",
                raw,
                cls._E4B_MODEL,
            )
            return cls._E4B_MODEL
        return raw

    @staticmethod
    def _install_review_llm_budget(reviewer: Any, settings: Any) -> None:
        """Apply Settings max_tokens / E4B model_id to this agent only.

        Wraps ``reviewer.llm.chat`` — does not write ``os.environ``.
        """
        llm = getattr(reviewer, "llm", None)
        if llm is None or not callable(getattr(llm, "chat", None)):
            return
        if getattr(llm, "_adk_review_budget_wrapped", False):
            return
        orig_chat = llm.chat
        max_tokens = int(settings.review_response_max_tokens)
        model_override = PipelineRunner._resolve_review_model(settings)

        async def _chat_with_review_budget(*args: Any, **kwargs: Any) -> Any:
            kwargs = dict(kwargs)
            kwargs["max_tokens"] = max_tokens
            kwargs["model_id"] = model_override
            return await orig_chat(*args, **kwargs)

        llm.chat = _chat_with_review_budget  # type: ignore[method-assign]
        llm._adk_review_budget_wrapped = True

    async def run_inline(
        self,
        db: AsyncSession,
        description: str,
        language: str = "python",
        *,
        framework: str | None = None,
        quota: "QuotaContext | None" = None,
    ) -> dict[str, Any]:
        """임시 CodeTask 를 만들고 PIPELINE 실행."""
        task = CodeTask(
            id=str(uuid.uuid4()),
            title=description[:120],
            description=description,
            language=language,
            status=TaskStatusEnum.PENDING,
        )
        db.add(task)
        await db.flush()
        return await self.run_task(db, task, framework=framework, quota=quota)

    async def run_task(
        self,
        db: AsyncSession,
        task: CodeTask,
        *,
        framework: str | None = None,
        quota: "QuotaContext | None" = None,
    ) -> dict[str, Any]:
        task.status = TaskStatusEnum.RUNNING
        await db.flush()

        norm = normalize_language(task.language)
        if norm not in SUPPORTED_LANGUAGES:
            raise ValueError(
                f"지원하지 않는 language 입니다: {task.language!r} "
                f"(허용: {', '.join(sorted(SUPPORTED_LANGUAGES))})",
            )

        cost_svc = CostOptimizerService()
        cost_sel = await cost_svc.select_model(task.description)
        strategy = (
            OrchestraStrategy.CONSENSUS
            if cost_sel.complexity == "critical"
            else OrchestraStrategy.PIPELINE
        )
        max_iter = 3 if cost_sel.complexity == "critical" else 2

        orch = Orchestrator(
            domain=OntologyDomain.SOFTWARE,
            strategy=strategy,
            max_iterations=max_iter,
        )
        settings = get_settings()
        pe = PolyglotExecutor(settings.code_sandbox_url or None)
        prompt_base = pe.build_pipeline_user_prompt(task.description, task.language)

        rag_txt = ""
        try:
            rag_txt = await KnowledgeAgent().build_rag_context(db, task.description)
        except Exception:
            log.debug("지식베이스 RAG 미적용", exc_info=True)

        addon = pe.build_system_addon(task.language, framework)

        routing_note = ""
        if cost_sel.complexity in {"complex", "critical"}:
            routing_note = (
                f"\n[COST 라우팅] complexity={cost_sel.complexity} · "
                f"suggested_model={cost_sel.selected_model}"
            )

        preamble = ""
        if rag_txt:
            preamble += f"[유사 구현 참고]\n{rag_txt}\n\n"

        prompt_base = preamble + prompt_base + routing_note
        prompt = (
            f"{prompt_base}\n\n[생성 규칙]\n{addon}"
            if addon else prompt_base
        )

        mon = get_pipeline_monitor()
        t0 = time.perf_counter()
        try:
            await mon.track(
                task.id, "pipeline", "PipelineRunner", "running",
                {"language": task.language, "phase_detail": "enqueue"},
            )
            await mon.track(
                task.id, "plan", "Planner", "running",
                {"_progress_hint": 15},
            )
            await mon.track(task.id, "plan", "Planner", "completed", {})
            await mon.track(
                task.id, "generate", "Generator", "running",
                {"_progress_hint": 30},
            )

            result       = await orch.execute(prompt)
            output       = (result.output or "").strip()
            iterations   = getattr(result, "iterations", 1)
            orch_passed  = getattr(result, "passed", False)

            await mon.track(
                task.id,
                "generate",
                "Generator",
                "completed",
                {"orchestrator_passed": orch_passed, "ralf_iterations": iterations},
            )
            await mon.track(
                task.id, "review", "Reviewer", "running",
                {"_progress_hint": 72, "iteration": iterations},
            )
            await mon.track(
                task.id, "review", "Reviewer", "completed",
                {},
            )
            if iterations > 1:
                await mon.track(
                    task.id, "fix", "Fixer", "running",
                    {"_progress_hint": 82, "loops": iterations - 1},
                )
                await mon.track(
                    task.id, "fix", "Fixer", "completed",
                    {"ralf_iterations": iterations},
                )

            await mon.track(
                task.id, "ontology", "OntologyValidator", "running",
                {"_progress_hint": 90},
            )

            code_clean = extract_fenced_code(output, norm)
            syntax_note = ""
            if norm == "python":
                vr = await self._analyzer.validate_snippet(code_clean, "python")
                on_pass = bool(vr.passed)
            else:
                ont_vr = await pe.validate_polyglot_ontology(code_clean, norm)
                syn = await pe.validate_syntax(code_clean, norm)
                on_pass = bool(ont_vr.passed) and syn.valid
                vr = ont_vr
                if not syn.valid:
                    syntax_note = "; ".join(syn.syntax_errors[:8])

            task.output_code       = code_clean[:16000] if code_clean else None
            task.ontology_passed   = on_pass
            task.status            = TaskStatusEnum.COMPLETED

            fb = vr.summary
            if not vr.passed and vr.errors:
                fb = "; ".join(f"{e.code}:{e.message}" for e in vr.errors[:6])[:4000]
            if syntax_note:
                fb = f"{fb} | syntax: {syntax_note}"[:4000]

            review = TaskReview(
                id=str(uuid.uuid4()),
                task_id=task.id,
                passed=on_pass,
                feedback=fb,
                model_used="pipeline",
            )
            db.add(review)
            await db.flush()

            quality_report = self._quality_report(vr, orch_passed)

            tok_est = len(code_clean or "") // 4 + len(task.description) // 4
            try:
                await cost_svc.record_usage(
                    db,
                    task_id=task.id,
                    selection=cost_sel,
                    actual_tokens=min(max(tok_est, cost_sel.estimated_tokens), 100_000),
                )
            except Exception:
                log.debug("모델 사용 로그 저장 스킵", exc_info=True)

            try:
                ok_run = orch_passed and on_pass
                await KnowledgeAgent().index_execution(
                    db,
                    task_id=task.id,
                    task=task.description,
                    result=code_clean or "",
                    language=task.language,
                    latency_ms=lat_ms,
                    success=ok_run,
                    ontology_passed=on_pass,
                    error_message=(
                        (
                            fb[:900]
                            if fb
                            else (
                                "orchestrator_fail"
                                if not orch_passed
                                else "ontology_fail"
                            )
                        )
                        if not ok_run
                        else None
                    ),
                )
            except Exception:
                log.warning(
                    "Knowledge 인덱스 실패 — 무시하고 진행 (임베딩/온톨로지 확인)",
                    exc_info=True,
                )

            log.info(
                "pipeline 완료 task=%s orch_pass=%s onto=%s",
                task.id[:8],
                orch_passed,
                on_pass,
            )
            redis_url = (get_settings().redis_url or "").strip()
            if redis_url:
                try:
                    await publish_platform_event(
                        redis_url,
                        EVENT_CODE_GENERATED,
                        {
                            "task_id":         task.id,
                            "language":        task.language,
                            "ontology_passed": on_pass,
                            "quality_report":  quality_report,
                        },
                    )
                except Exception as e:
                    log.warning("Redis 이벤트 code.generated 발행 스킵: %s", e)

            lat_ms = (time.perf_counter() - t0) * 1000.0
            await mon.track(
                task.id, "ontology", "OntologyValidator",
                "completed" if on_pass else "failed",
                {"ontology_passed": on_pass},
            )
            await mon.record_completion(
                task.id,
                success=on_pass,
                latency_ms=lat_ms,
                iterations=iterations,
                ontology_passed=on_pass,
                rough_char_count=len(code_clean or ""),
                model_hint="local/e4b-pipeline",
            )

            return {
                "task_id":           task.id,
                "status":            task.status.value,
                "output_code":       task.output_code,
                "ontology_passed":   on_pass,
                "iterations":        iterations,
                "summary":           vr.summary,
                "quality_report":    quality_report,
            }

        except Exception:
            log.exception("pipeline 실패")
            lat_ms = (time.perf_counter() - t0) * 1000.0
            try:
                await mon.track(
                    task.id, "pipeline", "PipelineRunner", "failed",
                    {"error": "exception"},
                )
                await mon.record_completion(
                    task.id,
                    success=False,
                    latency_ms=lat_ms,
                    iterations=0,
                    ontology_passed=False,
                    model_hint="local/e4b-pipeline",
                )
            except Exception:
                log.debug("monitor 실패 기록 스킵", exc_info=True)
            task.status = TaskStatusEnum.FAILED
            await db.flush()
            raise

    def _quality_report(self, vr: Any, orch_passed: bool) -> dict[str, Any]:
        errs = getattr(vr, "errors", None) or []
        out_errs: list[dict[str, str]] = []
        for e in errs[:20]:
            if isinstance(e, ValidationError):
                out_errs.append(
                    {
                        "code":    e.code,
                        "message": e.message,
                        "field":   getattr(e, "field", "") or "",
                    },
                )
            else:
                out_errs.append({"code": "?", "message": str(e), "field": ""})
        return {
            "ontology_passed":      bool(vr.passed),
            "ontology_summary":     vr.summary,
            "ontology_errors":      out_errs,
            "orchestrator_passed":  orch_passed,
        }

    async def generate(
        self,
        db: AsyncSession,
        task: str,
        language: str = "python",
        *,
        auto_commit: bool = False,
        framework: str | None = None,
        quota: "QuotaContext | None" = None,
    ) -> dict[str, Any]:
        """
        POST /pipeline/generate — 함수 설명 기반 코드 생성 + 품질 리포트.

        ``auto_commit`` 이 True 이면 생성 코드를 저장소 내 ``generated/snippets/`` 에
        쓴 뒤 `git add` + `git commit` 한다 (Week 5 5-1-1). ``quota`` 가 주어지면
        호출 종료 후 ``services.quota.record_call`` 로 사용량을 기록한다 (B-4).
        """
        t0 = time.perf_counter()
        success = False
        tokens_est = 0
        model_used: str | None = None
        try:
            payload = await self.run_inline(db, task, language, framework=framework, quota=quota)
            if (
                auto_commit and payload.get("output_code") and payload.get("status") != "failed"
            ):
                await self._try_git_commit_after_generate(
                    payload,
                    natural_task=task,
                    language=language,
                )
            success = bool(payload.get("ontology_passed")) or payload.get(
                "status"
            ) == TaskStatusEnum.COMPLETED.value
            tokens_est = (
                len(str(payload.get("output_code") or "")) // 4 + len(task) // 4
            )
            model_used = "local/e4b-pipeline"
            return payload
        finally:
            if quota is not None:
                try:
                    from services.quota import record_call

                    await record_call(
                        db,
                        quota,
                        success=success,
                        model_used=model_used,
                        tokens_estimated=tokens_est,
                        latency_ms=int((time.perf_counter() - t0) * 1000.0),
                    )
                except Exception:
                    log.warning("billing usage 기록 실패 (generate)", exc_info=True)

    async def _try_git_commit_after_generate(
        self,
        payload: dict[str, Any],
        natural_task: str,
        language: str,
    ) -> None:
        settings = get_settings()
        svc    = GitService(settings)
        repo   = settings.git_repo_path
        tid    = str(payload.get("task_id", "unknown"))
        code   = str(payload.get("output_code") or "")
        try:
            rel = await svc.write_generated_snippet(repo, tid, code, language)
            msg = (
                f"feat(autonogada): codegen task={tid[:8]} — "
                f"{natural_task[:72]}"
            )
            res = await svc.commit(repo, msg, [rel])
            git_info = commit_result_as_dict(res)
            git_info["path"] = rel
            git_info["pr_description"] = GitService.create_pr_description(
                [
                    {
                        "path":   rel,
                        "status": "generated",
                        "summary": natural_task[:120],
                    },
                ],
            )
            payload["git"] = git_info
        except GitOperationError as e:
            log.warning("auto_commit 실패: %s", e)
            payload["git"] = {"committed": False, "error": str(e)}
        except OSError as e:
            log.warning("snippet 쓰기 실패: %s", e)
            payload["git"] = {"committed": False, "error": str(e)}

    async def review_code(
        self,
        code: str,
        language: str = "python",
        context: str | None = None,
        *,
        quota: "QuotaContext | None" = None,
        db: AsyncSession | None = None,
        reviewer_agent: Any = None,
        expected_sha256: str | None = None,
    ) -> dict[str, Any]:
        """
        POST /pipeline/review — fail-closed dual text/json_schema review.

        ``passed = static_ok AND llm_verdict == PASS``. Ontology is informational
        only. LLM missing/error/empty/no-VERDICT/conflict → ``passed=false`` with
        ``feedback`` starting ``LLM_UNAVAILABLE:`` (HTTP 200).

        Live path uses ADK dual LM Studio caller (text VERDICT + json_schema).
        ``reviewer_agent`` remains for unit tests (mocked agent path).
        Does not write ``os.environ``.
        """
        from config import get_settings
        from services.evidence_automation import (
            code_sha256,
            estimate_tokens,
            normalize_source_for_hash,
        )
        from services.review_static import (
            DOC_REVIEW_MAX_TOKENS_FLOOR,
            REVIEW_FINAL_LINE_INSTRUCTION,
            assess_llm_completion,
            normalize_review_language,
            sanitize_code_for_llm_review,
            static_check,
        )

        settings = get_settings()
        t0 = time.perf_counter()
        success = False
        tokens_est = 0
        code_norm = normalize_source_for_hash(code)
        digest = code_sha256(code_norm)
        out: dict[str, Any] = {
            "passed": False,
            "feedback": "",
            "llm_review": "",
            "ontology_passed": None,
            "ontology_summary": "",
            "verdict": "FAIL",
            "llm_used": False,
            "model": None,
            "static_errors": [],
            "code_sha256": digest,
            "artifact_hash": digest,
            "latency_ms": 0,
            "tokens_estimated": 0,
            "tokens_input": None,
            "tokens_output": None,
            "tokens_source": "estimated",
            "sanitize_notes": [],
            "verdict_source": None,
            "runtime_base_url": None,
            "provider": None,
            "routing_policy": None,
            "route_attempts": [],
            "deferred": False,
            "review_meta": None,
        }
        try:
            if expected_sha256 is not None and str(expected_sha256).strip():
                exp = str(expected_sha256).strip().lower()
                if exp != digest:
                    out["feedback"] = (
                        "LLM_UNAVAILABLE: expected_sha256 mismatch "
                        f"(expected={exp[:16]}… got={digest[:16]}…)"
                    )
                    out["verdict"] = "FAIL"
                    return out

            static = static_check(code, language)
            out["static_errors"] = list(static.errors)
            review_kind = normalize_review_language(language)
            code_for_llm, sanitize_notes = sanitize_code_for_llm_review(
                code, language
            )
            out["sanitize_notes"] = list(sanitize_notes)

            if context:
                base_hint = context
            elif review_kind in {"yaml", "markdown", "document"}:
                base_hint = (
                    "제공된 YAML/Markdown 문서의 완전성·문법·필수 항목을 검토하세요. "
                    "파이썬 관례를 적용하지 마세요."
                )
            else:
                base_hint = "제공된 코드의 품질·보안·파이썬 관례를 검토하세요."
            hint = f"{base_hint}\n\n{REVIEW_FINAL_LINE_INSTRUCTION}"
            tokens_est = estimate_tokens(code, hint)
            out["tokens_estimated"] = tokens_est
            out["tokens_input"] = tokens_est
            out["tokens_source"] = "estimated"

            vr_meta = await self._analyzer.validate_snippet(code, language)
            out["ontology_passed"] = bool(getattr(vr_meta, "passed", False))
            out["ontology_summary"] = str(getattr(vr_meta, "summary", "") or "")

            if not static.ok:
                out["feedback"] = (
                    "; ".join(static.errors) or "static syntax check failed"
                )
                return out

            feedback_notes: list[str] = []
            if static.skipped and static.skip_reason:
                feedback_notes.append(static.skip_reason)
            feedback_notes.extend(sanitize_notes)

            model_id = self._resolve_review_model(settings)
            out["model"] = model_id

            # ── Live path: credit-aware dual text + json_schema
            if reviewer_agent is None:
                from services.review_llm import routed_dual_review

                try:
                    max_tokens = int(settings.review_response_max_tokens)
                    if review_kind in {"yaml", "markdown", "document"}:
                        max_tokens = max(max_tokens, DOC_REVIEW_MAX_TOKENS_FLOOR)
                    dual = await routed_dual_review(
                        code_for_llm,
                        context=base_hint,
                        language=language,
                        max_tokens=max_tokens,
                        timeout_ms=int(settings.review_call_timeout_ms),
                        db=db,
                        policy=getattr(settings, "routing_policy", "CREDIT_FIRST"),
                        allow_external=_effective_allow_external(
                            settings, context=base_hint
                        ),
                    )
                except Exception as exc:
                    out["feedback"] = (
                        f"LLM_UNAVAILABLE: dual review failed: "
                        f"{type(exc).__name__}: {exc}"
                    )
                    if feedback_notes:
                        out["feedback"] += "; " + "; ".join(feedback_notes)
                    return out

                out["llm_review"] = dual.llm_review
                out["llm_used"] = dual.llm_used
                out["model"] = dual.model or model_id
                out["runtime_base_url"] = dual.runtime_base_url
                out["verdict_source"] = dual.reconcile_note or None
                out["tokens_source"] = dual.tokens_source
                out["provider"] = dual.provider
                out["routing_policy"] = dual.routing_policy
                out["route_attempts"] = list(dual.route_attempts or [])
                out["deferred"] = bool(dual.deferred)
                out["review_meta"] = dict(dual.review_meta or {})
                if dual.tokens_input is not None:
                    out["tokens_input"] = dual.tokens_input
                if dual.tokens_output is not None:
                    out["tokens_output"] = dual.tokens_output
                out["tokens_estimated"] = int(dual.tokens_estimated or tokens_est)
                tokens_est = out["tokens_estimated"]

                if dual.unavailable_reason:
                    out["feedback"] = dual.unavailable_reason
                    if feedback_notes:
                        out["feedback"] += "; " + "; ".join(feedback_notes)
                    return out

                out["verdict"] = dual.verdict or "FAIL"
                out["feedback"] = dual.feedback or (
                    "LLM verdict PASS"
                    if dual.verdict == "PASS"
                    else "LLM verdict FAIL"
                )
                if feedback_notes:
                    out["feedback"] += "; " + "; ".join(feedback_notes)
                if dual.verdict == "PASS":
                    out["passed"] = True
                    success = True
                return out

            # ── Test / injected agent path (mocked ReviewerAgent)
            reviewer = reviewer_agent
            self._install_review_llm_budget(reviewer, settings)

            try:
                res = await reviewer.run(
                    hint,
                    context={"generated": code_for_llm, "iteration": 0},
                )
            except Exception as exc:
                out["feedback"] = (
                    f"LLM_UNAVAILABLE: review call failed: "
                    f"{type(exc).__name__}: {exc}"
                )
                if feedback_notes:
                    out["feedback"] += "; " + "; ".join(feedback_notes)
                return out

            if not getattr(res, "success", False):
                err = getattr(res, "error", None) or "reviewer 실패"
                out["feedback"] = f"LLM_UNAVAILABLE: {err}"
                if feedback_notes:
                    out["feedback"] += "; " + "; ".join(feedback_notes)
                return out

            review_out = res.output
            llm_review = getattr(review_out, "llm_review", None) or ""
            agent_feedback = getattr(review_out, "feedback", None) or ""
            out["llm_review"] = llm_review
            out["tokens_output"] = estimate_tokens(llm_review, agent_feedback)
            out["tokens_estimated"] = tokens_est + int(out["tokens_output"] or 0)
            out["tokens_source"] = "estimated"
            out["verdict_source"] = "agent_mock"
            tokens_est = out["tokens_estimated"]

            used_model = getattr(res, "model_used", None) or model_id
            if isinstance(used_model, str) and used_model.strip():
                out["model"] = used_model.strip()

            finish_reason = getattr(review_out, "finish_reason", None) or getattr(
                res, "finish_reason", None
            )
            from_reasoning_only = bool(
                getattr(review_out, "from_reasoning_only", False)
                or getattr(res, "from_reasoning_only", False)
            )

            if str(llm_review).strip():
                out["llm_used"] = True

            verdict, unavailable = assess_llm_completion(
                llm_review,
                finish_reason=finish_reason,
                from_reasoning_only=from_reasoning_only,
            )
            if unavailable:
                out["feedback"] = unavailable
                if feedback_notes:
                    out["feedback"] += "; " + "; ".join(feedback_notes)
                if agent_feedback and "LLM_UNAVAILABLE" in unavailable:
                    out["feedback"] += f"; agent_feedback={agent_feedback}"
                return out

            out["verdict"] = verdict
            if verdict != "PASS":
                out["feedback"] = agent_feedback or "LLM verdict FAIL"
                if feedback_notes:
                    out["feedback"] += "; " + "; ".join(feedback_notes)
                return out

            out["feedback"] = agent_feedback or "LLM verdict PASS"
            if feedback_notes:
                out["feedback"] += "; " + "; ".join(feedback_notes)
            out["passed"] = True
            success = True
            return out
        finally:
            out["latency_ms"] = int((time.perf_counter() - t0) * 1000.0)
            # Hash integrity: both digests must be present and equal
            if not out.get("code_sha256") or not out.get("artifact_hash"):
                out["passed"] = False
                out["feedback"] = "LLM_UNAVAILABLE: missing review hash fields"
                success = False
            elif out["code_sha256"] != out["artifact_hash"]:
                out["passed"] = False
                out["feedback"] = "LLM_UNAVAILABLE: code_sha256/artifact_hash mismatch"
                success = False
            if quota is not None and db is not None:
                try:
                    from services.quota import record_call

                    await record_call(
                        db,
                        quota,
                        success=success,
                        model_used="reviewer-heavy",
                        tokens_estimated=tokens_est,
                        latency_ms=out["latency_ms"],
                    )
                except Exception:
                    log.warning("billing usage 기록 실패 (review)", exc_info=True)

    async def fix_code(
        self,
        code: str,
        error_message: str,
        context: str | None = None,
        *,
        quota: "QuotaContext | None" = None,
        db: AsyncSession | None = None,
    ) -> dict[str, Any]:
        """
        POST /pipeline/fix — FixerAgent 로 오류/피드백 기반 수정 코드 생성.
        ``quota`` 가 주어지면 호출 종료 후 ``services.quota.record_call`` 로 사용량을 기록한다.
        """
        t0 = time.perf_counter()
        success = False
        tokens_est = 0
        try:
            review_stub = ReviewResult(
                passed=False,
                feedback=error_message,
                ontology_result=None,
            )
            fixer = FixerAgent(domain=OntologyDomain.SOFTWARE)
            task  = context or "주어진 오류를 해결하도록 코드를 수정하세요."
            res   = await fixer.run(
                task,
                context={
                    "generated": code,
                    "review":    review_stub,
                    "iteration": 1,
                },
            )
            tokens_est = (
                len(code or "") // 4
                + len(error_message or "") // 4
                + len(str(res.output or "")) // 4
            )
            if not res.success:
                return {"fixed_code": None, "error": res.error or "fixer 실패"}
            success = True
            return {"fixed_code": str(res.output).strip(), "error": None}
        finally:
            if quota is not None and db is not None:
                try:
                    from services.quota import record_call

                    await record_call(
                        db,
                        quota,
                        success=success,
                        model_used="fixer",
                        tokens_estimated=tokens_est,
                        latency_ms=int((time.perf_counter() - t0) * 1000.0),
                    )
                except Exception:
                    log.warning("billing usage 기록 실패 (fix)", exc_info=True)

    async def correct_until_pass(
        self,
        code: str,
        language: str = "python",
        *,
        max_retries: int = 2,
        context: str | None = None,
        quota: "QuotaContext | None" = None,
        db: AsyncSession | None = None,
        reviewer_agent: Any = None,
        expected_sha256: str | None = None,
    ) -> dict[str, Any]:
        """Bounded LLM review → fix → re-review loop (fail-closed).

        Stops immediately on verifier ``LLM_UNAVAILABLE``. Enforces max_retries,
        cumulative reviewer + fixer token budgets, wall-clock timeout, per-call
        review deadlines (via review_code), hash integrity, and repeated-code
        detection (same SHA after fix).
        """
        from config import get_settings
        from services.evidence_automation import (
            code_sha256,
            estimate_tokens,
            normalize_source_for_hash,
        )
        from services.polyglot_executor import extract_fenced_code

        settings = get_settings()
        retries = max(0, min(int(max_retries), 3))
        current = normalize_source_for_hash(code)
        seen_shas: set[str] = {code_sha256(current)}
        history: list[dict[str, Any]] = []
        t0 = time.perf_counter()
        reviewer_tokens = 0
        fixer_tokens = 0
        stop_reason: str | None = None

        def _budget_exceeded() -> str | None:
            elapsed = int((time.perf_counter() - t0) * 1000.0)
            if elapsed >= int(settings.correct_max_latency_ms):
                return "timeout"
            if reviewer_tokens >= int(settings.correct_max_reviewer_tokens):
                return "token_budget_reviewer"
            if fixer_tokens >= int(settings.correct_max_fixer_tokens):
                return "token_budget_fixer"
            combined = reviewer_tokens + fixer_tokens
            if combined >= int(settings.correct_max_tokens_estimated):
                return "token_budget"
            return None

        def _result(success: bool, *, last_review: Any = None) -> dict[str, Any]:
            return {
                "success": success,
                "final_code": current,
                "final_code_sha256": code_sha256(current),
                "initial_code_sha256": code_sha256(normalize_source_for_hash(code)),
                "reviews": len([h for h in history if h.get("stage") == "review"]),
                "fixes": len([h for h in history if h.get("stage") == "fix"]),
                "history": history,
                "last_review": last_review
                if last_review is not None
                else (history[-1] if history else None),
                "latency_ms_total": int((time.perf_counter() - t0) * 1000.0),
                "tokens_estimated_total": reviewer_tokens + fixer_tokens,
                "tokens_reviewer_total": reviewer_tokens,
                "tokens_fixer_total": fixer_tokens,
                "stop_reason": stop_reason,
                "model": self._resolve_review_model(settings),
            }

        for attempt in range(retries + 1):
            budget_hit = _budget_exceeded()
            if budget_hit:
                stop_reason = budget_hit
                break

            review = await self.review_code(
                current,
                language,
                context,
                quota=quota,
                db=db,
                reviewer_agent=reviewer_agent,
                expected_sha256=expected_sha256 if attempt == 0 else None,
            )
            reviewer_tokens += int(review.get("tokens_estimated") or 0)
            sha = code_sha256(current)
            review_sha = review.get("code_sha256")
            review_art = review.get("artifact_hash")
            fb = str(review.get("feedback") or "")
            unavailable = fb.startswith("LLM_UNAVAILABLE:")

            # Reject missing or mismatched review hashes (fail-closed)
            if not review_sha or not review_art:
                stop_reason = "hash_missing"
                history.append(
                    {
                        "attempt": attempt,
                        "stage": "review",
                        "code_sha256": review_sha,
                        "passed": False,
                        "verdict": review.get("verdict"),
                        "feedback": "missing review hash fields",
                        "unavailable": True,
                    }
                )
                return _result(False, last_review=review)
            if review_sha != sha or review_art != sha or review_sha != review_art:
                stop_reason = "hash_mismatch"
                history.append(
                    {
                        "attempt": attempt,
                        "stage": "review",
                        "code_sha256": review_sha,
                        "artifact_hash": review_art,
                        "expected_sha256": sha,
                        "passed": False,
                        "verdict": review.get("verdict"),
                        "feedback": "review hash mismatch",
                        "unavailable": True,
                    }
                )
                return _result(False, last_review=review)

            history.append(
                {
                    "attempt": attempt,
                    "stage": "review",
                    "code_sha256": review_sha,
                    "passed": bool(review.get("passed")),
                    "verdict": review.get("verdict"),
                    "llm_used": bool(review.get("llm_used")),
                    "feedback": fb[:300],
                    "latency_ms": review.get("latency_ms"),
                    "tokens_estimated": review.get("tokens_estimated"),
                    "tokens_source": review.get("tokens_source"),
                    "model": review.get("model"),
                    "unavailable": unavailable,
                }
            )
            if unavailable:
                stop_reason = "verifier_unavailable"
                return _result(False, last_review=review)

            if review.get("passed"):
                stop_reason = "passed"
                return _result(True, last_review=review)

            if attempt >= retries:
                stop_reason = "max_retries"
                break

            budget_hit = _budget_exceeded()
            if budget_hit:
                stop_reason = budget_hit
                break

            fix = await self.fix_code(
                current,
                review.get("feedback") or "review failed",
                context=context,
                quota=quota,
                db=db,
            )
            fixed_raw = (fix.get("fixed_code") or "").strip()
            fix_tok = estimate_tokens(
                current,
                str(review.get("feedback") or ""),
                fixed_raw,
            )
            fixer_tokens += fix_tok
            fixed = fixed_raw
            if fixed and "```" in fixed:
                extracted = extract_fenced_code(fixed, language)
                if extracted.strip():
                    fixed = extracted.strip()
            fixed = normalize_source_for_hash(fixed)
            new_sha = code_sha256(fixed) if fixed else None
            history.append(
                {
                    "attempt": attempt,
                    "stage": "fix",
                    "from_sha256": sha,
                    "to_sha256": new_sha,
                    "tokens_estimated": fix_tok,
                    "error": fix.get("error"),
                }
            )
            if not fixed:
                stop_reason = "empty_fix"
                break
            if new_sha in seen_shas or fixed == current:
                stop_reason = "repeated_code"
                break
            seen_shas.add(new_sha)  # type: ignore[arg-type]
            current = fixed

        if stop_reason is None:
            stop_reason = "exhausted"
        return _result(False)

    async def load_task(self, db: AsyncSession, task_id: str) -> CodeTask | None:
        return await db.scalar(select(CodeTask).where(CodeTask.id == task_id))
