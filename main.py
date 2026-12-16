"""
AutoNoGaDa ADK — FastAPI 엔트리

shared-libraries Orchestrator(PIPELINE) + OntologyValidator(SOFTWARE)
"""
import asyncio
import logging
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI

from api import api_router
from config import get_settings
from events import DEFAULT_EVENTS_CHANNEL, EventBus
from observability.fastapi_install import install_observability
from services.llm_platform.env_bootstrap import bootstrap_llm_env
from services.platform_event_handlers import autonogada_incoming_dispatch

log = logging.getLogger("main")

# Resolve GOOGLE/GEMINI + LOCAL_LLM_* aliases before Settings / providers read env.
_bootstrap = bootstrap_llm_env()
if not _bootstrap.ok:
    log.error(
        "LLM env bootstrap CONFLICT — commercial Google routes disabled until resolved"
    )

# Clear Settings cache so AliasChoices pick up bootstrapped env
get_settings.cache_clear()
settings = get_settings()
# Hard-enforce no auto top-up / no key logging regardless of .env
if settings.auto_topup_enabled or settings.log_api_keys:
    log.error("refusing ADK_AUTO_TOPUP_ENABLED / ADK_LOG_API_KEYS — forcing off")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    log.info("%s v%s 시작 (DB 스키마: alembic upgrade head)", settings.service_name, settings.version)
    log.info(
        "routing_policy=%s review_allow_external=%s require_confirmed_credit=%s "
        "env_aliases=%d (secrets not logged)",
        settings.routing_policy,
        settings.review_allow_external,
        settings.require_confirmed_credit,
        len(_bootstrap.applied_aliases),
    )
    app.state.llm_env_bootstrap = _bootstrap.as_dict()

    subscriber_stop = asyncio.Event()
    recovery_stop = asyncio.Event()
    redis_url = (settings.redis_url or "").strip()

    async def run_event_subscriber() -> None:
        await EventBus(redis_url).subscribe(
            DEFAULT_EVENTS_CHANNEL,
            autonogada_incoming_dispatch,
            stop_event=subscriber_stop,
        )

    async def run_recovery_loop() -> None:
        if not settings.auto_recovery_enabled:
            return
        from database import async_session_maker
        from services.llm_platform import deferred as deferred_jobs
        from services.pipeline_runner import PipelineRunner

        runner = PipelineRunner()
        interval = max(5, int(settings.recovery_check_interval_seconds))
        while not recovery_stop.is_set():
            try:
                async with async_session_maker() as db:
                    await deferred_jobs.resume_due_jobs(db, runner=runner, limit=5)
                    await db.commit()
            except Exception:
                log.exception("deferred recovery tick failed")
            try:
                await asyncio.wait_for(recovery_stop.wait(), timeout=interval)
            except asyncio.TimeoutError:
                pass

    sub_task: asyncio.Task[None] | None = None
    recovery_task: asyncio.Task[None] | None = None
    if redis_url:
        sub_task = asyncio.create_task(
            run_event_subscriber(),
            name="autonogada-platform-events-sub",
        )
        log.info("Redis 이벤트 구독: channel=%s", DEFAULT_EVENTS_CHANNEL)
    else:
        log.warning("redis_url 미설정 — 플랫폼 간 이벤트 구독 생략")

    if settings.auto_recovery_enabled:
        recovery_task = asyncio.create_task(
            run_recovery_loop(),
            name="autonogada-llm-recovery",
        )

    yield

    recovery_stop.set()
    subscriber_stop.set()
    for task in (recovery_task, sub_task):
        if task and not task.done():
            try:
                await asyncio.wait_for(task, timeout=5.0)
            except asyncio.TimeoutError:
                task.cancel()
            except Exception:
                log.exception("shutdown task error")

    log.info("%s 종료", settings.service_name)


app = FastAPI(
    title="AutoNoGaDa ADK",
    description="코드 자동화 — SOFTWARE Ontology + Agent PIPELINE",
    version=settings.version,
    lifespan=lifespan,
)

install_observability(app, settings.service_name)

app.include_router(api_router, prefix="/api/v1")

from api.health import router as health_router  # noqa: E402

app.include_router(health_router)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
    )
